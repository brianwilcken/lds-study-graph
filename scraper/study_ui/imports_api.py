"""File uploads, source titles and import status for the study UI."""

from __future__ import annotations

from contextlib import asynccontextmanager, contextmanager
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import unquote, urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from scraper.corpus_queue import DEFAULT_QUEUE, STAGES
from scraper.import_store import (
    FORMATS, ID_PATTERN, MAX_UPLOAD, PUBLISH_REQUEST, ROOT, archive, clean_filename, fingerprint, import_root,
    inbox_id, public_status, publish_upload, rename_source, save_json, stage_details, unpublished_partial,
)
from scraper.pipeline_control import PAUSED_FILE, RESUME_FILE, set_paused
from scraper.web_import import FetchError, WebPage, fetch_page

router = APIRouter(prefix="/api/imports")
_AUDIO_MIME = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
               ".aac": "audio/aac", ".ogg": "audio/ogg", ".opus": "audio/ogg", ".flac": "audio/flac"}


class SourceTitle(BaseModel):
    title: str


class PauseRequest(BaseModel):
    paused: bool


class WebImport(BaseModel):
    url: str = Field(max_length=4096)


def record_for(identifier: str) -> tuple[Path, dict]:
    if not ID_PATTERN.fullmatch(identifier):
        raise HTTPException(404, "Import not found")
    directory = import_root() / "records" / identifier
    try:
        record = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise HTTPException(404, "Import not found") from exc
    return directory, record


@router.get("")
def status() -> dict:
    root = import_root()
    items = public_status(root, DEFAULT_QUEUE)
    paused = (DEFAULT_QUEUE / PAUSED_FILE).is_file()
    if paused:
        draining = any(item["stages"].get(stage) == "pausing" for item in items for stage in STAGES)
        if watcher_running(root / "watch.lock"):
            draining |= any(item["state"] == "preparing" or item["stages"].get("neo4j") == "running"
                            for item in items)
        selected = any(item.get("can_pause") and not item["paused"] and not item["paused_by_queue"]
                       for item in items)
        state = "selected" if selected else "pausing" if draining else "paused"
    else:
        running = running_watchers(root)
        active = any(item["stages"].get(stage) == "running" for item in items for stage in STAGES)
        state = "ready" if running == len(STAGES) + 1 else "degraded" if running or active else "offline"
    return {"imports": items, "pipeline": {"state": state, "paused": paused}}


def watcher_running(path: Path) -> bool:
    try:
        with path.open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except FileNotFoundError:
        pass
    return False


def running_watchers(root: Path) -> int:
    paths = (root / "watch.lock", *(DEFAULT_QUEUE / f"{stage}-watch.lock" for stage in STAGES))
    return sum(watcher_running(path) for path in paths)


