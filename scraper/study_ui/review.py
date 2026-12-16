"""Owner-scoped evidence review, revision and replay."""
from copy import deepcopy
import json
import logging
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, StrictBool

from scraper.study_ui import (
    audit, auth, branches, commentary, corrections, delve_run, delve_settings, dependencies, document_access,
    evidence_review, locations, reexplore, research, versions,
)

router = APIRouter(prefix="/api/research/{session_id}/review")


class Edit(branches.Search):
    branch_id: str | None = Field(None, pattern="^[0-9a-f]{32}$")


class Selection(Edit):
    changes: dict[str, StrictBool]
    order: list[str] | None = None


def required(state):
    seed = state.get("search", {}).get("seed_id")
    priority = evidence_review.priority_ids(state.get("search", {}), state["result"]["passages"])
    return [pid for pid in state["included"] if pid == seed or state["manual"].get(pid) or pid in priority]


def prepare_answer(state, answer):
    answer.setdefault("answer_id", audit.version(answer))
    answer.setdefault("selection", state["included"].copy())
    answer.setdefault("question", state["question"])
    answer.setdefault("coverage", evidence_review.checklist(answer, required(state)))
    op = next((op for op in (state.get("run_record") or {}).get("operations", [])
               if op["kind"] == "commentary"), {}) if not state.get("branch_id") else {}
    answer.setdefault("operation_id", op.get("operation_id", answer["answer_id"]))
    answer.setdefault("revision_id", state["revision_id"])


def load(db, sid, bid, user, vid=None, *, displayed=False):
    owner = user["username"]
    if bid:
        snapshot, branch = branches.load(db, sid, bid, owner)
        state = snapshot | branch
    else:
        state = research._root_evidence(db, sid, owner)
    if (vid and vid != state["revision_id"]) or versions.head(db, sid, bid, None):
        return versions.read(db, sid, bid, vid or state["revision_id"])
    state.setdefault("included", list(evidence_review.index(state)))
    state["manual"] = {}
    state["full_graph"] = state["result"]["graph"]
    if bid:
        state.pop("evidence_changed", None)
        # A pending or search-only branch is displaying its parent's answer.
        if not displayed and state.get("search", {}).get("mode") != "delve":
            state["commentary"] = None
    if answer := state.get("commentary"):
        prepare_answer(state, answer)
    return state


def check(state, data):
    if state["revision_id"] != data.revision_id or state["status"] in ("running", "pending"):
        raise HTTPException(409, "The research changed or is still running. Reopen the saved evidence.")


def current(db, sid, data, user):
    state = load(db, sid, data.branch_id, user)
    check(state, data)
    return state


def cached(db, state, pid):
    row = db.execute("""SELECT passage FROM inspected_candidates
                        WHERE session_id=? AND version_id=? AND passage_id=?""",
                     (state["session_id"], state["revision_id"], pid)).fetchone()
    return json.loads(row[0]) if row else None


@router.get("/inspect")
def inspect(session_id: str, request: Request, passage_id: str, revision_id: str, branch_id: str | None = None,
            window: int = 0):
    user = request.state.user
    with auth.connection() as db:
        state = load(db, session_id, branch_id, user)
    if state["revision_id"] != revision_id or not 0 <= window <= 10:
        raise HTTPException(409, "Reopen this selection.")
    passage = evidence_review.index(state).get(passage_id)
    compact = not passage
    if compact:
        row = evidence_review.candidates(state)[0].get(passage_id, {})
        if not row.get("reference"):
            raise locations._unavailable()
        passage = evidence_review.acquire(state, user, row["reference"])
    result = {"passages": [passage]}
    locations.selection(result, user, passage_id)
    context = locations.resolve(result, user, passage_id, window=window) if window else None
    if compact:
        with auth.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current(db, session_id, Edit(branch_id=branch_id, revision_id=revision_id), user)
            locations.selection(result, user, passage_id)
            db.execute("INSERT OR REPLACE INTO inspected_candidates VALUES(?,?,?,?)",
                       (session_id, revision_id, passage_id, json.dumps(passage)))
    return {"passage": passage, "context": context}


