"""Immutable Delve starting points and their shared, session-local evidence snapshots."""

import json
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from scraper.study_ui import audit, delve_settings, locations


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
    counterarguments INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    FOREIGN KEY (session_id, snapshot_id)
        REFERENCES research_snapshots(session_id, snapshot_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS research_tree ON research_branches(session_id, sequence);
CREATE TABLE IF NOT EXISTS research_branch_settings (
    revision_id TEXT PRIMARY KEY,
    branch_id TEXT NOT NULL REFERENCES research_branches(branch_id) ON DELETE CASCADE,
    saved_at TEXT NOT NULL,
    retrieval TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS settings_by_branch ON research_branch_settings(branch_id);
CREATE TABLE IF NOT EXISTS research_branch_searches (
    revision_id TEXT PRIMARY KEY REFERENCES research_branch_settings(revision_id) ON DELETE CASCADE,
    record TEXT NOT NULL
);
"""


def _save_settings(db, branch_id, revision_id, retrieval):
    # Source restrictions and original grant IDs live in the branch's
    # immutable evidence snapshot and are shared across settings revisions.
    db.execute("INSERT INTO research_branch_settings VALUES (?, ?, ?, ?)",
               (revision_id, branch_id, audit.now(), json.dumps(retrieval)))


def initialize(db):
    delve_settings.presets()  # Validate operator configuration at startup.
    db.executescript(SCHEMA)
    if "counterarguments" not in {r["name"] for r in db.execute("PRAGMA table_info(research_branches)")}:
        db.execute("ALTER TABLE research_branches ADD COLUMN counterarguments INTEGER NOT NULL DEFAULT 0")
    db.execute("UPDATE research_branches SET status='interrupted' WHERE status='running'")
    # D015 saved the context separately. Resolve the other five controls
    # once, without changing the existing revision or its evidence.
    for row in db.execute("""
        SELECT b.branch_id, b.revision_id, b.context_window,
               json_extract(f.payload, '$.model') AS model,
               json_extract(f.payload, '$.settings') AS settings
        FROM research_branches b JOIN research_snapshots f USING (session_id, snapshot_id)
        LEFT JOIN research_branch_settings r USING (revision_id)
        WHERE r.revision_id IS NULL
    """).fetchall():
        snapshot = {"settings": json.loads(row["settings"]), "model": row["model"]}
        retrieval = delve_settings.resolve(snapshot, {}, delve_settings.Choices(), row["context_window"])
        _save_settings(db, row["branch_id"], row["revision_id"], retrieval)


class Edit(delve_settings.Choices):
    revision_id: str = Field(pattern="^[0-9a-f]{32}$")
    counterarguments: StrictBool | None = None


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision_id: str = Field(pattern="^[0-9a-f]{32}$")


class Start(delve_settings.Choices):
    counterarguments: StrictBool = False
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
        SELECT b.*, f.payload, r.retrieval, q.record FROM research_branches b
        JOIN research_branch_settings r USING (branch_id, revision_id)
        LEFT JOIN research_branch_searches q USING (revision_id)
        JOIN research_snapshots f USING (session_id, snapshot_id)
        JOIN research_sessions s USING (session_id)
        WHERE b.session_id = ? AND b.branch_id = ? AND s.owner = ?
    """, (session_id, branch_id, owner)).fetchone()
    if not row:
        raise HTTPException(404, "Research branch not found.")
    branch = dict(row)
    branch.pop("sequence")
    branch["start"] = json.loads(branch["start"])
    branch["retrieval"] = json.loads(branch["retrieval"])
    branch["model"] = branch["retrieval"]["model"]
    branch["counterarguments"] = bool(branch["counterarguments"])
    snapshot = json.loads(branch.pop("payload"))
    record = branch.pop("record")
    if record:
        search = json.loads(record)
        if search.get("mode") == "delve":
            snapshot["result"]["graph"] = search.pop("graph")
            snapshot["result"]["graph_expanded"] = snapshot["settings"].get("expand", True)
            snapshot["commentary"] = search.pop("commentary", None)
            snapshot["commentary_ref"] = audit.version(snapshot["commentary"]) if snapshot["commentary"] else None
            snapshot["included"] = search["included"]
        if search.get("mode") == "delve" or branch["status"] not in ("running", "interrupted"):
            branch["search"] = search
            snapshot["result"]["passages"].extend(search.pop("passages"))
    return snapshot, branch


def edit(db, session_id, branch_id, owner, data):
    snapshot, branch = load(db, session_id, branch_id, owner)
    if branch["revision_id"] != data.revision_id or branch["status"] != "pending":
        raise HTTPException(409, "This branch changed or is no longer pending. Reopen it to review the settings.")
    retrieval = delve_settings.resolve(snapshot, branch, data)
    counter = data.counterarguments if data.counterarguments is not None else branch["counterarguments"]
    if retrieval == branch["retrieval"] and counter == branch["counterarguments"]:
        return {"revision_id": data.revision_id}
    revision_id = uuid4().hex
    _save_settings(db, branch_id, revision_id, retrieval)
    db.execute("UPDATE research_branches SET revision_id = ?, context_window = ?, counterarguments=? WHERE branch_id = ?",
               (revision_id, retrieval["effective"]["context_window"], counter, branch_id))
    return {"revision_id": revision_id}


def create(db, session_id, user, data, root=None):
    if data.parent_id:
        snapshot, parent = load(db, session_id, data.parent_id, user["username"])
        snapshot_id = parent["snapshot_id"]
        if parent.get("search"):
            # Descendants can start from new passages, without modifying
            # the frozen evidence of siblings created before retrieval.
            snapshot_id = audit.version(snapshot)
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
    if not data.parent_id or snapshot_id != parent["snapshot_id"]:
        db.execute("""INSERT INTO research_snapshots (session_id, snapshot_id, payload) VALUES (?, ?, ?)
                      ON CONFLICT(session_id, snapshot_id) DO NOTHING""",
                   (session_id, snapshot_id, json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))))
    retrieval = delve_settings.resolve(snapshot, parent, data, data.window)
    window = retrieval["effective"]["context_window"]
    branch_id, revision_id = uuid4().hex, uuid4().hex
    db.execute("""
        INSERT INTO research_branches
        (session_id, branch_id, revision_id, parent_id, parent_revision_id, parent_question, snapshot_id,
         created_at, follow_up, question, start, context_window, counterarguments)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (session_id, branch_id, revision_id, data.parent_id, data.parent_revision_id, parent["question"],
          snapshot_id, audit.now(), data.follow_up or None, data.follow_up or snapshot["original_question"],
          json.dumps(start, ensure_ascii=False), window, data.counterarguments))
    _save_settings(db, branch_id, revision_id, retrieval)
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
