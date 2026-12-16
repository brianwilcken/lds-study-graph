import asyncio
import json
from unittest.mock import Mock

import pytest

from scraper.study_ui import auth, commentary, locations, retrieval
from test_delve_graph import study, login, excerpt


def edit(study, state, action, status=200, **kw):
    return study.post("/review/" + action, {"branch_id": state.get("branch_id"),
                      "revision_id": state["revision_id"], **kw}, status)


def read(study, child=None):
    return study.get("/review" + ("?branch_id=" + child["branch_id"] if child else ""))


@pytest.fixture
def prompts(study, monkeypatch):
    prompts = []

    async def receive(url, payload, consume, cancelled, received):
        received()
        prompt = json.loads(payload["messages"][1]["content"])
        prompts.append(prompt)
        ids = prompt.get("must_discuss", [])
        paragraph = {"text": "These passages describe teaching without identifying the method.",
                     "citations": ids or [1], "discussed": ids[:3], "treatment": "irrelevant"}
        consume(json.dumps({"paragraphs": [paragraph]}))
        return {"done_reason": "stop"}

    monkeypatch.setattr(commentary, "_receive", receive)
    return prompts


def test_review_edit_replay(study, prompts, monkeypatch):
    first = read(study)
    revised = edit(study, first, "revise", model="gemma4:12b")
    assert prompts[0]["question"] == "How did the teachers teach?"
    changed = edit(study, revised, "evidence", changes={"first": False})
    assert changed["evidence_changed"]
    saved = study.get("/evidence")
    assert all("first" not in e["evidence"] for e in saved["result"]["graph"]["edges"])
    assert saved["commentary"]["paragraphs"][0]["citations"] == ["first"]
    edit(study, revised, "evidence", 409, changes={"second": False})
    order = edit(study, changed, "evidence", changes={"first": True}, order=["second", "first"])
    assert order["evidence_changed"] and len(prompts) == 1
    updated = edit(study, order, "revise", model="gemma4:e4b")
    assert study.get("/evidence")["commentary"]["model"] == "gemma4:e4b"
    assert read(study)["coverage"][0]["links"] == [{"paragraph": 1, "treatment": "irrelevant"}]
    restored = edit(study, updated, "restore", version_id=revised["revision_id"])
    assert restored["evidence_changed"] and len(prompts) == 2
    assert read(study)["included"] == ["second", "first"]
    assert study.get("/evidence")["commentary"]["evidence_ids"] == ["first", "second"]
    assert len(read(study)["history"]) == 6
    monkeypatch.setattr(commentary, "answer", Mock(side_effect=ValueError))
    edit(study, restored, "revise", 503, model="gemma4:e4b")
    assert read(study)["revision_id"] == restored["revision_id"]
    login(study.client, "admin")
    assert study.client.get(study.base + "/review/version?version_id=" + revised["revision_id"]).status_code == 404


def test_branch_review_no_retrieval(study, prompts, monkeypatch):
    child = study.create(passage_id="first", follow_up="Which approach?")
    study.score = 1
    study.action(child, "run")
    before = read(study, child)
    pid = next(k for k, item in before["candidates"].items() if item.get("decision") == "below_threshold" and k != "first")
    assert before["candidates"][pid]["model"] == "gemma4:12b"
    monkeypatch.setattr(locations, "_point", Mock(side_effect=AssertionError))
    calls = retrieval.encode_query.call_count, len(study.batches)
    changed = edit(study, child, "evidence", changes={"first": False, pid: True})
    edit(study, child | changed, "revise", model="gemma4:12b")
    assert prompts[-1]["must_discuss"] == [1] and "Teach with patience." not in json.dumps(prompts[-1])
    assert prompts[-1]["question"] == "Which approach?"
    assert "original_question" not in prompts[-1] and "How did the teachers teach?" not in str(prompts[-1])
    assert calls == (retrieval.encode_query.call_count, len(study.batches))
    assert read(study, child)["coverage"][0]["passage_id"] == pid


