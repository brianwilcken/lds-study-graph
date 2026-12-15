"""Owner-scoped exports. Freeze the projection, render outside the write lock and verify it again."""
from hashlib import sha256
import json
import logging
from pydantic import ValidationError
from uuid import uuid4
import zlib

from fastapi import APIRouter, Request, Response, HTTPException

from scraper.study_ui import audit, auth, notebook, peer_store
from scraper.study_ui.publication import figures, formats, plan, sources
from scraper.study_ui.publication.sources import require

router = APIRouter(prefix="/api/research/{session_id}/publication")


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS publications (
            id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES research_sessions ON DELETE CASCADE,
            created TEXT NOT NULL, format TEXT NOT NULL, digest TEXT NOT NULL, payload BLOB NOT NULL
        );
        CREATE INDEX IF NOT EXISTS publications_by_session ON publications(session_id);
    """)


@router.get("")
def catalog(session_id: str, request: Request, record: str | None = None):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN")
        tree, active = sources.scope(db, session_id, user)
        if record:
            row = peer_store.get(db, "SELECT * FROM publications WHERE id=? AND session_id=?", (record, session_id))
            return json.loads(zlib.decompress(row.pop("payload"))) | row
        history = [dict(r) for r in db.execute("""SELECT id,created,format,digest FROM publications
                            WHERE session_id=? ORDER BY rowid DESC""", (session_id,))]
        choices = []
        for b in [tree["root"], *tree["branches"]]:
            bid = b.get("branch_id", "")
            if bid not in active:
                continue
            versions = [dict(r) for r in db.execute("""SELECT version_id,kind,created FROM research_versions
                            WHERE session_id=? AND branch=? ORDER BY rowid DESC""", (session_id, bid))]
            if b["status"] in ("pending", "running") and not versions:
                continue
            choices.append(dict(key="branch:" + bid, title=b["question"], current=b["revision_id"],
                                versions=versions or [dict(version_id=b["revision_id"], kind="original", created=b["created_at"])]))
        series = {}
        for row in db.execute("""SELECT version_id,series_id,created,status AS kind,json_extract(inputs,'$.question') AS title
                    FROM research_syntheses WHERE session_id=? AND status IN ('complete','partial') ORDER BY rowid DESC""",
                              (session_id,)):
            key = "synthesis:" + row["series_id"]
            item = series.setdefault(key, dict(key=key, title=row["title"], current=row["version_id"], versions=[]))
            item["versions"].append(dict(row))
        choices.extend(series.values())
        for row in db.execute("""SELECT id,branch,created,mode,as_of,json_extract(payload,'$.question') AS title
                            FROM assessments WHERE session_id=? ORDER BY rowid DESC""", (session_id,)):
            if row["branch"] in active or row["branch"] in series:
                choices.append(dict(key="assessment:" + row["id"], title=row["title"], current=row["id"],
                                    versions=[dict(version_id=row["id"], created=row["created"],
                                                   kind=row["mode"] + (" · " + row["as_of"] if row["as_of"] else ""))]))
        return dict(items=choices, notes=notebook.notes(db, session_id, user["username"], tree),
                    history=history, sections=plan.SECTIONS)


@router.get("/item")
def item(session_id: str, key: str, version_id: str, request: Request):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN")
        tree, active = sources.scope(db, session_id, user)
        try:
            pick = plan.Pick(key=key, version_id=version_id, passages=[])
        except ValidationError as exc:
            raise HTTPException(422, "Choose a saved version.") from exc
        return sources.options(sources.load(db, session_id, user, pick, tree, active))


@router.post("/preview")
def preview(session_id: str, request: Request, data: plan.Selection):
    with auth.connection() as db:
        db.execute("BEGIN")
        result, _ = plan.prepare(db, session_id, request.state.user, data)
    return result | {"images": [figures.svg(lines) for lines in result["figures"]]}


def receipt(view, retained, data):
    # Independent figures and citation-manager files need no unrelated document body in their records.
    if data.figure:
        lines = view["figures"][data.figure-1]
        numbers = {n for line in lines for n in line["references"]}
        refs = [r for r in view["citations"] if r["number"] in numbers]
        view = dict(style=view["style"], sections=[{"title": f"Figure {data.figure}", "key": "figures", "blocks": []}],
                    citations=refs, figures=[lines], works=[w for w in view["works"] if w["key"] in {c["key"] for c in refs}],
                    versions=[v for v in view["versions"] if v["version_id"] in {c["version"] for c in refs}])
        retained = [r for r in retained if r["number"] in numbers]
    if data.format == "bib":
        view = {k: view[k] for k in ("style", "versions", "citations", "works")}
        view["sections"] = [dict(title="BibTeX references", key="bibliography", blocks=[])]
    return zlib.compress(json.dumps({"publication": view, "retained": retained}, ensure_ascii=False).encode())


@router.post("/download")
def download(session_id: str, request: Request, data: plan.Download):
    user = request.state.user

    def checked(db):
        view, retained = plan.prepare(db, session_id, user, data)
        require(view["fingerprint"] == data.fingerprint, "Selection or access changed. Preview the publication again.")
        return view, retained

    with auth.connection() as db:
        db.execute("BEGIN")
        view, retained = checked(db)
    if data.format in ("png", "svg"):
        require(data.figure and data.figure <= len(view["figures"]), "Choose a previewed figure.")
    else:
        require(data.figure is None, "Choose a document format or one figure.")
    if data.format == "bib":
        require(view["works"], "Select evidence with references first.")
    try:
        raw = formats.render(view, data.format, data.figure)
    except HTTPException:
        raise
    except Exception as exc:
        logging.getLogger(__name__).warning("Publication rendering failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Rendering failed. No export was recorded. Try another format or a smaller selection.") from exc
    payload, identifier = receipt(view, retained, data), uuid4().hex
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        checked(db)
        db.execute("INSERT INTO publications VALUES(?,?,?,?,?,?)", (identifier, session_id, audit.now(),
                   data.format, sha256(raw).hexdigest(), payload))
    name = f"figure-{data.figure}" if data.figure else "research"
    return Response(raw, media_type=formats.MIME[data.format], headers={
        "Content-Disposition": f'attachment; filename="ponder-{name}.{data.format}"',
        "X-Publication-ID": identifier, "Content-Security-Policy": "default-src 'none'; sandbox",
    })
