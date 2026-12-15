"""Publish edition mappings locally. Only a current authorized read can supply new text."""
import argparse
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from scraper.study_ui import audit, auth, branches, document_access, evidence_review, locations, retrieval


class Span(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    chunk_id: str = Field(min_length=1)
    document_id: str | None = None
    start: int | None = Field(None, ge=0)
    end: int | None = Field(None, gt=0)
    text_sha256: str | None = Field(None, pattern="^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_offsets(self):
        if (self.start is None) != (self.end is None) or self.end is not None and self.start >= self.end:
            raise ValueError("Specify an exact start and end together.")
        return self


class Mapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    collection: str
    old_revision: str = Field(min_length=1)
    old: Span
    new_revision: str = Field(min_length=1)
    edition: str = Field(min_length=1)
    replacements: list[Span] = Field(max_length=100)

    @model_validator(mode="after")
    def validate_scope(self):
        if self.collection == "personal":
            if not self.old.document_id or not self.replacements or any(not s.document_id for s in self.replacements):
                raise ValueError("Personal mappings require both document IDs.")
        elif self.collection not in retrieval.COLLECTIONS:
            raise ValueError("Unknown collection.")
        if self.new_revision == self.old_revision:
            raise ValueError("Specify a different source revision.")
        return self


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS source_corrections(
        id TEXT PRIMARY KEY, collection TEXT, revision TEXT, chunk TEXT, mapping TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS corrections_by_chunk ON source_corrections(collection,revision,chunk)")


def publish(db, mapping):
    data = mapping.model_dump()
    key = audit.version(data)
    db.execute("INSERT OR IGNORE INTO source_corrections VALUES(?,?,?,?,?)",
               (key, mapping.collection, mapping.old_revision, mapping.old.chunk_id, json.dumps(data)))
    return key


def entitled(db, user, mapping):
    if mapping.collection == "personal":
        return all((rows := document_access.readable(db, user["username"], span.document_id))
                   and rows[0]["sha256"] == mapping.new_revision for span in mapping.replacements)
    return mapping.collection != "imported" or user["role"] == "elevated"


def notices(db, state, user):
    for pid, passage in evidence_review.index(state).items():
        src = passage["source"]
        rows = db.execute("""SELECT * FROM source_corrections WHERE collection=? AND revision=? AND chunk=?""",
                          (passage["collection"], src.get("source_revision"), src.get("chunk_id")))
        for row in rows:
            mapping = Mapping.model_validate_json(row["mapping"])
            old = mapping.old
            if old.document_id and old.document_id != src.get("document_id"):
                continue
            if not entitled(db, user, mapping):
                continue
            try:
                locations.selection(state["result"], user, pid)
            except HTTPException:
                continue
            identifier = audit.version([row["id"], pid])
            if identifier in state.get("corrections", {}):
                continue
            start = src.get("start", 0)
            exact = (old.start == start and old.end == start + len(passage["quote"]) or
                     old.start is None and (old.text_sha256 or passage["origin"] in ("search", "semantic")))
            if old.text_sha256 and old.text_sha256 != src["text_sha256"]:
                exact = False
            yield {"id": identifier, "passage_id": pid, "edition": mapping.edition,
                   "new_revision": mapping.new_revision, "resolved": bool(mapping.replacements and exact)}, mapping


def resolve(db, state, user, identifier, read=True):
    for notice, mapping in notices(db, state, user):
        if notice["id"] == identifier:
            break
    else:
        raise locations._unavailable()
    result = {"notice": notice, "old": evidence_review.index(state)[notice["passage_id"]], "new": []}
    if not read or not notice["resolved"]:
        return result
    for i, span in enumerate(mapping.replacements):
        talk = mapping.collection == "general-conference"
        point = str(uuid5(NAMESPACE_URL, f"general-conference:{span.chunk_id}")) if talk else span.chunk_id
        row = locations._point(point)
        if (row.get("collection") != mapping.collection or row.get("chunk_id") != span.chunk_id
                or row.get("source_revision") != mapping.new_revision
                or span.document_id and row.get("document_id") != span.document_id):
            raise locations._unavailable()
        base = row.get("start") if talk else 0
        if type(base) is not int:
            raise locations._unavailable()
        start = span.start if span.start is not None else base
        end = span.end if span.end is not None else base + len(row["text"])
        if not base <= start < end <= base + len(row["text"]):
            raise locations._unavailable()
        payload = row | {"text": row["text"][start-base:end-base], "start": start, "end": end}
        acquisition, titles = None, {}
        if mapping.collection == "personal":
            if not entitled(db, user, mapping):
                raise locations._unavailable()
            doc = document_access.readable(db, user["username"], span.document_id)[0]
            titles[span.document_id] = doc["title"]
            if doc["grant_id"]:
                acquisition = {"owner": doc["shared_by"], "grant_id": doc["grant_id"], "granted_at": doc["granted_at"],
                               "recipient": user["username"], "acquired_at": audit.now(), "revision_id": state["revision_id"]}
        p = retrieval._passage(f"edition-{identifier}-{i}", payload, "graph", titles)
        if span.text_sha256 and span.text_sha256 != p["source"]["text_sha256"]:
            raise locations._unavailable()
        if acquisition:
            p["source"]["acquisition"] = acquisition
        locations.selection({"passages": [p]}, user, p["id"])
        result["new"].append(p)
    result["fingerprint"] = audit.version([p["source"]["text_sha256"] for p in result["new"]])
    return result


def apply(state, user, comparison, accept):
    old, new, notice = comparison["old"], comparison["new"], comparison["notice"]
    pid = old["id"]
    decision = notice | {"accepted": accept, "from": audit.reference(old), "to": [audit.reference(p) for p in new]}
    state.setdefault("corrections", {})[notice["id"]] = decision
    if not accept:
        return decision
    if not new:
        raise HTTPException(409, "The correction has no verified match.")
    state["result"]["passages"].extend(new)
    for p in new:
        if p["collection"] == "personal":
            src = p["source"]
            doc = {"title": p["title"], "revision": src["source_revision"]}
            if grant := src.get("acquisition"):
                doc["grant"] = {k: grant[k] for k in ("grant_id", "owner", "granted_at")}
            state["settings"].setdefault("documents", {})[src["document_id"]] = doc
    include = pid in state["included"]
    state["manual"][pid] = False
    if include:
        pos = state["included"].index(pid)
        state["included"][pos:pos+1] = [p["id"] for p in new]
    for p in new:
        state["manual"][p["id"]] = include
    search = state.get("search", {})
    if search.get("seed_id") == pid:
        search.setdefault("query_seed", pid)
        search["seed_id"] = new[0]["id"]
        state["start"] = branches._excerpt(state["result"], user, new[0]["id"], None)
        search["retained_context"] = {}
    # An old relationship cannot be asserted against a new transcription
    # until the researcher re-explores it.
    evidence_review.graph(state)
    return decision


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    with auth.connection() as db:
        initialize(db)
        for item in json.loads(args.manifest.read_text()):
            print(publish(db, Mapping.model_validate(item)))
