"""Immutable Delve starting points and their shared, session-local evidence snapshots."""

import json
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from scraper.study_ui import audit, locations


SCHEMA = """
CREATE TABLE IF NOT EXISTS research_snapshots (
    session_id TEXT NOT NULL REFERENCES research_sessions(session_id) ON DELETE CASCADE,
    snapshot_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (session_id, snapshot_id)
);
CREATE TABLE IF NOT EXISTS research_branches (
    sequence INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL,
    branch_id TEXT NOT NULL UNIQUE,
    revision_id TEXT NOT NULL UNIQUE,
    parent_id TEXT REFERENCES research_branches(branch_id),
    parent_revision_id TEXT NOT NULL,
    parent_question TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    follow_up TEXT,
    question TEXT NOT NULL,
    start TEXT NOT NULL,
    context_window INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    FOREIGN KEY (session_id, snapshot_id)
        REFERENCES research_snapshots(session_id, snapshot_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS research_tree ON research_branches(session_id, sequence);
"""


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    parent_id: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")
    parent_revision_id: str = Field(pattern="^[0-9a-f]{32}$")
    passage_id: str = Field(min_length=1)
    edge_id: str | None = Field(default=None, min_length=1)
    follow_up: str | None = Field(default=None, max_length=1200)
    window: int | None = Field(default=None, ge=0, le=10, strict=True)


def tree(db, session_id, owner):
    root = db.execute("""
        SELECT r.revision_id, r.question, r.status, s.created_at
        FROM research_sessions s JOIN research_revisions r USING (session_id)
        WHERE s.owner = ? AND s.session_id = ? AND r.revision_number = 1
    """, (owner, session_id)).fetchone()
    if not root:
        raise HTTPException(404, "Research session not found.")
    # Sequence is assigned under the same write lock as the snapshot. It
    # orders siblings even when two requests share a timestamp.
    rows = db.execute("""
        SELECT branch_id, revision_id, parent_id, parent_revision_id, question, follow_up,
               created_at, status, json_extract(start, '$.title') AS title
        FROM research_branches WHERE session_id = ? ORDER BY sequence
    """, (session_id,))
    return {"root": dict(root), "branches": [dict(r) for r in rows]}


def load(db, session_id, branch_id, owner):
    row = db.execute("""
        SELECT b.*, f.payload FROM research_branches b
        JOIN research_snapshots f USING (session_id, snapshot_id)
        JOIN research_sessions s USING (session_id)
        WHERE b.session_id = ? AND b.branch_id = ? AND s.owner = ?
    """, (session_id, branch_id, owner)).fetchone()
    if not row:
        raise HTTPException(404, "Research branch not found.")
    branch = dict(row)
    branch.pop("sequence")
    branch["start"] = json.loads(branch["start"])
    return json.loads(branch.pop("payload")), branch


def create(db, session_id, user, data, root=None):
    if data.parent_id:
        snapshot, parent = load(db, session_id, data.parent_id, user["username"])
        snapshot_id = parent["snapshot_id"]
    else:
        parent = root
        # Freeze the evidence, decisions and answer together. No mutable Ask
        # row is needed to reconstruct this version, even during a live Ask.
        snapshot = root | {
            "original_question": root["question"], "root_revision_id": root["revision_id"],
            "included": [p["id"] for p in root["result"]["passages"]],
            "overrides": root["settings"].get("overrides", {}),
            "commentary_ref": audit.version(root["commentary"]) if root["commentary"] else None,
        }
        snapshot_id = audit.version(snapshot)
    if parent["revision_id"] != data.parent_revision_id:
        raise HTTPException(409, "The parent revision changed. Reopen it before starting a Delve.")

    passage, source, quote = locations.selection(snapshot["result"], user, data.passage_id, data.edge_id)
    # A direct corpus hit covers its whole chunk. Graph and conference
    # offsets retain their original passage-relative or talk-relative basis.
    if "start" not in source and "end" not in source and not data.edge_id:
        source = source | {"start": 0, "end": len(quote)}
    if (type(source.get("start")) is not int or type(source.get("end")) is not int
            or source["start"] < 0 or source["end"] - source["start"] != len(quote)):
        raise HTTPException(409, "This saved excerpt has no reliable span.")
    start = {"passage_id": data.passage_id, "edge_id": data.edge_id, "title": passage["title"],
             "collection": passage["collection"], "origin": "graph" if data.edge_id else passage["origin"],
             "quote": quote, "source": source}
    if not data.parent_id:
        db.execute("""INSERT INTO research_snapshots (session_id, snapshot_id, payload) VALUES (?, ?, ?)
                      ON CONFLICT(session_id, snapshot_id) DO NOTHING""",
                   (session_id, snapshot_id, json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))))
    inherited_window = parent.get("context_window", snapshot["overrides"].get("context_window", 3))
    window = data.window if data.window is not None else inherited_window
    branch_id, revision_id = uuid4().hex, uuid4().hex
    db.execute("""
        INSERT INTO research_branches
        (session_id, branch_id, revision_id, parent_id, parent_revision_id, parent_question, snapshot_id,
         created_at, follow_up, question, start, context_window)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (session_id, branch_id, revision_id, data.parent_id, data.parent_revision_id, parent["question"],
          snapshot_id, audit.now(), data.follow_up or None, data.follow_up or snapshot["original_question"],
          json.dumps(start, ensure_ascii=False), window))
    return {"session_id": session_id, "branch_id": branch_id, "revision_id": revision_id, "status": "pending"}


def exclusions(record):
    """Project the compact evidence decisions from the frozen, access-filtered run."""
    for step in (record or {}).get("operations", []):
        for batch in step.get("batches", []):
            if batch["outcome"] != "complete":
                continue
            for item in batch["candidates"]:
                for ref in item["evidence"]:
                    if item["decision"] != "retained" or ref["number"] not in item.get("selected", []):
                        yield {"edge_id": item["edge_id"], "evidence": ref,
                               "decision": "omitted" if item["decision"] == "retained" else item["decision"]}
