"""Private Ask history. Login sessions and research sessions have separate lifetimes."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import logging
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from scraper.study_ui import (
    audit, auth, branches, combined, commentary, corrections, delve_run, delve_search, document_access, versions,
)

router = APIRouter(prefix="/api/research")


def initialize() -> None:
    from scraper.study_ui import notebook, peer_store
    from scraper.study_ui.provenance import api as authority
    from scraper.study_ui.publication import api as publication
    with auth.connection() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS research_sessions (
                session_id TEXT PRIMARY KEY,
                owner TEXT REFERENCES users(username) ON DELETE SET NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS research_by_owner
                ON research_sessions(owner, created_at DESC, session_id DESC);
            CREATE TABLE IF NOT EXISTS research_revisions (
                revision_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES research_sessions(session_id),
                revision_number INTEGER NOT NULL,
                question TEXT NOT NULL,
                settings TEXT NOT NULL,
                model TEXT,
                status TEXT NOT NULL CHECK (status IN
                    ('running', 'complete', 'no_results', 'partial', 'stopped', 'failed', 'interrupted')),
                UNIQUE (session_id, revision_number)
            );
            CREATE TABLE IF NOT EXISTS research_runs (
                revision_id TEXT PRIMARY KEY REFERENCES research_revisions(revision_id) ON DELETE CASCADE,
                record TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS research_evidence (
                revision_id TEXT PRIMARY KEY REFERENCES research_revisions(revision_id) ON DELETE CASCADE,
                acquired_at TEXT NOT NULL,
                access_role TEXT NOT NULL,
                result TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS research_commentary (
                revision_id TEXT PRIMARY KEY REFERENCES research_evidence(revision_id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                model TEXT,
                evidence_ids TEXT NOT NULL,
                paragraphs TEXT NOT NULL,
                notice TEXT NOT NULL
            );
        """)
        branches.initialize(db)
        versions.initialize(db)
        corrections.initialize(db)
        notebook.initialize(db)
        peer_store.initialize(db)
        authority.initialize(db)
        publication.initialize(db)
        # The workspace runs one server process. No prior runs survive its restart.
        for row in db.execute("""
            SELECT revision_id, record FROM research_runs JOIN research_revisions USING (revision_id)
            WHERE status = 'running'
        """).fetchall():
            record = json.loads(row["record"])
            audit.finish(record, "interrupted", audit.now())
            db.execute("UPDATE research_runs SET record = ? WHERE revision_id = ?",
                       (_encode(record), row["revision_id"]))
        db.execute("UPDATE research_revisions SET status = 'interrupted' WHERE status = 'running'")


def _encode(record):
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"))


