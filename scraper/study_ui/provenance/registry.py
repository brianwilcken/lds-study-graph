"""Immutable releases. Service is half open [effective appointment, effective release)."""
from calendar import monthrange
from datetime import date
import json
from pathlib import Path
import re

from scraper.study_ui.audit import version

HOME = Path(__file__).parent
FP = "First Presidency"
TWELVE = "Quorum of the Twelve Apostles"
PRESIDENT = "President of the Church"


def bounds(value):
    if not re.fullmatch(r"\d{4}(-\d{2}){0,2}", value):
        raise ValueError("Use YYYY, YYYY-MM or YYYY-MM-DD")
    y, *rest = map(int, value.split("-"))
    if not rest:
        return date(y, 1, 1), date(y, 12, 31)
    m = rest[0]
    if len(rest) == 1:
        return date(y, m, 1), date(y, m, monthrange(y, m)[1])
    return date(y, m, rest[1]), date(y, m, rest[1])


def boundary(term, side, sources):
    records = term.get(side, [])
    if not records and side == "end":
        return date.max, date.max, {"records": [], "reason": "Open through reviewed coverage"}
    selected = [r for r in records if sources[r["source"]]["official"]] or records
    reason = "Official records preferred" if len(selected) < len(records) else "Recorded effective date"
    if resolution := term.get("resolutions", {}).get(side):
        if resolution["date"] not in [r["date"] for r in selected] or not resolution["reason"].strip():
            raise ValueError("Resolution must explain a supported effective date")
        selected = [resolution]
        reason = resolution["reason"]
    lo = max(bounds(r["date"])[0] for r in selected)
    hi = min(bounds(r["date"])[1] for r in selected)
    conflict = lo > hi
    if conflict:
        lo = min(bounds(r["date"])[0] for r in selected)
        hi = max(bounds(r["date"])[1] for r in selected)
        reason = "Conflicting records require human review"
    return lo, hi, {"records": records, "reason": reason, "disputed": conflict,
                    "resolution": term.get("resolutions", {}).get(side)}


def service(term, when, sources):
    first, last = bounds(when)
    start, latest, opening = boundary(term, "begin", sources)
    earliest, end, closing = boundary(term, "end", sources)
    if last < start or first >= end:
        state = "outside"
    elif first >= latest and last < earliest:
        state = "verified"
    else:
        state = "uncertain"
    if last > bounds(term["through"])[1]:
        state = "unknown"
    return {"office": term["office"], "body": term["body"], "status": state, "begin": opening,
            "end": closing, "through": term["through"], "milestones": term.get("milestones", []),
            "uncertain": [k for k, v in (("appointment", first < latest), ("release", last >= earliest))
                          if state == "uncertain" and v]}


def identify(roster, name):
    if not name:
        return None
    normalized = " ".join(name.casefold().split())
    ids = [k for k, names in roster["people"].items() if normalized in [n.casefold() for n in names]]
    return ids[0] if len(ids) == 1 else None


def capacity(roster, person, when):
    result = {"offices": [], "presiding": "unknown", "presiding_records": []}
    if not when:
        return result
    for term in roster["terms"]:
        if term.get("person") != person and term.get("person") is not None:
            continue
        row = service(term, when, roster["sources"])
        if row["status"] not in ("verified", "uncertain"):
            continue
        if term.get("person"):
            result["offices"].append(row)
        else:
            result["presiding_records"].append(row)
    presiding = result["presiding_records"]
    if len(presiding) == 1 and presiding[0]["status"] == "verified":
        result["presiding"] = presiding[0]["body"]
    elif presiding:
        result["presiding"] = "uncertain"
    return result


def validate(roster):
    queue = []
    date.fromisoformat(roster["verified"])
    if not roster["reviewer"].strip() or not roster["coverage"] or not roster["version"]:
        raise ValueError("Missing dated review")
    for source in roster["sources"].values():
        if not source["url"].startswith("https://") or not source["title"] or type(source["official"]) is not bool:
            raise ValueError("Each record needs a citation")
    if roster.get("entered"):
        date.fromisoformat(roster["entered"])
    for observation in roster.get("observations", []):
        bounds(observation["date"])
        if (observation["source"] not in roster["sources"] or not observation["body"]
                or not observation["members"] or set(observation["members"]) - roster["people"].keys()):
            raise ValueError("Uncited or unidentified roster observation")
    for i, term in enumerate(roster["terms"]):
        if term.get("person") and term["person"] not in roster["people"]:
            raise ValueError("Unidentified officeholder")
        if not term.get("person") and term["body"] not in (FP, TWELVE):
            raise ValueError("Unrecognized presiding body")
        bounds(term["through"])
        for milestone in term.get("milestones", []):
            bounds(milestone["date"])
            if not milestone["event"] or milestone["source"] not in roster["sources"]:
                raise ValueError("Uncited milestone")
        for side in ("begin", "end"):
            lo, hi, detail = boundary(term, side, roster["sources"])
            if detail.get("disputed"):
                queue.append({"term": i, "boundary": side, "records": detail["records"]})
        if boundary(term, "begin", roster["sources"])[0] >= boundary(term, "end", roster["sources"])[1]:
            raise ValueError("Inverted service term")
    return queue


def release():
    return json.loads((HOME / "registry.json").read_text())


def fingerprint(roster):
    return version(roster)