@router.get("")
def review(session_id: str, request: Request, branch_id: str | None = None):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN")
        state = load(db, session_id, branch_id, user)
        state = research._visible(state, user["username"])
        rows, skipped = evidence_review.candidates(state)
        for row in rows.values():
            ref = row.get("reference")
            if ref and ref.get("collection") == "personal":
                doc = ref.get("document_id")
                source = state["settings"].get("documents", {}).get(doc) or state["settings"].get(
                    "graph_documents", {}).get(doc, {})
                try:
                    locations._authorize(user, "personal", ref | {"acquisition": source.get("grant", {})})
                except HTTPException:
                    ref.pop("locator", None)
                    row["unavailable"] = True
                    for route in row.get("routes", []):
                        route.pop("relationship", None)
        response = {"revision_id": state["revision_id"], "history": versions.history(db, state),
                    "candidates": rows, "skipped": skipped, "included": state["included"], "manual": state["manual"],
                    "coverage": (state.get("commentary") or {}).get("coverage", [])}
        if branch_id:
            parent = load(db, session_id, state["parent_id"], user)
            response["parent_history"] = versions.history(db, parent)
            response["changes"] = dependencies.changes(db, state, parent)
            response["warnings"] = impact(db, session_id, state, user, {state["parent_id"]: parent})
            response["inherited_answer"] = dependencies.baseline(db, state)["answer_version"]
        response["local_warnings"] = dependencies.local_changes(state)
        response["corrections"] = [n for n, _ in corrections.notices(db, state, user)]
        response["affected"] = plan(db, session_id, state, user)
        response["running"] = (user["username"], session_id, branch_id) in _active
        return response


@router.post("/evidence")
def select(session_id: str, request: Request, data: Selection):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        old = current(db, session_id, data, user)
        state = deepcopy(old)
        selected = state["included"]
        known = evidence_review.index(state)
        for pid, include in data.changes.items():
            if pid not in known:
                passage = cached(db, state, pid)
                if not passage or not include:
                    raise HTTPException(409, "Inspect the excluded passage before including it.")
                state["result"]["passages"].append(passage)
            if include:
                locations.selection(state["result"], user, pid)
                if pid not in selected:
                    selected.append(pid)
            elif pid in selected:
                selected.remove(pid)
            state["manual"][pid] = include
        if data.order is not None:
            if sorted(data.order) != sorted(selected):
                raise HTTPException(422, "Order must list every selected passage exactly once.")
            state["included"] = data.order
        if state["included"] == old["included"] and state["manual"] == old["manual"]:
            raise HTTPException(422, "Choose an evidence change.")
        evidence_review.graph(state)
        return versions.append(db, old, state, "evidence", {"changes": data.changes, "order": data.order})


class Answer(Edit):
    note_versions: list[str] = Field(default_factory=list)
    model: commentary.AskModel
    prior_version: str | None = Field(None, pattern="^[0-9a-f]{32}$")


class Restore(Edit):
    version_id: str


def passages(state, ids):
    known = evidence_review.index(state)
    return [known[pid] for pid in ids if pid in known]


@router.get("/version")
def version(session_id: str, request: Request, version_id: str, branch_id: str | None = None):
    with auth.connection() as db:
        state = load(db, session_id, branch_id, request.state.user, version_id)
    answer = state.get("commentary") or {}
    differences = state.get("diff") or {}
    extra = differences.get("lost", []) + differences.get("added", [])
    return {"revision_id": version_id, "question": state["question"], "commentary": answer,
            "diff": state.get("diff"), "status": state["status"],
            "settings": state["settings"], "model": state["model"], "retrieval": state.get("retrieval"),
            "included": state["included"], "manual": state["manual"],
            "passages": passages(state, dict.fromkeys(state["included"] + answer.get("selection", [])
                                                      + answer.get("evidence_ids", []) + extra))}


@router.post("/restore")
def restore(session_id: str, request: Request, data: Restore):
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = current(db, session_id, data, request.state.user)
        source = load(db, session_id, data.branch_id, request.state.user, data.version_id)
        answer = source.get("commentary")
        if not answer or not answer["paragraphs"]:
            raise HTTPException(409, "That version has no answer.")
        state = deepcopy(previous)
        state["commentary"] = answer
        known = evidence_review.index(state)
        for p in passages(source, answer["evidence_ids"]):
            if p["id"] not in known:
                state["result"]["passages"].append(p)
        return versions.append(db, previous, state, "restore", {"from": data.version_id})


def prior(db, sid, state, user, version_id):
    if not version_id:
        return None
    if not state.get("branch_id"):
        raise HTTPException(422, "This question has no parent.")
    parent = load(db, sid, state["parent_id"], user, version_id)
    answer = parent.get("commentary")
    if not answer or not answer["paragraphs"]:
        raise HTTPException(409, "The selected parent version has no commentary.")
    from scraper.study_ui.combined import _identity
    differences = state.get("diff") or {}
    extra = differences.get("lost", []) + differences.get("added", [])
    return {"revision_id": version_id, "answer_id": answer["answer_id"], "branch_id": state["parent_id"],
            "operation_id": answer["operation_id"], "prior": answer.get("prior"),
            "dependencies": [{"key": _identity(p), "passage_id": p["id"],
                              "paragraphs": [n for n, row in enumerate(answer["paragraphs"], 1)
                                             if p["id"] in row["citations"]]}
                             for p in passages(parent, answer["evidence_ids"])],
            "text": {"question": answer["question"], "paragraphs": [p["text"] for p in answer["paragraphs"]]}}


