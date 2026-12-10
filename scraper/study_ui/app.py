"""FastAPI entry point for the local study workspace."""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from scraper.study_ui import commentary, retrieval
from scraper.study_ui.sample import COLLECTIONS as SAMPLE_COLLECTIONS
from scraper.study_ui.sample import EDGES, EXPLANATION, NODES, PASSAGES, QUESTION

_STATIC = Path(__file__).parent / "static"
_MODE = os.getenv("LDS_STUDY_MODE", "live")
_LOG = logging.getLogger(__name__)
_STOP_WORDS = frozenset(
    "about and are can did does from have how should that the their then this through "
    "used was were what when where which who will with would".split()
)

app = FastAPI(title="LDS Study Graph")
app.mount("/assets", StaticFiles(directory=_STATIC), name="assets")


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1200)
    collections: list[str] = Field(default_factory=lambda: list(retrieval.COLLECTIONS))
    expand: bool = True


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


@app.get("/api/workspace")
def workspace_data() -> dict:
    if _MODE == "sample":
        return {
            "mode": "sample", "collections": SAMPLE_COLLECTIONS,
            "example": _search(SearchRequest(question=QUESTION)),
        }
    return {
        "mode": "live", "collections": retrieval.COLLECTIONS, "example": None,
    }


@app.post("/api/search")
def search(request: SearchRequest) -> dict:
    if not request.question.strip():
        raise HTTPException(422, "Enter a question to search.")
    if set(request.collections) - retrieval.COLLECTIONS.keys():
        raise HTTPException(422, "Select a supported source collection.")
    if _MODE == "sample":
        return _search(request)
    try:
        return retrieval.search(request.question, request.collections, request.expand)
    except retrieval.RetrievalUnavailable as exc:
        _LOG.warning("Live passage search failed", exc_info=True)
        raise HTTPException(503, str(exc)) from exc


def _search_events(result: dict) -> Iterator[str]:
    yield json.dumps({"type": "retrieval", "result": result}, ensure_ascii=False) + "\n"
    if _MODE == "sample" or not result["passages"]:
        return
    try:
        explanation = commentary.generate(result)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _LOG.warning("Study commentary failed (%s)", type(exc).__name__)
        explanation = {
            "explanation": [], "model": "",
            "notice": "Commentary is temporarily unavailable. The retrieved passages are ready to read.",
        }
    yield json.dumps({"type": "commentary", **explanation}, ensure_ascii=False) + "\n"


@app.post("/api/search/stream")
def stream_search(request: SearchRequest) -> StreamingResponse:
    return StreamingResponse(
        _search_events(search(request)), media_type="application/x-ndjson",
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