@contextmanager
def pipeline_control():
    DEFAULT_QUEUE.mkdir(parents=True, exist_ok=True)
    with (DEFAULT_QUEUE / "control.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def ensure_runners(root: Path) -> None:
    expected = len(STAGES) + 1
    if running_watchers(root) == expected:
        return
    try:
        subprocess.run(["bash", str(ROOT / "scripts/start_import_pipeline.sh"), "--workers-only"],
                       cwd=ROOT, check=True, timeout=75, capture_output=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "Could not start the import runners. Check Docker and the import logs.") from exc
    deadline = monotonic() + 5
    while running_watchers(root) != expected:
        if monotonic() >= deadline:
            raise HTTPException(503, "Some import runners did not stay online. Check the import logs.")
        sleep(0.1)


@router.post("/pipeline", status_code=202)
def control_pipeline(update: PauseRequest) -> dict:
    with pipeline_control():
        if not update.paused:
            ensure_runners(import_root())
        set_paused(DEFAULT_QUEUE / PAUSED_FILE, update.paused)
        for marker in DEFAULT_QUEUE.glob(f"jobs/*/{RESUME_FILE}"):
            marker.unlink(missing_ok=True)
    return {"paused": update.paused}


@router.post("/{identifier}/pause", status_code=202)
def control_import(identifier: str, update: PauseRequest) -> dict:
    _, record = record_for(identifier)
    job_id = record.get("corpus_job") or ""
    if not ID_PATTERN.fullmatch(job_id):
        raise HTTPException(409, "This import is still being prepared.")
    job = DEFAULT_QUEUE / "jobs" / job_id
    if not (job / "corpus.json").is_file():
        raise HTTPException(409, "This import is still being prepared.")
    with pipeline_control():
        if all(stage == "done" for stage in stage_details(import_root(), record, DEFAULT_QUEUE).values()):
            raise HTTPException(409, "This import is complete.")
        if update.paused:
            set_paused(job / PAUSED_FILE, True)
            (job / RESUME_FILE).unlink(missing_ok=True)
        else:
            ensure_runners(import_root())
            if (DEFAULT_QUEUE / PAUSED_FILE).is_file():
                (job / RESUME_FILE).touch()
            set_paused(job / PAUSED_FILE, False)
    return {"paused": update.paused}


@asynccontextmanager
async def receive_file(request: Request, filename: str, inbox: Path, *, private=False):
    """Validate and stage a complete upload before either queue can see it."""
    try:
        name = clean_filename(filename)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if Path(name).suffix.casefold() not in FORMATS:
        raise HTTPException(415, "Choose plain text, Markdown, HTML, PDF, or a supported audio file.")
    try:
        announced = int(request.headers.get("content-length", "0"))
    except ValueError as exc:
        raise HTTPException(400, "Invalid upload length.") from exc
    if announced > MAX_UPLOAD:
        raise HTTPException(413, "Each upload can be up to 512 MiB.")
    inbox.mkdir(mode=0o700 if private else 0o777, parents=True, exist_ok=True)
    digest = sha256() if private else None
    with NamedTemporaryFile(dir=inbox, prefix=".", suffix=".part", delete=False) as file:
        temporary = Path(file.name)
        try:
            written = 0
            async for data in request.stream():
                written += len(data)
                if written > MAX_UPLOAD:
                    raise HTTPException(413, "Each upload can be up to 512 MiB.")
                if digest is not None:
                    digest.update(data)
                file.write(data)
            if not written:
                raise HTTPException(422, "The file is empty.")
            file.flush()
            yield temporary, name, digest.hexdigest() if digest else None
        except ClientDisconnect as exc:
            raise HTTPException(400, "The upload was interrupted.") from exc
        finally:
            temporary.unlink(missing_ok=True)


@router.post("", status_code=202)
async def upload(request: Request, filename: str) -> dict:
    inbox = import_root() / "inbox"
    async with receive_file(request, filename, inbox) as (temporary, name, _):
        destination = publish_upload(temporary, inbox, name)
        identifier = inbox_id(destination.name, temporary.stat().st_ino)
    return {"id": identifier, "name": destination.name, "state": "inbox"}


def download_source(url: str, *, allow_files: bool = False) -> tuple[WebPage, str]:
    try:
        page = fetch_page(url, allow_files=allow_files)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except FetchError as exc:
        raise HTTPException(502, str(exc)) from exc
    target = urlsplit(page.url)
    slug = unquote(target.path.rstrip("/").rsplit("/", 1)[-1]).strip(" .")
    extension = Path(slug).suffix
    if extension and FORMATS.get(extension.lower()) == FORMATS[page.suffix]:
        slug = slug.removesuffix(extension)
    return page, clean_filename(f"{slug or target.hostname}{page.suffix}")


@router.post("/url", status_code=202)
def import_url(update: WebImport) -> dict:
    page, name = download_source(update.url)
    root = import_root()
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root, prefix=".web-import-") as temporary:
        incoming = Path(temporary) / name
        incoming.write_bytes(page.content)
        with (root / "web-import.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            record = archive(root, incoming, fingerprint(incoming), source_url=page.url, encoding=page.encoding)
    if record is None:
        raise HTTPException(500, "Could not archive the downloaded page.")
    return {key: record[key] for key in ("id", "name", "state", "source_url")}


@router.post("/{identifier}/title")
def title(identifier: str, update: SourceTitle) -> dict:
    try:
        renamed = rename_source(import_root(), identifier, update.title)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not renamed:
        raise HTTPException(404, "Uploaded source not found.")
    return {"title": update.title.strip() or None}


@router.get("/{identifier}/source")
def original(identifier: str) -> FileResponse:
    _, record = record_for(identifier)
    filename = record.get("original")
    if not filename:
        raise HTTPException(404, "Archived file not found")
    path = import_root() / filename
    return source_response(path, path.name, record["kind"])


def source_response(path: Path, name: str, kind: str) -> FileResponse:
    if not path.is_file():
        raise HTTPException(404, "Archived file not found")
    if kind == "unsupported":
        raise HTTPException(415, "This file type is available in the archive.")
    if kind == "html":
        return FileResponse(path, media_type="application/octet-stream", filename=name,
                            headers={"X-Content-Type-Options": "nosniff"})
    mime = {"text": "text/plain", "pdf": "application/pdf"}.get(kind, _AUDIO_MIME.get(Path(name).suffix.lower()))
    return FileResponse(path, media_type=mime, filename=name, content_disposition_type="inline",
                        headers={"X-Content-Type-Options": "nosniff"})


@router.post("/{identifier}/retry", status_code=202)
def retry(identifier: str) -> dict:
    directory, _ = record_for(identifier)
    (directory / "retry").touch()
    return {"status": "retry_requested"}


@router.post("/{identifier}/publish", status_code=202)
def publish_saved_graph(identifier: str) -> dict:
    with pipeline_control():
        directory, record = record_for(identifier)
        job_id = record.get("corpus_job") or ""
        if not ID_PATTERN.fullmatch(job_id):
            raise HTTPException(409, "This import has no saved graph to publish.")
        request = directory / PUBLISH_REQUEST
        if not request.is_file():
            version = unpublished_partial(DEFAULT_QUEUE / "jobs" / job_id, record)
            if not version:
                raise HTTPException(409, "This import has no unpublished partial graph.")
            if not watcher_running(import_root() / "watch.lock"):
                ensure_runners(import_root())
            save_json(request, {"graph_version": version})
    return {"status": "publication_requested"}
