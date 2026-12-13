"""Cooperative pause markers shared by queue runners and stage processes."""

from dataclasses import dataclass
from pathlib import Path


PAUSED_FILE = "paused"
RESUME_FILE = "resume-while-paused"
PAUSED_EXIT = 75


class JobPaused(Exception):
    """The stage stopped after saving the results it had already accepted."""


@dataclass(frozen=True)
class PauseFiles:
    files: tuple[Path, ...] = ()
    intake_job: Path | None = None


def paused_by_queue(job: Path) -> bool:
    return (job.parent.parent / PAUSED_FILE).is_file() and not (job / RESUME_FILE).is_file()


def job_paused(job: Path) -> bool:
    return (job / PAUSED_FILE).is_file() or paused_by_queue(job)


def pause_requested(paths: tuple[Path, ...] | PauseFiles) -> bool:
    if isinstance(paths, PauseFiles):
        if paths.intake_job is not None and job_paused(paths.intake_job):
            return True
        paths = paths.files
    return any(path.is_file() for path in paths)


def set_paused(marker: Path, paused: bool) -> None:
    if paused:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
    else:
        marker.unlink(missing_ok=True)
