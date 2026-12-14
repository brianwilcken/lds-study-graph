"""Private source registry shared by the workspace and the Docling import controller."""

from contextlib import closing, contextmanager
import fcntl
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3


def database_path() -> Path:
    default = Path(__file__).resolve().parents[1] / "data/study-auth.sqlite3"
    return Path(os.getenv("LDS_STUDY_AUTH_DB", default)).expanduser()


def root(database: Path | None = None) -> Path:
    db = (database or database_path()).resolve()
    return db.with_name(db.name + ".library")


@contextmanager
def lease(directory: Path, *, exclusive=False):
    """Hold the document directory through a write, including child processes.

    An exclusive lease for deletion never waits on a busy worker. Missing
    directories are normal for a stale queue selection or a cleanup retry.
    """
    try:
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        yield None
        return
    try:
        mode = fcntl.LOCK_EX | fcntl.LOCK_NB if exclusive else fcntl.LOCK_SH
        fcntl.flock(fd, mode)
        yield fd
    finally:
        os.close(fd)


def processing_state(directory: Path) -> dict:
    try:
        return json.loads((directory / "state.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        # New submissions and pre-controller library entries start at inspection.
        return {"state": "received"}


def attached(database: Path, directory: Path, revision: str) -> bool:
    """Recheck the registry immediately before publishing a prepared graph."""
    if directory.parent != root(database):
        return False
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return bool(db.execute("""SELECT 1 FROM library_documents
                                  WHERE id=? AND sha256=? AND owner IS NOT NULL""",
                               (directory.name, revision)).fetchone())


def records(database: Path):
    """Read committed submissions. The web process alone manages ownership and titles."""
    storage = root(database)
    if not storage.is_dir() or not database.is_file():
        return
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        columns = {row["name"] for row in db.execute("PRAGMA table_info(library_documents)")}
        if not columns or "state" in columns:
            # Wait until the workspace has migrated the former local queue.
            return
        rows = db.execute("""
            SELECT id, name, kind, sha256, created_at, source_url, encoding, owner IS NULL AS detached
            FROM library_documents
        """).fetchall()
    for row in rows:
        directory = storage / row["id"]
        record = processing_state(directory)
        record.pop("corpus_job", None)
        # Never trust a checkpoint to select the source, owner, or publication scope.
        record.update(dict(row), personal=True, original=str(directory / "original"),
                      created=datetime.fromisoformat(row["created_at"]).timestamp())
        yield directory, record
