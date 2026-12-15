"""Public demo applications and decisions by the designated account reviewer."""

from hashlib import sha256
from secrets import token_bytes
from threading import BoundedSemaphore
from time import time
from typing import Literal
from uuid import uuid4

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from scraper.study_ui import auth

router = APIRouter(prefix="/api/auth")
FIELDS = {"full_name", "email", "username", "password", "justification"}
SUBMISSION_LIMITS = (5, 60)
HASH_SLOT = BoundedSemaphore(1)


def validate(fields):
    if set(fields) != FIELDS or any(not isinstance(v, str) or not v.strip() or "\x00" in v
                                    for v in fields.values()):
        raise HTTPException(400, "Complete all five fields.")
    try:
        for value in fields.values():
            value.encode()
    except UnicodeError as exc:
        raise HTTPException(400, "Enter valid text.") from exc
    name = fields["full_name"].strip()
    if len(name) > 160 or not name.isprintable():
        raise HTTPException(400, "Enter your full name on one line, up to 160 characters.")
    username = fields["username"].strip().lower()
    if not auth.USERNAME.fullmatch(username):
        raise HTTPException(400, "Start your username with a letter or digit. Use up to 128 letters, digits or ._@+-.")
    if not 15 <= len(fields["password"]) <= 256:
        raise HTTPException(400, "Use a password of 15 to 256 characters.")
    if len(fields["justification"]) > 250:
        raise HTTPException(400, "Use at most 250 characters for your justification.")
    try:
        email = validate_email(fields["email"].strip(), check_deliverability=False).normalized
    except EmailNotValidError as exc:
        raise HTTPException(400, "Enter a valid email address.") from exc
    return name, email.casefold(), username, fields["justification"].strip()


def submit(fields, client):
    name, email, username, reason = validate(fields)
    now = int(time())
    # Separate counters and hashing capacity keep sign-in available during a burst of applications.
    keys = ("apply:" + sha256(client.encode()).hexdigest(), "apply:all")
    with auth.connection() as db:
        db.execute("DELETE FROM login_attempts WHERE expires <= ?", (now,))
        for key, limit in zip(keys, SUBMISSION_LIMITS):
            row = db.execute("SELECT * FROM login_attempts WHERE key=?", (key,)).fetchone()
            if row and row["attempts"] >= limit:
                raise HTTPException(429, "Too many requests. Try again in a few minutes.",
                                    headers={"Retry-After": str(row["expires"] - now)})
            db.execute("""INSERT INTO login_attempts VALUES (?, ?, 1)
                          ON CONFLICT(key) DO UPDATE SET attempts = attempts + 1""",
                       (key, now + auth.LOGIN_WINDOW))
    if not HASH_SLOT.acquire(blocking=False):
        raise HTTPException(429, "The application form is busy. Try again shortly.", headers={"Retry-After": "5"})
    try:
        salt = token_bytes(16)
        digest = auth.password_hash(fields["password"], salt)
    finally:
        HASH_SLOT.release()
    # One response for new and duplicate submissions. Never replace credentials.
    with auth.connection() as db:
        db.execute("""
            INSERT INTO access_requests (id, username, full_name, email, justification, submitted, salt, password_hash)
            SELECT ?, ?, ?, ?, ?, ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM users WHERE username=?)
            ON CONFLICT DO NOTHING
        """, (uuid4().hex, username, name, email, reason, now, salt, digest, username))


@router.post("/register", status_code=202)
async def register(request: Request):
    if request.state.user:
        raise HTTPException(403, "Sign out before requesting a new account.")
    fields = await auth.credential_fields(request)
    await run_in_threadpool(submit, fields, request.client.host if request.client else "unknown")
    return {"received": True}


def reviewer(db, request):
    if not auth.can_review(db, request.state.user["username"]):
        raise HTTPException(403, "Only the designated reviewer can manage demo access.")


@router.get("/requests/count")
def pending_count(request: Request):
    with auth.connection() as db:
        db.execute("BEGIN")
        if not auth.can_review(db, request.state.user["username"]):
            return {"pending": None}
        return {"pending": db.execute("SELECT count(*) FROM access_requests WHERE status='pending'").fetchone()[0]}


@router.get("/requests")
def applications(request: Request):
    with auth.connection() as db:
        db.execute("BEGIN")
        reviewer(db, request)
        rows = db.execute("""SELECT id, full_name, email, username, justification, submitted, status
                             FROM access_requests ORDER BY submitted, id""")
        return {"applications": [dict(row) for row in rows]}


@router.post("/requests/{identifier}/{action}")
def decide(identifier: str, action: Literal["approve", "decline", "pause", "resume"], request: Request):
    expected = {"approve": "pending", "decline": "pending", "pause": "approved", "resume": "paused"}
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        reviewer(db, request)
        row = db.execute("SELECT username, status FROM access_requests WHERE id=?", (identifier,)).fetchone()
        if not row or row["status"] != expected[action]:
            raise HTTPException(409, "This request has changed. Refresh the list.")
        username = row["username"]
        if action == "decline":
            db.execute("DELETE FROM access_requests WHERE id=?", (identifier,))
            return {"status": "declined"}
        if action == "approve":
            created = db.execute("""
                INSERT INTO users (username, role, salt, password_hash)
                SELECT username, 'normal', salt, password_hash FROM access_requests WHERE id=?
                ON CONFLICT(username) DO NOTHING
            """, (identifier,))
            if not created.rowcount:
                raise HTTPException(409, "This username is already in use. The existing account is unchanged.")
        if action == "pause":
            if username == request.state.user["username"]:
                raise HTTPException(409, "You cannot pause your own reviewer account.")
            db.execute("DELETE FROM sessions WHERE username=?", (username,))
        else:
            db.execute("DELETE FROM login_attempts WHERE key=?", (username,))
        status = "paused" if action == "pause" else "approved"
        db.execute("""UPDATE access_requests SET account=username, status=?, salt=NULL, password_hash=NULL
                      WHERE id=?""", (status, identifier))
        return {"status": status}
