"""Files and status records shared by the drop folder, controller, and UI."""

from __future__ import annotations

from contextlib import closing, contextmanager
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from tempfile import NamedTemporaryFile
from time import time
from uuid import uuid4

from scraper.corpus_queue import DEFAULT_QUEUE, STAGES, graph_export, graph_export_version, jobs_in_order, stage_progress, stage_status
from scraper.pipeline_control import PAUSED_FILE, job_paused, paused_by_queue
from scripts.cluster_hosts import WORKERS

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = ROOT / "data/retrieval/imports"
MAX_UPLOAD = 512 * 1024 * 1024
MAX_TITLE = 200
PUBLISH_REQUEST = "publish.json"
FORMATS = {
    **dict.fromkeys((".txt", ".md", ".markdown"), "text"),
    **dict.fromkeys((".html", ".htm"), "html"),
    ".pdf": "pdf",
    **dict.fromkeys((".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus"), "audio"),
}
ID_PATTERN = re.compile(r"[0-9a-f]{64}")
_HOST_REFERENCE = re.compile("|".join(re.escape(value) for host in WORKERS for value in host), re.IGNORECASE)


def public_message(message: str, fallback: str) -> str:
    """Keep machine diagnostics in local state, including for preexisting imports."""
    return fallback if message and _HOST_REFERENCE.search(message) else message


def import_root() -> Path:
    return Path(os.getenv("LDS_IMPORT_ROOT", DEFAULT_ROOT)).resolve()


def clean_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    if not name or name in {".", ".."}:
        raise ValueError("Choose a file with a name")
    p = Path(name)
    # Keep the extension and leave enough room for a collision suffix.
    while len(name.encode()) > 200:
        name = p.stem[:len(p.stem) - 1] + p.suffix
        if name == str(p):
            raise ValueError("Filename is too long")
        p = Path(name)
    return name


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".", delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(data, file, ensure_ascii=False)
            file.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def records(root: Path):
    for path in (root / "records").glob("*/state.json"):
        yield path.parent, json.loads(path.read_text(encoding="utf-8"))


def register_prepared_jobs(root: Path, queue: Path) -> list[Path]:
    """Give prepared corpus submissions status and Neo4j publication."""
    registered = {record.get("corpus_job") for _, record in records(root)}
    added = []
    for job in jobs_in_order(queue):
        if job.name in registered:
            continue
        corpus_path = job / "corpus.json"
        corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
        documents = corpus["documents"]
        title = documents[0]["title"]
        if all(document["collection"] == "historical-conference-reports" for document in documents):
            title = "Historical Conference Reports"
        elif len(documents) > 1:
            title += f" and {len(documents) - 1} more"
        directory = root / "records" / job.name
        save_json(directory / "state.json", {
            "id": job.name, "name": title, "kind": "Prepared corpus", "state": "queued",
            "corpus_job": job.name, "passages": len(corpus["chunks"]),
            "created": corpus_path.stat().st_mtime, "updated": time(),
        })
        added.append(directory)
    return added


def fingerprint(path: Path) -> tuple[int, int, int] | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISREG(info.st_mode):
        return info.st_ino, info.st_size, info.st_mtime_ns
    return None


def inbox_paths(root: Path):
    return (path for path in (root / "inbox").glob("*")
            if not path.name.startswith(".") and path.suffix.casefold() not in {".part", ".tmp", ".crdownload"}
            and fingerprint(path) is not None)


def inbox_id(name: str, inode: int) -> str:
    return sha256(f"inbox:{inode}:{name}".encode()).hexdigest()


