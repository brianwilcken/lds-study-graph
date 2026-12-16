"""Account management, session storage, and access checks for the study workspace."""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from getpass import getpass
from hashlib import scrypt, sha256
from hmac import compare_digest
import json
import os
import re
from secrets import token_bytes, token_urlsafe
import sqlite3
from threading import BoundedSemaphore
from time import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from scraper.library_store import database_path


router = APIRouter(prefix="/api/auth")
ROLES = ("normal", "elevated")
COOKIE = "scripture_study_session"
SECURE_COOKIE = "__Host-" + COOKIE
SESSION_SECONDS = 24 * 60 * 60
USERNAME = re.compile(r"[a-z0-9][a-z0-9._@+\-]{0,127}\Z", re.ASCII)
TOKEN = re.compile(r"[a-zA-Z0-9_-]{43}\Z")
LOGIN_WINDOW = 300
LOGIN_LIMITS = (8, 100)
LOGIN_SLOTS = BoundedSemaphore(2)
LOOPBACK = {"127.0.0.1", "::1", "localhost"}
PUBLIC_ASSETS = {"/assets/login.js", "/assets/register.js", "/assets/styles.css", "/assets/brian-wilcken.jpg"}
NORMAL_PATHS = {"/", "/api/workspace", "/api/search", "/api/search/stream", "/api/search/stop", "/api/auth/logout",
                "/api/tutorials"}


