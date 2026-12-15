"""Historical provenance release checks. All people and disputes in policy examples are fictional."""
from copy import deepcopy
from datetime import date
from hashlib import sha256
import io
import json

import pytest

from scraper import export_neo4j, index_qdrant, provenance_audit, source_history
from scraper.study_ui import research, retrieval
from scraper.study_ui.provenance import api, evidence, policy, registry, verify
from scraper.study_ui.provenance.registry import FP, PRESIDENT, TWELVE
from test_delve_graph import study, login
from test_synthesis import calls, run, choices

BOOK = "book-of-mormon"
TODAY = date(2026, 12, 15)


def event(when, src="a"):
    return {"date": when, "source": src}


def term(person, office, body, begin="1840", end="1900"):
    return {"person": person, "office": office, "body": body, "begin": [event(begin)], "end": [event(end)],
            "through": "2026"}


@pytest.fixture
def chart():
    return {"verified": "2026-12-15", "version": "v1", "coverage": ["1840–2026"], "reviewer": "test",
            "sources": {k: {"official": k != "c", "url": "https://example.org/" + k, "title": k} for k in "abc"},
            "people": {n: [n] for n in ("Early", "Later", "Other")}, "statements": [],
            "terms": [term("Early", PRESIDENT, FP), term("Later", PRESIDENT, FP, "1901", "2026"),
                      term("Later", "Seventy", "Seventy"), term("Other", "Apostle", TWELVE),
                      term(None, "Presiding", FP), term(None, "Presiding", TWELVE, "1900", "1901"),
                      term(None, "Presiding", FP, "1901", "2026")]}


def claim(key="old", when="1850", person="Early", **kw):
    return dict(id=key, date=when, person=person, kind="doctrine", review="verified", title=key, text=key,
                collection=BOOK, point="one point", stance="early", chunk_id="first") | kw


def analyze(chart, rows, mode="trace", as_of=None, search=None, today=TODAY):
    return policy.evaluate(rows, chart, mode, today, as_of, search or (lambda *_: ([], {"status": "complete"})))


def test_audit_dropped_metadata_and_staging(tmp_path):
    doc = {"collection": "historical-conference-reports", "id": "d", "title": "Published work",
           "conference": "1930/04", "scan_sha1": "digest", "transcription": {"revision": "ocr"}}
    row = {"document_id": "d", "id": "chunk", "page_start": 2, "page_end": 3,
           "kind": "book", "collection": doc["collection"], "text": "Text"}
    buf = io.StringIO()
    export_neo4j.write_corpus_nodes(buf, [doc], [row])
    path = tmp_path / "corpus.json"
    path.write_text(json.dumps({"documents": [doc], "chunks": [row]}))
    payload = next(index_qdrant._corpus_passages(path))[1]
    source = retrieval._passage("sample", payload, "search")["source"]
    for key in ("scan_sha1", "transcription_revision", "conference", "page_start", "date_precision"):
        assert key in buf.getvalue() and source[key] == payload[key]
    all_fields = source_history.citation(source)
    stages = {name: all_fields.copy() for name in ("corpus", "index", "graph", "graph retrieval", "graph display",
                                                    "index retrieval", "index display")}
    del stages["graph retrieval"]["conference"]
    del stages["graph display"]["conference"]
    stages["index"] = None
    assert provenance_audit.differences(stages) == {"graph retrieval": ["conference"], "index": "awaiting publication"}
    assert not provenance_audit.missing(payload, source_history.metadata(doc))
    with pytest.raises(ValueError):
        provenance_audit.missing(payload, {"scan_sha1": "other"})
    p = payload | {"speaker": "E.", "text": "I remember August 21, 1852."}
    assert not source_history.candidate(p)["date"] and source_history.candidate(p)["review"] == "ambiguous"
    p.update(speaker="A and B", text="A discourse delivered July 8th, 1852. Text", start=7)
    c = source_history.candidate(p)
    assert c["date"] == "1852-07-08" and c["review"] == "ambiguous" and c["start"] == 7
    assert c == source_history.candidate(p) and p["text"][:c["end"] - 7] == c["span"]


