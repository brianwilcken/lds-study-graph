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

from anyio import CancelScope
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from scraper.study_ui import (
    access_requests, audit, auth, commentary, deletion, delve_settings, document_access, imports_api, library,
    highlights, history_deletion, notebook, peer, research, retrieval, review, source_catalog, synthesis, tutorials,
)
from scraper.study_ui.provenance import api as authority
from scraper.study_ui.publication import api as publication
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
    research.initialize()
    library.initialize()
    stop = asyncio.Event()
    cleaner = asyncio.create_task(deletion.retry_pending(stop))
    try:
        yield
    finally:
        stop.set()
        await research.shutdown_investigations()
        await cleaner


app = FastAPI(title="PONDER Restoration Studies", lifespan=lifespan)
app.middleware("http")(auth.authorize)
app.mount("/assets", StaticFiles(directory=_STATIC), name="assets")
app.include_router(auth.router)
app.include_router(access_requests.router)
app.include_router(imports_api.router)
app.include_router(library.router)
app.include_router(research.router)
app.include_router(history_deletion.router)
app.include_router(review.router)
app.include_router(notebook.router)
app.include_router(peer.router)
app.include_router(authority.router)
app.include_router(publication.router)
app.include_router(synthesis.router)
app.include_router(tutorials.router)


class SearchRequest(BaseModel):
    origin: highlights.Origin | None = None
    question: str = Field(min_length=1, max_length=1200)
    collections: list[str] = Field(default_factory=lambda: list(retrieval.COLLECTIONS))
    document_ids: list[str] = Field(default_factory=list)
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


@app.api_route("/about", methods=["GET", "HEAD"], include_in_schema=False)
def about_page() -> FileResponse:
    return FileResponse(_STATIC / "about.html")


@app.get("/login", include_in_schema=False)
def login_page(request: Request) -> Response:
    if request.state.user:
        return RedirectResponse("/", status_code=303)
    return FileResponse(_STATIC / "login.html")


@app.get("/register", include_in_schema=False)
def register_page(request: Request) -> Response:
    if request.state.user:
        return RedirectResponse("/", status_code=303)
    return FileResponse(_STATIC / "register.html")


@app.get("/api/workspace")
def workspace_data(request: Request, catalog: bool = True) -> dict:
    user = request.state.user
    elevated = user["role"] == "elevated"
    if _MODE == "sample":
        return {
            "mode": "sample", "collections": SAMPLE_COLLECTIONS,
            "example": _search(SearchRequest(question=QUESTION)), "user": user,
        }
    notice = ""
    try:
        ready = retrieval.ready_collections() if catalog else frozenset()
    except retrieval.RetrievalUnavailable as exc:
        _LOG.warning("Source catalog is unavailable", exc_info=True)
        ready = frozenset()
        notice = str(exc)
    collections = {key: name for key, name in retrieval.COLLECTIONS.items()
                   if key in ready and (elevated or key != "imported")}
    if elevated:
        collections.update(source_catalog.imported_titles(ready))
    documents = library.searchable(user["username"]) if catalog else {}
    return {"mode": "live", "collections": collections, "collections_notice": notice,
            "partial_graphs": source_catalog.partial_graphs(ready, collections),
            "documents": {key: doc["title"] for key, doc in documents.items()},
            "shared_documents": {key: doc["grant"]["owner"] for key, doc in documents.items() if "grant" in doc},
            "models": commentary.MODEL_OPTIONS, "default_model": commentary.default_model(), "example": None,
            "delve": delve_settings.catalog(),
            "imports": elevated, "user": user}


def _requested_sources(request: SearchRequest, user: dict) -> list[str]:
    if not request.question.strip():
        raise HTTPException(422, "Enter a question to search.")
    requested = request.collections
    explicit = "collections" in request.model_fields_set
    if (not requested and not request.document_ids) or any(
            key not in retrieval.COLLECTIONS and not retrieval.is_import(key) for key in requested):
        raise HTTPException(422, "Select a supported source collection.")
    elevated = user["role"] == "elevated"
    if not elevated and any(map(retrieval.is_import, requested)):
        if explicit:
            raise HTTPException(403, "Imported files require elevated access.")
        requested = [key for key in requested if not retrieval.is_import(key)]
    return requested


