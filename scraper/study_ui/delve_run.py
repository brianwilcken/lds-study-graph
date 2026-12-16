"""Run one frozen Delve revision with a cancellable retrieval budget."""

import asyncio
import logging
from threading import Event
from time import monotonic

from fastapi import HTTPException

from scraper.study_ui import (
    ask_workers, audit, commentary, delve_graph, delve_review, delve_search, document_access,
    evidence_review, locations, retrieval,
)

_LOG = logging.getLogger(__name__)


class Control:
    def __init__(self):
        self.stop = asyncio.Event()
        self.cancelled = Event()
        self.report("Checking sources")

    def report(self, phase, **fields):
        self.progress = {"phase": phase, **fields}

    def cancel(self):
        self.stop.set()
        self.cancelled.set()

    def reason(self, deadline):
        if self.stop.is_set():
            return "stopped"
        if monotonic() >= deadline:
            return "deadline"
        return None

    async def lookup(self, call, deadline, default):
        """Abandon a slow read without waiting for an unrelated route."""
        task = asyncio.create_task(call)
        stopped = asyncio.create_task(self.stop.wait())
        try:
            done, _ = await asyncio.wait([task, stopped], timeout=max(0, deadline - monotonic()),
                                         return_when=asyncio.FIRST_COMPLETED)
            if task in done:
                return task.result()
        except (HTTPException, *retrieval._SERVICE_ERRORS):
            _LOG.warning("Delve lookup failed", exc_info=True)
        finally:
            stopped.cancel()
            task.cancel()
            await asyncio.gather(task, stopped, return_exceptions=True)
        return default


async def investigate(snapshot, branch, user, scope, control, checkpoint, *, write=True):
    settings = branch["retrieval"]["effective"]
    deadline = monotonic() + settings["time_limit_seconds"]
    start = branch["start"]
    started_at = audit.now()
    with document_access.watch(scope.access):
        ready = set()
        if scope.collections or scope.graph_collections or start.get("collection", "personal") != "personal":
            ready = await control.lookup(asyncio.to_thread(retrieval.ready_collections), deadline, set())
        if start.get("kind") in ("entity", "relationship", "commentary"):
            cls = delve_graph.CommentaryReview if start["kind"] == "commentary" else delve_graph.GraphReview
            review = cls(snapshot, branch, scope, ready, control, deadline)
            record = {"revision_id": branch["revision_id"], "input_version": audit.version(start),
                      "started_at": started_at, "operations": [], "context_available": True}
            models = await control.lookup(asyncio.to_thread(ask_workers.commentary_models,
                                          commentary.preferred_worker(), branch["model"], None), deadline, {})
            review.hosts = list(models)
            review.partial = not models
            context = await review.context(snapshot, user, record)
            await review.explore(snapshot, user, scope, ready, record)
        else:
            review, record, context = await _passage(snapshot, branch, user, scope, ready, control, deadline, started_at)
        reason = control.reason(deadline)
        review.export(record, reason)
        for operation in [*record["operations"], *record["batches"], *record["hops"]]:
            operation["operation_id"] = audit.version([branch["revision_id"], operation])
        record["status"] = "partial" if reason or review.partial else "complete"
        record.pop("ended_at", None)
        record["retrieved_at"] = audit.now()
        if not write:
            record["retained_context"] = context if record.get("focus") else _surroundings(context, set())
        if write and not control.stop.is_set() and record["included"]:
            await asyncio.to_thread(checkpoint, record, scope)
            control.report("Preparing commentary")
            await asyncio.to_thread(write_answer, snapshot, branch, record, context, control)
        if control.stop.is_set():
            record["status"] = "stopped"
        record["ended_at"] = audit.now()
        return record