@dataclass
class Run:
    session_id: str
    revision_id: str
    access_role: str
    record: dict
    access: document_access.Access
    model: str | None = None

    def observe(self, event: dict, selected_model: str) -> None:
        if event["type"] == "audit":
            audit.observe(self.record, event)
        # A selected model may never get a worker or any candidates to score.
        if event.get("active_workers"):
            self.model = selected_model
        if event.get("model") and event.get("action") != "prompt":
            self.model = event["model"]

    def _acquire(self, result, now):
        if not self.access.grants:
            return

        def mark(source):
            if grant := self.access.grants.get(source.get("document_id")):
                # Snapshots append passages across hops. Preserve first acquisition.
                source.setdefault("acquisition", grant | {
                    "recipient": self.access.recipient, "acquired_at": now, "revision_id": self.revision_id,
                })

        for passage in result["passages"]:
            mark(passage.get("source", {}))
        for edge in result.get("graph", {}).get("edges", []):
            for span in edge.get("spans", []):
                # Mentions refer back to the passage. Relationship spans
                # may carry their own narrower source and locator.
                if "source" in span:
                    mark(span["source"])

    def checkpoint(self, *, result: dict | None = None, answer: dict | None = None,
                   status: str = "running") -> None:
        """Replace the current snapshot atomically. Late writes cannot reopen a closed revision."""
        now = audit.now()
        with auth.connection() as db:
            updated = db.execute("""
                UPDATE research_revisions SET status = ?, model = COALESCE(?, model)
                WHERE revision_id = ? AND status = 'running'
            """, (status, self.model, self.revision_id))
            if not updated.rowcount:
                return
            # The status update holds SQLite's write lock. Revocation and
            # acquisition therefore commit in one unambiguous order.
            self.access.check(db)
            if result is not None:
                self._acquire(result, now)
                audit.evidence(self.record, result, now)
                snapshot = {key: result[key] for key in (
                    "passages", "graph", "graph_expanded", "graph_notice", "exploration_reason", "progress"
                ) if key in result}
                db.execute("""
                    INSERT INTO research_evidence (revision_id, acquired_at, access_role, result)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(revision_id) DO UPDATE SET
                        acquired_at = excluded.acquired_at, result = excluded.result
                """, (self.revision_id, now, self.access_role,
                      json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))))
            if answer is not None:
                audit.commentary(self.record, answer, status, now)
                # Each update contains the full validated prefix, including the final event.
                db.execute("""
                    INSERT INTO research_commentary
                        (revision_id, created_at, model, evidence_ids, paragraphs, notice)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(revision_id) DO UPDATE SET
                        created_at = excluded.created_at, model = excluded.model,
                        evidence_ids = excluded.evidence_ids, paragraphs = excluded.paragraphs,
                        notice = excluded.notice
                """, (self.revision_id, now, answer.get("model") or None, json.dumps(answer["evidence_ids"]),
                      json.dumps(answer["explanation"], ensure_ascii=False), answer.get("notice", "")))

            if status != "running":
                audit.finish(self.record, status, now)
            db.execute("UPDATE research_runs SET record = ? WHERE revision_id = ?",
                       (_encode(self.record), self.revision_id))

    def finish(self, status: str, *, answer: dict | None = None) -> None:
        try:
            self.checkpoint(status=status, answer=answer)
        except document_access.AccessChanged:
            self.interrupt()
            if answer is not None:
                raise

    def interrupt(self) -> None:
        """Close the last durable record, discarding any pending observations."""
        with auth.connection() as db:
            updated = db.execute("""UPDATE research_revisions SET status='interrupted'
                                    WHERE revision_id=? AND status='running'""", (self.revision_id,))
            if updated.rowcount:
                row = db.execute("SELECT record FROM research_runs WHERE revision_id=?", (self.revision_id,)).fetchone()
                record = json.loads(row["record"])
                audit.finish(record, "interrupted", audit.now())
                db.execute("UPDATE research_runs SET record=? WHERE revision_id=?", (_encode(record), self.revision_id))


def begin(owner: str, question: str, settings: dict, *, role: str = "normal") -> Run:
    now = audit.now()
    revision = uuid4().hex
    access = document_access.Access.from_settings(owner, settings)
    run = Run(uuid4().hex, revision, role, audit.begin(revision, question, settings, now), access)
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        access.check(db)
        db.execute("""
            INSERT INTO research_sessions (session_id, owner, created_at) VALUES (?, ?, ?)
        """, (run.session_id, owner, now))
        db.execute("""
            INSERT INTO research_revisions
                (revision_id, session_id, revision_number, question, settings, status)
            VALUES (?, ?, 1, ?, ?, 'running')
        """, (run.revision_id, run.session_id, question, json.dumps(settings)))
        db.execute("INSERT INTO research_runs (revision_id, record) VALUES (?, ?)", (revision, _encode(run.record)))
    return run


_ROOT = """
    SELECT s.session_id, s.created_at, COALESCE(v.version_id, r.revision_id) AS revision_id,
           r.question, r.settings, COALESCE(json_extract(v.details, '$.model'), r.model) AS model,
           COALESCE(json_extract(v.details, '$.status'), r.status) AS status,
           EXISTS (SELECT 1 FROM research_runs a WHERE a.revision_id = r.revision_id) AS has_record,
           EXISTS (SELECT 1 FROM research_evidence e WHERE e.revision_id = r.revision_id) AS has_evidence,
           json_extract(v.details, '$.answer') IS NOT NULL OR EXISTS (SELECT 1 FROM research_commentary c
                   WHERE c.revision_id = r.revision_id AND c.paragraphs != '[]') AS has_answer
    FROM research_sessions s JOIN research_revisions r USING (session_id)
    LEFT JOIN research_versions v ON v.rowid = (
        SELECT rowid FROM research_versions WHERE session_id=s.session_id AND branch='' AND detached=0
        ORDER BY rowid DESC LIMIT 1)
    WHERE s.owner = ? AND r.revision_number = 1
"""