@pytest.mark.parametrize("side", ["begin", "end"])
def test_hp4_dates_precedence_uncertainty_and_corrections(chart, side):
    t = chart["terms"][0]
    t[side] = [event("1852-04-01"), event("1852-05-01", "c")]

    def status(when):
        return registry.service(t, when, chart["sources"])["status"]

    before, after = ("outside", "verified") if side == "begin" else ("verified", "outside")
    assert status("1852-04") == after
    t[side].append(event("1852-05-01", "b"))
    assert status("1852-03-31") == before and status("1852-04") == "uncertain" and status("1852-05-01") == after
    assert len(registry.validate(chart)[0]["records"]) == 3
    old = deepcopy(chart)
    t["resolutions"] = {side: {"date": "1852-04-01", "reason": "Verified effective date in A"}}
    assert status("1852-04") == after and not registry.validate(chart)
    assert registry.service(old["terms"][0], "1852-04", chart["sources"])["status"] == "uncertain"
    del t["resolutions"]
    t[side] = [event("1852")]
    assert [status(x) for x in ("1851", "1852-06", "1853")] == [before, "uncertain", after]
    t[side] = [event("1852-06")]
    assert [status(x) for x in ("1852-05", "1852-06", "1852-07")] == [before, "uncertain", after]


def test_hp4_milestones_and_presiding_transitions(chart):
    t = term("Other", "Office", "Auxiliary", "1852-08-01", "1853-08-01")
    t["milestones"] = [dict(event(when), event=k) for k, when in
        (("extended", "1852-03-15"), ("announced", "1852-03-20"), ("sustained", "1852-04-05"),
         ("ordained", "1852-04-09"), ("set apart", "1852-04-09"), ("release announced", "1853-04-09"))]
    chart["terms"].append(t)
    assert not registry.validate(chart)
    assert [len(registry.capacity(chart, "Other", x)["offices"])
            for x in ("1852-07-31", "1852-08-01", "1853-07-31", "1853-08-01")] == [1, 2, 2, 1]
    for row in chart["terms"]:
        for side in ("begin", "end"):
            if len(row[side][0]["date"]) == 4:
                row[side][0]["date"] += "-01-01"
    assert [registry.capacity(chart, "Other", x)["presiding"] for x in
            ("1899", "1900", "1901", "1799")] == [FP, TWELVE, FP, "unknown"]
    assert registry.capacity(chart | {"terms": []}, None, "1900")["presiding"] == "unknown"
    assert analyze(chart, [claim(when="1900", person="Other")])["records"][0]["authority"] == "individual"


def test_collective_delegation_and_scripture(chart):
    scripture = claim("verse", kind="scripture", person=None)
    proof = claim("proof", kind="issuance", person=None, covers=["delegated", "joint"], bodies=[FP, TWELVE])
    personal = claim("own", person="Other", assignment="Marriage")
    delegated = claim("delegated", kind="interpretation", person="Other", represented=[FP], authorization="proof",
                      links=[{"relation": "interprets", "target": "verse"}])
    joint = delegated | {"id": "joint", "represented": [FP, TWELVE], "links": [{"relation": "cites", "target": "verse"}]}
    example = delegated | {"id": "example"}
    result = analyze(chart, [scripture, proof, personal, delegated, joint, example])
    verse, _, own, instruction, proclamation, final = result["records"]
    assert verse["authority"] == "canonical wording"
    assert own["authority"] == final["authority"] == "individual" and own["reasons"]
    assert instruction["authority"] == proclamation["authority"] == "presiding collective"
    assert instruction["person"] == "Other" and instruction["authorization_number"] == 2
    assert len(proclamation["represented"]) == 2 and "interpretation" in instruction["links"][0]
    assert "interpretation" not in proclamation["links"][0]
    assert any(f["citations"] == [4, 3] for f in result["findings"])


