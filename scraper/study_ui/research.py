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
        """)
        # The workspace runs one server process. No prior runs survive its restart.
        db.execute("UPDATE research_revisions SET status = 'interrupted' WHERE status = 'running'")


@dataclass
class Run:
    session_id: str
    revision_id: str
    model: str | None = None

    def observe(self, event: dict, selected_model: str) -> None:
        # A selected model may never get a worker or any candidates to score.
        if event.get("active_workers"):
            self.model = selected_model
        if event.get("model"):
            self.model = event["model"]

    def finish(self, status: str) -> None:
        with auth.connection() as db:
            db.execute("""
                UPDATE research_revisions SET status = ?, model = ?
                WHERE revision_id = ? AND status = 'running'
            """, (status, self.model, self.revision_id))


def begin(owner: str, question: str, settings: dict) -> Run:
    run = Run(uuid4().hex, uuid4().hex)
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
    SELECT s.session_id, s.created_at, r.revision_id, r.question, r.settings, r.model, r.status
    FROM research_sessions s JOIN research_revisions r USING (session_id)
    WHERE s.owner = ? AND r.revision_number = 1
"""


def _record(row) -> dict:
    return dict(row) | {"settings": json.loads(row["settings"])}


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
