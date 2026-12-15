"""Bind human-inspectable policy records to immutable excerpts, with explicit lookup scope."""
from datetime import date
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
import requests

from scraper import source_history
from scraper.study_ui import locations, retrieval
from scraper.study_ui.provenance import policy, registry


def scope(settings):
    allowed = set(settings.get("collections", []))
    if settings.get("expand") and settings.get("follow_other_sources"):
        allowed.update(settings.get("graph_collections", []))
    # The release contains only public source assertions. Never query private or uploaded records
    # to find a corroborating source, even for an elevated user.
    return sorted(k for k in allowed if k in retrieval.COLLECTIONS and not retrieval.is_import(k))


def source_key(p):
    s = p["source"]
    if p["collection"] == "general-conference":
        return s.get("talk_id")
    if p["collection"] == "journal-of-discourses":
        return f'{s.get("document_id")}:{s.get("discourse")}'


def accessible(p):
    return not any(p.get(k) for k in ("quotation_only", "access_revoked", "source_deleted"))


def trace(p, roster, allowed):
    s = p["source"]
    key = source_key(p)
    c = source_history.candidates().get(key) if key and accessible(p) and p["collection"] in allowed else None
    if c and (not s.get("source_revision") or s.get("source_revision") != c["source_revision"]):
        c = None
    byline = s.get("speaker") or s.get("author") or ""
    when = (c or {}).get("date")
    if not when and p["collection"] == "general-conference":
        when = (s.get("conference") or "").replace("/", "-")
    person = registry.identify(roster, byline)
    if not person and c and c["review"] != "ambiguous":
        person = registry.identify(roster, c["name"])
    result = {"passage": p["id"], "title": p["title"], "byline": byline, "candidate": c,
              "source": source_history.citation(s) | {k: s[k] for k in ("source_revision", "text_sha256") if k in s},
              "person": person, "date": when, "identity": "candidate" if person else "unknown"}
    if person and when:
        try:
            result.update(registry.capacity(roster, person, when))
        except ValueError:
            result["date"] = None
    return result


def lookup(record):
    chunk = record["chunk_id"]
    point = str(uuid5(NAMESPACE_URL, "general-conference:" + chunk)) if record["collection"] == "general-conference" else chunk
    raw = locations._point(point)
    if raw.get("section_archived") or raw.get("collection") != record["collection"] or raw.get("chunk_id") != chunk:
        raise ValueError("Source changed")
    p = retrieval._passage(chunk, raw, "search")
    text = policy.extract(record, p)
    if not text:
        raise ValueError("The cited edition has changed")
    return record | {"text": text}


def selected(passages, roster):
    result, known = [], {}
    for p in passages:
        if not accessible(p):
            continue
        matched = False
        for record in roster["statements"]:
            if text := policy.extract(record, p):
                matched = True
                if record["id"] in known:
                    known[record["id"]]["passages"].append(p["id"])
                    continue
                row = record | {"text": text, "passage": p["id"], "passages": [p["id"]]}
                known[record["id"]] = row
                result.append(row)
        if p["collection"] in policy.CANON and not matched:
            src = p["source"]
            result.append(dict(id="canonical-" + str(len(result)), kind="scripture", review="verified",
                               title=p["title"], collection=p["collection"], text=p["quote"], date=None,
                               revision=src.get("source_revision"), chunk_id=src.get("chunk_id"), passage=p["id"],
                               start=src.get("start", 0), end=src.get("end", len(p["quote"])),
                               sha256=src.get("text_sha256"), method="Canonical collection · date unverified"))
    return result


def related(rows, roster, allowed, cutoff, fetch):
    index = {r["id"]: r for r in roster["statements"]}
    seen = {r["id"] for r in rows}
    for row in rows:
        targets = [row.get("qualification"), row.get("authorization"), *(l["target"] for l in row.get("links", []))]
        for key in targets:
            if not key or key in seen:
                continue
            seen.add(key)
            other = index.get(key)
            if not other or other["collection"] not in allowed:
                continue
            if cutoff and (not other.get("date") or registry.bounds(other["date"])[1] > cutoff):
                continue
            try:
                rows.append(fetch(other) | {"additional": "Supporting reference"})
            except (ValueError, OSError, HTTPException):
                continue


