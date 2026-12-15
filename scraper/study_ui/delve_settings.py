"""Delve budgets. A preset is resolved only at selection, never on reopen."""

import json
import os

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from scraper.study_ui.commentary import AskModel
from scraper.study_ui.exploration import Effort


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    semantic_depth: int = Field(ge=1, le=200, title="Similar passages")
    graph_hops: int = Field(ge=1, le=10, title="Graph hops")
    candidate_limit: int = Field(ge=1, le=500, title="Candidates to evaluate")
    context_window: int = Field(ge=0, le=10, title="Passages on each side")
    relevance_threshold: int = Field(ge=1, le=5, title="Minimum relevance")
    time_limit_seconds: int = Field(ge=1, le=1800, title="Time limit (seconds)")


_DEFAULTS = {
    "low": dict(semantic_depth=8, graph_hops=1, candidate_limit=12, context_window=2,
                relevance_threshold=3, time_limit_seconds=30),
    "medium": dict(semantic_depth=16, graph_hops=3, candidate_limit=36, context_window=3,
                   relevance_threshold=3, time_limit_seconds=90),
    "high": dict(semantic_depth=32, graph_hops=5, candidate_limit=96, context_window=5,
                 relevance_threshold=3, time_limit_seconds=240),
}


def presets():
    custom = json.loads(os.getenv("LDS_DELVE_PRESETS", "{}"))
    if not isinstance(custom, dict) or custom.keys() - _DEFAULTS.keys():
        raise ValueError("LDS_DELVE_PRESETS must be an object keyed by low, medium or high")
    result = {}
    for name, defaults in _DEFAULTS.items():
        changes = custom.get(name, {})
        if not isinstance(changes, dict):
            raise ValueError(f"LDS_DELVE_PRESETS.{name} must be an object")
        result[name] = Limits.model_validate(defaults | changes).model_dump()
    return result


def catalog():
    return {"presets": presets(), "controls": Limits.model_json_schema()["properties"]}


class Choices(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    model: AskModel | None = None
    # Omitting the preset keeps the immediate parent's frozen values.
    # Explicit selection (including reset) loads today's preset.
    preset: Effort | None = None
    overrides: dict[str, StrictInt] = Field(default_factory=dict)
    preview: Limits | None = None

    @field_validator("overrides")
    @classmethod
    def validate_overrides(cls, values):
        Limits.model_validate(_DEFAULTS["medium"] | values)
        return values


def resolve(snapshot, parent, choices, window=None):
    saved = parent.get("retrieval")
    settings = snapshot["settings"]
    if saved and not choices.preset:
        preset, defaults, base = saved["preset"], saved["defaults"], saved["effective"]
    else:
        preset = choices.preset or settings.get("effort", "low")
        defaults = presets()[preset]
        base = defaults if choices.preset else defaults | settings.get("overrides", {})
    effective = base | choices.overrides
    if window is not None:
        if "context_window" in choices.overrides:
            raise HTTPException(422, "Specify the context window only once.")
        effective["context_window"] = window
    if choices.preview and choices.preview.model_dump() != effective:
        raise HTTPException(409, "The retrieval settings changed. Reload the page to review them.")
    return {
        "model": choices.model or (saved or snapshot)["model"],
        "preset": preset, "defaults": defaults, "effective": effective,
        "overrides": {key: value for key, value in effective.items() if defaults[key] != value},
    }
