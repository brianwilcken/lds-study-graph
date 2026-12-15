"""Repeat one frozen investigation through the same Ask and Delve pipelines."""
import asyncio
from copy import deepcopy
from uuid import uuid4

from fastapi import HTTPException

from scraper.study_ui import (
    audit, auth, combined, delve_run, delve_search, delve_settings, dependencies, document_access, evidence_review,
    exploration, research, retrieval, versions,
)


async def root(state, user, control):
    settings = state["settings"]
    collections = settings["collections"]
    allowed = settings.get("graph_collections", [])
    if any(map(retrieval.is_import, collections + allowed)):
        if user["role"] != "elevated":
            raise HTTPException(403, "The original source scope is no longer accessible.")
        ready = await asyncio.to_thread(retrieval.ready_collections)
        collections = retrieval.expand_imports(collections, ready)
        allowed = retrieval.expand_imports(allowed, ready)
        if any(retrieval.is_import(key) and key not in ready for key in collections + allowed):
            raise HTTPException(409, "An imported file from the original search is unavailable.")
    question = state["question"]
    record = state["run_record"] = audit.begin(state["revision_id"], question, settings, audit.now())

    def observe(event):
        if event["type"] == "audit":
            audit.observe(record, event)
        elif event["type"] == "hop":
            audit.evidence(record, event["result"], audit.now())

    with audit.capture(observe):
        control.report("Repeating search")
        result, hits = await asyncio.to_thread(retrieval.lookup, question, collections, settings.get("expand", True),
                                                documents=settings.get("documents"))
        audit.evidence(record, result, audit.now())
        if hits and settings.get("expand", True) and not control.stop.is_set():
            control.report("Exploring connections")
            explore = exploration.Exploration(result, hits, allowed, settings.get("effort", "low"), state["model"],
                                              control.stop, observe, documents=settings.get("graph_documents"))
            result = await explore.run()
            audit.evidence(record, result, audit.now())
    state["status"] = ("stopped" if control.stop.is_set() else "complete"
                       if result.get("exploration_reason", "complete") == "complete" else "partial")
    audit.finish(record, state["status"], audit.now())
    state["acquired_at"] = audit.now()
    state["included"] = [p["id"] for p in result["passages"]]
    return result


async def child(state, user, control):
    with auth.connection() as db:
        snapshot = dependencies.frozen(db, state)
    # Reuse the initiating edge for location and access checks. The displayed
    # graph may have changed, including an explicit exclusion of its support.
    snapshot["result"]["passages"] = state["result"]["passages"]
    snapshot["settings"] = state["settings"]
    scope = delve_search.authorized_scope(snapshot, state["start"], user, graph=True)
    record = await delve_run.investigate(snapshot, state, user, scope, control, None, write=False)
    result = {"passages": record.pop("passages"), "graph": record.pop("graph")}
    state.update(search=record, status=record["status"], included=list(record["included"]))
    return result


def merge(state, old, result):
    known = evidence_review.index(old)
    # Keep citation IDs unique even when a new edition reuses an index ID.
    remap = {}
    same = {combined._identity(p): p["id"] for p in known.values()}
    for passage in result["passages"]:
        pid, key = passage["id"], combined._identity(passage)
        target = same.get(key, key if pid in known else pid)
        if target != pid:
            remap[pid] = target
        known[target] = passage | {"id": target}
    graph = result["graph"]
    if remap:
        for node in graph["nodes"]:
            if node.get("passage_id") in remap:
                node["passage_id"] = remap[node["passage_id"]]
        for edge in graph["edges"]:
            edge["evidence"] = [remap.get(pid, pid) for pid in edge["evidence"]]
            for span in edge.get("spans", []):
                span["passage_id"] = remap.get(span["passage_id"], span["passage_id"])
        if search := state.get("search"):
            search["seed_id"] = remap.get(search["seed_id"], search["seed_id"])
            for old_id, new_id in remap.items():
                if old_id in search["decisions"]:
                    search["decisions"][new_id] = search["decisions"].pop(old_id) | {"id": new_id}
            for match in search["matches"]:
                match["passage_id"] = remap.get(match["passage_id"], match["passage_id"])
    state["result"].update(result)
    state["result"]["passages"] = list(known.values())
    state["full_graph"] = graph
    selected = list(dict.fromkeys(remap.get(pid, pid) for pid in state["included"]))
    for pid, accepted in state.get("accepted", {}).items():
        if accepted and pid not in selected:
            selected.append(pid)
    for pid, include in state["manual"].items():
        if include and pid not in selected:
            selected.append(pid)
        elif not include and pid in selected:
            selected.remove(pid)
    state["included"] = selected
    evidence_review.graph(state)
    before, after = set(old["included"]), set(selected)
    return {"added": sorted(after - before), "retained": sorted(before & after), "lost": sorted(before - after)}


async def run(old, user, control, interpretation, choices, notes=()):
    from scraper.study_ui import review

    sid, bid = old["session_id"], old.get("branch_id")
    state = deepcopy(old)
    state["revision_id"] = uuid4().hex
    if choices:
        state["model"] = choices.model or state["model"]
        if bid:
            state["retrieval"] = delve_settings.resolve(state, state, choices)
            state["context_window"] = state["retrieval"]["effective"]["context_window"]
        elif choices.preset:
            state["settings"]["effort"] = choices.preset
    access = document_access.Access.from_settings(user["username"], state["settings"])
    with document_access.watch(access):
        access.check()
        result = await child(state, user, control) if bid else await root(state, user, control)
        run = research.Run(sid, state["revision_id"], state["access_role"], {}, access)
        run._acquire(result, audit.now())
        diff = state["diff"] = merge(state, old, result)
        error = None
        if state["included"] and not control.stop.is_set():
            try:
                state["commentary"] = await asyncio.to_thread(
                    review.generate, state, user, state["model"], interpretation, control, notes)
            except HTTPException as exc:
                error = exc.detail
                state["status"] = "partial"
        if control.stop.is_set():
            state["status"] = "stopped"
        elif not state["included"]:
            state["status"] = "partial"
            error = "No passages were selected for commentary."
        with auth.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            access.check(db)
            latest = review.load(db, sid, bid, user)
            detached = latest["revision_id"] != old["revision_id"]
            details = {"diff": diff, "error": error, "launch": old["revision_id"],
                       "current_at_finish": latest["revision_id"]}
            saved = versions.append(db, old, state, "re-explore", details, detached=detached, vid=state["revision_id"])
            return saved | details | {"status": state["status"]}
