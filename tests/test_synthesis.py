"""Session notebook and versioned synthesis over real saved Ask and Delve records."""
import json
import pytest

from scraper.study_ui import ask_workers, auth, commentary, corrections, locations, research, retrieval
from test_delve_graph import study, login, excerpt
from test_evidence_review import edit, read


def selection(child):
    return {"branch_id": child.get("branch_id"), "revision_id": child["revision_id"]}


def choices(*branches, omit=(), **extra):
    return {"question": "Where do the witnesses agree?", "model": "gemma4:12b",
            "selections": [selection(b) for b in branches], "omit": list(omit), **extra}


def pin(study, child, pid="first"):
    return study.post("/notebook/pin", selection(child) | {"passage_id": pid})["pin_id"]


def preview(study, body):
    return study.post("/synthesis/preview", body)


def run(study, body, acknowledge=False):
    plan = preview(study, body)
    record = study.post("/synthesis/generate", body | {"fingerprint": plan["fingerprint"],
                                                       "acknowledge_conflicts": acknowledge})
    return study.get("/synthesis?version_id=" + record["version_id"])


def dispose(study, child):
    study.action(child, "prune")
    params = selection(child)
    study.post("/notebook/delete", params, 409)
    token = study.post("/notebook/delete-preview", params)["confirmation"]
    return study.post("/notebook/delete", params | {"confirmation": token})


@pytest.fixture
def calls(study, monkeypatch):
    calls = []

    async def receive(url, payload, consume, cancelled, received):
        received()
        prompt = json.loads(payload["messages"][1]["content"])
        calls.append(prompt)
        if "stage" not in prompt:
            ids = prompt.get("must_discuss") or [1]
            consume(json.dumps({"paragraphs": [{"text": "This is a direct source statement.",
                                "citations": ids, "discussed": ids, "treatment": "relevant"}]}))
        else:
            number = (prompt["excerpts"][0]["number"] if "excerpts" in prompt
                      else prompt["batch_findings"][0]["citations"][0])
            answer = {"findings": [{"kind": "qualification", "text": "Consider historical differences.",
                                    "citations": [number]}]}
            if "review_pins" in prompt:
                answer["pin_reviews"] = [{"number": n, "disposition": "inconclusive", "reason": "Limited date."}
                                         for n in prompt["review_pins"]]
            consume(json.dumps(answer))
        return {"done_reason": "stop"}

    monkeypatch.setattr(commentary, "_receive", receive)
    return calls


def test_private_note_targets_explicit_version_and_isolation(study, calls):
    root = {"revision_id": study.root}
    for kind, key in [("entity", "entity-one"), ("relationship", "relationship-one"),
                      ("branch", None), ("passage", "first")]:
        old = study.post("/notebook/note", {"target": root | {"kind": kind, "item_id": key}, "text": "Idea " + kind})
    update = {"previous_id": old["version_id"], "text": "Unpublished draft"}
    study.post("/notebook/note", update)
    study.post("/notebook/note", update, 409)
    notes = study.get("/notebook")["notes"]
    assert len(notes) == 4 and notes[0]["author"] == "reader" and len(notes[0]["versions"]) == 2
    assert notes[0]["target"]["item_id"] == "first"
    child = study.create(passage_id="first")
    study.action(child, "run")
    assert "researcher_notes" not in calls[-1]
    edit(study, child, "revise", model="gemma4:12b", note_versions=[old["version_id"]])
    assert calls[-1]["researcher_notes"] == [{"text": "Idea passage", "author": "reader", "version_id": old["version_id"]}]
    assert "Unpublished" not in str(calls)
    answer = study.branch(child)["commentary"]
    assert answer["researcher_notes"] == [{"author": "reader", "version_id": old["version_id"]}]
    assert "Idea passage" not in str(answer)
    saved = run(study, choices(root))
    assert "Idea" not in str(saved) + str(calls[-1])
    login(study.client, "admin")
    for endpoint in ["/notebook", "/synthesis", "/synthesis?version_id=" + saved["version_id"]]:
        assert study.client.get(study.base + endpoint).status_code == 404
    study.post("/notebook/note", update, 404)
    study.post("/notebook/pin", root | {"passage_id": "first"}, 404)


