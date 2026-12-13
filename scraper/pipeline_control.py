"""Cooperative pause markers shared by queue runners and stage processes."""

from pathlib import Path


PAUSED_FILE = "paused"
PAUSED_EXIT = 75


class JobPaused(Exception):
    """The stage stopped after saving the results it had already accepted."""


def pause_requested(paths: tuple[Path, ...]) -> bool:
    return any(path.is_file() for path in paths)


def set_paused(marker: Path, paused: bool) -> None:
    if paused:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
    else:
        marker.unlink(missing_ok=True)
