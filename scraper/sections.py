"""Document-scoped structure shared by importers before they split passages."""

from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path
import re
from uuid import NAMESPACE_URL, uuid5


SECTION_FIELDS = (
    "source_revision", "original_title", "section_id", "section_type", "section_label",
    "heading_path", "heading_occurrences", "section_occurrence", "boundary_evidence",
)
PASSAGE_FIELDS = (
    *SECTION_FIELDS, "passage_order", "line_start", "line_end",
    "inferred_heading", "section_model", "boundary_page", "boundary_paragraph", "boundary_offset",
)


def revision(path: Path) -> str:
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


class Structure:
    """Keep sibling occurrences and document-wide order independent of chunk size."""

    def __init__(self, document: dict, source_revision: str):
        document["source_revision"] = source_revision
        document.setdefault("original_title", document["title"])
        self.document = document
        self._stack = []
        self._counts = Counter()
        self.order = 0
        self.fields = {
            "source_revision": source_revision, "original_title": document["original_title"],
            "section_id": None, "section_type": "unknown", "section_label": None,
            "heading_path": [], "heading_occurrences": [], "section_occurrence": None,
            "boundary_evidence": "unknown",
        }

    def start(self, label: str, kind: str, evidence: str, level: int = 1):
        while self._stack and self._stack[-1][0] >= level:
            self._stack.pop()
        key = (tuple(self._stack), label)
        self._counts[key] += 1
        occurrence = self._counts[key]
        self._stack.append((level, label, occurrence))
        identity = json.dumps(["section", self.document["id"], self.document["source_revision"], self._stack],
                              ensure_ascii=False, separators=(",", ":"))
        self.fields.update(
            section_id=str(uuid5(NAMESPACE_URL, identity)), section_type=kind, section_label=label,
            heading_path=[entry[1] for entry in self._stack],
            heading_occurrences=[entry[2] for entry in self._stack],
            section_occurrence=occurrence, boundary_evidence=evidence,
        )

    def stamp(self, passage: dict) -> dict:
        self.order += 1
        passage.update(self.fields, passage_order=self.order)
        return passage


# Require a standalone numbered heading. References in ordinary prose such
# as "Chapter 2 teaches ..." must not end a section.
_NUMBERED = re.compile(
    r"(chapter|section|speech|discourse|address|part|book)\s+"
    r"(?:\d+[a-z]?|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)"
    r"(?:[.:]?|\s*(?:[.:]\s+|[-–—]\s*)\S.{0,150})", re.I,
)
_MARKDOWN = re.compile(r" {0,3}(#{1,6})[ \t]+(.+)")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")


def heading_kind(label: str) -> str:
    match = _NUMBERED.fullmatch(label)
    if not match:
        return "section"
    kind = match[1].lower()
    return "speech" if kind in {"address", "discourse"} else kind


def text_blocks(text: str, *, markdown=False, headings=None):
    """Yield (first line, optional heading, source lines) in reading order.

    Page-local outline and layout hints must match a line of actual text.
    The caller carries its Structure across pages, including headingless ones.
    """
    lines = text.splitlines()
    start, heading, fence = 0, None, None
    for index, line in enumerate(lines):
        label = " ".join(line.split())
        if not label:
            continue
        if markdown:
            if fence:
                if re.fullmatch(re.escape(fence[0]) + "{%d,}" % len(fence), label):
                    fence = None
                continue
            if marker := _FENCE.match(line):
                fence = marker[1]
                continue
        if headings and label in headings:
            level, evidence = headings[label]
        elif markdown and (match := _MARKDOWN.fullmatch(line)):
            level = len(match[1])
            label = re.sub(r"\s+#+$", "", match[2]).strip()
            evidence = f"markdown:h{level}"
        elif markdown and index + 1 < len(lines) and re.fullmatch(r" {0,3}(?:={3,}|-{3,})\s*", lines[index + 1]):
            level = 1 if lines[index + 1].strip().startswith("=") else 2
            evidence = f"markdown:setext-h{level}"
        elif _NUMBERED.fullmatch(label):
            level = {"part": 1, "book": 1, "section": 3}.get(heading_kind(label), 2)
            evidence = "numbered-heading"
        else:
            continue
        if index > start:
            yield start + 1, heading, lines[start:index]
        start, heading = index, (label, heading_kind(label), evidence, level)
    if start < len(lines):
        yield start + 1, heading, lines[start:]


def layout_headings(document, page):
    """Read Docling's explicit title/section labels without importing it in the web process."""
    result = {}
    for item, _ in document.iterate_items(page_no=page):
        label = getattr(item, "label", None)
        if label in {"title", "section_header"}:
            text = " ".join(item.text.split())
            level = 1 if label == "title" else 1 + (getattr(item, "level", None) or 1)
            result[text] = (level, "docling:" + str(label))
    return result