def test_endorsement_not_approval_or_citation(chart):
    lesson = claim("manual", person=None, kind="explanation", official_publication=True, edition="first",
                   links=[{"relation": "cites", "target": k} for k in ["verse", "address"]])
    verse = claim("verse", kind="scripture", person=None)
    a, _, address = analyze(chart, [lesson, verse, claim("address")])["records"]
    assert a["authority"] == "endorsed supporting evidence" and not a["represented"] and not a["person"]
    assert all(r["verified"] for r in a["links"]) and address["authority"] == "presidential teaching"
    assert not analyze(chart, [lesson, verse])["records"][0]["links"][1]["verified"]


@pytest.mark.parametrize("format", ["conference", "devotional", "commercial book"])
@pytest.mark.parametrize("participation", ["confirmed", "absent", "unknown"])
def test_presidential_teaching_and_qualifications(chart, format, participation):
    teaching = claim(format=format, counselors=participation)
    old = claim("original", person="Later", publication="1940")
    reaffirmed = claim("later", "1918", "Later", links=[{"target": "original", "relation": "reaffirms"}])
    qualified = claim("guess", qualification="preceding")
    rows = [teaching, old, reaffirmed, claim("preceding", kind="opinion"), qualified,
            *[claim(k, kind=k) for k in policy.QUALIFIED]]
    a, b, c, _, q, *others = analyze(chart, rows)["records"]
    assert a["authority"] == c["authority"] == "presidential teaching"
    assert b["authority"] == "individual" and b["offices"][0]["office"] == "Seventy"
    assert c["links"][0]["number"] == 2 and q["qualification_number"] == 4
    assert all(r["authority"] == "qualified or personal" for r in [q, *others])
    assert not analyze(chart, [qualified])["records"][0]["eligible"]


def test_hp3_historical_reprint_and_recollection(chart):
    rows = [claim("record", "1843", recorded="1843", publication="1940", compiler="Compiler", edition="1940"),
            claim("note", "1940", kind="editorial", publication="1940"), claim("later", "1918", "Later"),
            claim("memory", "1843", witness="Eve", event="Sermon", recorded="1883", credibility="similar",
                  kind="recollection", stance="disagrees"),
            claim("journal", "1843-03-02", witness="Sam", event="Sermon", recorded="1843-03-02",
                  credibility="similar", kind="recollection")]
    r = analyze(chart, rows, "historical", "1843")
    assert [i["eligible"] for i in r["records"]] == [True, False, False, True, True]
    assert r["records"][0]["edition"] == "1940" and r["records"][3]["interval_years"] == 40
    assert not r["checks"] and r["findings"][0]["citations"] == [4, 5]
    assert analyze(chart, [rows[3]], "historical", "1843")["records"][0]["retrospective"]
    inputs = api.model_inputs(r | {"registry": chart, "mode": "historical", "as_of": "1843"}, "What happened?", "gemma4:12b")
    assert [e["number"] for e in inputs["evidence"]] == [1, 4, 5]
    assert inputs["evidence"][1]["assessment"]["witness"] == "Eve"


def test_specific_precedence_relevance_and_age(chart):
    older = claim(when="1857", publication="1940", coverage=90)
    newer = claim("update", "1918", "Later", stance="changed", coverage=25)
    unrelated = claim("another", "2000", "Later", point="other")
    result = analyze(chart, [older, newer, unrelated], "current")
    assert [r["coverage"] for r in result["records"][:1]] == [90]
    assert len(result["findings"]) == 1 and result["findings"][0]["citations"] == [1, 2]
    old = analyze(chart, [older, unrelated], "current")
    assert not old["findings"] and old["checks"][0]["warning"] and not old["records"][0]["links"]
    past = analyze(chart, [older, newer], "historical", "1857")
    assert not past["records"][1]["eligible"] and not past["checks"]
    anniversary = claim(when="1976-12-15", person="Later")
    assert not analyze(chart, [anniversary], "current")["checks"]
    assert analyze(chart, [anniversary], "current", today=date(2026, 12, 16))["checks"]


