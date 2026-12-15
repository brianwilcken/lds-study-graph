"""Claim-level rules for PONDER. Never alter retrieval scores, selections or saved answers."""
from collections import defaultdict
from datetime import date
from hashlib import sha256

from scraper.study_ui.provenance.registry import bounds, capacity, FP, PRESIDENT, TWELVE

CANON = {"old-testament", "new-testament", "book-of-mormon", "doctrine-and-covenants", "pearl-of-great-price"}
QUALIFIED = {"opinion", "speculation", "uncertainty", "recollection", "anecdote"}
INSTRUCTION = {"doctrine", "official statement", "interpretation"}


def anniversary(when):
    end = bounds(when)[1]
    try:
        return end.replace(year=end.year + 50)
    except ValueError:
        return date(end.year + 50, 2, 28)


def extract(record, passage):
    """Only the verified overlap at the original coordinates, never an adjacent chunk or a text search."""
    src = passage["source"]
    if (record["collection"] != passage["collection"] or record["chunk_id"] != src.get("chunk_id")
            or record["revision"] != src.get("source_revision")):
        return None
    base = src.get("start", 0)
    lo, hi = record["start"] - base, record["end"] - base
    text = passage["quote"]
    if 0 <= lo < hi <= len(text) and sha256(text[lo:hi].encode()).hexdigest() == record["sha256"]:
        return text[lo:hi]


def assess(row, roster, available, cutoff):
    """A review record covers one proposition. Authority never propagates to its neighbours."""
    when, kind = row.get("date"), row["kind"]
    person = row.get("person")
    offices = capacity(roster, person, when)
    result = dict(offices, authority="unknown", eligible=False, represented=[], reasons=[], links=[])
    reasons = result["reasons"]
    if row.get("review") != "verified":
        reasons.append("Attribution requires review.")
        return result
    if cutoff:
        if not when or bounds(when)[1] > cutoff:
            reasons.append("Delivery or availability by the cutoff is unverified.")
            return result
        if row.get("publication") and bounds(row["publication"])[1] > cutoff and not row.get("recorded"):
            reasons.append("Later edition with no dated underlying record.")
            return result
    if row.get("recorded") and when:
        recorded = row["recorded"]
        if bounds(recorded)[0] > bounds(when)[1] and row.get("witness"):
            lag = bounds(recorded)[0].year - bounds(when)[0].year
            result.update(retrospective=True, interval_years=lag)
            reasons.append(f'Retrospective eyewitness account by {row["witness"]}. Event {when}, first recorded '
                           f'{recorded} ({lag} calendar years apart). Wording attributed to the witness.')
        elif cutoff and bounds(recorded)[1] > cutoff:
            reasons.append("Later recording without a verified eyewitness connection.")
            return result
        elif row.get("witness") and recorded == when and (len(when) == 10 or row.get("contemporary")):
            result["contemporary"] = True
            reasons.append(f'Contemporaneous record by {row["witness"]}, recorded {recorded}.')
    if kind == "editorial" and cutoff and (not row.get("publication") or bounds(row["publication"])[1] > cutoff):
        reasons.append("Editorial addition outside the requested period.")
        return result
    if not when and kind != "scripture":
        reasons.append("Original date unknown.")
        return result
    result["eligible"] = True
    for link in row.get("links", []):
        target = available.get(link["target"])
        verified = bool(target and (not cutoff or target.get("date") and bounds(target["date"])[1] <= cutoff))
        result["links"].append({"relation": link["relation"], "target": link["target"], "verified": verified,
                                "number": target["number"] if verified else None})
    if kind == "scripture" and row["collection"] in CANON:
        result["authority"] = "canonical wording"
        return result
    if row.get("official_publication") and row.get("edition"):
        result["endorsement"] = "institutional endorsement"
        reasons.append("Official publication supports endorsement. No ecclesiastical rank follows from publication alone.")
        result["authority"] = "endorsed supporting evidence"
    if row.get("assignment"):
        reasons.append("Assigned subject only. The exposition remains individual.")
    if q := row.get("qualification"):
        if q not in available:
            result["eligible"] = False
            reasons.append("The qualifying context is unavailable.")
            return result
        result["qualification_number"] = available[q]["number"]
    if row.get("qualification") or kind in QUALIFIED:
        result["authority"] = "qualified or personal"
        reasons.append("Preserve the speaker’s personal qualification or recollection.")
        return result
    if row.get("represented"):
        evidence = row.get("authorization")
        if (not evidence or evidence not in available or
                available[evidence]["kind"] not in ("authorization", "issuance") or
                row["id"] not in available[evidence].get("covers", []) or
                not set(row["represented"]) <= set(available[evidence].get("bodies", []))):
            reasons.append("Authorization of this teaching is unverified.")
        else:
            result.update(represented=row["represented"], authorization_number=available[evidence]["number"])
            reasons.append("Authorization is limited to this specific teaching.")
    offices = [t for t in result["offices"] if t["status"] == "verified"]
    bodies = result["represented"]
    if kind in INSTRUCTION and not row.get("represented") and any(t["office"] == PRESIDENT and t["body"] == FP for t in offices):
        result["authority"] = "presidential teaching"
        reasons.append("Ultimate authority under the research policy, independent of venue or counselor participation.")
    elif bodies and kind in INSTRUCTION:
        result["authority"] = "presiding collective" if result["presiding"] in bodies else "collective"
        if {FP, TWELVE} <= set(bodies):
            reasons.append("Joint concurrence. Same weight as a First Presidency statement on this point.")
    elif person and not result.get("endorsement"):
        result["authority"] = "individual"
        if not offices:
            reasons.append("Office at delivery unverified.")
    if kind == "interpretation" and FP in bodies:
        for link in result["links"]:
            if (link["verified"] and link["relation"] == "interprets"
                    and available[link["target"]]["kind"] == "scripture"):
                link["interpretation"] = "First Presidency interpretation of the cited wording only"
    return result