def _visible_settings(db, settings, owner):
    # A separate Ask survives deletion of the session it was launched from.
    origin = settings.get("origin")
    if origin and not db.execute("SELECT 1 FROM research_sessions WHERE session_id=? AND owner=?",
                                 (origin["session_id"], owner)).fetchone():
        settings.pop("origin")
    return settings


def _record(db, row, owner) -> dict:
    settings = _visible_settings(db, json.loads(row["settings"]), owner)
    return dict(row) | {"settings": settings, "has_evidence": bool(row["has_evidence"]),
                        "has_answer": bool(row["has_answer"]), "has_record": bool(row["has_record"])}


@router.get("")
def history(request: Request, before: str | None = None, limit: int = Query(25, ge=1, le=100)) -> dict:
    owner = request.state.user["username"]
    query = _ROOT
    params = [owner]
    if before:
        query += """
            AND (s.created_at, s.session_id) < (
                SELECT created_at, session_id FROM research_sessions WHERE owner = ? AND session_id = ?
            )
        """
        params.extend((owner, before))
    with auth.connection() as db:
        rows = db.execute(query + " ORDER BY s.created_at DESC, s.session_id DESC LIMIT ?",
                          (*params, limit + 1)).fetchall()
        return {"sessions": [_record(db, row, owner) for row in rows[:limit]], "has_more": len(rows) > limit}


