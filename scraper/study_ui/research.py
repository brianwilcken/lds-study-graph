"""Private Ask history. Login sessions and research sessions have separate lifetimes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request

from scraper.study_ui import auth

router = APIRouter(prefix="/api/research")


def initialize() -> None:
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
            CREATE TABLE IF NOT EXISTS research_evidence (
                revision_id TEXT PRIMARY KEY REFERENCES research_revisions(revision_id) ON DELETE CASCADE,
                acquired_at TEXT NOT NULL,
                access_role TEXT NOT NULL,
                result TEXT NOT NULL
            );
        """)
        # The workspace runs one server process. No prior runs survive its restart.
        db.execute("UPDATE research_revisions SET status = 'interrupted' WHERE status = 'running'")


@dataclass
class Run:
    session_id: str
    revision_id: str
    access_role: str
    model: str | None = None

    def observe(self, event: dict, selected_model: str) -> None:
        # A selected model may never get a worker or any candidates to score.
        if event.get("active_workers"):
            self.model = selected_model
        if event.get("model"):
            self.model = event["model"]

    def save_evidence(self, result: dict) -> None:
        """Freeze retrieval independently of subsequent commentary and live source availability."""
        snapshot = {key: result[key] for key in (
            "passages", "graph", "graph_expanded", "graph_notice", "exploration_reason"
        ) if key in result}
        with auth.connection() as db:
            db.execute("""
                INSERT INTO research_evidence (revision_id, acquired_at, access_role, result)
                VALUES (?, ?, ?, ?)
            """, (self.revision_id, datetime.now(timezone.utc).isoformat(), self.access_role,
                  json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))))

    def finish(self, status: str) -> None:
        with auth.connection() as db:
            db.execute("""
                UPDATE research_revisions SET status = ?, model = ?
                WHERE revision_id = ? AND status = 'running'
            """, (status, self.model, self.revision_id))


def begin(owner: str, question: str, settings: dict, *, role: str = "normal") -> Run:
    run = Run(uuid4().hex, uuid4().hex, role)
    with auth.connection() as db:
        db.execute("""
            INSERT INTO research_sessions (session_id, owner, created_at) VALUES (?, ?, ?)
        """, (run.session_id, owner, datetime.now(timezone.utc).isoformat()))
        db.execute("""
            INSERT INTO research_revisions
                (revision_id, session_id, revision_number, question, settings, status)
            VALUES (?, ?, 1, ?, ?, 'running')
        """, (run.revision_id, run.session_id, question, json.dumps(settings)))
    return run


_ROOT = """
    SELECT s.session_id, s.created_at, r.revision_id, r.question, r.settings, r.model, r.status,
           EXISTS (SELECT 1 FROM research_evidence e WHERE e.revision_id = r.revision_id) AS has_evidence
    FROM research_sessions s JOIN research_revisions r USING (session_id)
    WHERE s.owner = ? AND r.revision_number = 1
"""


def _record(row) -> dict:
    return dict(row) | {"settings": json.loads(row["settings"]), "has_evidence": bool(row["has_evidence"])}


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
    return {"sessions": [_record(row) for row in rows[:limit]], "has_more": len(rows) > limit}


@router.get("/{session_id}")
def session(session_id: str, request: Request) -> dict:
    with auth.connection() as db:
        row = db.execute(_ROOT + " AND s.session_id = ?",
                         (request.state.user["username"], session_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Research session not found.")
    return _record(row)


@router.get("/{session_id}/evidence")
def evidence(session_id: str, request: Request) -> dict:
    with auth.connection() as db:
        row = db.execute("""
            SELECT s.session_id, s.created_at, r.revision_id, r.question, r.settings,
                   e.acquired_at, e.access_role, e.result
            FROM research_sessions s JOIN research_revisions r USING (session_id)
            JOIN research_evidence e USING (revision_id)
            WHERE s.owner = ? AND s.session_id = ? AND r.revision_number = 1
        """, (request.state.user["username"], session_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Saved evidence not found.")
    return dict(row) | {"settings": json.loads(row["settings"]), "result": json.loads(row["result"])}