def _sources(request: SearchRequest, user: dict, *, partial_graphs=None) -> tuple[list[str], list[str]]:
    requested = _requested_sources(request, user)
    if _MODE == "sample":
        return requested, list(SAMPLE_COLLECTIONS) if request.follow_other_sources else requested
    if not requested and not (request.expand and request.follow_other_sources):
        return [], []
    ready = retrieval.ready_collections()
    allowed = retrieval.ready_scope(list(retrieval.COLLECTIONS), ready)
    if user["role"] != "elevated":
        allowed = [key for key in allowed if not retrieval.is_import(key)]
    requested = retrieval.expand_imports(requested, allowed)
    selected = [key for key in requested if key in allowed]
    if "collections" in request.model_fields_set and len(selected) != len(requested):
        raise HTTPException(409, "A selected source is awaiting publication. Refresh the source list.")
    graph_scope = allowed if request.follow_other_sources else selected
    if partial_graphs is not None:
        partial_graphs.update(source_catalog.partial_graphs(ready, graph_scope if request.expand else selected))
    return selected, graph_scope


def _status(result: dict) -> str:
    if not result["passages"]:
        return "no_results"
    if result.get("exploration_reason") == "stopped":
        return "stopped"
    return "partial" if result.get("graph_notice") else "complete"


def _explore(request: SearchRequest, result: dict, hits: list, allowed: list[str], run: research.Run,
             graph_documents: dict) -> dict:
    if not hits or not request.expand:
        return result
    run.checkpoint(result=result)
    model = request.model or commentary.default_model()

    def report(event):
        run.observe(event, model)
        if event["type"] == "audit" and audit.needs_checkpoint(event):
            run.checkpoint()
        if event["type"] == "hop":
            run.checkpoint(result=event["result"])

    exploration = Exploration(result, hits, allowed, request.effort, model, asyncio.Event(), report,
                              documents=graph_documents,
                              checkpoint=lambda snapshot: run.checkpoint(result=snapshot))
    with document_access.watch(run.access), audit.capture(report):
        return asyncio.run(exploration.run())


def _submit(request: SearchRequest, user: dict, *, stream: bool):
    owner = user["username"]
    run = None
    if request.document_ids and _MODE == "sample":
        raise HTTPException(422, "Personal documents require live search.")
    documents = library.searchable(owner, request.document_ids) if request.document_ids else {}
    graph_documents = {}
    if request.expand and _MODE == "live":
        eligible = library.searchable(owner) if request.follow_other_sources else documents
        graph_documents = {key: doc for key, doc in eligible.items() if doc["graph_ready"]}

    partial_graphs = {}

    def begin(selected, allowed):
        settings = request.model_dump(exclude={"question", "document_ids", "origin"})
        if request.origin:
            with auth.connection() as db:
                settings["origin"] = highlights.origin(db, user, request.origin)
        settings["model"] = request.model or commentary.default_model()
        if documents:
            settings["documents"] = documents
        if graph_documents:
            settings["graph_documents"] = graph_documents
        if partial_graphs:
            settings["partial_graphs"] = partial_graphs
        settings.update(collections=selected, graph_collections=allowed if request.expand else [])
        if labels := source_catalog.imported_titles(selected + settings["graph_collections"]):
            settings["import_titles"] = labels
        return research.begin(owner, request.question, settings, role=user["role"])

    try:
        selected, allowed = _sources(request, user, partial_graphs=partial_graphs)
        if _MODE == "sample":
            result, hits = _search(request.model_copy(update={"collections": selected})), []
            if not stream:
                return result
        else:
            run = begin(selected, allowed)
            with document_access.watch(run.access), audit.capture(lambda event: audit.observe(run.record, event)):
                options = {"documents": documents} if documents else {}
                result, hits = retrieval.lookup(request.question, selected, request.expand, **options)
            run.access.check()
            if not stream:
                result = _explore(request, result, hits, allowed, run, graph_documents)
                run.checkpoint(result=result, status=_status(result))
                return result | {"session_id": run.session_id}
        return _SearchStream(result, saved=run, model=request.model, hits=hits, collections=allowed,
                             effort=request.effort, owner=owner, graph_documents=graph_documents)
    except document_access.AccessChanged:
        if run:
            run.interrupt()
        return JSONResponse({"detail": document_access.NOTICE}, status_code=409)
    except retrieval.RetrievalUnavailable as exc:
        _LOG.warning("Live passage search failed", exc_info=True)
        if run is None:
            # The catalog itself was unavailable after request and role validation.
            try:
                run = begin(_requested_sources(request, user), [])
            except document_access.AccessChanged:
                return JSONResponse({"detail": document_access.NOTICE}, status_code=409)
        run.finish("failed")
        return JSONResponse({"detail": str(exc), "session_id": run.session_id}, status_code=503)
    except Exception:
        if run is None:
            raise
        run.finish("failed")
        _LOG.exception("Ask failed for session %s", run.session_id)
        return JSONResponse({"detail": "The search failed.", "session_id": run.session_id}, status_code=500)