def test_scoped_guidance_and_incomplete_search(chart, monkeypatch):
    chart["statements"] = [claim("update", "2001", "Later", stance="changed", collection="general-conference")]
    old = claim(when="1857", aliases=["modern phrase"])
    scope = evidence.scope({"collections": ["journal-of-discourses"], "expand": True,
                            "graph_collections": ["general-conference"], "follow_other_sources": False})
    queries = []
    monkeypatch.setattr(evidence, "semantic", lambda q, s: queries.append((q,s)) or [])

    def search(o, ids):
        return evidence.guidance(o, ids, chart, scope, TODAY, fetch=lambda r: r)

    assert analyze(chart, [old], "current", search=search)["checks"][0]["warning"]
    assert queries[0][1] == ["journal-of-discourses"] and "modern phrase" in queries[0][0]
    scope.append("general-conference")
    updated = analyze(chart, [old], "current", search=search)
    assert updated["checks"][0]["matches"] == [2] and "warning" not in updated["checks"][0]
    assert updated["findings"] and len(queries) == 2
    assert not analyze(chart, [old], "historical", "1857", search=search)["checks"] and len(queries) == 2
    monkeypatch.setattr(evidence, "semantic", lambda *_: (_ for _ in ()).throw(TimeoutError()))
    scope.pop()
    assert analyze(chart, [old], "current", search=search)["checks"][0]["status"] == "incomplete"


def test_gate_saved_revision_scope_and_reassessment(study, calls, chart, monkeypatch):
    p = study.get("/evidence")["result"]["passages"][0]
    row = claim(when="1857", start=0, end=len(p["quote"]), revision="A",
                sha256=sha256(p["quote"].encode()).hexdigest(), locator="https://example.org/record", method="Reviewed")
    assert policy.extract(row, p) and not policy.extract(row | {"revision": "B"}, p)
    chart["statements"] = [row]
    monkeypatch.setattr(registry, "release", lambda: chart)
    data = {"revision": study.root, "mode": "historical", "as_of": "1857", "model": "gemma4:12b"}
    study.post("/authority", data, 409)
    monkeypatch.setattr(verify, "enabled", lambda _: True)
    saved = study.post("/authority", data)
    assert saved["records"][0]["authority"] == "presidential teaching"
    assert "review_pins" not in calls[-1] and "pinned" not in calls[-1]["excerpts"][0]
    assert calls[-1]["excerpts"][0]["assessment"]["authority"] == "presidential teaching"
    assert saved["analysis"]["findings"] and study.get("/evidence")["revision_id"] == study.root
    chart["version"] = "v2"
    chart["terms"][0]["begin"] = [event("1858")]
    assert study.post("/authority", data)["records"][0]["authority"] == "individual"
    research.initialize()
    url = "/authority?assessment=" + saved["id"]
    assert study.get(url) == saved and study.get("/authority")["version"] == "v2"
    syn = run(study, choices({"revision_id": study.root}))
    updated = study.post("/authority", data | {"revision": syn["version_id"], "synthesis": True})
    assert updated["records"][0]["authority"] == "individual"
    login(study.client, "admin")
    assert study.client.get(study.base + url).status_code == 404
    study.post("/authority", data, 404)


def test_scoped_semantic_leads_and_archive_filter(monkeypatch, chart):
    requests = []
    allowed = evidence.scope({"collections": [BOOK, "personal", "imported:x"], "expand": True,
                              "follow_other_sources": True, "graph_collections": ["general-conference"]})
    assert allowed == [BOOK, "general-conference"]
    monkeypatch.setattr(retrieval, "encode_query", lambda *a, **kw: ([1], {"indices": [0], "values": [1]}, None))
    hit = {"chunk_id": "xyz", "kind": "conference_talk", "title": "Modern phrase", "collection": "general-conference",
           "conference": "2001/04", "author": "Later", "text": "Unverified"}

    def query(session, body, **kw):
        requests.append(body)
        return [{"payload": hit | overrides} for overrides in
                ({}, {"conference": "1840/01"}, {"collection": "personal"}, {"section_archived": True})]

    monkeypatch.setattr(retrieval, "query_points", query)
    rows, report = evidence.guidance(claim(), set(), chart, allowed, TODAY)
    assert not rows and report["status"] == "incomplete" and report["unreviewed"] == 1
    assert [x["title"] for x in report["leads"]] == ["Modern phrase"]
    assert all(q["filter"] == requests[0]["filter"] for q in requests[0]["prefetch"])
    assert requests[0]["filter"]["must_not"][0]["key"] == "section_archived"