def answer_inputs(state, user, interpretation):
    if not state["included"]:
        raise HTTPException(422, "Select evidence before requesting commentary.")
    known = evidence_review.index(state)
    search = state.get("search", {})
    context = search.get("retained_context", {}).copy()
    seed = search.get("seed_id")
    if seed and seed not in state["included"]:
        context = {}
    if context and state.get("start", {}).get("kind") == "relationship":
        for i, support in enumerate(state["start"]["supports"], 1):
            if not any(known[pid]["quote"] == support["quote"] for pid in state["included"]):
                context = {k: v for k, v in context.items() if not k.startswith(f"excerpt {i} ")}
    for pid, passage in known.items():
        if pid not in state["included"]:
            context = {k: text for k, text in context.items() if passage["quote"] not in text}
    selected = []
    for pid in state["included"]:
        passage, _, _ = locations.selection(state["result"], user, pid)
        selected.append(passage)
    metadata = {"must_discuss": [state["included"].index(pid) + 1 for pid in required(state)],
                "original_question": state.get("original_question", state["question"]), "context": context,
                "counterarguments_requested": state.get("counterarguments", False)}
    if search.get("focus"):
        metadata["investigation"] = search["focus"]
    if interpretation:
        metadata["prior_interpretation"] = interpretation["text"]
    return {"priority_ids": evidence_review.priority_ids(search, selected),
            "question": state["question"], "passages": selected,
            "graph": state["result"]["graph"], "revision": metadata}


def generate(state, user, model, interpretation, control, notes=()):
    inputs = answer_inputs(state, user, interpretation)
    if notes:
        inputs["revision"]["researcher_notes"] = notes
    events = []
    try:
        with audit.capture(events.append):
            result = commentary.answer(inputs, model=model, report=control.report, cancelled=control.cancelled)
    except document_access.AccessChanged:
        raise
    except Exception as exc:
        raise HTTPException(503, "Commentary failed. Check model availability and selection size.") from exc
    received = next((e["ids"] for e in reversed(events) if e["action"] == "received"), state["included"])
    paragraphs = result["explanation"]
    if (received != state["included"] or not paragraphs or control.cancelled.is_set()
            or any(not row["citations"] or set(row["citations"]) - set(received) for row in paragraphs)):
        raise HTTPException(409, "No complete cited answer was available. The previous answer is unchanged.")
    answer = {"model": result.get("model") or model, "created_at": audit.now(), "operation_id": uuid4().hex,
              "revision_id": state["revision_id"], "paragraphs": paragraphs, "evidence_ids": received,
              "notice": result.get("notice", ""), "events": events, "prior_commentary_used": bool(interpretation)}
    if notes:
        answer["researcher_notes"] = [{"author": n["author"], "version_id": n["version_id"]} for n in notes]
    if interpretation:
        answer["prior"] = {k: v for k, v in interpretation.items() if k != "text"}
    prepare_answer(state, answer)
    return answer


@router.post("/revise")
def revise(session_id: str, request: Request, data: Answer):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN")
        previous = current(db, session_id, data, user)
        from scraper.study_ui.notebook import selected_notes
        notes = selected_notes(db, session_id, user, data.note_versions)
        interpretation = prior(db, session_id, previous, user, data.prior_version)
    state = deepcopy(previous)
    # Only the selected documents can enter a commentary-only request.
    # Losing access to an unrelated, excluded source must not block it.
    selected_documents = {p["source"].get("document_id") for p in passages(state, state["included"])
                          if p["collection"] == "personal"}
    documents = {key: doc for group in ("documents", "graph_documents")
                 for key, doc in state["settings"].get(group, {}).items() if key in selected_documents}
    access = document_access.Access.from_settings(user["username"], {"documents": documents})
    try:
        with document_access.watch(access):
            access.check()
            state["commentary"] = generate(state, user, data.model, interpretation, delve_run.Control(), notes)
        with auth.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            access.check(db)
            for pid in state["included"]:
                locations.selection(state["result"], user, pid)
            current(db, session_id, data, user)
            state["model"] = data.model
            if state.get("retrieval"):
                state["retrieval"]["model"] = data.model
            return versions.append(db, previous, state, "commentary", {"prior_version": data.prior_version})
    except document_access.AccessChanged as exc:
        raise HTTPException(409, document_access.NOTICE) from exc


class Sync(Edit):
    parent_revision_id: str
    choices: dict[str, StrictBool]


@router.post("/sync")
def sync(session_id: str, request: Request, data: Sync):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = current(db, session_id, data, user)
        if not data.branch_id:
            raise HTTPException(422, "This question has no parent.")
        parent = load(db, session_id, previous["parent_id"], user)
        if parent["revision_id"] != data.parent_revision_id:
            raise HTTPException(409, "Review the new parent revision first.")
        state = deepcopy(previous)
        dependencies.synchronize(db, state, parent, data.choices)
        for pid in set(state["included"]) - set(previous["included"]):
            locations.selection(state["result"], user, pid)
        return versions.append(db, previous, state, "sync", {"parent": data.parent_revision_id, "choices": data.choices})