@app.post("/api/search")
def search(request: SearchRequest, browser: Request):
    return _submit(request, browser.state.user, stream=False)


@app.post("/api/search/stream")
def stream_search(request: SearchRequest, browser: Request):
    return _submit(request, browser.state.user, stream=True)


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
    emitted = []

    def publish(paragraph, model_name):
        emitted.append(paragraph)
        send({"type": "commentary_paragraph", "paragraph": paragraph, "model": model_name})

    try:
        document_access.check()
        with audit.capture(send):
            explanation = commentary.answer(
                result, model=model, cancelled=cancelled,
                report=lambda message: send({"type": "status", "message": message}),
                emit=publish,
            )
    except document_access.AccessChanged:
        raise
    except AskWorkerUnavailable as exc:
        explanation = {"explanation": [], "model": "", "notice": f"{exc} The retrieved passages are ready to read."}
    except Exception as exc:
        _LOG.warning("Study commentary failed (%s)", type(exc).__name__)
        explanation = {
            "explanation": [], "model": "",
            "notice": "Commentary is temporarily unavailable. The retrieved passages are ready to read.",
        }
    if emitted:
        # The browser has already shown these paragraphs, even if the worker then failed.
        explanation["explanation"] = emitted + explanation["explanation"][len(emitted):]
        explanation["model"] = explanation.get("model") or model
    if not cancelled.is_set():
        send({"type": "commentary", **explanation})


