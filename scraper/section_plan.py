"""Map reliable boundaries onto immutable pre-section snapshots, without running inference."""

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from hashlib import sha256
from itertools import groupby
import json
import re
from uuid import NAMESPACE_URL, uuid5

from scraper.build_corpus import structured_prose
from scraper.index_qdrant import _conference_passages
from scraper.sections import PASSAGE_FIELDS, Structure, revision


@dataclass
class Target:
    point: str
    payload: dict
    metadata: dict
    children: list[dict] = field(default_factory=list)
    talk_passages: list[str] | None = None
    graph_deferred: bool = False

    @property
    def owner(self):
        return self.payload.get("talk_id") or self.payload["document_id"]


def talks(path):
    groups = defaultdict(list)
    for point, payload in _conference_passages(path):
        groups[payload["talk_id"]].append((point, payload))
    for group in groups.values():
        ids = [p["chunk_id"] for _, p in group]
        for point, payload in group:
            yield Target(point, payload, _fields(payload), talk_passages=ids)


def _fields(row):
    return {k: row[k] for k in PASSAGE_FIELDS if row.get(k) is not None}


def _compact(text):
    return "".join(text.split())


def _align(old, fresh):
    """Map section changes by character position, never by a possibly repeated quote.

    Rewrapping a book can add whitespace at a hyphen. Match all non-space
    characters in order and slice the original, including its punctuation.
    """
    if "".join(_compact(r["text"]) for r in old) != "".join(_compact(r["text"]) for r in fresh):
        raise ValueError(f"Different source wording for {old[0]['document_id']}")
    changes = {}
    previous = object()
    offset = 0
    for row in fresh:
        key = row.get("section_id")
        if key != previous:
            changes[offset] = _fields(row)
            previous = key
        offset += len(_compact(row["text"]))
    boundaries = list(changes)
    offset = 0
    current = {}
    order = 0
    for row in old:
        text = row["text"]
        limit = offset + len(_compact(text))
        cuts = {0: changes.get(offset, current)}
        crossings = boundaries[bisect_left(boundaries, offset + 1):bisect_left(boundaries, limit)]
        if crossings:
            positions = [m.start() for m in re.finditer(r"\S", text)]
            for boundary in crossings:
                cuts[positions[boundary - offset]] = changes[boundary]
        offset = limit
        starts = sorted(cuts)
        pieces = []
        for start, stop in zip(starts, starts[1:] + [len(text)]):
            order += 1
            current = cuts[start]
            metadata = current | {"passage_order": order}
            # An original line range is meaningful only for the exact same window.
            for key in ("line_start", "line_end"):
                metadata.pop(key, None)
            if len(starts) > 1:
                end = len(text[:stop].rstrip())
                identifier = str(uuid5(NAMESPACE_URL, f'{row["id"]}:{metadata["source_revision"]}:{start}:{end}'))
                pieces.append(dict(id=identifier, start=start, end=end, text=text[start:end], metadata=metadata))
        yield row, metadata if not pieces else {"source_revision": current["source_revision"],
                                               "original_title": current["original_title"],
                                               "section_archived": True}, pieces


def _legacy(document, rows, revision_id):
    structure = Structure(document.copy(), revision_id)
    previous = None
    for row in rows:
        key = None
        if row.get("discourse") is not None:
            key = row["discourse"]
            label, kind = row["reference"], "speech"
        elif row.get("chapter") is not None:
            key = row["chapter"]
            kind = "section" if row["collection"] == "doctrine-and-covenants" else "chapter"
            label = re.split(r":\d| heading$| note$", row["reference"])[0]
        elif document["kind"] == "speech" and document["collection"] == "byu-speeches-mcconkie":
            key, label, kind = document["id"], document["title"], "speech"
        elif document["collection"] == "mormon-doctrine-1966" or ", section " in row["reference"]:
            key = row["reference"]
            kind = "entry" if document["collection"] == "mormon-doctrine-1966" else "section"
            label = key.split(", section ")[-1].removeprefix("Mormon Doctrine (1966), ")
        if key is not None and (key != previous or (kind == "entry" and row.get("part") == 1)):
            structure.start(label, kind, "legacy:reference")
        previous = key
        yield structure.stamp(row.copy())


def _page_rows(document, pages, revision_id):
    structure = Structure(document.copy(), revision_id)
    for number in sorted(pages, key=int):
        page = pages[number]
        if isinstance(page, str):
            page = {"text": page}
        yield from structured_prose(structure, str(number), "", page["text"], headings=page.get("headings"))