@contextmanager
def _title_database(root: Path):
    with closing(sqlite3.connect(root / "titles.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS titles (id TEXT PRIMARY KEY, title TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS archived (inbox_id TEXT PRIMARY KEY, record_id TEXT NOT NULL)")
        db.execute("BEGIN IMMEDIATE")
        yield db


def source_titles(root: Path) -> dict[str, str]:
    path = root / "titles.sqlite3"
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='titles'").fetchone():
            return {}
        return dict(db.execute("SELECT id, title FROM titles"))


def clean_title(title: str) -> str:
    title = title.strip()
    if len(title) > MAX_TITLE or any(ord(char) < 32 for char in title):
        raise ValueError(f"Enter a title of up to {MAX_TITLE} characters on one line.")
    return title


def rename_source(root: Path, identifier: str, title: str) -> bool:
    title = clean_title(title)
    if not root.is_dir() or not ID_PATTERN.fullmatch(identifier):
        return False
    with _title_database(root) as db:
        alias = db.execute("SELECT record_id FROM archived WHERE inbox_id = ?", (identifier,)).fetchone()
        if alias:
            identifier, = alias
        else:
            state = root / "records" / identifier / "state.json"
            if state.is_file():
                if not json.loads(state.read_text(encoding="utf-8")).get("original"):
                    return False
            elif not any(inbox_id(path.name, info[0]) == identifier
                         for path in inbox_paths(root) if (info := fingerprint(path))):
                return False
        if title:
            db.execute("INSERT INTO titles VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET title=excluded.title",
                       (identifier, title))
        else:
            db.execute("DELETE FROM titles WHERE id = ?", (identifier,))
    return True


def _archive_title(root: Path, pending: str, identifier: str) -> None:
    with _title_database(root) as db:
        db.execute("INSERT INTO archived VALUES (?, ?) ON CONFLICT(inbox_id) DO UPDATE SET record_id=excluded.record_id",
                   (pending, identifier))
        db.execute(
            "INSERT INTO titles SELECT ?, title FROM titles WHERE id = ? "
            "ON CONFLICT(id) DO UPDATE SET title=excluded.title",
            (identifier, pending),
        )
        db.execute("DELETE FROM titles WHERE id = ?", (pending,))


def publish_upload(temporary: Path, inbox: Path, name: str) -> Path:
    target = inbox / name
    while True:
        try:
            os.link(temporary, target)
            return target
        except FileExistsError:
            target = inbox / f"{Path(name).stem}-{uuid4().hex[:8]}{Path(name).suffix}"


def archive(root: Path, incoming: Path, expected: tuple[int, int, int], *,
            source_url: str | None = None, encoding: str | None = None) -> dict | None:
    """Record an intake before moving it so a restart can complete the move."""
    if fingerprint(incoming) != expected:
        return None
    kind = FORMATS.get(incoming.suffix.casefold(), "unsupported")
    descriptor = os.open(incoming, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as file:
        info = os.fstat(file.fileno())
        if (info.st_ino, info.st_size, info.st_mtime_ns) != expected or not stat.S_ISREG(info.st_mode):
            return None
        digest = file_digest(file, "sha256").hexdigest()
    if fingerprint(incoming) != expected:
        return None
    identity = sha256((f"{kind}:{source_url}:{digest}" if source_url else f"{kind}:{digest}").encode()).hexdigest()
    pending = inbox_id(incoming.name, expected[0])
    state = root / "records" / identity / "state.json"
    if state.exists():
        record = json.loads(state.read_text(encoding="utf-8"))
        destination = root / record["original"]
        if destination.exists():
            duplicate = root / "duplicates" / kind / identity / uuid4().hex / clean_filename(incoming.name)
            duplicate.parent.mkdir(parents=True, exist_ok=True)
            _archive_title(root, pending, identity)
            incoming.rename(duplicate)
            return record
    else:
        destination = root / "originals" / kind / identity / clean_filename(incoming.name)
        record = {"id": identity, "name": incoming.name, "kind": kind, "sha256": digest,
                  "created": time(), "original": destination.relative_to(root).as_posix(),
                  "state": "received", "updated": time()}
        if source_url:
            record.update(source_url=source_url, encoding=encoding)
        save_json(state, record)
    destination.parent.mkdir(parents=True, exist_ok=True)
    _archive_title(root, pending, identity)
    incoming.rename(destination)
    return record


def stage_details(root: Path, record: dict, queue: Path = DEFAULT_QUEUE) -> dict[str, str]:
    stages = dict.fromkeys(STAGES, "pending")
    if job_id := record.get("corpus_job"):
        job = queue / "jobs" / job_id
        for stage in STAGES:
            stages[stage] = stage_status(job, stage)
    neo4j = record.get("neo4j", "pending")
    paused = job_paused(job) if job_id else (queue / PAUSED_FILE).is_file()
    if neo4j == "pending" and paused:
        neo4j = "paused"
    return {**stages, "neo4j": neo4j}


def unpublished_partial(job: Path, record: dict) -> str | None:
    if stage_status(job, "graph") != "partial":
        return None
    try:
        version = graph_export_version(graph_export(job.name))
    except FileNotFoundError:
        return None
    return version if version != record.get("neo4j_graph_version") else None


def public_status(root: Path, queue: Path = DEFAULT_QUEUE) -> list[dict]:
    active = []
    titles = source_titles(root)
    for directory, record in records(root):
        stages = stage_details(root, record, queue)
        counts = {}
        job_id = record.get("corpus_job")
        job = queue / "jobs" / job_id if job_id else None
        if job is not None and record.get("passages"):
            counts = {stage: stage_progress(job, stage, record["passages"], stages[stage]) for stage in STAGES}
        ready_to_publish = job is not None and bool(unpublished_partial(job, record))
        if (directory / PUBLISH_REQUEST).is_file() and stages["neo4j"] != "running":
            stages["neo4j"] = "publish_queued"
        elif ready_to_publish and stages["neo4j"] in {"pending", "paused"}:
            stages["neo4j"] = "manual"
        resumable = bool(job_id and record["state"] != "complete" and any(state != "done" for state in stages.values()))
        if record.get("error"):
            record["error"] = public_message(record["error"], "Processing issue. See the import logs for details.")
        if record.get("progress"):
            record["progress"] = public_message(record["progress"], "Preparing the document…")
        active.append({key: record[key] for key in (
            "id", "name", "kind", "created", "state", "updated", "error", "progress", "passages",
            "html_review", "source_url",
        ) if key in record} | {"title": titles.get(record["id"]), "stages": stages,
                              "completed_passages": counts, "has_original": "original" in record,
                              "can_pause": resumable,
                              "can_publish": ready_to_publish and stages["neo4j"] not in {"publish_queued", "running"},
                              "paused": job is not None and (job / PAUSED_FILE).is_file(),
                              "paused_by_queue": job is not None and paused_by_queue(job)})
    for path in inbox_paths(root):
        try:
            info = path.stat()
        except FileNotFoundError:
            continue
        identifier = inbox_id(path.name, info.st_ino)
        active.append({"id": identifier, "name": path.name, "title": titles.get(identifier),
                       "kind": FORMATS.get(path.suffix.lower(), "unsupported"),
                       "created": info.st_mtime, "state": "inbox", "stages": {}})
    return sorted(active, key=lambda row: row["created"], reverse=True)