@router.get("/{session_id}")
def session(session_id: str, request: Request) -> dict:
    owner = request.state.user["username"]
    with auth.connection() as db:
        row = db.execute(_ROOT + " AND s.session_id = ?", (owner, session_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Research session not found.")
        return _record(db, row, owner)


def _deleted_sources(settings: dict) -> set[str]:
    ids = set(settings.get("documents", {})) | set(settings.get("graph_documents", {}))
    if not ids:
        return set()
    with auth.connection() as db:
        return {row[0] for row in db.execute(
            "SELECT document_id FROM library_deletions WHERE document_id IN (SELECT value FROM json_each(?))",
            (json.dumps(list(ids)),))}


def _hide_legacy_workers(record):
    """Omit host metadata from older Ask and Delve responses without altering stored evidence."""
    if not record:
        return
    for operation in [record, *record.get("operations", [])]:
        for step in [operation, *operation.get("batches", [])]:
            for attempt in step.get("attempts", []):
                attempt.pop("worker", None)


def _saved_record(raw, deleted):
    record = json.loads(raw) if isinstance(raw, str) else raw
    _hide_legacy_workers(record)
    if record and deleted:
        # Preserve the audit decision and stable IDs. Candidate labels and
        # locators are not part of the saved excerpts.
        for operation in record["operations"]:
            for batch in [*operation.get("batches", []), {"candidates": operation.get("unranked", [])}]:
                for candidate in batch["candidates"]:
                    for ref in candidate["evidence"]:
                        if ref.get("document_id") in deleted:
                            ref.pop("locator", None)
                            if candidate.get("decision") != "retained":
                                candidate["relationship"] = ["Original source no longer available"]
                                candidate.pop("endpoints", None)
    return record


def _root_evidence(db, session_id, owner):
    row = db.execute("""
            SELECT s.session_id, s.created_at, r.revision_id, r.question, r.settings, r.status,
                   e.acquired_at, e.access_role, e.result, c.created_at AS answered_at,
                   c.model, r.model AS used_model, c.evidence_ids, c.paragraphs, c.notice, a.record
            FROM research_sessions s JOIN research_revisions r USING (session_id)
            JOIN research_evidence e USING (revision_id)
            LEFT JOIN research_commentary c USING (revision_id)
            LEFT JOIN research_runs a USING (revision_id)
            WHERE s.owner = ? AND s.session_id = ? AND r.revision_number = 1
        """, (owner, session_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Saved evidence not found.")
    result = json.loads(row["result"])
    settings = json.loads(row["settings"])
    answer = None
    if row["answered_at"] is not None:
        ids = json.loads(row["evidence_ids"])
        paragraphs = json.loads(row["paragraphs"])
        targets = set(ids).intersection(p["id"] for p in result["passages"])
        missing = dict.fromkeys(pid for p in paragraphs for pid in p["citations"] if pid not in targets)
        answer = {
            "created_at": row["answered_at"], "model": row["model"], "evidence_ids": ids,
            "paragraphs": paragraphs, "notice": row["notice"], "unresolved": list(missing),
        }
    metadata = {key: row[key] for key in ("session_id", "created_at", "revision_id", "question",
                                         "status", "acquired_at", "access_role")}
    record = json.loads(row["record"]) if row["record"] else None
    requested = next((op["settings"].get("requested_model") for op in (record or {}).get("operations", [])
                      if op["kind"] == "commentary"), None)
    model = settings.get("model") or requested or row["model"] or row["used_model"] or commentary.default_model()
    state = metadata | {"settings": settings, "model": model, "result": result, "commentary": answer,
                       "run_record": record}
    versions.overlay(db, session_id, state)
    return state


def _visible(saved, owner):
    # Apply today's access state to a fresh copy, never to the stored snapshot.
    settings, result = saved["settings"], saved["result"]
    if settings.get("origin"):
        with auth.connection() as db:
            _visible_settings(db, settings, owner)
    deleted = _deleted_sources(settings)
    active = None
    for passage in result["passages"]:
        source = passage.get("source", {})
        if source.get("document_id") in deleted:
            passage.update(url="", source_deleted=True)
        elif acquisition := source.get("acquisition"):
            if active is None:
                with auth.connection() as db:
                    active = document_access.active_ids(db, owner)
            if acquisition["grant_id"] not in active:
                passage.update(url="", access_revoked=True)
    saved["run_record"] = _saved_record(saved["run_record"], deleted)
    return saved


@router.get("/{session_id}/evidence")
def evidence(session_id: str, request: Request) -> dict:
    owner = request.state.user["username"]
    with auth.connection() as db:
        saved = _root_evidence(db, session_id, owner)
    return _visible(saved, owner)


@router.get("/{session_id}/branches")
def tree(session_id: str, request: Request):
    with auth.connection() as db:
        return branches.tree(db, session_id, request.state.user["username"])


@router.get("/{session_id}/graph")
def combined_graph(session_id: str, request: Request):
    owner = request.state.user["username"]
    with auth.connection() as db:
        # The tree and all contributors must belong to one SQLite snapshot.
        db.execute("BEGIN")
        return combined.build(db, session_id, owner, _root_evidence(db, session_id, owner))


@router.post("/{session_id}/branches/{branch_id}/prune")
def prune(session_id: str, branch_id: str, data: branches.Search, request: Request):
    with auth.connection() as db:
        return branches.move(db, session_id, branch_id, request.state.user["username"], data.revision_id, restore=False)


@router.post("/{session_id}/branches/{branch_id}/restore")
def restore(session_id: str, branch_id: str, data: branches.Search, request: Request):
    with auth.connection() as db:
        return branches.move(db, session_id, branch_id, request.state.user["username"], data.revision_id, restore=True)


@router.post("/{session_id}/branches", status_code=201)
def delve(session_id: str, data: branches.Start, request: Request):
    user = request.state.user
    with auth.connection() as db:
        # Serialize the parent read, grant check and insertion with Ask checkpoints and revocations.
        db.execute("BEGIN IMMEDIATE")
        root = None if data.parent_id else _root_evidence(db, session_id, user["username"])
        return branches.create(db, session_id, user, data, root)


@router.post("/{session_id}/branches/{branch_id}/settings")
def edit_settings(session_id: str, branch_id: str, data: branches.Edit, request: Request):
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        return branches.edit(db, session_id, branch_id, request.state.user["username"], data)


def _start_search(session_id, branch_id, revision_id, user, full, prior_version=None, note_versions=()):
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        snapshot, entry = branches.load(db, session_id, branch_id, user["username"])
        if (entry["revision_id"] != revision_id or entry["status"] not in ("pending", "failed", "interrupted")
                or entry.get("search", {}).get("mode") == "delve"):
            raise HTTPException(409, "Reopen this branch to see its current settings and search status.")
        if note_versions:
            from scraper.study_ui.notebook import selected_notes
            entry["researcher_notes"] = selected_notes(db, session_id, user, note_versions)
        if prior_version:
            from scraper.study_ui.review import prior
            entry["prior"] = prior(db, session_id, entry, user, prior_version)
        scope = delve_search.authorized_scope(snapshot, entry["start"], user, graph=full)
        scope.access.check(db)
        db.execute("UPDATE research_branches SET status='running' WHERE revision_id=?", (revision_id,))
    return snapshot, entry, scope


def _save_search(record, scope, *, checkpoint=False):
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        # Serialize acquisition with grant withdrawal and source deletion.
        scope.access.check(db)
        now = audit.now()
        revision_id = record["revision_id"]

        def acquire(source):
            if grant := scope.access.grants.get(source.get("document_id")):
                source.setdefault("acquisition", grant | {
                    "recipient": scope.access.recipient, "acquired_at": now, "revision_id": revision_id,
                })

        for passage in record["passages"]:
            acquire(passage["source"])
        for edge in record.get("graph", {}).get("edges", []):
            for span in edge.get("spans", []):
                if "source" in span:
                    acquire(span["source"])
        status = "running" if checkpoint else record["status"]
        changed = db.execute("""UPDATE research_branches SET status=?
                                WHERE revision_id=? AND status='running'""", (status, revision_id))
        if not changed.rowcount:
            raise HTTPException(409, "The launching revision is no longer active.")
        db.execute("""INSERT INTO research_branch_searches (revision_id, record) VALUES (?, ?)
                      ON CONFLICT(revision_id) DO UPDATE SET record=excluded.record""", (revision_id, _encode(record)))


@dataclass
class _Investigation:
    revision: str
    full: bool
    control: delve_run.Control
    task: asyncio.Task | None = None


_active: dict[tuple[str, str, str], _Investigation] = {}
_LOG = logging.getLogger(__name__)


async def shutdown_investigations():
    tasks = []
    for active in list(_active.values()):
        if active.task is not None:
            active.control.cancel()
            tasks.append(active.task)
    if tasks:
        _, pending = await asyncio.wait(tasks, timeout=3)
        for task in pending:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@router.get("/{session_id}/branches/{branch_id}/progress")
async def progress(session_id: str, branch_id: str, request: Request):
    key = (request.state.user["username"], session_id, branch_id)
    if active := _active.get(key):
        return {"running": True, "revision_id": active.revision, "can_stop": active.full,
                **active.control.progress}
    return {"running": False}


@router.post("/{session_id}/branches/{branch_id}/stop")
async def stop_branch(session_id: str, branch_id: str, data: branches.Search, request: Request):
    active = _active.get((request.state.user["username"], session_id, branch_id))
    if not active or not active.full or active.revision != data.revision_id:
        raise HTTPException(404, "No active investigation for this revision.")
    active.control.cancel()
    return {"stopping": True}


class Launch(branches.Search):
    note_versions: list[str] = Field(default_factory=list)
    prior_version: str | None = None


@router.post("/{session_id}/branches/{branch_id}/run")
async def run_branch(session_id: str, branch_id: str, data: Launch, request: Request, background: bool = False):
    return await _execute(session_id, branch_id, data, request.state.user, full=True, background=background)


@router.post("/{session_id}/branches/{branch_id}/search")
async def search_branch(session_id: str, branch_id: str, data: branches.Search, request: Request,
                        background: bool = False):
    return await _execute(session_id, branch_id, data, request.state.user, full=False, background=background)


async def _execute(session_id, branch_id, data, user, *, full, background):
    key = (user["username"], session_id, branch_id)
    try:
        # Check ownership, settings and grants and claim the revision before
        # acknowledging the launch. A second POST cannot start the same run.
        snapshot, entry, scope = await asyncio.to_thread(
            _start_search, session_id, branch_id, data.revision_id, user, full,
            getattr(data, "prior_version", None), getattr(data, "note_versions", ()))
    except document_access.AccessChanged as exc:
        raise HTTPException(409, document_access.NOTICE) from exc
    active = _Investigation(data.revision_id, full, delve_run.Control())
    _active[key] = active
    if not full:
        active.control.report("Searching passages")

    async def investigate():
        try:
            if full:
                record = await delve_run.investigate(
                    snapshot, entry, user, scope, active.control,
                    lambda record, scope: _save_search(record, scope, checkpoint=True))
            else:
                record = await delve_search.search(snapshot, entry, user, scope)
            await asyncio.to_thread(_save_search, record, scope)
            return {"revision_id": data.revision_id, "status": record["status"]}
        except BaseException:
            with auth.connection() as db:
                db.execute("""UPDATE research_branches SET status='interrupted'
                              WHERE revision_id=? AND status='running'""", (entry["revision_id"],))
            raise
        finally:
            active.control.cancel()
            if _active.get(key) is active:
                del _active[key]

    if background:
        # Keep a strong reference for the lifetime of the run, independent of
        # the browser connection. The branch holds the durable result.
        active.task = asyncio.create_task(investigate())
        active.task.add_done_callback(_log_investigation_failure)
        return JSONResponse({"revision_id": data.revision_id, "status": "running"}, status_code=202)
    try:
        return await investigate()
    except document_access.AccessChanged as exc:
        raise HTTPException(409, document_access.NOTICE) from exc


def _log_investigation_failure(task):
    if not task.cancelled() and (error := task.exception()):
        _LOG.error("Background Delve interrupted", exc_info=error)


@router.get("/{session_id}/branches/{branch_id}")
def branch(session_id: str, branch_id: str, request: Request):
    owner = request.state.user["username"]
    with auth.connection() as db:
        snapshot, entry = branches.load(db, session_id, branch_id, owner, historical=True)
    saved = _visible(snapshot, owner)
    _hide_legacy_workers(entry.get("search"))
    decisions = entry.get("search", {}).get("decisions", {})
    if decisions:
        deleted = _deleted_sources(saved["settings"])
        for item in decisions.values():
            ref = item.get("reference")
            if ref and ref.get("document_id") in deleted:
                ref["locator"] = "Original source no longer available"
    return saved | entry | {"excluded": list(branches.exclusions(saved["run_record"]))}


@router.get("/{session_id}/record")
def record(session_id: str, request: Request) -> dict:
    """A lookup failure may have a record but no evidence snapshot."""
    owner = request.state.user["username"]
    with auth.connection() as db:
        row = db.execute("""
            SELECT s.session_id, r.revision_id, r.question, r.status, r.settings, a.record
            FROM research_sessions s JOIN research_revisions r USING (session_id)
            JOIN research_runs a USING (revision_id)
            WHERE s.owner = ? AND s.session_id = ? AND r.revision_number = 1
        """, (owner, session_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Run record not found.")
        settings = _visible_settings(db, json.loads(row["settings"]), owner)
    return {"session_id": session_id, "revision_id": row["revision_id"], "question": row["question"],
            "status": row["status"], "settings": settings,
            "run_record": _saved_record(row["record"], _deleted_sources(settings))}


@router.get("/{session_id}/passage")
def locate(session_id: str, passage_id: str, request: Request, edge_id: str | None = None,
           window: int = Query(0, ge=0, le=10), branch_id: str | None = None):
    from scraper.study_ui.locations import resolve

    # The browser can name a saved selection, never supply its own document,
    # source revision, grant or offsets.
    saved = branch(session_id, branch_id, request) if branch_id else evidence(session_id, request)
    return resolve(saved["result"], request.state.user, passage_id, edge_id, window=window)