def _replay(document, rows, directory, record, revision_id, scans):
    if directory and (directory / "pages.json").exists():
        pages = json.loads((directory / "pages.json").read_text())
        native = pages["native"]
        for number in pages["vision"]:
            path = directory / "vision" / f"{number:06}.json"
            if not path.exists():
                return
            native[str(number)] = json.loads(path.read_text())
        return list(_page_rows(document, native, revision_id))
    if record.get("conversion") == "text":
        from scraper.import_media import _read_text
        from scraper.import_store import import_root

        path = import_root() / record["original"]
        if path.is_file() and revision(path) == revision_id:
            return list(structured_prose(Structure(document.copy(), revision_id), "", "",
                                         _read_text(path, record.get("encoding")),
                                         markdown=record["name"].lower().endswith((".md", ".markdown"))))
    if scans and document.get("scan_sha1"):
        # Only accept standalone layout titles that still match the archived page.
        structure = Structure(document.copy(), revision_id)
        output = []
        for page, group in groupby(rows, key=lambda r: r["page_start"]):
            text = " ".join(r["text"] for r in group)
            starts = {}
            for title, level in scans.get((revision_id, page), []):
                if title and text.count(title) == 1:
                    pos = text.index(title)
                    end = pos + len(title)
                    if (not pos or text[pos-1].isspace()) and (end == len(text) or text[end].isspace()):
                        starts[pos] = (title, level)
            last = 0
            for pos in sorted(starts):
                if text[last:pos].strip():
                    output.append(structure.stamp({"text": text[last:pos]}))
                title, level = starts[pos]
                structure.start(title, "section", "docling:section_header", level)
                last = pos
            output.append(structure.stamp({"text": text[last:]}))
        return output


def scan_headings(directory):
    result = defaultdict(list)
    for path in directory.glob("*.provenance.json"):
        data = json.loads(path.read_text())
        source = path.with_name(path.name.removesuffix(".provenance.json") + ".json")
        if not source.is_file():
            continue
        for item in json.loads(source.read_text()).get("texts", []):
            if item["label"] in ("title", "section_header") and item.get("prov"):
                key = (data["sha1"], item["prov"][0]["page_no"])
                result[key].append((" ".join(item["text"].split()), item.get("level") or 1))
    return result


def grouped(corpus):
    rows = defaultdict(list)
    for row in corpus["chunks"]:
        rows[row["document_id"]].append(row)
    return {doc["id"]: (doc, rows[doc["id"]]) for doc in corpus["documents"] if rows[doc["id"]]}


def targets(corpus, *, structured=None, directory=None, record=None, scans=None, collections=(),
            explicit=False):
    record = record or {}
    for identifier, (document, rows) in grouped(corpus).items():
        if collections and document["collection"] not in collections:
            continue
        rev = document.get("source_revision") or document.get("scan_sha1") or record.get("sha256")
        if not rev:
            rev = sha256(json.dumps([[r["id"], r["text"]] for r in rows], ensure_ascii=False).encode()).hexdigest()
        complete = all(r.get("source_revision") and r.get("passage_order") for r in rows)
        if complete and not explicit:
            plan = ((row, _fields(row), []) for row in rows)
        elif structured and identifier in structured:
            new_doc, fresh = structured[identifier]
            if new_doc["collection"] != document["collection"] or (
                    document.get("source_revision") and document["source_revision"] != new_doc["source_revision"]):
                raise ValueError("Cannot map across source revisions")
            if any(r.get("source_revision") != new_doc["source_revision"] for r in fresh):
                raise ValueError("Mismatched structured revision")
            if explicit:
                # A supplied replacement must also preserve word boundaries.
                def words(chunks):
                    return [word for r in chunks for word in r["text"].split()]

                if words(rows) != words(fresh):
                    raise ValueError(f"Different source wording for {identifier}")
            plan = _align(rows, fresh)
        else:
            fresh = _replay(document, rows, directory, record, rev, scans)
            plan = _align(rows, fresh) if fresh else (
                (row, _fields(row), []) for row in _legacy(document, rows, rev))
        for row, fields, pieces in plan:
            payload = {k: v for k, v in row.items() if k != "id" and v is not None}
            payload.update(chunk_id=row["id"], title=document["title"])
            yield Target(row["id"], payload, fields, pieces)