def evaluate(records, roster, mode, today, as_of=None, search=None):
    """Return evidence in its original order. Chronology orders citations within comparisons only."""
    cutoff = bounds(as_of)[1] if mode == "historical" else None
    rows, checks, findings = [], [], []
    points = defaultdict(list)

    def add(group):
        rows.extend(dict(row, number=len(rows) + 1) for row in group)
        # Eligibility can depend on another record (for example, a qualifying passage).
        # Resolve dependencies before attributing an interpretation or sending any text to a model.
        originals = [dict(row) for row in rows]
        visible = {r["id"]: r for r in originals if r.get("review") == "verified"}
        while True:
            decisions = [assess(row, roster, visible, cutoff) for row in originals]
            excluded = {r["id"] for r, decision in zip(originals, decisions) if not decision["eligible"]}
            if not excluded.intersection(visible):
                break
            for key in excluded:
                visible.pop(key, None)
        for row, decision in zip(rows, decisions):
            row.update(decision)

    add(records)
    for row in rows:
        if row["eligible"] and row.get("point"):
            points[row["point"]].append(row)
    for point, group in points.items():
        def ordered(items):
            return sorted(items, key=lambda r: bounds(r["date"])[0] if r.get("date") else date.min)

        def finding(text, items):
            findings.append({"point": point, "text": text, "citations": [r["number"] for r in ordered(items)]})

        prophets = ordered([r for r in group if r["authority"] == "presidential teaching"])
        if mode == "current" and prophets and today > anniversary(prophets[-1]["date"]):
            old = prophets[-1]
            try:
                found, report = search(old, {r["id"] for r in rows})
            except (TimeoutError, OSError, ValueError, RuntimeError):
                found, report = [], {"status": "incomplete"}
            count = len(rows)
            add([r for r in found if r["point"] == point and bounds(r["date"])[0] > bounds(old["date"])[1]])
            later = [r for r in rows[count:] if r["eligible"] and r["authority"] == "presidential teaching"]
            group.extend(later)
            prophets = ordered(prophets + later)
            check = {**report, "point": point, "after": old["date"], "matches": [r["number"] for r in later]}
            if today > anniversary(prophets[-1]["date"]):
                message = ("The search was incomplete." if report["status"] == "incomplete" else
                           "No later verified guidance was found in the searched records.")
                check["warning"] = (f'Teaching over 50 years old ({prophets[-1]["date"]}). {message} '
                                    "Later guidance may exist outside these results. Age and silence do not supersede it.")
            checks.append(check)
        if mode == "current" and prophets:
            latest = prophets[-1]
            for old in prophets[:-1]:
                if (old.get("stance") and latest.get("stance") and latest["stance"] != old["stance"]
                        and old["person"] != latest["person"]):
                    if bounds(old["date"])[1] < bounds(latest["date"])[0]:
                        finding(f'The later President’s teaching ({latest["date"]}, {latest["stance"]}) governs this '
                                f'point over the earlier reading ({old["date"]}, {old["stance"]}).', [old, latest])
                    else:
                        finding("Overlapping dates prevent determining precedence.", [old, latest])
        for r in group:
            if r["authority"] == "individual":
                for body in group:
                    if body["authority"] in ("collective", "presiding collective") and any(
                            (t["body"] in body["represented"] or FP in body["represented"]) and t["status"] == "verified"
                                                  for t in r["offices"]):
                        finding("The authorized collective statement takes precedence over its member’s individual remarks.",
                                [body, r])
            if r.get("retrospective"):
                for other in group:
                    if (other.get("contemporary") and other["date"][:4] == r["date"][:4] and r.get("credibility")
                            and r["credibility"] == other.get("credibility") and r.get("stance") and other.get("stance")
                            and other["stance"] != r["stance"] and r.get("event") == other.get("event")):
                        finding(f'The accounts differ ({other["stance"]} / {r["stance"]}). With comparable credibility, '
                                'the contemporaneous account carries greater weight because it was recorded closer to the event.',
                                [other, r])
    return {"records": rows, "checks": checks, "findings": findings}
