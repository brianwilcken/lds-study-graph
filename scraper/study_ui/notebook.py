"""Owner-only annotations, session pins and final disposal of pruned work."""
import json
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from scraper.study_ui import audit, auth, branches, combined, evidence_review, highlights, locations, review, versions

router = APIRouter(prefix="/api/research/{session_id}/notebook")


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS research_notes (
            note_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES research_sessions ON DELETE CASCADE,
            branch TEXT NOT NULL, author TEXT NOT NULL, target TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS notes_by_branch ON research_notes(session_id,branch);
        CREATE TABLE IF NOT EXISTS note_versions (
            version_id TEXT PRIMARY KEY, note_id TEXT NOT NULL REFERENCES research_notes ON DELETE CASCADE,
            created TEXT NOT NULL, body TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS note_history ON note_versions(note_id);
        CREATE TABLE IF NOT EXISTS research_pins (
            pin_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES research_sessions ON DELETE CASCADE,
            identity TEXT NOT NULL, pinned_at TEXT NOT NULL, passage TEXT NOT NULL, paths TEXT NOT NULL,
            UNIQUE(session_id,identity)
        );
        CREATE TABLE IF NOT EXISTS research_syntheses (
            version_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES research_sessions ON DELETE CASCADE,
            series_id TEXT NOT NULL, previous_id TEXT, created TEXT NOT NULL, status TEXT NOT NULL,
            inputs TEXT NOT NULL, output TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS synthesis_history ON research_syntheses(session_id,series_id);
        UPDATE research_syntheses SET status='interrupted' WHERE status='running';
    """)


class Target(review.Edit):
    highlight: highlights.Highlight | None = None
    kind: Literal["passage", "entity", "relationship", "branch"]
    item_id: str | None = None


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Target | None = None
    previous_id: str | None = None
    text: str = Field(min_length=1, max_length=20000)


def passage(db, state, pid):
    return evidence_review.index(state).get(pid) or review.cached(db, state, pid)


def target_label(db, state, target):
    key = target.item_id
    graph = state["result"]["graph"]
    if target.kind == "branch" and key is None:
        return state["question"]
    if target.kind == "passage" and (p := passage(db, state, key)):
        return p["title"]
    labels = {n["id"]: n["label"] for n in graph["nodes"]}
    if target.kind == "entity" and any(n["kind"] == "entity" and n["id"] == key for n in graph["nodes"]):
        return labels[key]
    if target.kind == "relationship":
        for edge in graph["edges"]:
            if edge["id"] == key:
                return " → ".join([labels[edge["source"]], edge["label"], labels[edge["target"]]])
    raise HTTPException(404, "Note target not found in this version.")


@router.post("/note")
def save_note(session_id: str, request: Request, data: Note):
    user = request.state.user
    if not data.text.strip() or bool(data.previous_id) == bool(data.target):
        raise HTTPException(422, "Supply note text and either a target or the version being edited.")
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        tree = branches.tree(db, session_id, user["username"])
        if t := data.target:
            state = review.load(db, session_id, t.branch_id, user, t.revision_id, displayed=bool(t.highlight))
            target = t.model_dump(exclude={"highlight"}) | {"label": target_label(db, state, t)}
            if t.highlight:
                if t.kind != "branch":
                    raise HTTPException(422, "Choose a single note target.")
                p, _ = highlights.resolve(db, state, user, t.highlight)
                target.update(highlight=t.highlight.model_dump(exclude_defaults=True),
                              label=p["title"] if p else "Commentary")
            nid = uuid4().hex
            db.execute("INSERT INTO research_notes VALUES(?,?,?,?,?)",
                       (nid, session_id, t.branch_id or "", user["username"], json.dumps(target)))
        else:
            row = db.execute("""SELECT note_id,branch FROM research_notes JOIN note_versions USING(note_id)
                                WHERE session_id=? AND author=? AND version_id=?""",
                             (session_id, user["username"], data.previous_id)).fetchone()
            if not row or any(b["branch_id"] == row["branch"] for b in tree["recycle_bin"]):
                raise HTTPException(404, "Active note not found.")
            nid = row["note_id"]
            latest = db.execute("SELECT version_id FROM note_versions WHERE note_id=? ORDER BY rowid DESC LIMIT 1",
                                (nid,)).fetchone()[0]
            if latest != data.previous_id:
                raise HTTPException(409, "This note changed. Reopen it to edit the latest version.")
        vid = uuid4().hex
        db.execute("INSERT INTO note_versions VALUES(?,?,?,?)", (vid, nid, audit.now(), data.text))
        return {"note_id": nid, "version_id": vid}


def notes(db, sid, owner, tree):
    active = {""} | {b["branch_id"] for b in tree["branches"]}
    result = {}
    for row in db.execute("""SELECT n.*,v.version_id,v.created,v.body FROM research_notes n
                             JOIN note_versions v USING(note_id) WHERE session_id=? AND author=?
                             ORDER BY v.rowid DESC""", (sid, owner)):
        if row["branch"] in active:
            note = result.setdefault(row["note_id"], {"note_id": row["note_id"], "author": owner,
                                     "target": json.loads(row["target"]), "versions": []})
            note["versions"].append({"version_id": row["version_id"], "created": row["created"], "text": row["body"]})
    return list(result.values())


def selected_notes(db, sid, user, ids):
    if not ids:
        return []
    available = notes(db, sid, user["username"], branches.tree(db, sid, user["username"]))
    by_id = {v["version_id"]: (n, v) for n in available for v in n["versions"]}
    if set(ids) - by_id.keys() or len({by_id[k][0]["note_id"] for k in ids}) != len(ids):
        raise HTTPException(409, "Choose one available version of each private note.")
    return [{"version_id": key, "author": by_id[key][0]["author"], "text": by_id[key][1]["text"]} for key in ids]


def available(passage, user):
    try:
        locations.selection({"passages": [passage]}, user, passage["id"])
        return True
    except HTTPException:
        passage.update(url="", access_revoked=True)
        return False


def routes(state):
    if not state.get("branch_id"):
        return {p["id"]: [{"route": p["origin"]}] for p in state["result"]["passages"]}
    search = state.get("search", {})
    paths = {m["passage_id"]: m["routes"] for m in search.get("matches", [])}
    if seed := search.get("seed_id"):
        paths.setdefault(seed, [{"route": "start"}])
    for pid, included in state.get("manual", {}).items():
        if included:
            paths.setdefault(pid, [{"route": "manual"}])
    return paths


def path(state, pid, trail, steps):
    search = state.get("search", {})
    when = search.get("retrieved_at") or search.get("ended_at") or search.get("started_at")
    return {"branch_id": state.get("branch_id"), "revision_id": state["revision_id"], "trail": trail,
            "passage_id": pid, "routes": steps, "discovered_at": when or state.get("acquired_at") or state["created_at"]}


def trails(tree):
    parents = {b["branch_id"]: b["parent_id"] for b in tree["branches"] + tree["recycle_bin"]}
    result = {None: []}
    for bid in parents:
        trail = []
        while bid:
            trail.append(bid)
            bid = parents[bid]
        result[trail[0]] = trail[::-1]
    return result


def discoveries(db, sid, user, tree, wanted):
    # Replay original and revised discoveries so re-exploration cannot erase an earlier route.
    paths = trails(tree)
    seen = set()
    for item in [tree["root"], *tree["branches"], *tree["recycle_bin"]]:
        bid = item.get("branch_id")
        history = db.execute("SELECT version_id FROM research_versions WHERE session_id=? AND branch=? ORDER BY rowid",
                             (sid, bid or "")).fetchall()
        if history:
            states = (versions.read(db, sid, bid, row[0]) for row in history)
        elif bid:
            snapshot, branch = branches.load(db, sid, bid, user["username"], historical=True)
            states = [snapshot | branch]
        else:
            states = [review.load(db, sid, None, user)]
        for state in states:
            index = evidence_review.index(state)
            for pid, steps in routes(state).items():
                if pid not in index or (key := combined._identity(index[pid])) not in wanted:
                    continue
                signature = (key, bid, audit.version(steps))
                if signature not in seen:
                    seen.add(signature)
                    yield key, path(state, pid, paths[bid], steps)


def pins(db, sid, user, tree):
    entries = {}
    pruned = {b["branch_id"] for b in tree["recycle_bin"]}
    for row in db.execute("SELECT * FROM research_pins WHERE session_id=? ORDER BY rowid", (sid,)):
        p = json.loads(row["passage"])
        entries[row["identity"]] = dict(row) | {"passage": p, "available": available(p, user),
                                                "paths": json.loads(row["paths"])}
    if entries:
        for key, route in discoveries(db, sid, user, tree, entries):
            found = entries[key]["paths"]
            if not any(p["branch_id"] == route["branch_id"] and p.get("routes") == route["routes"] for p in found):
                found.append(route)
        for entry in entries.values():
            for route in entry["paths"]:
                if not route.get("deleted"):
                    route["pruned"] = route["branch_id"] in pruned
    return list(entries.values())


class Pin(review.Edit):
    passage_id: str | None = None
    highlight: highlights.Highlight | None = None


@router.post("/pin")
def pin(session_id: str, request: Request, data: Pin):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        tree = branches.tree(db, session_id, user["username"])
        state = review.load(db, session_id, data.branch_id, user, data.revision_id)
        if data.highlight:
            if data.passage_id:
                raise HTTPException(422, "Choose a single pin target.")
            p, _ = highlights.resolve(db, state, user, data.highlight)
            if not p:
                raise HTTPException(422, "Only source text can be pinned as evidence.")
        elif data.passage_id:
            p = passage(db, state, data.passage_id)
        else:
            raise HTTPException(422, "Choose a passage or a selection.")
        if not p or not available(p, user):
            raise HTTPException(404, "Inspect an accessible quotation before pinning it.")
        key = combined._identity(p)
        pid = (data.highlight.passage_id or p["id"]) if data.highlight else data.passage_id
        steps = routes(state).get(pid)
        if not steps:
            steps = evidence_review.candidates(state)[0].get(pid, {}).get("routes") or [{"route": "inherited"}]
        route = path(state, pid, trails(tree)[data.branch_id], steps)
        db.execute("""INSERT INTO research_pins VALUES(?,?,?,?,?,?) ON CONFLICT(session_id,identity) DO NOTHING""",
                   (uuid4().hex, session_id, key, audit.now(), json.dumps(p), json.dumps([route])))
        return dict(db.execute("SELECT pin_id FROM research_pins WHERE session_id=? AND identity=?",
                               (session_id, key)).fetchone())


class Unpin(BaseModel):
    pin_id: str


@router.post("/unpin")
def unpin(session_id: str, request: Request, data: Unpin):
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        branches.tree(db, session_id, request.state.user["username"])
        if not db.execute("DELETE FROM research_pins WHERE session_id=? AND pin_id=?",
                          (session_id, data.pin_id)).rowcount:
            raise HTTPException(404, "Pin not found.")
    return {"removed": True}


@router.get("")
def read(session_id: str, request: Request, branch_id: str | None = None):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN")
        tree = branches.tree(db, session_id, user["username"])
        active = [tree["root"], *tree["branches"]]
        history = {}
        for row in db.execute("""SELECT branch,version_id,kind,created,detached FROM research_versions
                                 WHERE session_id=? ORDER BY rowid DESC""", (session_id,)):
            history.setdefault(row["branch"], []).append(dict(row))
        for b in active:
            b["versions"] = history.get(b.get("branch_id", ""), [{"version_id": b["revision_id"],
                                                                  "kind": "original", "created": b["created_at"]}])
        entries = pins(db, session_id, user, tree)
        by_key = {pin["identity"]: pin["pin_id"] for pin in entries}
        local = {}
        if entries and any(b.get("branch_id") == branch_id for b in active):
            state = review.load(db, session_id, branch_id, user)
            known = evidence_review.index(state)
            for row in db.execute("SELECT passage_id,passage FROM inspected_candidates WHERE session_id=? AND version_id=?",
                                  (session_id, state["revision_id"])):
                known[row["passage_id"]] = json.loads(row["passage"])
            for pid, p in known.items():
                if pin_id := by_key.get(combined._identity(p)):
                    local[pid] = pin_id
        return {"notes": notes(db, session_id, user["username"], tree), "pins": entries,
                "local_pins": local, "branches": active,
                "fork_container": bool(db.execute("SELECT 1 FROM peer_forks WHERE session_id=?", (session_id,)).fetchone())}


class Disposal(review.Edit):
    confirmation: str | None = None


def subtree(tree, data):
    rows = tree["recycle_bin"]
    root = next((b for b in rows if b["branch_id"] == data.branch_id == b["pruned_by"]), None)
    if not root or root["revision_id"] != data.revision_id:
        raise HTTPException(409, "Review the current Recycle Bin before deleting.")
    ids = {data.branch_id}
    for b in rows:  # Parent rows precede their children, even in separately pruned groups.
        if b["parent_id"] in ids:
            ids.add(b["branch_id"])
    return [b for b in rows if b["branch_id"] in ids]


@router.post("/delete-preview")
def preview_delete(session_id: str, request: Request, data: Disposal):
    with auth.connection() as db:
        rows = subtree(branches.tree(db, session_id, request.state.user["username"]), data)
        return {"branches": rows, "confirmation": audit.version(rows)}


@router.post("/delete")
def delete(session_id: str, request: Request, data: Disposal):
    from scraper.study_ui import synthesis
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        tree = branches.tree(db, session_id, user["username"])
        rows = subtree(tree, data)
        if data.confirmation != audit.version(rows):
            raise HTTPException(409, "Confirm permanent deletion of the current subtree.")
        ids = {b["branch_id"] for b in rows}
        if any((user["username"], session_id, bid) in review._active for bid in ids):
            raise HTTPException(409, "Wait for re-exploration to finish.")
        synthesis.retire_paths(db, session_id, ids)
        for pin in pins(db, session_id, user, tree):
            kept, deleted = [], {}
            for item in pin["paths"]:
                bid = item["branch_id"]
                if bid in ids:
                    deleted.setdefault(bid, {"branch_id": bid, "deleted": True, "discovered_at": item["discovered_at"]})
                else:
                    kept.append(item)
            if deleted:
                db.execute("UPDATE research_pins SET paths=? WHERE pin_id=?",
                           (json.dumps(kept + list(deleted.values())), pin["pin_id"]))
        for b in reversed(rows):
            bid = b["branch_id"]
            db.execute("""DELETE FROM inspected_candidates WHERE session_id=? AND version_id IN (
                          SELECT version_id FROM research_versions WHERE session_id=? AND branch=?
                          UNION SELECT revision_id FROM research_branch_settings WHERE branch_id=?)""",
                       (session_id, session_id, bid, bid))
            db.execute("DELETE FROM assessments WHERE session_id=? AND branch=?", (session_id, bid))
            db.execute("DELETE FROM research_versions WHERE session_id=? AND branch=?", (session_id, bid))
            db.execute("DELETE FROM research_notes WHERE session_id=? AND branch=?", (session_id, bid))
            db.execute("DELETE FROM research_branches WHERE session_id=? AND branch_id=?", (session_id, bid))
        db.execute("""DELETE FROM research_snapshots WHERE session_id=? AND snapshot_id NOT IN
                      (SELECT snapshot_id FROM research_branches WHERE session_id=?)""", (session_id, session_id))
        return {"deleted": len(rows)}
