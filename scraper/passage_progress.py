"""Publish durable passage counts for the import queue."""

from pathlib import Path
from tempfile import NamedTemporaryFile


def save_count(path: Path, completed: int) -> None:
    with NamedTemporaryFile(mode="w", dir=path.parent, prefix=".", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(f"{completed}\n")
            file.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def read_count(path: Path) -> int | None:
    try:
        return int(path.read_text())
    except (OSError, ValueError):
        return None
