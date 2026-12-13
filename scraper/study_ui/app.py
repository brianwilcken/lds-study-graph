"""FastAPI entry point for the local study workspace."""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from scraper.study_ui import auth, commentary, imports_api, retrieval
from scraper.study_ui.ask_workers import AskWorkerUnavailable
from scraper.study_ui.sample import COLLECTIONS as SAMPLE_COLLECTIONS
from scraper.study_ui.sample import EDGES, EXPLANATION, NODES, PASSAGES, QUESTION

_STATIC = Path(__file__).parent / "static"
_MODE = os.getenv("LDS_STUDY_MODE", "live")
_LOG = logging.getLogger(__name__)
_STOP_WORDS = frozenset(
    "about and are can did does from have how should that the their then this through "
    "used was were what when where which who will with would".split()
)

@asynccontextmanager
async def lifespan(_: FastAPI):
    auth.initialize()
    yield


app = FastAPI(title="Scripture Study Graph", lifespan=lifespan)
app.middleware("http")(auth.authorize)
app.mount("/assets", StaticFiles(directory=_STATIC), name="assets")
app.include_router(auth.router)
app.include_router(imports_api.router)


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1200)
    collections: list[str] = Field(default_factory=lambda: list(retrieval.COLLECTIONS))
    expand: bool = True
    model: commentary.AskModel | None = None


class PreviewRequest(BaseModel):
    kind: Literal["node", "edge"]
    id: str = Field(min_length=1, max_length=120)


def _terms(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.casefold())) - _STOP_WORDS


def _search(request: SearchRequest) -> dict:
    terms = _terms(request.question)
    direct = []
    for passage_id, passage in PASSAGES.items():
        if passage["collection"] not in request.collections:
            continue
        matched = terms & _terms(" ".join((passage["title"], passage["quote"], passage["terms"])))
        if matched:
            direct.append((len(matched), passage_id))
    origin = {passage_id: "search" for _, passage_id in sorted(direct, key=lambda row: -row[0])[:2]}
    seeds = set(origin)
    if request.expand:
        for edge in EDGES:
            endpoints = {edge["source"], edge["target"]}
            if not endpoints & seeds:
                continue
            for passage_id in edge["evidence"]:
                if PASSAGES[passage_id]["collection"] in request.collections:
                    origin.setdefault(passage_id, "graph")

    results = [
        {key: value for key, value in passage.items() if key != "terms"} | {"origin": origin[passage_id]}
        for passage_id, passage in PASSAGES.items() if passage_id in origin
    ]
    edges = [edge for edge in EDGES if set(edge["evidence"]) & origin.keys()]
    node_ids = {endpoint for edge in edges for endpoint in (edge["source"], edge["target"])}
    nodes = [node for node_id, node in NODES.items() if node_id in node_ids]
    explanation = []
    if terms >= {"nephi", "obedience"} and {"nephi", "eyring"} <= origin.keys():
        explanation = [paragraph for paragraph in EXPLANATION if set(paragraph["citations"]) <= origin.keys()]
    elif results:
        explanation = [
            {"text": f'{row["title"]} contains this passage: “{row["quote"]}”', "citations": [row["id"]]}
            for row in results
        ]
    return {
        "question": request.question, "passages": results, "explanation": explanation,
        "graph": {"nodes": nodes, "edges": edges},
    }


@app.get("/", include_in_schema=False)
def workspace() -> FileResponse:
    return FileResponse(_STATIC / "index.html")


@app.get("/login", include_in_schema=False)
def login_page(request: Request) -> Response:
    if request.state.user:
        return RedirectResponse("/", status_code=303)
    return FileResponse(_STATIC / "login.html")


@app.get("/api/workspace")
def workspace_data(request: Request) -> dict:
    user = request.state.user
    elevated = user["role"] == "elevated"
    if _MODE == "sample":
        return {
            "mode": "sample", "collections": SAMPLE_COLLECTIONS,
            "example": _search(SearchRequest(question=QUESTION)), "user": user,
        }
    notice = ""
    try:
        ready = retrieval.ready_collections()
    except retrieval.RetrievalUnavailable as exc:
        _LOG.warning("Source catalog is unavailable", exc_info=True)
        ready = frozenset()
        notice = str(exc)
    collections = {key: name for key, name in retrieval.COLLECTIONS.items()
                   if key in ready and (elevated or key != "imported")}
    default_model = os.getenv("LDS_STUDY_COMMENTARY_MODEL", commentary.DEFAULT_MODEL)
    if default_model not in commentary.MODEL_OPTIONS:
        default_model = commentary.DEFAULT_MODEL
    return {"mode": "live", "collections": collections, "collections_notice": notice,
            "models": commentary.MODEL_OPTIONS, "default_model": default_model, "example": None,
            "imports": elevated, "user": user}


