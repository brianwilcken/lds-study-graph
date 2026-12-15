"""Preview, freeze and revisit an owner-scoped set of evidence across branches."""
import asyncio
import json
import logging
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from scraper.study_ui.provenance.evidence import scope as source_scope
from scraper.study_ui import (
    audit, auth, branches, combined, commentary, corrections, document_access, evidence_review,
    notebook, review, synthesis_model,
)

router = APIRouter(prefix="/api/research/{session_id}/synthesis")
_tasks = set()


class Choices(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selections: list[review.Edit]
    omit: list[str] = Field(default_factory=list)
    question: str = Field(min_length=1, max_length=1200)
    model: commentary.AskModel
    previous_id: str | None = None


class Launch(Choices):
    fingerprint: str
    acknowledge_conflicts: StrictBool = False


def series(db, sid, previous):
    if not previous:
        return None
    row = db.execute("SELECT series_id FROM research_syntheses WHERE session_id=? AND version_id=?",
                     (sid, previous)).fetchone()
    if not row:
        raise HTTPException(404, "Previous synthesis not found.")
    return row[0]


def locator(ref):
    return tuple(ref.get(k) for k in ("collection", "document_id", "talk_id", "chunk_id", "start"))


def accepted(db, sid, evidence):
    # Match an adoption to an actual saved quotation, even when another branch
    # assigned it a different local passage ID.
    lookup = {}
    for row in evidence:
        ref = audit.reference(row["passage"])
        lookup[locator(ref), ref.get("source_revision"), ref.get("text_sha256")] = row["number"]
    result = {}
    for r in db.execute("""SELECT version_id,details FROM research_versions
                           WHERE session_id=? AND kind='correction' AND json_extract(details,'$.accepted')=1""", (sid,)):
        decision = json.loads(r["details"])
        old = decision["from"]
        number = lookup.get((locator(old), old.get("source_revision"), old.get("text_sha256")))
        if number:
            result[r["version_id"]] = {"number": number, "edition": decision["edition"]}
    return result


def assemble(db, sid, user, choices):
    tree = branches.tree(db, sid, user["username"])
    series(db, sid, choices.previous_id)
    active = {b.get("branch_id"): b for b in [tree["root"], *tree["branches"]]}
    trails = notebook.trails(tree)
    pins = notebook.pins(db, sid, user, tree)
    if set(choices.omit) - {p["pin_id"] for p in pins}:
        raise HTTPException(409, "The session pins changed. Review the selection again.")
    if not choices.question.strip() or len({s.branch_id for s in choices.selections}) != len(choices.selections):
        raise HTTPException(422, "Enter a question and choose at most one version per branch.")
    omitted = {p["identity"] for p in pins if p["pin_id"] in choices.omit}
    collections = set()
    selected, evidence, decisions, conflicts, unavailable = [], {}, [], [], []

    def add(p, paths):
        key = combined._identity(p)
        if key in omitted:
            return
        row = evidence.setdefault(key, {"number": len(evidence) + 1, "passage": p, "paths": []})
        for path in paths:
            if path not in row["paths"]:
                row["paths"].append(path)
        return row

    for selection in choices.selections:
        bid = selection.branch_id
        if bid not in active or active[bid]["status"] in ("pending", "running"):
            raise HTTPException(409, "Select a saved version of an active branch.")
        state = review.load(db, sid, bid, user, selection.revision_id)
        collections.update(source_scope(state["settings"]))
        selected.append(selection.model_dump() | {"head": active[bid]["revision_id"]})
        index = evidence_review.index(state)
        routes = notebook.routes(state)
        ids = state["included"]
        if bid and state.get("search", {}).get("mode") != "delve" and "evidence_changed" not in state:
            ids = list(routes)
        for pid in ids:
            if pid not in index:
                unavailable.append(f"Missing passage {pid} in {selection.revision_id[:8]}.")
                continue
            route = notebook.path(state, pid, trails[bid], routes.get(pid, [{"route": "inherited"}]))
            add(index[pid], [route | {"pruned": False}])
        for notice, _ in corrections.notices(db, state, user):
            key = combined._identity(index[notice["passage_id"]])
            if notice["passage_id"] in ids and key in evidence:
                conflicts.append(f'[{evidence[key]["number"]}] has a pending correction to {notice["edition"]}.')

    for pin in pins:
        decision = {"pin_id": pin["pin_id"], "citation": audit.reference(pin["passage"]),
                    "omitted": pin["identity"] in omitted}
        if not decision["omitted"]:
            if pin["identity"] not in evidence:
                pin_state = {"result": {"passages": [pin["passage"]]}}
                for notice, _ in corrections.notices(db, pin_state, user):
                    conflicts.append(f'Pin [{len(evidence)+1}] has a correction to {notice["edition"]}.')
            row = add(pin["passage"], [])
            for route in pin["paths"]:
                if not any(old["branch_id"] == route["branch_id"] and old.get("routes") == route.get("routes")
                           for old in row["paths"]):
                    row["paths"].append(route | {"pin_only": True})
            row["pin_id"] = pin["pin_id"]
            decision["number"] = row["number"]
            if not pin["available"]:
                unavailable.append(f'Pin [{row["number"]}] is no longer accessible.')
        decisions.append(decision)

    rows = list(evidence.values())
    locations = {}
    for row in rows:
        p, n = row["passage"], row["number"]
        if not notebook.available(p, user):
            unavailable.append(f'[{n}] {p["title"]} is unavailable for new model use.')
        ref = audit.reference(p)
        key = locator(ref)
        if key in locations:
            conflicts.append(f"[{locations[key]}] and [{n}] contain different versions of the same source location.")
        locations[key] = n
    adopted = accepted(db, sid, rows)
    for change in adopted.values():
        conflicts.append(f'[{change["number"]}] predates an accepted correction to {change["edition"]}.')
    if not rows:
        unavailable.append("Select at least one passage through a branch or pin.")
    return {"question": choices.question, "model": choices.model, "previous_id": choices.previous_id,
            "source_scope": sorted(collections), "selections": selected, "evidence": rows, "pins": decisions, "accepted": adopted,
            "conflicts": list(dict.fromkeys(conflicts)), "unavailable": unavailable}


@router.post("/preview")
def preview(session_id: str, request: Request, data: Choices):
    with auth.connection() as db:
        db.execute("BEGIN")
        inputs = assemble(db, session_id, request.state.user, data)
        return inputs | {"fingerprint": audit.version(inputs)}


def retire_paths(db, sid, ids):
    """Keep independently cited evidence. Drop route details belonging to discarded work."""
    rows = db.execute("SELECT version_id,status,inputs FROM research_syntheses WHERE session_id=?", (sid,)).fetchall()
    for row in rows:
        inputs = json.loads(row["inputs"])
        affected = any(s["branch_id"] in ids for s in inputs["selections"])
        for item in inputs["evidence"]:
            for i, path in enumerate(item["paths"]):
                if path["branch_id"] in ids:
                    affected = True
                    item["paths"][i] = {"branch_id": path["branch_id"], "discovered_at": path["discovered_at"],
                                        "deleted": True}
        if not affected:
            continue
        if row["status"] == "running":
            raise HTTPException(409, "Wait for the synthesis using this branch to finish.")
        db.execute("UPDATE research_syntheses SET inputs=? WHERE version_id=?",
                   (json.dumps(inputs), row["version_id"]))


def changes(db, sid, user, tree, inputs):
    live = {b.get("branch_id"): b for b in [tree["root"], *tree["branches"], *tree["recycle_bin"]]}
    flags = []
    for item in inputs["selections"]:
        bid = item["branch_id"]
        label = f"Branch {bid[:8]}" if bid else "Original question"
        if bid not in live:
            flags.append(f"{label} was permanently deleted.")
        elif live[bid].get("pruned_by"):
            flags.append(f"{label} is in the Recycle Bin.")
        elif live[bid]["revision_id"] != item["head"]:
            flags.append(f'{label} changed from {item["head"][:8]} to {live[bid]["revision_id"][:8]}.')
    pins = {r[0] for r in db.execute("SELECT pin_id FROM research_pins WHERE session_id=?", (sid,))}
    for row in inputs["evidence"]:
        n = row["number"]
        if not notebook.available(row["passage"], user):
            flags.append(f"[{n}] is now a saved quotation only. Source access is unavailable.")
        if pid := row.get("pin_id"):
            if pid not in pins:
                flags.append(f"[{n}] was unpinned.")
            for path in row["paths"]:
                bid = path["branch_id"]
                if bid not in live:
                    if not path.get("already_deleted"):
                        flags.append(f"Pin [{n}] lost its discovery branch {bid[:8]}.")
                elif bool(live[bid].get("pruned_by")) != path.get("pruned", False):
                    status = "pruned" if live[bid].get("pruned_by") else "restored"
                    flags.append(f"Pin [{n}] came through branch {bid[:8]}, now {status}.")
    for key, change in accepted(db, sid, inputs["evidence"]).items():
        if key not in inputs["accepted"]:
            flags.append(f'A correction to [{change["number"]}] was accepted ({change["edition"]}).')
    return list(dict.fromkeys(flags))


@router.get("")
def history(session_id: str, request: Request, version_id: str | None = None):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN")
        tree = branches.tree(db, session_id, user["username"])
        result = []
        for row in db.execute("""SELECT * FROM research_syntheses WHERE session_id=?
                                 AND (? IS NULL OR version_id=?) ORDER BY rowid DESC""",
                              (session_id, version_id, version_id)):
            item = dict(row)
            inputs, output = json.loads(item.pop("inputs")), json.loads(item.pop("output"))
            item.update(question=inputs["question"], model=inputs["model"],
                        changes=changes(db, session_id, user, tree, inputs))
            if version_id:
                if item["status"] == "interrupted":
                    for batch in output["batches"]:
                        if batch["status"] == "running":
                            batch["status"] = "interrupted"
                return item | {"inputs": inputs, "output": output}
            result.append(item)
        if version_id:
            raise HTTPException(404, "Synthesis not found.")
        return result


def execute(vid, inputs, user):
    documents = {}
    for row in inputs["evidence"]:
        p = row["passage"]
        if p["collection"] == "personal":
            src = p["source"]
            documents[src["document_id"]] = {"grant": src.get("acquisition")}
    access = document_access.Access.from_settings(user["username"], {"documents": documents})
    output = synthesis_model.initial(inputs)

    def save(status="running"):
        with auth.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if status != "failed":
                access.check(db)
            db.execute("""UPDATE research_syntheses SET status=?,output=?
                          WHERE version_id=? AND status='running'""", (status, json.dumps(output), vid))

    try:
        with document_access.watch(access):
            access.check()
            status = synthesis_model.generate(inputs, output, save)
            access.check()
            save(status)
    except document_access.AccessChanged:
        output = synthesis_model.initial(inputs) | {"error": document_access.NOTICE}
        save("failed")
    except Exception:
        logging.getLogger(__name__).exception("Could not finish synthesis")
        output["error"] = "Synthesis could not finish. Check model availability and the batch record."
        save("failed")


@router.post("/generate")
async def generate(session_id: str, request: Request, data: Launch, background: bool = False):
    user = request.state.user

    def start():
        with auth.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            inputs = assemble(db, session_id, user, data)
            if data.fingerprint != audit.version(inputs):
                raise HTTPException(409, "Evidence or settings changed. Preview the selection again.")
            if inputs["unavailable"] or (inputs["conflicts"] and not data.acknowledge_conflicts):
                raise HTTPException(409, "Resolve access issues and review the conflicts before generating.")
            vid = uuid4().hex
            for row in inputs["evidence"]:
                for path in row["paths"]:
                    if path.get("deleted"):
                        path["already_deleted"] = True
            db.execute("INSERT INTO research_syntheses VALUES(?,?,?,?,?,?,?,?)",
                       (vid, session_id, series(db, session_id, data.previous_id) or vid, data.previous_id,
                        audit.now(), "running", json.dumps(inputs), json.dumps(synthesis_model.initial(inputs))))
            return vid, inputs

    vid, inputs = await asyncio.to_thread(start)
    task = asyncio.create_task(asyncio.to_thread(execute, vid, inputs, user))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    if not background:
        await task
    return {"version_id": vid}