class _SearchStream(StreamingResponse):
    """Close the run even if the client leaves during a send, including the headers."""

    def __init__(self, result, *, saved, **options):
        self.saved = saved
        self.result = result
        super().__init__(_search_events(result, saved=saved, **options), media_type="application/x-ndjson",
                         headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    async def stream_response(self, send):
        try:
            await super().stream_response(send)
        except BaseException:
            with CancelScope(shield=True):
                await self.body_iterator.aclose()
                if self.saved:
                    # If the generator never started, there was no finally block.
                    # Its own terminal write takes precedence if it did run.
                    try:
                        await run_in_threadpool(self.saved.checkpoint, result=self.result, status="interrupted")
                    except document_access.AccessChanged:
                        await run_in_threadpool(self.saved.interrupt)
            raise


async def _search_events(result: dict, model=None, *, hits=None, collections=None, effort="low",
                         owner=None, saved: research.Run | None = None, graph_documents=None):
    def line(event):
        if saved:
            event["session_id"] = saved.session_id
        return json.dumps(event, ensure_ascii=False) + "\n"

    explore = bool(hits and result["graph_expanded"])
    initial = {"type": "retrieval", "result": result}
    loop = asyncio.get_running_loop()
    pending = asyncio.Queue()
    events = asyncio.Queue()
    cancelled = Event()
    stop = asyncio.Event()
    search_id = uuid4().hex
    model = model or commentary.default_model()
    frozen = result
    ready = asyncio.Event()

    async def produce():
        with document_access.watch(saved.access if saved else None):
            await explore_and_write()

    async def explore_and_write():
        nonlocal frozen
        if explore:
            run = Exploration(result, hits, collections, effort, model, stop, pending.put_nowait,
                              documents=graph_documents,
                              checkpoint=lambda data: pending.put_nowait({"type": "batch", "result": data}))
            with audit.capture(pending.put_nowait):
                frozen = await run.run()
            _active.pop(search_id, None)
        pending.put_nowait({"type": "writing", "message": "Writing the cited answer",
                            "reason": frozen.get("exploration_reason"), "notice": frozen.get("graph_notice", "")})
        await ready.wait()
        if cancelled.is_set():
            return
        await asyncio.to_thread(_write_answer, frozen, model, cancelled,
                                lambda event: loop.call_soon_threadsafe(pending.put_nowait, event))

    async def record():
        # Serialize checkpoints independently of browser backpressure. Only publish
        # progress once the corresponding evidence or validated text is durable.
        paragraphs = []
        while (event := await pending.get()) is not None:
            kind = event["type"]
            if saved:
                saved.observe(event, model)
                if kind in ("batch", "hop"):
                    await run_in_threadpool(saved.checkpoint, result=event["result"])
                elif kind == "audit" and audit.needs_checkpoint(event):
                    await run_in_threadpool(saved.checkpoint)
                elif kind == "writing":
                    if explore:
                        await run_in_threadpool(saved.checkpoint, result=frozen)
                    audit.observe(saved.record, {"action": "writing", "time": audit.now(),
                                                "settings": {"requested_model": model}})
                    await run_in_threadpool(saved.checkpoint)
                elif kind in ("commentary_paragraph", "commentary"):
                    ids = [p["id"] for p in frozen["passages"]] if event.get("model") else []
                    if kind == "commentary_paragraph":
                        paragraphs.append(event["paragraph"])
                        await run_in_threadpool(saved.checkpoint, answer={
                            "model": event["model"], "explanation": paragraphs, "evidence_ids": ids,
                        })
                    else:
                        status = _status(frozen)
                        if status == "complete" and event.get("notice"):
                            status = "partial"
                        await run_in_threadpool(saved.finish, status, answer=event | {"evidence_ids": ids})
            if kind not in ("batch", "audit"):
                events.put_nowait(event)
            if kind == "writing":
                ready.set()

    producer = recorder = None
    finished = False
    try:
        empty = not result["passages"]
        if saved:
            with CancelScope(shield=True):
                await run_in_threadpool(saved.checkpoint, result=result, status="no_results" if empty else "running")
        if _MODE == "sample" or empty:
            finished = True
            yield line(initial)
            return
        if explore:
            initial["search_id"] = search_id
            _active[search_id] = (owner, stop)
        yield line(initial)
        producer = asyncio.create_task(produce())
        producer.add_done_callback(lambda _: pending.put_nowait(None))
        recorder = asyncio.create_task(record())
        recorder.add_done_callback(lambda _: events.put_nowait(None))
        started = monotonic()
        while True:
            try:
                event = await asyncio.wait_for(events.get(), timeout=5)
            except TimeoutError:
                event = {"type": "heartbeat" if search_id in _active else "commentary_heartbeat",
                         "elapsed_seconds": int(monotonic() - started)}
            # A result may have waited in the queue behind a slow client.
            if saved and saved.access:
                await run_in_threadpool(saved.access.check)
            if event is None:
                recorder.result()
                producer.result()
                break
            if event["type"] == "writing":
                started = monotonic()
            finished = event["type"] == "commentary"
            yield line(event)
            if finished:
                break
    except document_access.AccessChanged:
        stop.set()
        cancelled.set()
        with CancelScope(shield=True):
            await run_in_threadpool(saved.interrupt)
        finished = True
        yield line({"type": "access_changed", "notice": document_access.NOTICE})
    finally:
        _active.pop(search_id, None)
        stop.set()
        cancelled.set()
        with CancelScope(shield=True):
            failed = False
            if producer is not None:
                if not ready.is_set():
                    producer.cancel()
                outcomes = await asyncio.gather(producer, recorder, return_exceptions=True)
                failed = any(isinstance(outcome, Exception) for outcome in outcomes)
            if saved and not finished:
                await run_in_threadpool(saved.finish, "failed" if failed else "interrupted")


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