@app.post("/api/search")
def search(request: SearchRequest, browser: Request) -> dict:
    if not request.question.strip():
        raise HTTPException(422, "Enter a question to search.")
    requested = request.collections
    explicit_sources = "collections" in request.model_fields_set
    if set(requested) - retrieval.COLLECTIONS.keys():
        raise HTTPException(422, "Select a supported source collection.")
    if "imported" in requested and browser.state.user["role"] != "elevated":
        if explicit_sources:
            raise HTTPException(403, "Imported files require elevated access.")
        requested = [key for key in requested if key != "imported"]
    if _MODE == "sample":
        return _search(request.model_copy(update={"collections": requested}))
    try:
        ready = retrieval.ready_collections()
        collections = [key for key in requested if key in ready]
        if explicit_sources and len(collections) != len(requested):
            raise HTTPException(409, "A selected source is awaiting publication. Refresh the source list.")
        return retrieval.search(request.question, collections, request.expand)
    except retrieval.RetrievalUnavailable as exc:
        _LOG.warning("Live passage search failed", exc_info=True)
        raise HTTPException(503, str(exc)) from exc


def _search_events(result: dict, model: commentary.AskModel | None = None) -> Iterator[str]:
    yield json.dumps({"type": "retrieval", "result": result}, ensure_ascii=False) + "\n"
    if _MODE == "sample" or not result["passages"]:
        return
    events = Queue()
    cancelled = Event()
    started = monotonic()

    def write_answer() -> None:
        try:
            explanation = commentary.answer(
                result, model=model, cancelled=cancelled,
                report=lambda message: events.put({"type": "status", "message": message}),
                emit=lambda paragraph, model_name: events.put({
                    "type": "commentary_paragraph", "paragraph": paragraph, "model": model_name,
                }),
            )
        except AskWorkerUnavailable as exc:
            explanation = {"explanation": [], "model": "", "notice": f"{exc} The retrieved passages are ready to read."}
        except Exception as exc:
            _LOG.warning("Study commentary failed (%s)", type(exc).__name__)
            explanation = {
                "explanation": [], "model": "",
                "notice": "Commentary is temporarily unavailable. The retrieved passages are ready to read.",
            }
        events.put({"type": "commentary", **explanation})

    Thread(target=write_answer, name="ask-commentary", daemon=True).start()
    try:
        while True:
            try:
                event = events.get(timeout=10)
            except Empty:
                event = {"type": "commentary_heartbeat", "elapsed_seconds": int(monotonic() - started)}
            yield json.dumps(event, ensure_ascii=False) + "\n"
            if event["type"] == "commentary":
                break
    finally:
        cancelled.set()


@app.post("/api/search/stream")
def stream_search(request: SearchRequest, browser: Request) -> StreamingResponse:
    return StreamingResponse(
        _search_events(search(request, browser), request.model), media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@app.post("/api/graph/preview")
def deletion_preview(request: PreviewRequest) -> dict:
    if request.kind == "node":
        selected = NODES.get(request.id)
        edges = [edge for edge in EDGES if request.id in (edge["source"], edge["target"])]
    else:
        selected = next((edge for edge in EDGES if edge["id"] == request.id), None)
        edges = [selected] if selected else []
    if selected is None:
        raise HTTPException(404, "Select an item in the sample graph.")

    removed_edges = {edge["id"] for edge in edges}
    affected = {endpoint for edge in edges for endpoint in (edge["source"], edge["target"])}
    supported = {
        endpoint for edge in EDGES if edge["id"] not in removed_edges
        for endpoint in (edge["source"], edge["target"])
    }
    removed_nodes = affected - supported - PASSAGES.keys()
    if request.kind == "node":
        removed_nodes.add(request.id)
    return {
        "mode": "sample",
        "nodes": [node["label"] for key, node in NODES.items() if key in removed_nodes],
        "edges": [f'{NODES[edge["source"]]["label"]} → {NODES[edge["target"]]["label"]}' for edge in edges],
        "evidence_links": sum(len(edge["evidence"]) for edge in edges),
    }
