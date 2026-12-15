"""Account-scoped tutorial preferences. Demonstration research stays in the browser."""
import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from scraper.study_ui import auth

router = APIRouter()
LESSONS = json.loads(Path(__file__).with_name("tutorials.json").read_text(encoding="utf-8"))


class Open(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["open", "dismiss"]


class Progress(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["paused", "completed", "exited"]
    lesson: str = Field(max_length=48)
    version: int
    step: str = Field(max_length=48)


@router.post("/api/tutorials")
def tutorials(request: Request, update: Open | Progress):
    user = request.state.user["username"]
    with auth.connection() as db:
        # Only one browser can claim the invitation, even with simultaneous logins.
        first = db.execute("INSERT OR IGNORE INTO tutorials(username, invitation) VALUES (?, 'offered')",
                           (user,)).rowcount
        if update.action == "open":
            data = db.execute("SELECT progress FROM tutorials WHERE username=?", (user,)).fetchone()
            return {"invite": bool(first), "lessons": LESSONS, "progress": json.loads(data["progress"])}
        if update.action == "dismiss":
            db.execute("UPDATE tutorials SET invitation='dismissed' WHERE username=?", (user,))
        else:
            lesson = next((item for item in LESSONS if item["id"] == update.lesson), None)
            if not lesson or update.version != lesson["version"] or not any(
                    step["id"] == update.step for step in lesson["steps"]):
                raise HTTPException(409, "This lesson changed. Reload the workspace to restart it.")
            progress = json.dumps({"version": update.version, "step": update.step, "status": update.action})
            db.execute("""UPDATE tutorials SET progress=json_set(progress, ?, json(?)),
                          invitation=CASE WHEN ? = 'intro' THEN 'accepted' ELSE invitation END
                          WHERE username=?""", ("$." + update.lesson, progress, update.lesson, user))
    return {"saved": True}
