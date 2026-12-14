"""FastAPI entry point for the local study workspace."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from scraper.study_ui import auth, commentary, imports_api, retrieval
from scraper.study_ui.ask_workers import AskWorkerUnavailable
from scraper.study_ui.exploration import Effort, Exploration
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
    effort: Effort = "low"
    follow_other_sources: bool = False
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
                if request.follow_other_sources or PASSAGES[passage_id]["collection"] in request.collections:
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
    return {"mode": "live", "collections": collections, "collections_notice": notice,
            "models": commentary.MODEL_OPTIONS, "default_model": commentary.default_model(), "example": None,
            "imports": elevated, "user": user}


def _sources(request: SearchRequest, user: dict) -> tuple[list[str], list[str]]:
    if not request.question.strip():
        raise HTTPException(422, "Enter a question to search.")
    requested = request.collections
    explicit = "collections" in request.model_fields_set
    if set(requested) - retrieval.COLLECTIONS.keys():
        raise HTTPException(422, "Select a supported source collection.")
    elevated = user["role"] == "elevated"
    if not elevated and "imported" in requested:
        if explicit:
            raise HTTPException(403, "Imported files require elevated access.")
        requested = [key for key in requested if key != "imported"]
    if _MODE == "sample":
        return requested, list(SAMPLE_COLLECTIONS) if request.follow_other_sources else requested
    ready = retrieval.ready_collections()
    allowed = [key for key in retrieval.COLLECTIONS if key in ready and (elevated or key != "imported")]
    selected = [key for key in requested if key in allowed]
    if explicit and len(selected) != len(requested):
        raise HTTPException(409, "A selected source is awaiting publication. Refresh the source list.")
    return selected, allowed if request.follow_other_sources else selected


@app.post("/api/search")
def search(request: SearchRequest, browser: Request) -> dict:
    try:
        selected, allowed = _sources(request, browser.state.user)
        if _MODE == "sample":
            return _search(request.model_copy(update={"collections": selected}))
        if not request.expand or request.effort == "low":
            options = {"graph_collections": allowed} if request.follow_other_sources else {}
            return retrieval.search(request.question, selected, request.expand, **options)
        result, hits = retrieval.lookup(request.question, selected, True)
        if not hits:
            return result
        run = Exploration(result, hits, allowed, request.effort, request.model or commentary.default_model(),
                          asyncio.Event(), lambda event: None)
        return asyncio.run(run.run())
    except retrieval.RetrievalUnavailable as exc:
        _LOG.warning("Live passage search failed", exc_info=True)
        raise HTTPException(503, str(exc)) from exc


# The workspace runs in a single FastAPI process. Stop targets the exploration
# phase only. Disconnect also cancels commentary and releases search state.
_active: dict[str, tuple[str, asyncio.Event]] = {}


class StopRequest(BaseModel):
    search_id: str = Field(min_length=32, max_length=32)


@app.post("/api/search/stop")
async def stop_exploration(request: StopRequest, browser: Request) -> dict:
    active = _active.get(request.search_id)
    if active is None or active[0] != browser.state.user["username"]:
        raise HTTPException(404, "This exploration is no longer active.")
    active[1].set()
    return {"stopped": True}


def _write_answer(result, model, cancelled, send):
    try:
        explanation = commentary.answer(
            result, model=model, cancelled=cancelled,
            report=lambda message: send({"type": "status", "message": message}),
            emit=lambda paragraph, model_name: send({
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
    send({"type": "commentary", **explanation})


def _line(event: dict) -> str:
    return json.dumps(event, ensure_ascii=False) + "\n"


async def _search_events(result: dict, model=None, *, hits=None, collections=None, effort="low", owner=None):
    explore = bool(hits and result["graph_expanded"])
    initial = {"type": "retrieval", "result": result}
    if _MODE == "sample" or not result["passages"]:
        yield _line(initial)
        return
    loop = asyncio.get_running_loop()
    events = asyncio.Queue()
    cancelled = Event()
    stop = asyncio.Event()
    search_id = uuid4().hex
    if explore:
        initial["search_id"] = search_id
        _active[search_id] = (owner, stop)
    model = model or commentary.default_model()

    async def produce():
        frozen = result
        if explore:
            run = Exploration(result, hits, collections, effort, model, stop, events.put_nowait)
            frozen = await run.run()
            _active.pop(search_id, None)
        events.put_nowait({"type": "writing", "message": "Writing the cited answer",
                           "reason": frozen.get("exploration_reason"), "notice": frozen.get("graph_notice", "")})
        await asyncio.to_thread(_write_answer, frozen, model, cancelled,
                                lambda event: loop.call_soon_threadsafe(events.put_nowait, event))

    task = None
    try:
        yield _line(initial)
        task = asyncio.create_task(produce())
        started = monotonic()
        while True:
            try:
                event = await asyncio.wait_for(events.get(), timeout=5)
            except TimeoutError:
                if task.done():
                    task.result()
                event = {"type": "heartbeat" if search_id in _active else "commentary_heartbeat",
                         "elapsed_seconds": int(monotonic() - started)}
            if event["type"] == "writing":
                started = monotonic()
            yield _line(event)
            if event["type"] == "commentary":
                break
    finally:
        _active.pop(search_id, None)
        stop.set()
        cancelled.set()
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@app.post("/api/search/stream")
def stream_search(request: SearchRequest, browser: Request) -> StreamingResponse:
    try:
        selected, allowed = _sources(request, browser.state.user)
        if _MODE == "sample":
            result, hits = _search(request.model_copy(update={"collections": selected})), []
        else:
            result, hits = retrieval.lookup(request.question, selected, request.expand)
    except retrieval.RetrievalUnavailable as exc:
        _LOG.warning("Live passage search failed", exc_info=True)
        raise HTTPException(503, str(exc)) from exc
    return StreamingResponse(
        _search_events(result, request.model, hits=hits, collections=allowed, effort=request.effort,
                       owner=browser.state.user["username"]),
        media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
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
