"""Personal document acquisition, status, and read-only sharing."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import unquote
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, StrictBool
from starlette.concurrency import run_in_threadpool

from scraper.corpus_queue import requeue_stage, stage_progress, stage_status
from scraper.import_store import FORMATS, clean_title, import_root, public_message
from scraper.library_store import processing_state, root
from scraper.pipeline_control import PAUSED_FILE
from scraper.study_ui import auth, deletion, document_access, imports_api
from scraper.study_ui.imports_api import SourceTitle, WebImport, download_source, receive_file, source_response

router = APIRouter(prefix="/api/library")
_FIELDS = "id, name, kind, title, created_at, source_url, encoding"


def initialize() -> None:
    with auth.connection() as db:
        # The initial library stored local queue state here. Keep the metadata and
        # let the controller inspect existing originals using the shared recipe.
        db.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(library_documents)")}
        migrate = "state" in columns
        if migrate:
            db.execute("ALTER TABLE library_documents RENAME TO library_files")
        db.execute("""
            CREATE TABLE IF NOT EXISTS library_documents (
                id TEXT PRIMARY KEY,
                owner TEXT REFERENCES users(username) ON DELETE SET NULL,
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                title TEXT,
                sha256 TEXT NOT NULL,
                created_at TEXT NOT NULL,
                source_url TEXT NOT NULL DEFAULT '',
                encoding TEXT,
                UNIQUE(owner, kind, sha256, source_url)
            )
        """)
        if migrate:
            fields = "id, owner, name, kind, title, sha256, created_at"
            if "source_url" in columns:
                fields += ", source_url, encoding"
            db.execute(f"INSERT INTO library_documents ({fields}) SELECT {fields} FROM library_files")
            db.execute("DROP TABLE library_files")
        db.execute("CREATE INDEX IF NOT EXISTS library_by_owner ON library_documents(owner, created_at DESC)")
        document_access.initialize(db)
        deletion.initialize(db)


def _graph_status(directory: Path, record: dict) -> str:
    stage = stage_status(directory, "graph")
    if stage == "done":
        if record.get("neo4j") == "done":
            return "ready"
        if record.get("neo4j") == "failed" and not (directory / "retry").exists():
            return "failed"
        return "publishing"
    if stage in ("failed", "partial"):
        return stage
    if (imports_api.DEFAULT_QUEUE / PAUSED_FILE).exists():
        return "paused"
    return stage


def _status(row) -> dict:
    directory = root() / row["id"]
    record = processing_state(directory)
    state = record["state"]
    notice = public_message(record.get("progress") or "", "Preparing the document…")
    searchable = False
    if state == "prepared":
        state = "ready"
        stage = stage_status(directory, "embeddings")
        searchable = stage == "done"
        if stage == "failed":
            state = "failed"
            notice = "Search indexing failed. Retry to resume from the saved passages."
        elif not searchable:
            notice = ("Search indexing is paused." if (imports_api.DEFAULT_QUEUE / PAUSED_FILE).exists()
                      else "Indexing passages for Ask.")
    elif state == "failed" and not (directory / "retry").exists():
        # Detailed parser errors may contain host paths or worker addresses.
        notice = "Preparation failed. The original is available. You can retry this import."
        if record.get("error") == "Missing original":
            notice = "The original is missing. Ask the administrator to restore the library backup."
        elif record.get("error") == "HTML review found no passages suitable for indexing.":
            notice = record["error"]
    elif state != "preparing":
        state = "queued"
        if (imports_api.DEFAULT_QUEUE / PAUSED_FILE).exists():
            notice = "The import pipeline is paused."
        elif not imports_api.watcher_running(import_root() / "controller.lock"):
            notice = "Waiting for the import controller to start."
        elif not notice:
            notice = {"html": "Waiting for HTML review.", "speech": "Waiting for transcription.",
                      "vision": "Waiting for OCR."}.get(record.get("conversion"), "")
    elif not imports_api.watcher_running(import_root() / "controller.lock"):
        notice = "Waiting for the import controller to restart."
    title = row["title"] if row["title"] is not None else record.get("page_title")
    graph = _graph_status(directory, record) if searchable else None
    completed = stage_progress(directory, "graph", record.get("passages", 0), graph) if graph else None
    return dict(row) | {"title": title or None, "state": state, "passages": record.get("passages", 0),
                        "graph": graph, "graph_completed": completed,
                        "notice": notice, "searchable": searchable, "html_review": record.get("html_review")}


def searchable(owner: str, identifiers: list[str] | None = None) -> dict[str, dict]:
    """Resolve access from the live registry. Never cache personal source choices."""
    wanted = set(identifiers) if identifiers is not None else None
    documents = {}
    if root().is_dir():
        with auth.connection() as db:
            rows = document_access.readable(db, owner)
        for row in rows:
            identifier = row["id"]
            if wanted is not None and identifier not in wanted:
                continue
            directory = root() / identifier
            if stage_status(directory, "embeddings") != "done":
                continue
            record = processing_state(directory)
            if record["state"] == "prepared":
                documents[identifier] = {"title": row["title"] or record.get("page_title") or row["name"],
                                         "revision": row["sha256"],
                                         "graph_ready": _graph_status(directory, record) == "ready"}
                if row["grant_id"]:
                    documents[identifier]["grant"] = {
                        "owner": row["shared_by"], "grant_id": row["grant_id"], "granted_at": row["granted_at"],
                    }
    if wanted is not None and wanted != documents.keys():
        raise HTTPException(404, "A selected library document is unavailable. Refresh the source list.")
    return documents


def _owned(identifier: str, request: Request) -> dict:
    with auth.connection() as db:
        row = db.execute(f"SELECT {_FIELDS} FROM library_documents WHERE id=? AND owner=?",
                         (identifier, request.state.user["username"])).fetchone()
    if row is None:
        raise HTTPException(404, "Library document not found.")
    return dict(row)


def _display(row):
    fields = _FIELDS.split(", ")
    if row["grant_id"]:
        fields.extend(("shared_by", "grant_id", "granted_at"))
    return {key: row[key] for key in fields}


def _readable(identifier: str, request: Request) -> dict:
    with auth.connection() as db:
        rows = document_access.readable(db, request.state.user["username"], identifier)
    if not rows:
        raise HTTPException(404, "Library document not found.")
    return _display(rows[0])


@router.get("")
def documents(request: Request) -> dict:
    with auth.connection() as db:
        rows = document_access.readable(db, request.state.user["username"])
        pending = db.execute("SELECT count(*) FROM library_deletions WHERE owner=? AND completed_at IS NULL",
                             (request.state.user["username"],)).fetchone()[0]
    return {"documents": [_status(_display(row)) for row in rows], **({"deleting": pending} if pending else {})}


class DeleteDocument(BaseModel):
    confirm: StrictBool


@router.post("/{identifier}/delete")
def delete_document(identifier: str, update: DeleteDocument, request: Request):
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        owner = _require_owner(db, identifier, request)
        if not update.confirm:
            raise HTTPException(422, "Confirm permanent deletion of this document.")
        deletion.detach(db, owner, identifier)
    if deletion.clean(identifier):
        return {"status": "deleted"}
    return JSONResponse({"status": "deleting"}, status_code=202)


class Share(BaseModel):
    recipient: str


def _require_owner(db, identifier, request):
    owner = request.state.user["username"]
    if not db.execute("SELECT 1 FROM library_documents WHERE id=? AND owner=?", (identifier, owner)).fetchone():
        raise HTTPException(404, "Library document not found.")
    return owner


@router.get("/{identifier}/grants")
def grants(identifier: str, request: Request) -> dict:
    with auth.connection() as db:
        owner = _require_owner(db, identifier, request)
        rows = db.execute("""SELECT grant_id, recipient, granted_at FROM document_grants
                             WHERE document_id=? AND owner=? AND revoked_at IS NULL ORDER BY recipient""",
                          (identifier, owner))
        return {"grants": [dict(row) for row in rows]}


@router.post("/{identifier}/grants")
def share(identifier: str, update: Share, request: Request) -> dict:
    recipient = update.recipient.strip().lower()
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        owner = _require_owner(db, identifier, request)
        if recipient == owner or not auth.USERNAME.fullmatch(recipient):
            raise HTTPException(422, "Enter another researcher's username.")
        if not db.execute("SELECT 1 FROM users WHERE username=?", (recipient,)).fetchone():
            raise HTTPException(404, "No account found with that username.")
        db.execute("""INSERT INTO document_grants (grant_id, document_id, owner, recipient, granted_at)
                      VALUES (?, ?, ?, ?, ?) ON CONFLICT(recipient, document_id) WHERE revoked_at IS NULL
                      DO NOTHING""", (uuid4().hex, identifier, owner, recipient, datetime.now(timezone.utc).isoformat()))
        return dict(db.execute("""SELECT grant_id, recipient, granted_at FROM document_grants
                                  WHERE document_id=? AND recipient=? AND revoked_at IS NULL""",
                               (identifier, recipient)).fetchone())


@router.post("/{identifier}/grants/{grant_id}/revoke")
def revoke(identifier: str, grant_id: str, request: Request) -> dict:
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        owner = _require_owner(db, identifier, request)
        row = db.execute("""UPDATE document_grants SET revoked_at=?
                            WHERE document_id=? AND owner=? AND grant_id=? AND revoked_at IS NULL
                            RETURNING recipient, revoked_at""",
                         (datetime.now(timezone.utc).isoformat(), identifier, owner, grant_id)).fetchone()
        if not row:
            raise HTTPException(404, "Active grant not found.")
        return dict(row)


def _enqueue(request: Request, temporary: Path, name: str, digest: str, *,
             source_url: str = "", encoding: str | None = None) -> dict:
    owner = request.state.user["username"]
    kind = FORMATS[Path(name).suffix.casefold()]
    identifier = uuid4().hex
    directory = root() / identifier
    created = False
    try:
        with auth.connection() as db:
            # Recheck the original session after a potentially long transfer.
            db.execute("BEGIN IMMEDIATE")
            token = auth.token_hash(request.cookies.get(request.state.auth_cookie))
            if not db.execute("""SELECT 1 FROM sessions WHERE token_hash=? AND username=?
                                 AND expires > unixepoch()""", (token, owner)).fetchone():
                raise HTTPException(401, "Sign in to continue.")
            existing = db.execute(f"""SELECT {_FIELDS} FROM library_documents
                                      WHERE owner=? AND kind=? AND sha256=? AND source_url=?""",
                                  (owner, kind, digest, source_url)).fetchone()
            if existing:
                return _status(existing) | {"duplicate": True}
            directory.mkdir(mode=0o700)
            created = True
            temporary.replace(directory / "original")
            row = db.execute(f"""
                INSERT INTO library_documents (id, owner, name, kind, sha256, created_at, source_url, encoding)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING {_FIELDS}
            """, (identifier, owner, name, kind, digest, datetime.now(timezone.utc).isoformat(),
                  source_url, encoding)).fetchone()
    except Exception:
        if created:
            (directory / "original").unlink(missing_ok=True)
            directory.rmdir()
        raise
    return _status(row) | {"duplicate": False}


@router.post("", status_code=202)
async def upload(request: Request, x_study_filename: str = Header()) -> dict:
    async with receive_file(request, unquote(x_study_filename), root(), private=True) as (path, name, digest):
        return await run_in_threadpool(_enqueue, request, path, name, digest)


@router.post("/url", status_code=202)
def import_url(request: Request, update: WebImport) -> dict:
    page, name = download_source(update.url, allow_files=True)
    root().mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=root(), prefix=".", suffix=".part", delete=False) as file:
        path = Path(file.name)
        try:
            file.write(page.content)
            file.flush()
            return _enqueue(request, path, name, sha256(page.content).hexdigest(),
                            source_url=page.url, encoding=page.encoding)
        finally:
            path.unlink(missing_ok=True)


@router.get("/{identifier}")
def status(identifier: str, request: Request) -> dict:
    return _status(_readable(identifier, request))


@router.post("/{identifier}/retry", status_code=202)
def retry(identifier: str, request: Request) -> dict:
    row = _owned(identifier, request)
    directory = root() / row["id"]
    record = processing_state(directory)
    state = record["state"]
    if state == "prepared":
        if requeue_stage(directory, "embeddings") or requeue_stage(directory, "graph"):
            return _status(row)
        if record.get("neo4j") == "failed":
            (directory / "retry").touch()
            return _status(row)
    if state != "failed":
        raise HTTPException(409, "Only failed imports can be retried.")
    (directory / "retry").touch()
    return _status(row)


@router.get("/{identifier}/source")
def original(identifier: str, request: Request) -> FileResponse:
    row = _readable(identifier, request)
    response = source_response(root() / row["id"] / "original", row["name"], row["kind"])
    if row["kind"] == "text" and re.fullmatch(r"[a-zA-Z0-9._-]{1,64}", row["encoding"] or ""):
        response.headers["Content-Type"] = "text/plain; charset=" + row["encoding"]
    return response


@router.post("/{identifier}/title")
def title(identifier: str, update: SourceTitle, request: Request) -> dict:
    try:
        value = clean_title(update.title)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with auth.connection() as db:
        changed = db.execute("UPDATE library_documents SET title=? WHERE id=? AND owner=?",
                             (value, identifier, request.state.user["username"]))
        if not changed.rowcount:
            raise HTTPException(404, "Library document not found.")
    return {"title": value or None}
