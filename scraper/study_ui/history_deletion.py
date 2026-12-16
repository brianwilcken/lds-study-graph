"""Preview and permanently remove one owner's Ask session and its research tree."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from scraper.study_ui import audit, auth, branches, review

router = APIRouter(prefix="/api/research/{session_id}")

# A session may own an invitation, or be the fork submitting a proposal on one.
_PACKETS = """SELECT id FROM peer_packets WHERE source=:sid OR invitation IN
              (SELECT id FROM peer_invites WHERE source=:sid)"""


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision_id: str = Field(pattern="^[a-f0-9]{32}$")


class Confirmation(Selection):
    confirmation: str = Field(pattern="^[a-f0-9]{64}$")


def _preview(db, sid, owner, revision):
    tree = branches.tree(db, sid, owner)
    root = tree["root"]
    if revision != root["revision_id"]:
        raise HTTPException(409, "This question changed. Refresh History and review it again.")

    def rows(sql):
        return [tuple(row) for row in db.execute(sql + " ORDER BY 1", {"sid": sid})]

    syntheses = rows("SELECT version_id,status FROM research_syntheses WHERE session_id=:sid")
    if (root["status"] == "running" or any(b["status"] == "running" for b in tree["branches"])
            or any(status == "running" for _, status in syntheses)
            or any(key[:2] == (owner, sid) for key in tuple(review._active))):
        raise HTTPException(409, "Wait for research in this session to finish, then try again.")

    # Bind confirmation to the actual items, even when an edit leaves the totals unchanged.
    items = {
        "versions": rows("SELECT version_id FROM research_versions WHERE session_id=:sid"),
        "notes": rows("SELECT note_id FROM research_notes WHERE session_id=:sid"),
        "pins": rows("SELECT pin_id FROM research_pins WHERE session_id=:sid"),
        "syntheses": syntheses,
        "assessments": rows("SELECT id FROM assessments WHERE session_id=:sid"),
        "publications": rows("SELECT id FROM publications WHERE session_id=:sid"),
        "invitations": rows("SELECT id FROM peer_invites WHERE source=:sid AND revoked IS NULL"),
        "shared_versions": rows(_PACKETS),
        "comments": rows(f"SELECT id FROM peer_comments WHERE packet IN ({_PACKETS})"),
        "decisions": rows("SELECT id FROM peer_decisions WHERE session_id=:sid"),
    }
    edits = rows("""SELECT v.version_id FROM note_versions v JOIN research_notes n USING(note_id)
                    WHERE n.session_id=:sid""")
    counts = {key: len(value) for key, value in items.items()}
    counts.update(branches=len(tree["branches"]), recycled=len(tree["recycle_bin"]))
    return {"question": root["question"], "counts": counts,
            "confirmation": audit.version([sid, owner, tree, items, edits])}


@router.post("/delete-preview")
def preview(session_id: str, request: Request, data: Selection):
    with auth.connection() as db:
        db.execute("BEGIN")
        return _preview(db, session_id, request.state.user["username"], data.revision_id)


@router.post("/delete")
def delete(session_id: str, request: Request, data: Confirmation):
    owner = request.state.user["username"]
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        plan = _preview(db, session_id, owner, data.revision_id)
        if data.confirmation != plan["confirmation"]:
            raise HTTPException(409, "Research changed. Review the deletion again before confirming.")

        params = {"sid": session_id}
        # Keep independent forks, authorship and decisions in other sessions.
        db.execute("""DELETE FROM peer_links WHERE fork=:sid OR fork IN
                      (SELECT session_id FROM peer_forks WHERE invitation IN
                       (SELECT id FROM peer_invites WHERE source=:sid))""", params)
        db.execute("DELETE FROM peer_forks WHERE session_id=:sid", params)
        db.execute("DELETE FROM peer_decisions WHERE session_id=:sid", params)
        db.execute("""DELETE FROM peer_credits WHERE revision IN (
                      SELECT version_id FROM research_versions WHERE session_id=:sid UNION ALL
                      SELECT version_id FROM research_syntheses WHERE session_id=:sid)""", params)
        db.execute(f"DELETE FROM peer_comments WHERE packet IN ({_PACKETS})", params)
        db.execute(f"DELETE FROM peer_packets WHERE id IN ({_PACKETS})", params)
        db.execute("DELETE FROM peer_invites WHERE source=:sid", params)
        # Revisions predate session cascades. Their evidence, answers and runs
        # cascade from the revision. All other private records cascade from the session.
        db.execute("DELETE FROM research_revisions WHERE session_id=:sid", params)
        db.execute("DELETE FROM research_sessions WHERE session_id=? AND owner=?", (session_id, owner))
        return {"deleted": session_id}