def test_duplicate_paths_pruning_and_explicit_omission(study, calls):
    a, b, c = [study.create(passage_id="first") for _ in range(3)]
    for child in (a, b, c):
        study.action(child, "run")
    pid = next(p["id"] for p in study.branch(a)["result"]["passages"] if p["quote"] == "A shared passage.")
    key = pin(study, a, pid)
    assert pin(study, b, pid) == key
    b.update(edit(study, b, "evidence", changes={pid: False}))
    study.action(a, "prune")
    entry, = study.get("/notebook")["pins"]
    assert len(entry["paths"]) == 3 and sum(p["pruned"] for p in entry["paths"]) == 1
    assert entry["passage"]["source"]["source_revision"] == "A"
    body = choices(b, c)
    plan = preview(study, body)
    assert len(plan["evidence"]) == 3
    assert len(next(r for r in plan["evidence"] if "pin_id" in r)["paths"]) == 3
    omitted = run(study, choices(b, c, omit=[key]))
    assert omitted["output"]["pins"][0]["status"] == "omitted"
    assert "A shared passage" not in str(calls[-1])
    assert preview(study, body) == plan
    saved = run(study, body)
    assert saved["status"] == "complete" and not saved["changes"]
    assert saved["output"]["pins"][0]["reviews"][0]["disposition"] == "inconclusive"
    assert len(calls[-1]["excerpts"]) == 3
    study.action(a, "restore")
    assert len(study.get("/notebook")["pins"]) == 1
    study.post("/synthesis/generate", body | {"fingerprint": plan["fingerprint"]}, 409)
    study.post("/notebook/unpin", {"pin_id": key})
    assert pid not in read(study, b)["included"] and pid in read(study, c)["included"]
    assert "unpinned" in str(study.get("/synthesis")[0]["changes"])
    assert not study.get("/synthesis")[1]["changes"]


def test_small_context_failed_middle_batch_and_split_pin(study, calls, monkeypatch):
    data = [excerpt(str(i), "Teaching " * (500 if i == 0 else 140)) for i in range(5)]
    run_id = research.begin("reader", "What?", {"collections": ["book-of-mormon"]})
    run_id.checkpoint(result={"passages": [retrieval._passage(p["id"], p, "search") for p in data],
                              "graph": {"nodes": [], "edges": []}}, status="complete")
    study.base = "/api/research/" + run_id.session_id
    keys = [pin(study, {"revision_id": run_id.revision_id}, p["id"]) for p in data]
    monkeypatch.setattr(ask_workers, "commentary_context", lambda *args: 2048)
    receive = commentary._receive

    async def fail(*args):
        if len(calls) == 1:
            calls.append({})
            raise TimeoutError
        return await receive(*args)

    monkeypatch.setattr(commentary, "_receive", fail)
    saved = run(study, choices(omit=keys[-1:]))
    output = saved["output"]
    assert saved["status"] == "partial"
    assert output["batches"][1]["status"] == "failed"
    assert [p["status"] for p in output["pins"]] == ["outstanding", "considered", "considered", "considered", "omitted"]
    assert calls[-1]["stage"] == "synthesis" and output["findings"]
    ranges = [span for batch in output["batches"] for span in batch.get("spans", []) if span["number"] == 1]
    assert ranges[0]["start"] == 0 and ranges[-1]["end"] == len(data[0]["text"])
    assert all(a["end"] == b["start"] for a, b in zip(ranges, ranges[1:]))


