"""Data classes for conference talks."""

from dataclasses import dataclass, field


@dataclass
class Talk:
    """A single General Conference talk."""

    title: str
    author: str
    session: str  # e.g. "Saturday Morning Session"
    conference: str  # e.g. "2026/04"
    url: str
    body: str = field(default="")

    @property
    def slug(self) -> str:
        """URL slug portion, e.g. '11oaks'."""
        return self.url.rstrip("/").rsplit("/", 1)[-1]


@dataclass
class Conference:
    """A General Conference (e.g. April 2026) with its sessions and talks."""

    conference: str  # e.g. "2026/04"
    talks: list[Talk] = field(default_factory=list)