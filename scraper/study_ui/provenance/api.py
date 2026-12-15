"""Owner-only, immutable assessments of saved Ask, Delve and synthesis revisions."""
import json
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from scraper.study_ui import audit, auth, branches, commentary, evidence_review, notebook, review, synthesis_model
from scraper.study_ui.provenance import registry, evidence, verify

router = APIRouter(prefix="/api/research/{session_id}/authority")


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS assessments(
            id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES research_sessions ON DELETE CASCADE,
            branch TEXT NOT NULL, revision TEXT NOT NULL, created TEXT NOT NULL,
            registry TEXT NOT NULL, mode TEXT NOT NULL, as_of TEXT, payload TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS assessment_subject ON assessments(session_id,branch);
    """)


class Assess(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern="^[a-f0-9]{32}$")
    branch_id: str | None = Field(None, pattern="^[a-f0-9]{32}$")
    synthesis: bool = False
    mode: Literal["trace", "current", "historical"]
    as_of: str | None = None
    model: commentary.AskModel | None = None


def load(db, sid, user, data):
    branches.tree(db, sid, user["username"])
    if data.synthesis:
        if data.branch_id:
            raise HTTPException(422, "Choose a synthesis or branch.")
        row = db.execute("""SELECT inputs, series_id FROM research_syntheses WHERE session_id=? AND version_id=?
                          AND status IN ('complete','partial')""", (sid, data.revision)).fetchone()
        if row is None:
            raise HTTPException(404, "Saved synthesis not found.")
        inputs = json.loads(row["inputs"])
        passages = [r["passage"] for r in inputs["evidence"]]
        # Older syntheses and peer copies retain only the collections represented in the selection.
        scope = inputs.get("source_scope", evidence.scope({"collections": [p["collection"] for p in passages]}))
        return "synthesis:" + row["series_id"], inputs["question"], passages, scope
    state = review.load(db, sid, data.branch_id, user, data.revision)
    if state["status"] in ("pending", "running") or state["settings"].get("fork_container"):
        raise HTTPException(409, "Choose completed research.")
    ids = state["included"]
    if data.branch_id and state.get("search", {}).get("mode") not in ("delve", "shared") and "evidence_changed" not in state:
        ids = list(notebook.routes(state))
    index = evidence_review.index(state)
    return data.branch_id or "", state["question"], [index[k] for k in ids if k in index], evidence.scope(state["settings"])


def model_inputs(result, question, model):
    rows = []
    for record in result["records"]:
        if not record["eligible"]:
            continue
        person = result["registry"]["people"].get(record.get("person"), ["Unknown"])[0]
        fields = ("authority", "date", "kind", "represented", "reasons", "qualification_number", "assignment",
                  "endorsement", "event", "format", "compiler", "reader", "authorization_number", "point",
                  "witness", "recorded", "publication", "edition", "presiding", "stance")
        trace = {k: record[k] for k in fields if k in record}
        trace["offices"] = [{k: o[k] for k in ("body", "office", "status")} for o in record["offices"]]
        trace["speaker"] = person
        trace["links"] = [l for l in record["links"] if l["verified"]]
        rows.append({"number": record["number"], "paths": [], "passage": {"title": record["title"],
                     "quote": record["text"]}, "assessment": trace})
    if not rows:
        raise HTTPException(409, "No supported statements for this scope and date. Use Inspect sources to review gaps.")
    rules = {"mode": result["mode"], "as_of": result["as_of"], "comparisons": result["findings"],
             "warnings": [c["warning"] for c in result["checks"] if c.get("warning")]}
    return {"question": question, "model": model, "selections": [], "pins": [], "evidence": rows, "assessment": rules}


@router.get("")
def history(session_id: str, request: Request, assessment: str | None = None, branch_id: str = ""):
    with auth.connection() as db:
        branches.tree(db, session_id, request.state.user["username"])
        if assessment:
            row = db.execute("SELECT payload FROM assessments WHERE session_id=? AND id=?", (session_id, assessment)).fetchone()
            if not row:
                raise HTTPException(404, "Assessment not found.")
            return json.loads(row[0])
        entries = [dict(r) for r in db.execute("""SELECT id,revision,created,registry,mode,as_of FROM assessments
                WHERE session_id=? AND branch=? ORDER BY rowid DESC""", (session_id, branch_id))]
    roster = registry.release()
    return {"history": entries, "enabled": verify.enabled(roster), "version": roster["version"],
            "coverage": roster["coverage"], "verified": roster["verified"], "reviewer": roster["reviewer"],
            "entered": roster.get("entered"), "review_queue": registry.validate(roster),
            "observations": roster.get("observations", []), "people": roster["people"], "sources": roster["sources"],
            "terms": roster["terms"]}


@router.post("")
def assess(session_id: str, data: Assess, request: Request):
    if (data.mode == "historical") != bool(data.as_of) or (data.mode == "trace" and data.model):
        raise HTTPException(422, "Use a cutoff only for historical interpretation. Inspection uses no model.")
    try:
        if data.as_of:
            registry.bounds(data.as_of)
    except ValueError as exc:
        raise HTTPException(422, "Enter a valid year, month or day.") from exc
    roster = registry.release()
    enabled = verify.enabled(roster)
    if not enabled and data.mode != "trace":
        raise HTTPException(409, "Recheck the current release before using authority rules.")
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN")
        branch, question, passages, scope = load(db, session_id, user, data)
    result = evidence.analyze(passages, roster, data.mode, scope, data.as_of, enabled=enabled)
    result.update(id=uuid4().hex, revision=data.revision, question=question, created=audit.now(), model=data.model)
    if data.model:
        inputs = model_inputs(result, question, data.model)
        output = synthesis_model.initial(inputs)
        try:
            status = synthesis_model.generate(inputs, output, lambda: None)
        except Exception as exc:
            raise HTTPException(503, "Analysis could not finish. Check model availability or use the evidence view.") from exc
        result.update(analysis=output, status=status)
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        # Do not resurrect permanently deleted branch data or overwrite a saved assessment.
        load(db, session_id, user, data)
        db.execute("INSERT INTO assessments VALUES(?,?,?,?,?,?,?,?,?)", (result["id"], session_id, branch,
                   data.revision, result["created"], roster["version"], data.mode, data.as_of, json.dumps(result)))
    return result