def test_prior_impact_sync(study, prompts):
    root = edit(study, read(study), "revise", model="gemma4:12b")
    study.root = root["revision_id"]
    child = study.create(passage_id="first", follow_up="What did they teach about patience?")
    sibling = study.create(passage_id="second")
    study.action(child, "run")
    study.action(sibling, "run")
    assert all("prior_interpretation" not in p for p in prompts)
    updated = edit(study, child, "revise", model="gemma4:12b", prior_version=study.root)
    assert prompts[-1]["prior_interpretation"]["paragraphs"]
    assert prompts[-1]["question"] == "What did they teach about patience?"
    assert "How did the teachers teach?" not in str(prompts[-1])
    changed = edit(study, root, "evidence", changes={"first": False})
    info = read(study, child)
    assert {"prior", "semantic", "expansion", "cited"} <= {w["kind"] for w in info["warnings"]}
    assert [r["branch_id"] for r in read(study)["affected"]] == [child["branch_id"]]
    choices = {r["key"]: False for r in info["changes"]["items"]}
    sync = edit(study, child | updated, "sync", parent_revision_id=changed["revision_id"], choices=choices)
    assert read(study, child)["included"] == info["included"]
    edit(study, child | sync, "revise", model="gemma4:12b")
    assert "prior_interpretation" not in prompts[-1]


def test_repeat_preserves_exclusions_and_diffs(study, prompts):
    child = study.create(passage_id="first")
    study.action(child, "run")
    changed = edit(study, child, "evidence", changes={"first": False, "second": True})
    result = edit(study, child | changed, "re-explore", overrides={"semantic_depth": 2})["results"][0]
    assert result["status"] == "complete", result
    assert "second" in result["diff"]["retained"]
    assert "Teach with patience." not in json.dumps(prompts[-1])
    saved = study.branch(child)
    assert saved["retrieval"]["effective"]["semantic_depth"] == 2
    assert saved["manual"] == {"first": False, "second": True}
    assert len(read(study, child)["history"]) == 3


def test_repeat_concurrent_edit_is_detached(study, prompts, monkeypatch):
    child = study.create(passage_id="first")
    study.action(child, "run")
    original = retrieval.encode_query
    edits = []

    def pause(*args, **kw):
        if not edits:
            edits.append(edit(study, child, "evidence", changes={"first": False}))
        return original(*args, **kw)

    monkeypatch.setattr(retrieval, "encode_query", pause)
    result = edit(study, child, "re-explore")["results"][0]
    assert result["detached"]
    info = read(study, child)
    assert info["revision_id"] == edits[0]["revision_id"] and "first" not in info["included"]
    assert info["history"][0]["previous_id"] == child["revision_id"]


def test_correct_split_and_decline(study, prompts, monkeypatch):
    from scraper.study_ui import corrections
    child = study.create(passage_id="first")
    study.action(child, "run")
    sibling = study.create(passage_id="first")
    study.action(sibling, "run")
    parts = [excerpt("revised1", "Teach them", revision="B"), excerpt("revised2", "with patience.", revision="B")]
    monkeypatch.setattr(locations, "_point", lambda key: next(row for row in parts if row["id"] == key))
    mapping = corrections.Mapping(collection="book-of-mormon", old_revision="A", new_revision="B",
        old={"chunk_id": "first", "start": 0, "end": len(study.first["text"])}, edition="Second edition",
        replacements=[{"chunk_id": row["id"]} for row in parts])
    with auth.connection() as db:
        corrections.publish(db, mapping)
        corrections.publish(db, mapping.model_copy(update={"old": corrections.Span(chunk_id="second"), "replacements": []}))
    info = read(study, child)
    assert [n["resolved"] for n in info["corrections"]] == [True, False]
    cid = info["corrections"][0]["id"]
    compare = study.get("/review/correction?branch_id=" + child["branch_id"] + "&correction_id=" + cid)
    assert [p["quote"] for p in compare["new"]] == [p["text"] for p in parts]
    updated = edit(study, child, "correction", accept=True, correction_id=cid, fingerprint=compare["fingerprint"])
    assert updated["evidence_changed"]
    assert study.branch(child)["start"]["quote"] == parts[0]["text"]
    assert study.branch(sibling)["start"]["quote"] == study.first["text"]
    edit(study, sibling, "correction", accept=False, correction_id=cid)
    assert study.branch(sibling)["start"]["quote"] == study.first["text"]
    old = study.get("/review/version?branch_id=" + child["branch_id"] + "&version_id=" + child["revision_id"])
    assert old["passages"][0]["quote"] == study.first["text"]
    assert len(prompts) == 2