def test_twelve_branches_delete_three_keep_historical_citations(study, calls):
    children = []
    for i in range(12):
        hit = excerpt(str(i), f"Unique quotation {i}.")
        retrieval.query_points.side_effect = lambda *a, **kw: [{"id": hit["id"], "payload": hit}]
        child = study.create(passage_id="first", follow_up="Discarded question " + str(i))
        study.action(child, "run")
        children.append(child)
    pin(study, children[0], study.branch(children[0])["search"]["matches"][0]["passage_id"])
    study.post("/notebook/note", {"target": selection(children[0]) | {"kind": "branch"}, "text": "Private"})
    saved = run(study, choices(*children))
    assert len(saved["inputs"]["evidence"]) == 14
    for child in children[:3]:
        assert dispose(study, child)["deleted"] == 1
        assert study.client.get(study.base + "/branches/" + child["branch_id"]).status_code == 404
        study.action(child, "restore", 404)
    book = study.get("/notebook")
    assert not book["notes"]
    route, = book["pins"][0]["paths"]
    assert set(route) == {"deleted", "branch_id", "discovered_at"}
    old = study.get("/synthesis?version_id=" + saved["version_id"])
    assert old["changes"] and old["output"] == saved["output"]
    assert "Unique quotation 2." in str(old) and "Discarded question" not in str(old)
    fresh = run(study, choices(*children[3:], previous_id=saved["version_id"]))
    assert len(fresh["inputs"]["evidence"]) == 12 and not fresh["changes"]
    assert "Unique quotation 0." in str(fresh) and "Unique quotation 2." not in str(fresh)
    assert fresh["series_id"] == old["series_id"] and len(study.get("/synthesis")) == 2


def test_accepted_revision_and_conflicts_do_not_rewrite_old_versions(study, calls, monkeypatch):
    root = {"revision_id": study.root}
    key = pin(study, root)
    saved = run(study, choices(root))
    new = excerpt("corrected", "Teach with exactness.", revision="B")
    monkeypatch.setattr(locations, "_point", lambda _: new)
    with auth.connection() as db:
        corrections.publish(db, corrections.Mapping(collection="book-of-mormon", old_revision="A", new_revision="B",
            old={"chunk_id": "first", "start": 0, "end": len(study.first["text"])}, edition="Second edition",
            replacements=[{"chunk_id": "corrected"}]))
    assert not study.get("/synthesis")[0]["changes"]
    notice = read(study)["corrections"][0]["id"]
    compare = study.get("/review/correction?correction_id=" + notice)
    new_root = edit(study, root, "correction", accept=True, correction_id=notice, fingerprint=compare["fingerprint"])
    assert "Second edition" in str(study.get("/synthesis")[0]["changes"])
    body = choices(new_root)
    plan = preview(study, body)
    assert plan["conflicts"]
    study.post("/synthesis/generate", body | {"fingerprint": plan["fingerprint"]}, 409)
    newer = run(study, choices(new_root, omit=[key], previous_id=saved["version_id"]))
    assert new["text"] in str(newer["inputs"]["evidence"])
    assert study.first["text"] not in str(calls[-1])
    original = study.get("/synthesis?version_id=" + saved["version_id"])
    assert saved["inputs"] == original["inputs"]
    assert study.first["text"] in str(original) and len(calls) == 2


def test_withdrawn_access_keeps_citations_but_blocks_new_inference(study, calls):
    with auth.connection() as db:
        db.execute("""INSERT INTO library_documents(id,owner,name,kind,title,sha256,created_at)
                      VALUES('A','admin','text','file','Test','A','today')""")
        db.execute("INSERT INTO document_grants VALUES ('grant','A','admin','reader','today',NULL)")
    doc = study.first | {"document_id": "A", "collection": "personal"}
    original = research.begin("reader", "Why?", {"documents": {"A": {"revision": "A", "grant": {
        "grant_id": "grant", "owner": "admin", "granted_at": "today"}}}, "collections": []})
    original.checkpoint(result={"passages": [retrieval._passage("first", doc, "search", {"A": "First"})],
                                "graph": {"nodes": [], "edges": []}}, status="complete")
    study.base = "/api/research/" + original.session_id
    pin(study, {"revision_id": original.revision_id})
    saved = run(study, choices())
    assert saved["status"] == "complete"
    with auth.connection() as db:
        db.execute("UPDATE document_grants SET revoked_at='now'")
    plan = preview(study, choices())
    assert plan["unavailable"] and not study.get("/notebook")["pins"][0]["available"]
    study.post("/synthesis/generate", choices() | {"fingerprint": plan["fingerprint"]}, 409)
    old = study.get("/synthesis?version_id=" + saved["version_id"])
    citation = old["inputs"]["evidence"][0]["passage"]
    assert old["changes"] and citation["quote"] == doc["text"] and not citation["url"]
    assert citation["source"]["acquisition"]["grant_id"] == "grant" and len(calls) == 1