async def _passage(snapshot, branch, user, scope, ready, control, deadline, started_at):
    start, settings = branch["start"], branch["retrieval"]["effective"]
    review = delve_review.Review(snapshot, branch, scope, ready, control, deadline)
    control.report("Searching passages and connections")
    fallback = {"revision_id": branch["revision_id"], "input_version": audit.version(start),
                "matches": [], "passages": [], "operations": [], "status": "failed"}
    semantic = delve_search.search(snapshot, branch, user, scope, ready=ready, deadline=deadline,
                                   cancelled=control.cancelled)
    # Give individual semantic routes time to return their partial
    # results when they hit the common deadline.
    record, graph, models, context = await asyncio.gather(
        control.lookup(semantic, deadline + 0.1, fallback),
        control.lookup(asyncio.to_thread(review.fetch, set()), deadline, None),
        control.lookup(asyncio.to_thread(ask_workers.commentary_models, commentary.preferred_worker(),
                                        branch["model"], None), deadline, {}),
        control.lookup(asyncio.to_thread(locations.resolve, snapshot["result"], user, start["passage_id"],
                                        start["edge_id"], window=branch["context_window"]), deadline, None),
    )
    if record is fallback:
        record["error"] = control.reason(deadline) or "unavailable"
    record["started_at"] = started_at
    review.semantic(record)
    review.hosts = list(models)
    frontier = set()
    partial = record["status"] != "complete"
    for hop in range(1, settings["graph_hops"] + 1):
        if hop > 1:
            control.report("Following connections", hop=hop)
            graph = await control.lookup(asyncio.to_thread(review.fetch, frontier), deadline, None)
        if graph is None:
            partial = True
            record["graph_error"] = control.reason(deadline) or "unavailable"
            graph = ([], [])
        edges = review.discover(hop, frontier, *graph)
        reserve = bool(edges and hop < settings["graph_hops"])
        await review.assess(hop, edges, reserve)
        frontier = review.connect()
        if control.reason(deadline) or not review.hosts or review.used >= settings["candidate_limit"]:
            break
        if not frontier:
            if reserve:
                await review.assess(hop, [], False)
                frontier = review.connect()
            if not frontier or review.used >= settings["candidate_limit"]:
                break
    record["context_available"] = context is not None
    if context:
        record["context"] = {side: [p["chunk_id"] for p in context[side]] for side in ("before", "after")}
    review.partial |= partial or context is None
    return review, record, context


def _surroundings(context, selected):
    if not context:
        return {}
    # A graph selection may start partway into the indexed chunk.
    before = [p["text"] for p in context["before"]] + [context["text"][:context["start"]]]
    after = [context["text"][context["end"]:]] + [p["text"] for p in context["after"]]
    return {side: "\n".join(piece for piece in pieces if piece and piece not in selected)
            for side, pieces in (("before", before), ("after", after))}


def write_answer(snapshot, branch, record, context, control):
    indexed = {p["id"]: p for p in snapshot["result"]["passages"] + record["passages"]}
    selected = [indexed[pid] for pid in record["included"]]
    metadata = {"original_question": snapshot["original_question"], "counterarguments": branch["counterarguments"]}
    if record.get("focus"):
        metadata.update(focus=record["focus"], context=context)
    else:
        metadata["context"] = _surroundings(context, {p["quote"] for p in selected})
    priority = evidence_review.priority_ids(record, selected)
    inputs = {"priority_ids": priority, "question": branch["question"], "passages": selected, "graph": record["graph"], "delve": metadata}
    if notes := branch.get("researcher_notes"):
        inputs["researcher_notes"] = notes
    record["retained_context"] = metadata["context"]
    if branch.get("prior"):
        inputs["prior_interpretation"] = branch["prior"]["text"]
    events = []
    try:
        with audit.capture(events.append):
            generated = commentary.answer(inputs, model=branch["model"], report=control.report,
                                          cancelled=control.cancelled)
        document_access.check()
    except document_access.AccessChanged:
        raise
    except Exception:
        _LOG.warning("Branch commentary failed", exc_info=True)
        generated = {"explanation": [], "notice": "Commentary unavailable. The discoveries are saved."}
    received = next((e for e in reversed(events) if e["action"] == "received"), None)
    ids = received["ids"] if received else record["included"] if generated["explanation"] else []
    paragraphs = [p for p in generated["explanation"] if p["citations"] and set(p["citations"]) <= set(ids)]
    discussion = next((i for i, p in enumerate(paragraphs, 1)
                       if p.get("assessment") and record["seed_id"] in p["citations"]), None)
    notice = generated.get("notice", "")
    if len(ids) < len(selected) and paragraphs:
        notice += " Some lower-ranked passages did not fit in the model context."
    if (record["seed_id"] and not discussion) or notice or not paragraphs:
        record["status"] = "partial"
    record["commentary"] = {"model": generated.get("model") or branch["model"], "created_at": audit.now(),
                            "evidence_ids": ids, "paragraphs": paragraphs, "notice": notice.strip(),
                            "prior_commentary_used": bool(branch.get("prior")),
                            "revision_id": branch["revision_id"], "events": events}
    if notes:
        record["commentary"]["researcher_notes"] = [
            {"author": n["author"], "version_id": n["version_id"]} for n in notes]
    if branch.get("prior"):
        record["commentary"]["prior"] = {k: v for k, v in branch["prior"].items() if k != "text"}
    if record["seed_id"]:
        record["commentary"]["discussion_paragraph"] = discussion
    answer = record["commentary"]
    answer["selection"] = record["included"].copy()
    answer["question"] = branch["question"]
    required = [pid for pid in record["included"] if pid == record["seed_id"] or pid in priority]
    answer["coverage"] = evidence_review.checklist(answer, required)
    answer["operation_id"] = audit.version([branch["revision_id"], "commentary", events])