def test_five_manual_selections_grouping_omission_and_restart(study, monkeypatch, prompts):
    from scraper.study_ui import research
    leads = [excerpt(str(i), "Different teaching number " + str(i)) for i in range(5)]
    retrieval.query_points.side_effect = lambda *a, **kw: [{"id": p["id"], "payload": p} for p in leads]
    child = study.create(passage_id="first")
    study.score = 1
    study.action(child, "run")
    ids = [pid for pid, row in read(study, child)["candidates"].items()
           if pid.startswith("delve-") and row["decision"] == "below_threshold"]
    assert len(ids) == 5
    edited = edit(study, child, "evidence", changes={"first": False, **dict.fromkeys(ids, True)})
    edit(study, child | edited, "revise", model="gemma4:12b")
    assert len(prompts) == 2
    assert prompts[-1]["must_discuss"] == [1, 2, 3, 4, 5]
    assert {x["text"] for x in prompts[-1]["excerpts"]} == {p["text"] for p in leads}
    research.initialize()
    info = read(study, child)
    assert [entry["status"] for entry in info["coverage"]] == ["Discussed"] * 3 + ["Unaddressed"] * 2
    assert len(prompts) == 2
    assert len(info["history"]) == 3


def test_preview_subtree_and_partial_failure(study, prompts, monkeypatch):
    from scraper.study_ui import reexplore
    child = study.create(passage_id="first")
    sibling = study.create(passage_id="second")
    study.action(child, "run")
    grand = study.create(child, passage_id="first")
    pruned = study.create(child, passage_id="first")
    for branch in (grand, sibling, pruned):
        study.action(branch, "run")
    study.action(pruned, "prune")
    changed = edit(study, read(study), "evidence", changes={"first": False})
    preview = read(study)["affected"]
    expected = {child["branch_id"]: child["revision_id"], grand["branch_id"]: grand["revision_id"]}
    assert {r["branch_id"]: r["revision_id"] for r in preview} == expected
    edit(study, changed, "re-explore", 409, descendants={})
    original = reexplore.child
    ran = []

    async def fail_one(state, *args):
        ran.append(state["branch_id"])
        if state["branch_id"] == child["branch_id"]:
            raise RuntimeError("offline")
        return await original(state, *args)

    monkeypatch.setattr(reexplore, "child", fail_one)
    monkeypatch.setattr(retrieval, "expand_low", lambda result, *args: result)
    results = edit(study, changed, "re-explore", descendants=expected)["results"]
    assert [r["status"] for r in results] == ["complete", "failed", "complete"], results
    assert ran == list(expected)
    assert study.branch(child)["revision_id"] == child["revision_id"]
    assert study.branch(grand)["parent_revision_id"] == child["revision_id"]
    assert study.branch(sibling)["revision_id"] == sibling["revision_id"]


def test_stop_repeat(study, prompts, monkeypatch):
    from scraper.study_ui import delve_run
    child = study.create(passage_id="first")
    study.action(child, "run")
    original = delve_run.investigate

    async def stop_after_search(*args, **kwargs):
        result = await original(*args, **kwargs)
        await asyncio.to_thread(edit, study, child, "stop")
        return result

    monkeypatch.setattr(delve_run, "investigate", stop_after_search)
    result = edit(study, child, "re-explore")["results"][0]
    assert result["status"] == "stopped"
    assert len(prompts) == 1
    assert study.branch(child)["commentary"]["paragraphs"]