def impact(db, sid, state, user, cache):
    def get(bid):
        if bid not in cache:
            cache[bid] = load(db, sid, bid, user)
        return cache[bid]
    warnings = []
    node = state
    while node.get("branch_id"):
        parent = get(node["parent_id"])
        warnings.extend(dependencies.warnings(db, state, node, parent))
        node = parent
    return warnings


def plan(db, sid, state, user):
    tree = branches.tree(db, sid, user["username"])
    bid = state.get("branch_id")
    cache = {bid: state}
    subtree = {bid}
    work = []
    for row in tree["branches"]:
        if row["parent_id"] not in subtree:
            continue
        child_id = row["branch_id"]
        subtree.add(child_id)
        if row["status"] in ("pending", "running"):
            continue
        child = cache[child_id] = load(db, sid, child_id, user)
        warnings = [w for w in impact(db, sid, child, user, cache)
                    if w["changed_branch"] in subtree and w["kind"] not in ("inherited", "rediscovered")]
        if warnings:
            work.append({"branch_id": child_id, "revision_id": child["revision_id"], "question": child["question"],
                         "model": child["model"], "warnings": warnings})
    return work


class Repeat(Edit, delve_settings.Choices):
    note_versions: list[str] = Field(default_factory=list)
    prior_version: str | None = None
    descendants: dict[str, str] | None = None


_active = {}


@router.post("/stop")
async def stop(session_id: str, data: Edit, request: Request):
    key = (request.state.user["username"], session_id, data.branch_id)
    control = _active.get(key)
    if not control:
        raise HTTPException(409, "No re-exploration is running.")
    control.cancel()
    return {"status": "stopping"}


@router.post("/re-explore")
async def repeat(session_id: str, request: Request, data: Repeat):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN")
        state = current(db, session_id, data, user)
        from scraper.study_ui.notebook import selected_notes
        notes = selected_notes(db, session_id, user, data.note_versions)
        interpretation = prior(db, session_id, state, user, data.prior_version)
        work = [state]
        if data.descendants is not None:
            preview = plan(db, session_id, state, user)
            if {r["branch_id"]: r["revision_id"] for r in preview} != data.descendants:
                raise HTTPException(409, "The affected branches changed. Review the preview again.")
            work.extend(load(db, session_id, row["branch_id"], user) for row in preview)
    keys = [(user["username"], session_id, item.get("branch_id")) for item in work]
    if any(k in _active for k in keys):
        raise HTTPException(409, "A selected branch is already running.")
    control = delve_run.Control()
    _active.update(dict.fromkeys(keys, control))
    results = []
    try:
        for i, item in enumerate(work):
            if control.stop.is_set():
                result = {"status": "skipped"}
            else:
                try:
                    result = await reexplore.run(item, user, control, None if i else interpretation,
                                                 None if i else data, () if i else notes)
                except document_access.AccessChanged:
                    result = {"status": "failed", "error": document_access.NOTICE}
                except HTTPException as exc:
                    result = {"status": "failed", "error": exc.detail}
                except Exception:
                    logging.getLogger(__name__).exception("Re-exploration failed")
                    result = {"status": "failed", "error": "Re-exploration failed. Previous versions are available."}
            results.append({"branch_id": item.get("branch_id"), **result})
    finally:
        for key in keys:
            _active.pop(key, None)
    return {"results": results}


class Correction(Edit):
    correction_id: str
    accept: StrictBool
    fingerprint: str | None = None


@router.get("/correction")
def compare_correction(session_id: str, request: Request, correction_id: str, branch_id: str | None = None):
    user = request.state.user
    with auth.connection() as db:
        state = load(db, session_id, branch_id, user)
        return corrections.resolve(db, state, user, correction_id)


@router.post("/correction")
def decide_correction(session_id: str, request: Request, data: Correction):
    user = request.state.user
    with auth.connection() as db:
        previous = current(db, session_id, data, user)
        comparison = corrections.resolve(db, previous, user, data.correction_id, data.accept)
        if data.accept and (not data.fingerprint or data.fingerprint != comparison.get("fingerprint")):
            raise HTTPException(409, "Compare the current edition before adopting it.")
        db.execute("BEGIN IMMEDIATE")
        current(db, session_id, data, user)
        for p in [comparison["old"], *comparison["new"]]:
            locations.selection({"passages": [p]}, user, p["id"])
        state = deepcopy(previous)
        decision = corrections.apply(state, user, comparison, data.accept)
        return versions.append(db, previous, state, "correction", decision)