def test_mid_run_change_freezes_inputs_and_invalid_citations_fail(study, calls, monkeypatch):
    root = {"revision_id": study.root}
    receive = commentary._receive

    async def change(*args):
        edit(study, root, "evidence", changes={"second": False})
        return await receive(*args)

    monkeypatch.setattr(commentary, "_receive", change)
    old = run(study, choices(root))
    assert old["status"] == "complete" and old["changes"] and len(old["inputs"]["evidence"]) == 2
    assert len(preview(study, choices(root))["evidence"]) == 2
    assert len(preview(study, choices(read(study)))["evidence"]) == 1

    async def invalid(url, payload, consume, cancelled, received):
        received()
        consume(json.dumps({"findings": [{"kind": "interpretation", "text": "An invented citation.",
                                          "citations": [47]}], "pin_reviews": []}))
        return {"done_reason": "stop"}

    monkeypatch.setattr(commentary, "_receive", invalid)
    bad = run(study, choices(root))
    assert bad["status"] == "failed" and not bad["output"]["findings"]


def test_nested_disposal_and_restart_keep_independent_paths(study, calls):
    parent = study.create(passage_id="first")
    study.action(parent, "run")
    nested = study.create(parent, passage_id="first")
    sibling = study.create(passage_id="first")
    study.action(sibling, "run")
    other = study.post("/notebook/note", {"target": selection(sibling) | {"kind": "branch"}, "text": "Surviving note"})
    study.post("/branches/" + nested["branch_id"] + "/run",
               {"revision_id": nested["revision_id"], "note_versions": [other["version_id"]]})
    assert calls[-1]["researcher_notes"][0]["text"] == "Surviving note"
    pin(study, nested)
    nested.update(edit(study, nested, "evidence", changes={"first": False}))
    saved = run(study, choices(sibling))
    study.action(nested, "prune")
    assert dispose(study, parent)["deleted"] == 2
    with auth.connection() as db:
        for table, col in (("research_branches", "branch_id"), ("research_branch_settings", "branch_id"),
                           ("research_versions", "branch")):
            assert not db.execute(f"SELECT 1 FROM {table} WHERE {col} IN (?,?)",
                                  (parent["branch_id"], nested["branch_id"])).fetchall()
        assert not db.execute("""SELECT 1 FROM research_snapshots
                                 WHERE snapshot_id NOT IN (SELECT snapshot_id FROM research_branches)""").fetchall()
    research.initialize()
    book = study.get("/notebook")
    assert book["notes"][0]["versions"][0]["text"] == "Surviving note"
    assert len(book["pins"]) == 1
    paths = book["pins"][0]["paths"]
    assert {p["branch_id"] for p in paths if not p.get("deleted")} == {None, sibling["branch_id"]}
    assert {p["branch_id"] for p in paths if p.get("deleted")} == {parent["branch_id"], nested["branch_id"]}
    assert study.get("/synthesis?version_id=" + saved["version_id"])["output"] == saved["output"]
    assert not study.get("/branches")["recycle_bin"]


def test_contradictory_pin_assessment_is_visible(study, calls, monkeypatch):
    pin(study, {"revision_id": study.root})

    async def contradict(url, payload, consume, cancelled, received):
        received()
        consume(json.dumps({"findings": [{"kind": "agreement", "text": "The speakers agree.", "citations": [1]}],
                            "pin_reviews": [{"number": 1, "disposition": "irrelevant", "reason": "Different topic."}]}))
        return {"done_reason": "stop"}

    monkeypatch.setattr(commentary, "_receive", contradict)
    saved = run(study, choices())
    assert saved["status"] == "partial"
    assert saved["output"]["batches"][0]["status"] == "inconsistent"
    assert "irrelevant" in saved["output"]["batches"][0]["error"]