def test_compact_inspection_and_original_decisions(study, monkeypatch):
    from scraper.study_ui import audit
    candidate = excerpt("extra", "Another quotation.")
    ref = audit.reference(retrieval._passage("excluded", candidate, "graph")) | {"number": 1}
    item = {"decision": "omitted", "relationship": ["A", "taught", "B"], "edge_id": "relationship-q",
            "endpoints": [study.teacher, study.pupil], "evidence": [ref]}
    op = {"kind": "graph", "hop": 1, "skipped": [{"decision": "duplicate", "source_ids": ["extra"]}],
          "batches": [{"outcome": "complete", "model": "gemma4:12b", "candidates": [item]},
                      {"outcome": "deadline", "model": "gemma4:12b", "candidates": [
                          item | {"decision": "deadline", "evidence": [ref | {"passage_id": "late"}]}]}]}
    with auth.connection() as db:
        db.execute("UPDATE research_runs SET record=? WHERE revision_id=?",
                   (json.dumps({"operations": [op]}), study.root))
    info = read(study)
    assert info["skipped"][0]["decision"] == "duplicate"
    assert "model" not in info["candidates"]["late"]
    edit(study, info, "evidence", 409, changes={"excluded": True})
    path = study.base + "/review/inspect?revision_id=" + study.root + "&passage_id=excluded"
    monkeypatch.setattr(locations, "_point", lambda key: candidate | {"text": "Wrong words here."})
    assert study.client.get(path).status_code == 404
    monkeypatch.setattr(locations, "_point", lambda key: candidate)
    assert study.client.get(path).json()["passage"]["quote"] == candidate["text"]
    monkeypatch.setattr(locations, "_point", Mock(side_effect=AssertionError))
    edit(study, info, "evidence", changes={"excluded": True, "first": False})
    assert "excluded" in read(study)["included"]
    assert read(study)["candidates"]["excluded"]["decision"] == "omitted"
    assert any(e["id"] == item["edge_id"] for e in study.get("/evidence")["result"]["graph"]["edges"])


def test_new_edition_requires_current_grant(study, monkeypatch):
    from scraper.study_ui import corrections, research
    with auth.connection() as db:
        for doc in ("A", "B"):
            db.execute("""INSERT INTO library_documents(id,owner,name,kind,title,sha256,created_at)
                          VALUES(?,?,'text','file','Test',?,'today')""", (doc, "reader" if doc == "A" else "admin", doc))
        db.execute("INSERT INTO document_grants VALUES ('grant','B','admin','reader','today',NULL)")
        corrections.publish(db, corrections.Mapping(collection="personal", old_revision="A", new_revision="B",
            old={"chunk_id": "first", "document_id": "A"}, edition="New",
            replacements=[{"chunk_id": "second", "document_id": "B"}]))
    orig = study.first | {"document_id": "A", "collection": "personal"}
    run = research.begin("reader", "Why?", {"documents": {"A": {"revision": "A"}}, "collections": []})
    run.checkpoint(result={"passages": [retrieval._passage("first", orig, "search", {"A": "First"})],
                           "graph": {"nodes": [], "edges": []}}, status="complete")
    study.base = "/api/research/" + run.session_id
    notice = read(study)["corrections"][0]
    with auth.connection() as db:
        db.execute("UPDATE document_grants SET revoked_at='now'")
    monkeypatch.setattr(locations, "_point", Mock(side_effect=AssertionError))
    assert not read(study)["corrections"]
    assert study.client.get(study.base + "/review/correction?correction_id=" + notice["id"]).status_code == 404


