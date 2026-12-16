"""Immutable Delve starting points and their shared, session-local evidence snapshots."""

import json
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from scraper.study_ui import audit, delve_settings, highlights, locations, versions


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
    pruned_by TEXT,
    pruned_at TEXT,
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
    columns = {r["name"] for r in db.execute("PRAGMA table_info(research_branches)")}
    if "pruned_by" not in columns:
        db.execute("ALTER TABLE research_branches ADD COLUMN pruned_by TEXT")
    if "pruned_at" not in columns:
        db.execute("ALTER TABLE research_branches ADD COLUMN pruned_at TEXT")
    if "counterarguments" not in columns:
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
    highlight: highlights.Highlight | None = None
    counterarguments: StrictBool = False
    parent_id: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")
    parent_revision_id: str = Field(pattern="^[0-9a-f]{32}$")
    passage_id: str | None = Field(default=None, min_length=1)
    entity_id: str | None = Field(default=None, min_length=1)
    edge_id: str | None = Field(default=None, min_length=1)
    follow_up: str | None = Field(default=None, max_length=1200)
    window: int | None = Field(default=None, ge=0, le=10, strict=True)

    @model_validator(mode="after")
    def target(self):
        if self.highlight:
            if self.entity_id or self.passage_id or self.edge_id:
                raise ValueError("Choose one starting point.")
            return self
        if self.entity_id and (self.passage_id or self.edge_id):
            raise ValueError("Choose one starting point.")
        if not (self.entity_id or self.passage_id or self.edge_id):
            raise ValueError("A starting point is required.")
        return self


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
               created_at, status, pruned_by, pruned_at, json_extract(start, '$.title') AS title
        FROM research_branches WHERE session_id = ? ORDER BY sequence
    """, (session_id,))
    result = {"root": dict(root), "branches": [], "recycle_bin": []}
    for row in rows:
        result["recycle_bin" if row["pruned_by"] else "branches"].append(dict(row))
    heads = {r["branch"]: r for r in db.execute("""
        SELECT branch, version_id, json_extract(details, '$.status') AS status FROM research_versions
        WHERE session_id=? AND detached=0 ORDER BY rowid
    """, (session_id,))}
    for item in [result["root"], *result["branches"], *result["recycle_bin"]]:
        if current := heads.get(item.get("branch_id", "")):
            item.update(revision_id=current["version_id"], status=current["status"])
    return result


def move(db, session_id, branch_id, owner, revision_id, *, restore):
    """Each removed subtree has a separate marker, even under a later removal."""
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    row = db.execute("""
        SELECT b.revision_id, b.pruned_by, parent.pruned_by AS parent_bin
        FROM research_branches b JOIN research_sessions s USING (session_id)
        LEFT JOIN research_branches parent ON parent.branch_id=b.parent_id
        WHERE b.session_id=? AND b.branch_id=? AND s.owner=?
    """, (session_id, branch_id, owner)).fetchone()
    if not row:
        raise HTTPException(404, "Research branch not found.")
    if versions.head(db, session_id, branch_id, row["revision_id"]) != revision_id or row["pruned_by"] != (branch_id if restore else None):
        raise HTTPException(409, "Reopen the research tree to review this branch.")
    if restore:
        if row["parent_bin"]:
            raise HTTPException(409, "Restore the parent branch first.")
        changed = db.execute("""UPDATE research_branches SET pruned_by=NULL, pruned_at=NULL
                                WHERE session_id=? AND pruned_by=?""", (session_id, branch_id)).rowcount
    else:
        subtree = """
            WITH RECURSIVE subtree(id) AS (
                SELECT branch_id FROM research_branches WHERE session_id=? AND branch_id=?
                UNION ALL
                SELECT b.branch_id FROM research_branches b JOIN subtree ON b.parent_id=subtree.id
                WHERE b.pruned_by IS NULL
            )
        """
        params = (session_id, branch_id)
        if db.execute(subtree + """SELECT 1 FROM research_branches
                                   WHERE branch_id IN subtree AND status='running'""", params).fetchone():
            raise HTTPException(409, "Stop running investigations in this subtree before removing it.")
        db.execute(subtree + "UPDATE research_branches SET pruned_by=?, pruned_at=? WHERE branch_id IN subtree",
                   (*params, branch_id, audit.now()))
        changed = db.execute("SELECT changes()").fetchone()[0]
    return {"branch_id": branch_id, "changed": changed}


def load(db, session_id, branch_id, owner, *, historical=False):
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
    if row["pruned_by"] and not historical:
        raise HTTPException(409, "Restore this branch before continuing your research.")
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
            snapshot.pop("manual", None)
            snapshot.pop("evidence_changed", None)
        if search.get("mode") == "delve" or branch["status"] not in ("running", "interrupted"):
            branch["search"] = search
            snapshot["result"]["passages"].extend(search.pop("passages"))
    versions.overlay(db, session_id, snapshot, branch)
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


def _excerpt(result, user, passage_id, edge_id):
    passage, source, quote = locations.selection(result, user, passage_id, edge_id)
    # A direct corpus hit covers its whole chunk. Graph and conference
    # offsets retain their original passage-relative or talk-relative basis.
    if "start" not in source and "end" not in source and not edge_id:
        source = source | {"start": 0, "end": len(quote)}
    if (type(source.get("start")) is not int or type(source.get("end")) is not int
            or source["start"] < 0 or source["end"] - source["start"] != len(quote)):
        raise HTTPException(409, "This saved excerpt has no reliable span.")
    return {"passage_id": passage_id, "edge_id": edge_id, "title": passage["title"],
            "collection": passage["collection"], "origin": "graph" if edge_id else passage["origin"],
            "quote": quote, "source": source}


def check_graph_access(result, user, start):
    if start["kind"] == "relationship":
        for support in start["supports"]:
            locations.selection(result, user, support["passage_id"], support["edge_id"])
        return
    # A shared node may remain reachable through another permitted source.
    for pid in start["evidence"]:
        try:
            locations.selection(result, user, pid)
            return
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
    if start["evidence"]:
        raise locations._unavailable()


def _graph_start(db, snapshot, user, data):
    result = snapshot["result"]
    graph = result["graph"]
    nodes = {n["id"]: n for n in graph["nodes"] if n["kind"] == "entity"}
    if data.entity_id:
        node = nodes.get(data.entity_id)
        if not node or not node["id"].startswith("entity-"):
            raise HTTPException(404, "Entity not found on this graph.")
        incident = [e for e in graph["edges"] if node["id"] in (e["source"], e["target"])]
        start = {"kind": "entity", "title": node["label"], "entity": node,
                 "paths": [path for edge in incident for path in edge.get("paths") or [[edge["id"]]]],
                 "evidence": list(dict.fromkeys(pid for edge in incident for pid in edge["evidence"]))}
        check_graph_access(result, user, start)
    else:
        edge = next((e for e in graph["edges"] if e["id"] == data.edge_id), None)
        if not edge or not edge["id"].startswith("relationship-") or not {edge["source"], edge["target"]} <= nodes.keys():
            raise HTTPException(404, "Relationship not found on this graph.")
        subject, obj = nodes[edge["source"]], nodes[edge["target"]]
        spans = {span["passage_id"] for span in edge.get("spans", []) if span.get("text")}
        supports = [_excerpt(result, user, pid, edge["id"] if pid in spans else None)
                    for pid in dict.fromkeys(edge["evidence"])]
        start = {"kind": "relationship", "edge_id": edge["id"], "subject": subject, "object": obj,
                 "predicate": edge.get("predicate", edge["label"]), "label": edge["label"],
                 "supports": supports, "paths": edge.get("paths", []),
                 "title": " → ".join((subject["label"], edge["label"], obj["label"]))}
    path = db.execute("""
        WITH RECURSIVE ancestors(branch_id, parent_id, question, title, depth) AS (
            SELECT branch_id, parent_id, question, json_extract(start, '$.title'), 0
            FROM research_branches WHERE branch_id = ?
            UNION ALL
            SELECT b.branch_id, b.parent_id, b.question, json_extract(b.start, '$.title'), a.depth+1
            FROM research_branches b JOIN ancestors a ON b.branch_id = a.parent_id
        ) SELECT branch_id, question, title FROM ancestors ORDER BY depth DESC
    """, (data.parent_id,))
    start["research_path"] = [dict(row) for row in path]
    return start


def _highlight_start(db, snapshot, user, highlight):
    passage, leads = highlights.resolve(db, snapshot, user, highlight)
    passages = snapshot["result"]["passages"]
    known = {p["id"]: p for p in passages}
    if passage:
        if passage["id"] not in known:
            passages.append(passage)
        return _excerpt(snapshot["result"], user, passage["id"], None)
    citations = []
    for p in leads:
        pid = p["id"]
        if highlight.synthesis_id and known.get(pid) != p:
            pid = "lead-" + audit.version(p)
            if pid not in known:
                passages.append(p | {"id": pid})
                known[pid] = passages[-1]
        citations.append({"passage_id": pid, "title": p["title"]})
    return {"kind": "commentary", "title": highlight.text[:150], "quote": highlight.text,
            "citations": citations, "origin": highlight.kind}


def create(db, session_id, user, data, root=None):
    if data.parent_id:
        snapshot, parent = load(db, session_id, data.parent_id, user["username"])
        snapshot_id = parent["snapshot_id"]
        if parent.get("search") or versions.head(db, session_id, data.parent_id, None):
            # Descendants can start from new passages, without modifying
            # the frozen evidence of siblings created before retrieval.
            snapshot_id = audit.version(snapshot)
    else:
        parent = root
        # Freeze the evidence, decisions and answer together. No mutable Ask
        # row is needed to reconstruct this version, even during a live Ask.
        snapshot = root | {
            "original_question": root["question"], "root_revision_id": root["revision_id"],
            "included": root.get("included", [p["id"] for p in root["result"]["passages"]]),
            "overrides": root["settings"].get("overrides", {}),
            "commentary_ref": audit.version(root["commentary"]) if root["commentary"] else None,
        }
        snapshot_id = audit.version(snapshot)
    if (data.highlight and data.highlight.historical and parent["revision_id"] != data.parent_revision_id):
        parent = versions.read(db, session_id, data.parent_id, data.parent_revision_id)
        # Keep the chosen edition frozen. Branch bookkeeping belongs to the new child.
        snapshot = {k: v for k, v in parent.items() if k in snapshot}
        snapshot.setdefault("original_question", parent.get("original_question", parent["question"]))
        snapshot.setdefault("root_revision_id", parent.get("root_revision_id", parent["revision_id"]))
    snapshot.pop("credit", None)
    if parent["revision_id"] != data.parent_revision_id:
        raise HTTPException(409, "The parent revision changed. Reopen it before starting a Delve.")

    if data.highlight:
        if data.highlight.synthesis_id and snapshot["settings"].get("fork_container"):
            inputs, _ = highlights.synthesis(db, snapshot, data.highlight)
            if settings := inputs.get("source_settings"):
                # The root of a fork is a container without an Ask or search scope.
                snapshot.update(settings=settings, model=inputs["model"], original_question=inputs["question"])
                parent = parent | {"question": inputs["question"]}
        start = _highlight_start(db, snapshot | {"revision_id": data.parent_revision_id}, user, data.highlight)
        start["highlight"] = data.highlight.model_dump(exclude_defaults=True)
        snapshot_id = audit.version(snapshot)
    elif data.passage_id:
        start = _excerpt(snapshot["result"], user, data.passage_id, data.edge_id)
    else:
        start = _graph_start(db, snapshot, user, data)
    if data.highlight or not data.parent_id or snapshot_id != parent["snapshot_id"]:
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
          snapshot_id, audit.now(), data.follow_up or None, data.follow_up or parent["question"],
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
