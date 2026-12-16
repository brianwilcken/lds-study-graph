"""Resolve browser selections against the owner's saved text, never client-supplied evidence."""
from hashlib import sha256
import json
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from scraper.study_ui import audit, locations, retrieval


class Highlight(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["passage", "context", "commentary", "finding", "evidence", "pin"]
    start: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=12000)
    passage_id: str | None = Field(default=None, min_length=1)
    edge_id: str | None = Field(default=None, min_length=1)
    chunk_id: str | None = Field(default=None, min_length=1)
    window: int = Field(default=0, ge=0, le=10)
    index: int | None = Field(default=None, ge=0)
    synthesis_id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    pin_id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    historical: bool = False

    @model_validator(mode="after")
    def validate_target(self):
        if (not self.text.strip() or
                (self.kind in ("passage", "context")) != bool(self.passage_id) or
                (self.kind == "context") != bool(self.chunk_id) or
                (self.kind == "pin") != bool(self.pin_id) or
                (self.kind in ("finding", "evidence")) != bool(self.synthesis_id) or
                (self.kind in ("commentary", "finding", "evidence")) != (self.index is not None) or
                (self.edge_id and not self.passage_id)):
            raise ValueError("Choose text in one passage or commentary paragraph.")
        return self

    def check(self, text):
        if text[self.start:self.start + len(self.text)] != self.text:
            raise HTTPException(409, "The displayed text has changed. Select it again.")


class Origin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(pattern="^[a-f0-9]{32}$")
    branch_id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    revision_id: str = Field(pattern="^[a-f0-9]{32}$")
    highlight: Highlight


def _context(result, settings, user, h, anchor, source):
    hit = locations.resolve(result, user, h.passage_id, h.edge_id, window=h.window,
                            include_payload=True)
    if h.chunk_id == hit["source"]["chunk_id"]:
        return anchor, hit["source"] | _grant(source), hit["text"], 0
    for side in ("before", "after"):
        for piece in hit[side]:
            if piece["chunk_id"] == h.chunk_id:
                row = piece["_payload"]
                # The context reader trims overlap at the edge nearest the anchor.
                offset = len(row["text"]) - len(piece["text"]) if side == "after" else 0
                if row["text"][offset:offset + len(piece["text"])] != piece["text"]:
                    raise locations._unavailable()
                doc_id = row.get("document_id")
                docs = settings.get("graph_documents", {}) | settings.get("documents", {})
                title = docs.get(doc_id, {}).get("title") or settings.get("import_titles", {}).get(
                    "imported:" + str(doc_id), row.get("title") or anchor["title"])
                p = retrieval._passage(row["chunk_id"], row, "delve", {doc_id: title})
                return p, p["source"] | _grant(source), piece["text"], offset
    raise locations._unavailable()


def _grant(source):
    return {"acquisition": source["acquisition"]} if "acquisition" in source else {}


def synthesis(db, state, h):
    row = db.execute("""SELECT inputs,output FROM research_syntheses WHERE session_id=? AND version_id=?
                        AND status IN ('complete','partial')""", (state["session_id"], h.synthesis_id)).fetchone()
    if not row:
        raise HTTPException(404, "Saved synthesis not found.")
    return json.loads(row["inputs"]), json.loads(row["output"])


def _synthesis(db, state, h):
    inputs, output = synthesis(db, state, h)
    evidence = inputs["evidence"]
    if h.kind == "evidence":
        return evidence[h.index]["passage"], []
    finding = output["findings"][h.index]
    h.check(finding["text"])
    by_number = {r["number"]: r["passage"] for r in evidence}
    return None, [by_number[n] for n in finding["citations"] if n in by_number]


def resolve(db, state, user, h):
    """Return the precise source passage or a non-evidentiary claim with its citation leads."""
    result = state["result"]
    try:
        if h.pin_id:
            row = db.execute("SELECT passage FROM research_pins WHERE session_id=? AND pin_id=?",
                             (state["session_id"], h.pin_id)).fetchone()
            if not row:
                raise HTTPException(404, "Pin no longer available.")
            passage = json.loads(row["passage"])
            result = {"passages": [passage]}
            pid = passage["id"]
        elif h.synthesis_id:
            passage, leads = _synthesis(db, state, h)
            if not passage:
                return None, leads
            result = {"passages": [passage]}
            pid = passage["id"]
        elif h.kind == "commentary":
            para = ((state.get("commentary") or {}).get("paragraphs") or [])[h.index]
            h.check(para["text"])
            by_id = {p["id"]: p for p in result["passages"]}
            return None, [by_id.get(pid, {"id": pid, "title": "Unresolved citation"})
                          for pid in para["citations"]]
        else:
            pid = h.passage_id
            if not h.edge_id and not any(p["id"] == pid for p in result["passages"]):
                # An inspected exclusion may still be outside the saved evidence set.
                from scraper.study_ui import review
                if cached := review.cached(db, state, pid):
                    result = {"passages": [cached]}
    except IndexError:
        raise HTTPException(409, "Reopen the saved text and select it again.") from None
    passage, source, text = locations.selection(result, user, pid, h.edge_id)
    offset = 0
    if h.kind == "context":
        passage, source, text, offset = _context(result, state["settings"], user, h, passage, source)
    h.check(text)
    base = source.get("start", 0)
    if (type(base) is not int or base < 0 or
            (not h.chunk_id and source.get("end", base + len(text)) != base + len(text))):
        raise locations._unavailable()
    start = base + offset + h.start
    source = source | {"start": start, "end": start + len(h.text),
                       "text_sha256": sha256(h.text.encode()).hexdigest()}
    pid = "selection-" + audit.version([passage["collection"], source])
    return passage | {"id": pid, "source": source, "quote": h.text, "origin": "delve"}, []


def origin(db, user, data):
    from scraper.study_ui import review
    state = review.load(db, data.session_id, data.branch_id, user, data.revision_id, displayed=True)
    passage, leads = resolve(db, state, user, data.highlight)
    return {"session_id": data.session_id, "branch_id": data.branch_id,
            "revision_id": data.revision_id, "kind": data.highlight.kind,
            "title": passage["title"] if passage else state["question"],
            "citations": [p["id"] for p in leads],
            "highlight": data.highlight.model_dump(exclude_defaults=True)}