def test_selective_sync_preserves_local_choice_and_prior(study, prompts, monkeypatch):
    from scraper.study_ui import research
    additional = excerpt("third", "Third conviction.")
    run = research.begin("reader", "What is conviction?", {
        "model": "gemma4:12b", "collections": ["book-of-mormon"], "graph_collections": [],
        "expand": False, "effort": "low"})
    result = {"passages": [retrieval._passage(p["id"], p, "search") for p in (study.first, study.second, additional)],
              "graph": {"nodes": [], "edges": []}}
    run.checkpoint(result=result, status="complete")
    study.base = "/api/research/" + run.session_id
    initial = edit(study, read(study), "evidence", changes={"second": False, "third": False})
    study.root = edit(study, initial, "revise", model="gemma4:12b")["revision_id"]
    child = study.create(passage_id="second")
    retrieval.query_points.side_effect = lambda *a, **kw: [{"id": "first", "payload": study.first}]
    study.action(child, "run")
    local = edit(study, child, "evidence", changes={"first": True})
    revised = edit(study, read(study), "evidence", changes={"second": True, "third": True, "first": False})
    updated = edit(study, revised, "revise", model="gemma4:e4b")
    info = read(study, child)
    rows = info["changes"]["items"]
    assert len(rows) == 4 and any(r.get("discovered") and not r["proposed"] for r in rows)
    calls = len(prompts), retrieval.encode_query.call_count
    choices = {row["key"]: row["proposed"] is True for row in rows}
    edit(study, child | local, "sync", choices=choices, parent_revision_id=updated["revision_id"])
    info = read(study, child)
    assert info["manual"] == {"first": True}
    assert info["inherited_answer"] == study.root and set(info["included"]) == {"first", "second", "third"}
    assert (len(prompts), retrieval.encode_query.call_count) == calls


def test_uncited_exposure_and_omission(study, prompts, monkeypatch):
    child = study.create(passage_id="second")
    study.action(child, "run")
    changed = edit(study, child, "evidence", changes={"first": True})
    seen = []

    async def bare(url, payload, consume, cancelled, received):
        received()
        seen.append(json.loads(payload["messages"][1]["content"]))
        consume(json.dumps({"paragraphs": [{"text": "There are diverse accounts of faith.", "citations": [1]}]}))
        return {"done_reason": "stop"}

    monkeypatch.setattr(commentary, "_receive", bare)
    edit(study, child | changed, "revise", model="gemma4:12b")
    edit(study, read(study), "evidence", changes={"first": False})
    info = read(study, child)
    assert len(seen) == 2 and seen[1]["continuation"]["missing_excerpts"]
    assert len(info["coverage"]) == len(seen[0]["must_discuss"]) == 4
    assert all(r["status"] == "Unaddressed" for r in info["coverage"])
    assert "exposed" in {w["kind"] for w in info["warnings"]}
    assert "cited" not in {w["kind"] for w in info["warnings"]}


@pytest.mark.parametrize("target", [{"entity_id": "entity-one"}, {"edge_id": "relationship-one"}])
def test_repeat_graph_start_and_restore_tree(study, prompts, target):
    parent = study.create(passage_id="first", follow_up="Summarize this selection.")
    child = study.create(parent, follow_up="Why teach with patience?", **target)
    study.action(child, "run")
    before = study.branch(child)
    repeated = edit(study, child, "re-explore")["results"][0]
    assert repeated["status"] == "complete", repeated
    assert len(prompts) == 2
    assert prompts[0]["investigation"] == prompts[1]["investigation"]
    assert all(p["question"] == before["question"] for p in prompts)
    assert before["parent_question"] not in str(prompts)
    assert before["original_question"] not in str(prompts)
    updated = study.branch(child)
    assert updated["revision_id"] != child["revision_id"] and updated["start"] == before["start"]
    study.action(updated, "prune")
    edit(study, updated, "evidence", 409, changes={"first": False})
    study.action(updated, "restore")
    assert study.branch(child)["revision_id"] == repeated["revision_id"]