def semantic(query, allowed):
    deadline = monotonic() + 25
    with requests.Session() as session:
        session.trust_env = False
        dense, sparse, _ = retrieval.encode_query(session, query, deadline=deadline)
        filters = {"should": retrieval.central_filters(allowed),
                   "must_not": [{"key": "section_archived", "match": {"value": True}}]}
        request = retrieval.passage_query(dense, sparse, filters, 24)
        return [r["payload"] for r in retrieval.query_points(session, request, deadline=deadline)
                if r["payload"].get("collection") in allowed]


def guidance(old, known, roster, allowed, today, fetch=lookup):
    # Search normalized point IDs and curator-supplied synonyms even if a vector encoder is offline.
    query = " ".join([old["point"], *old.get("aliases", []), "later prophetic guidance"])
    report = {"query": query, "collections": allowed, "status": "complete", "semantic_hits": 0}
    candidates = [r for r in roster["statements"] if r["collection"] in allowed and r["id"] not in known
                  and r.get("date") and registry.bounds(r["date"])[0] > registry.bounds(old["date"])[1]
                  and registry.bounds(r["date"])[1] <= today and r["kind"] in policy.INSTRUCTION and
                  r.get("point") == old["point"]]
    if allowed:
        try:
            hits = [h for h in semantic(query, allowed) if h["collection"] in allowed and not h.get("section_archived")]
            report.update(semantic_hits=len(hits), unreviewed=0, leads=[])
            for h in hits:
                # A semantic match is a lead. Only a dated, reviewed span can change the determination.
                passage = retrieval._passage(h["chunk_id"], h, "search")
                if h["chunk_id"] == old["chunk_id"] or any(policy.extract(r, passage) for r in candidates):
                    continue
                info = trace(passage, roster, allowed)
                when = info["date"]
                if when and (registry.bounds(when)[1] <= registry.bounds(old["date"])[1]
                             or registry.bounds(when)[0] > today):
                    continue
                report["unreviewed"] += 1
                if len(report["leads"]) < 5:
                    report["leads"].append({"title": passage["title"], "byline": info["byline"],
                                            "date": when, "chunk_id": h["chunk_id"], "url": h.get("url"),
                                            "quote": passage["quote"][:480]})
            if report["unreviewed"]:
                report["status"] = "incomplete"
        except (OSError, KeyError, ValueError, TimeoutError, RuntimeError):
            report.update(status="incomplete", failure="Semantic lookup did not complete")
    else:
        report["status"] = "incomplete"
    later = []
    for record in candidates:
        offices = registry.capacity(roster, record.get("person"), record["date"])["offices"]
        if not any(o["office"] == registry.PRESIDENT and o["body"] == registry.FP and o["status"] == "verified"
                   for o in offices):
            continue
        try:
            result = fetch(record) | {"additional": "Later guidance"}
            if record.get("qualification") or record.get("represented"):
                # Never import a claim detached from its qualifying or issuing evidence.
                report["status"] = "incomplete"
                continue
            later.append(result)
        except (ValueError, OSError, HTTPException):
            report["status"] = "incomplete"
    return later, report


def analyze(passages, roster, mode, allowed, as_of=None, today=None, fetch=lookup, *, enabled=True):
    today = today or date.today()
    cutoff = registry.bounds(as_of)[1] if mode == "historical" else None
    records = selected(passages, roster) if enabled else []
    bylines = roster if enabled else roster | {"terms": [], "people": {}}
    traces = [trace(p, bylines, allowed) for p in passages]
    if mode != "trace":
        related(records, roster, allowed, cutoff, fetch)
    result = policy.evaluate(records, roster, mode, today, as_of,
                             search=lambda old, known: guidance(old, known, roster, allowed, today, fetch))
    for t in traces:
        t["statements"] = [r["number"] for r in result["records"]
                           if t["passage"] in r.get("passages", [r.get("passage")])]
    return result | {"enabled": enabled, "traces": traces, "mode": mode, "as_of": as_of, "today": today.isoformat(), "scope": allowed,
                     "registry": {k: roster[k] for k in ("version", "verified", "reviewer", "coverage", "sources", "people", "entered") if k in roster},
                     "digest": registry.fingerprint(roster)}