def test_historical_proof_is_not_accepted_by_date_alone(chart):
    authorization = claim("proof", kind="authorization", covers=["joint"], bodies=[FP],
                          publication="1940", recorded="1883")
    joint = claim("joint", represented=[FP], authorization="proof", person="Other")
    a, b = analyze(chart, [authorization, joint], "historical", "1850")["records"]
    assert not a["eligible"] and not b["represented"] and not b.get("authorization_number")


def test_issued_text_and_saved_scope():
    roster = registry.release()
    rows = {r["id"]: r for r in roster["statements"]}
    joint = rows["family-duty"]
    selected = [joint | {"text": "Quoted"}]
    evidence.related(selected, roster, ["general-conference"], None, lambda x: x)
    result = analyze(roster, selected)["records"]
    assert result[0]["represented"] == [FP, TWELVE] and result[0]["authorization_number"] == 2
    assert not result[0]["links"][0]["verified"]
    evidence.related(selected, roster, ["general-conference", "old-testament"], None, lambda x: x)
    result = analyze(roster, selected)["records"]
    assert result[0]["links"][0]["verified"] and "interpretation" not in result[0]["links"][0]
    letter = analyze(roster, [rows["smith-letter"]], "historical", "1843")["records"][0]
    assert letter["eligible"] and letter["authority"] == "presidential teaching" and letter["original"]
    assert not analyze(roster, [letter], "historical", "1843-02-27")["records"][0]["eligible"]


def test_disabled_release_on_changed_roster_code_or_tests(tmp_path, monkeypatch):
    roster = registry.release()
    receipt = tmp_path / "receipt"
    monkeypatch.setattr(verify, "RECEIPT", receipt)
    assert not verify.enabled(roster)
    receipt.write_text(json.dumps(dict(digest=verify.digest(roster), date="2026-12-15",
                                       checks=sha256(verify.TEST.read_bytes()).hexdigest(),
                                       version=roster["version"], sources=len(roster["statements"]))))
    assert verify.enabled(roster)
    assert not verify.enabled(roster | {"reviewer": "changed"})
    monkeypatch.setattr(verify, "TEST", receipt)
    assert not verify.enabled(roster)


def test_branch_assessment_follows_inclusions_and_history(study):
    child = study.create(entity_id="entity-one", follow_up="How was Jacob taught?")
    study.action(child, "run")
    branch = study.branch(child)
    assessment = study.post("/authority", dict(branch_id=child["branch_id"], revision=branch["revision_id"], mode="trace"))
    assert assessment["traces"] and assessment["question"] == branch["question"]
    assert not study.get("/authority")["history"]
    assert study.get("/authority?branch_id=" + child["branch_id"])["history"][0]["id"] == assessment["id"]


def test_disabled_inspection_and_duplicate_spans(study, chart):
    p = study.get("/evidence")["result"]["passages"][0]
    chart["statements"] = [claim(when="1857", start=0, end=len(p["quote"]), revision="A",
                                 sha256=sha256(p["quote"].encode()).hexdigest())]
    result = evidence.analyze([p, p | {"id": "also"}], chart, "trace", [BOOK])
    assert len(result["records"]) == 1 and [t["statements"] for t in result["traces"]] == [[1], [1]]
    assert not evidence.analyze([p], chart, "trace", [BOOK], enabled=False)["records"]
    assert not evidence.analyze([p | {"access_revoked": True}], chart, "current", [BOOK])["records"]
