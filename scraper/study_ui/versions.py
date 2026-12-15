"""Append-only research history. Native Ask/Delve rows remain the first edition."""
import json
import zlib
from uuid import uuid4

from fastapi import HTTPException

from scraper.study_ui import audit


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS research_versions (
            version_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES research_sessions ON DELETE CASCADE,
            branch TEXT NOT NULL, previous_id TEXT, kind TEXT NOT NULL, created TEXT NOT NULL,
            detached INTEGER NOT NULL, details TEXT NOT NULL, payload BLOB NOT NULL
        );
        CREATE INDEX IF NOT EXISTS versions_by_branch ON research_versions(session_id,branch,detached);
        CREATE TABLE IF NOT EXISTS inspected_candidates (
            session_id TEXT NOT NULL REFERENCES research_sessions ON DELETE CASCADE,
            version_id TEXT NOT NULL, passage_id TEXT NOT NULL, passage TEXT NOT NULL,
            PRIMARY KEY(session_id,version_id,passage_id)
        );
    """)


def head(db, sid, bid, default):
    row = db.execute("""SELECT version_id FROM research_versions
                        WHERE session_id=? AND branch=? AND detached=0 ORDER BY rowid DESC LIMIT 1""",
                     (sid, bid or "")).fetchone()
    return row[0] if row else default


def read(db, sid, bid, vid):
    row = db.execute("""SELECT payload FROM research_versions
                        WHERE session_id=? AND branch=? AND version_id=?""", (sid, bid or "", vid)).fetchone()
    if not row:
        raise HTTPException(404, "Revision not found.")
    return json.loads(zlib.decompress(row[0]))


def overlay(db, sid, snapshot, branch=None):
    entry = branch or snapshot
    bid = entry.get("branch_id")
    vid = head(db, sid, bid, entry["revision_id"])
    if vid == entry["revision_id"]:
        return
    state = read(db, sid, bid, vid)
    for key in ("included", "manual", "result", "commentary", "commentary_ref", "evidence_changed",
                "run_record", "retrieval", "settings", "acquired_at", "credit"):
        if key in state:
            snapshot[key] = state[key]
    for key in ("revision_id", "status", "model", "search", "retrieval", "context_window", "start"):
        if key in state:
            entry[key] = state[key]


def history(db, state):
    rows = db.execute("""SELECT version_id,previous_id,kind,created,detached,details
                         FROM research_versions WHERE session_id=? AND branch=? ORDER BY rowid DESC""",
                      (state["session_id"], state.get("branch_id") or ""))
    return [dict(r) | {"details": json.loads(r["details"])} for r in rows] or [
        {"version_id": state["revision_id"], "kind": "original", "created": state["created_at"],
         "details": summary(state), "detached": False}]


def summary(state):
    answer = state.get("commentary") or {}
    return {"model": answer.get("model"), "answer": answer.get("answer_id"),
            "count": len(state["included"]), "status": state["status"]}


def insert(db, item, parent, action, at, extra, separate):
    blob = zlib.compress(json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode())
    db.execute("INSERT INTO research_versions VALUES(?,?,?,?,?,?,?,?,?)",
               (item["revision_id"], item["session_id"], item.get("branch_id") or "", parent, action, at,
                separate, json.dumps(summary(item) | extra), blob))


def append(db, previous, state, kind, details, *, detached=False, vid=None):
    old = previous["revision_id"]
    if not db.execute("SELECT 1 FROM research_versions WHERE version_id=?", (old,)).fetchone():
        insert(db, previous, None, "original", previous["created_at"], {}, False)
    db.execute("DELETE FROM inspected_candidates WHERE session_id=? AND version_id=?",
               (previous["session_id"], old))
    if state.get("credit") and kind != "peer review":
        owner = db.execute("SELECT owner FROM research_sessions WHERE session_id=?", (state["session_id"],)).fetchone()[0]
        state["credit"] = state["credit"] | {"authors": list(dict.fromkeys(state["credit"]["authors"] + [owner]))}
    state["revision_id"] = vid or uuid4().hex
    answer = state.get("commentary")
    state["commentary_ref"] = answer.get("answer_id") if answer else None
    state["evidence_changed"] = bool(answer and answer["selection"] != state["included"])
    insert(db, state, old, kind, audit.now(), details, detached)
    return {"revision_id": state["revision_id"], "detached": detached, "evidence_changed": state["evidence_changed"]}