@contextmanager
def connection():
    with closing(sqlite3.connect(database_path(), timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        yield db


def initialize() -> None:
    path = database_path()
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    path.chmod(0o600)
    with connection() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                role TEXT NOT NULL CHECK (role IN ('normal', 'elevated')),
                salt BLOB NOT NULL,
                password_hash BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash BLOB PRIMARY KEY,
                username TEXT NOT NULL REFERENCES users ON DELETE CASCADE,
                expires INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS sessions_user ON sessions (username);
            CREATE TABLE IF NOT EXISTS login_attempts (
                key TEXT PRIMARY KEY,
                expires INTEGER NOT NULL,
                attempts INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS access_reviewer (
                slot INTEGER PRIMARY KEY CHECK (slot = 1),
                username TEXT REFERENCES users(username) ON DELETE SET NULL
            );
            -- Existing single-administrator installations get one reviewer.
            -- Removing that account leaves the slot empty until explicitly assigned.
            INSERT OR IGNORE INTO access_reviewer (slot, username)
                SELECT 1, min(username) FROM users WHERE role = 'elevated' HAVING count(*) = 1;
            CREATE TABLE IF NOT EXISTS access_requests (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL COLLATE NOCASE,
                justification TEXT NOT NULL CHECK (length(justification) BETWEEN 1 AND 250),
                submitted INTEGER NOT NULL,
                salt BLOB,
                password_hash BLOB,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','paused')),
                account TEXT UNIQUE REFERENCES users(username) ON DELETE CASCADE,
                CHECK ((status = 'pending' AND account IS NULL AND salt IS NOT NULL AND password_hash IS NOT NULL)
                    OR (status != 'pending' AND account IS NOT NULL AND account = username
                        AND salt IS NULL AND password_hash IS NULL))
            );
            CREATE INDEX IF NOT EXISTS requests_by_status ON access_requests(status, submitted);
        """)
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tutorials'").fetchone():
            db.execute("""CREATE TABLE tutorials (
                username TEXT PRIMARY KEY REFERENCES users(username) ON DELETE CASCADE,
                invitation TEXT NOT NULL, progress TEXT NOT NULL DEFAULT '{}'
            )""")
            # Returning users can start from Help without an interrupting welcome dialog.
            db.execute("INSERT INTO tutorials(username, invitation) SELECT username, 'existing' FROM users")


def password_hash(password: str, salt: bytes) -> bytes:
    return scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024 * 1024, dklen=32)


def token_hash(token: str | None) -> bytes | None:
    return sha256(token.encode()).digest() if token and TOKEN.fullmatch(token) else None


def can_review(db, username: str) -> bool:
    return db.execute("""
        SELECT 1 FROM access_reviewer JOIN users USING(username)
        WHERE username = ? AND role = 'elevated'
    """, (username,)).fetchone() is not None


def session_user(token: str | None) -> dict | None:
    digest = token_hash(token)
    if digest is None:
        return None
    with connection() as db:
        row = db.execute("""
            SELECT users.username, users.role FROM sessions JOIN users USING (username)
            WHERE sessions.token_hash = ? AND sessions.expires > ?
        """, (digest, int(time()))).fetchone()
    return dict(row) if row else None


def start_session(username: str, password: str, previous: str | None) -> str | None:
    if not LOGIN_SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Sign-in is busy. Try again shortly.", headers={"Retry-After": "5"})
    try:
        now = int(time())
        with connection() as db:
            db.execute("DELETE FROM login_attempts WHERE expires <= ?", (now,))
            for key, limit in zip((username, ""), LOGIN_LIMITS):
                row = db.execute("SELECT expires, attempts FROM login_attempts WHERE key = ?", (key,)).fetchone()
                if row and row["attempts"] >= limit:
                    raise HTTPException(429, "Too many sign-in attempts. Try again shortly.",
                                        headers={"Retry-After": str(row["expires"] - now)})
                db.execute("""
                    INSERT INTO login_attempts VALUES (?, ?, 1)
                    ON CONFLICT(key) DO UPDATE SET attempts = attempts + 1
                """, (key, now + LOGIN_WINDOW))
            user = db.execute("SELECT salt, password_hash FROM users WHERE username = ?", (username,)).fetchone()
        actual = password_hash(password, user["salt"] if user else bytes(16))
        if not compare_digest(actual, user["password_hash"] if user else bytes(32)) or user is None:
            return None
        token = token_urlsafe(32)
        with connection() as db:
            db.execute("DELETE FROM sessions WHERE expires <= ? OR token_hash = ?", (now, token_hash(previous)))
            created = db.execute("""
                INSERT INTO sessions (token_hash, username, expires)
                SELECT ?, username, ? FROM users WHERE username = ? AND password_hash = ?
                AND NOT EXISTS (SELECT 1 FROM access_requests WHERE account=users.username AND status='paused')
            """, (token_hash(token), now + SESSION_SECONDS, username, user["password_hash"]))
            if not created.rowcount:
                return None
            db.execute("DELETE FROM login_attempts WHERE key = ?", (username,))
        return token
    finally:
        LOGIN_SLOTS.release()


def secure_cookie(request: Request) -> bool:
    direct_loopback = (
        request.url.scheme == "http" and request.url.hostname in LOOPBACK
        and request.client is not None and request.client.host in LOOPBACK
        and not any(header in request.headers for header in (
            "forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "cf-connecting-ip",
        ))
    )
    return not direct_loopback


async def authorize(request: Request, call_next):
    path = request.url.path
    read = request.method in {"GET", "HEAD"}
    # The tunnel connects to loopback over HTTP even for HTTPS visitors.
    # Never serve a sign-in form or process a write for a plaintext visitor.
    if "cf-connecting-ip" in request.headers and request.headers.get("x-forwarded-proto") == "http":
        host = request.headers.get("host", "").lower().removesuffix(":80")
        if not read or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host):
            return JSONResponse({"detail": "Use HTTPS to access PONDER."}, status_code=403)
        return RedirectResponse(str(request.url.replace(scheme="https", netloc=host)), status_code=308)
    if read and path in PUBLIC_ASSETS:
        return await call_next(request)

    public_page = read and path in ("/login", "/register", "/about")
    login_api = request.method == "POST" and path in ("/api/auth/login", "/api/auth/register")
    secure = secure_cookie(request)
    cookie = SECURE_COOKIE if secure else COOKIE
    request.state.auth_cookie = cookie
    request.state.secure_cookie = secure
    user = await run_in_threadpool(session_user, request.cookies.get(cookie))
    request.state.user = user
    if not user and not (public_page or login_api):
        response = (RedirectResponse("/login", status_code=303) if read and path == "/"
                    else JSONResponse({"detail": "Sign in to continue."}, status_code=401))
    elif user and user["role"] != "elevated" and not (
        path in NORMAL_PATHS or path.startswith("/assets/") or public_page or login_api
        or ((read or request.method == "POST") and re.fullmatch(r"/api/peer(?:/[a-z-]+)?", path))
        or (read and re.fullmatch(r"/api/library(?:/[0-9a-f]{32}(?:/(?:source|grants))?)?", path))
        or (request.method == "POST" and re.fullmatch(r"/api/library(?:/url|/[0-9a-f]{32}/(?:title|retry|delete|grants(?:/[0-9a-f]{32}/revoke)?))?", path))
        or ((read or request.method == "POST") and re.fullmatch(
            r"/api/research/[0-9a-f]{32}/(?:review|notebook|synthesis|authority|publication)(?:/[a-z-]+)?", path))
        or (read and re.fullmatch(r"/api/research(?:/[0-9a-f]{32}(?:/(?:evidence|record|passage|graph))?)?", path))
        or (request.method == "POST" and re.fullmatch(r"/api/research/[0-9a-f]{32}/delete(?:-preview)?", path))
        or (read and re.fullmatch(r"/api/research/[0-9a-f]{32}/branches(?:/[0-9a-f]{32}(?:/progress)?)?", path))
        or (request.method == "POST" and re.fullmatch(
            r"/api/research/[0-9a-f]{32}/branches(?:/[0-9a-f]{32}/(?:settings|search|run|stop|prune|restore))?", path))
    ):
        response = JSONResponse({"detail": "This feature requires elevated access."}, status_code=403)
    elif not read and (request.headers.get("x-study-request") != "1"
                       or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"):
        # Browser requests from other origins cannot send this header without a CORS preflight.
        response = JSONResponse({"detail": "Send this request from the study workspace."}, status_code=403)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    return response


async def credential_fields(request: Request) -> dict:
    # Keep secrets out of validation responses and bound unauthenticated requests.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 8192:
            raise HTTPException(413, "Account form is too large.")
        body.extend(chunk)
    try:
        fields = json.loads(body)
        if not isinstance(fields, dict):
            raise ValueError
        return fields
    except (ValueError, RecursionError) as exc:
        raise HTTPException(400, "Enter valid account details.") from exc


@router.post("/login")
async def login(request: Request) -> Response:
    fields = await credential_fields(request)
    try:
        username = fields["username"].strip().lower()
        password = fields["password"]
        if not USERNAME.fullmatch(username) or not isinstance(password, str) or not 0 < len(password) <= 256:
            raise ValueError
        password.encode()
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(400, "Enter a valid username and password.") from exc
    cookie = request.state.auth_cookie
    token = await run_in_threadpool(start_session, username, password, request.cookies.get(cookie))
    if token is None:
        raise HTTPException(401, "The username or password is incorrect.")
    response = Response(status_code=204)
    response.set_cookie(cookie, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=request.state.secure_cookie, samesite="strict")
    return response


@router.post("/logout")
def logout(request: Request) -> Response:
    cookie = request.state.auth_cookie
    with connection() as db:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(request.cookies.get(cookie)),))
    response = Response(status_code=204)
    response.delete_cookie(cookie, secure=request.state.secure_cookie, httponly=True, samesite="strict")
    return response


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage PONDER Restoration Studies accounts.")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("create", "set-password", "set-role", "set-reviewer", "remove"):
        options = commands.add_parser(command)
        options.add_argument("username")
        if command in {"create", "set-role"}:
            options.add_argument("role", choices=ROLES)
    commands.add_parser("list")
    args = parser.parse_args()
    initialize()
    if args.command == "list":
        with connection() as db:
            for row in db.execute("SELECT username, role FROM users ORDER BY username"):
                print(f'{row["username"]}\t{row["role"]}')
        return

    username = args.username.strip().lower()
    if not USERNAME.fullmatch(username):
        parser.error("Use a username of up to 128 characters with letters, digits, or ._@+-.")
    if args.command in {"create", "set-password"}:
        password = getpass("Password: ")
        if not 15 <= len(password) <= 256:
            parser.error("Use a password of 15 to 256 characters.")
        if password != getpass("Confirm password: "):
            parser.error("The passwords did not match.")
        salt = token_bytes(16)
        digest = password_hash(password, salt)
    with connection() as db:
        if args.command == "set-reviewer":
            updated = db.execute("""
                INSERT OR REPLACE INTO access_reviewer (slot, username)
                SELECT 1, username FROM users WHERE username = ? AND role = 'elevated'
            """, (username,))
            if not updated.rowcount:
                parser.error("Select an existing elevated account.")
        elif args.command == "create":
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM access_requests WHERE username=? AND status='pending'", (username,)).fetchone():
                parser.error("Review the pending request for this username first.")
            result = db.execute("INSERT OR IGNORE INTO users VALUES (?, ?, ?, ?)",
                                (username, args.role, salt, digest))
            if not result.rowcount:
                parser.error("That account already exists.")
            if args.role == "elevated":
                db.execute("INSERT OR IGNORE INTO access_reviewer VALUES(1, ?)", (username,))
        else:
            if args.command == "set-password":
                result = db.execute("UPDATE users SET salt = ?, password_hash = ? WHERE username = ?",
                                    (salt, digest, username))
            elif args.command == "set-role":
                result = db.execute("UPDATE users SET role = ? WHERE username = ?", (args.role, username))
            else:
                result = db.execute("DELETE FROM users WHERE username = ?", (username,))
            if not result.rowcount:
                parser.error("Account not found.")
            db.execute("DELETE FROM sessions WHERE username = ?", (username,))
        db.execute("DELETE FROM login_attempts WHERE key = ?", (username,))
    print(f"Updated {username}.")


if __name__ == "__main__":
    main()
