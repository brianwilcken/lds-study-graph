"""Reopen private evidence and commentary through HTTP with a persistent, isolated SQLite file."""

from hashlib import sha256
import json
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from scraper.study_ui import app, auth, commentary, research, retrieval


BOOK = "book-of-mormon"
QUESTION = "What did Alma teach about faith?"
HEADERS = {"X-Study-Request": "1"}


def sign_in(browser, username="reader"):
    response = browser.post("/api/auth/login", headers=HEADERS,
                            json={"username": username, "password": "test password only"})
    assert response.status_code == 204


@pytest.fixture
def sources(tmp_path, monkeypatch):
    monkeypatch.setenv("LDS_STUDY_AUTH_DB", str(tmp_path / "workspace.sqlite3"))
    monkeypatch.setattr(app, "_MODE", "live")
    auth.initialize()
    with auth.connection() as db:
        for name, role in [("reader", "normal"), ("other", "elevated")]:
            salt = name.encode()
            db.execute("INSERT INTO users VALUES (?, ?, ?, ?)",
                       (name, role, salt, auth.password_hash("test password only", salt)))
    # Start with an existing account database, before any research tables.
    monkeypatch.setattr(retrieval, "ready_collections", lambda: {BOOK})
    first = {"title": "Alma", "reference": "Alma 32:21", "document_id": "doc",
             "collection": BOOK, "kind": "scripture", "chunk_id": "32-21",
             "chapter": 32, "verse_start": 21, "verse_end": 21, "source_revision": "edition-A",
             "text": "A quotation  with\nspacing and faith.", "content_hash": "index-version"}
    second = first | {"chunk_id": "32-22", "text": "Second result", "reference": "Alma 32:22"}
    points = [{"id": "z", "payload": first}, {"id": "a", "payload": second}]
    monkeypatch.setattr(retrieval, "_retrieve", lambda *_: points)

    faith = {"id": "f", "name": "Faith", "type": "concept"}
    hope = {"id": "h", "name": "Hope", "type": "concept"}
    graph = Mock()
    mention = {"id": "m", "text": "faith", "start": 30, "end": 35}
    graph.seeds.return_value = [{"passage_id": "z", "entities": [faith | {"mention": mention}]}]
    graph.neighbors.return_value = [{
        "source": faith, "target": hope, "relationship_id": "r", "predicate": "related_to",
        "direct_id": "z", "direct_span": first | mention,
        "extra": second | {"id": "e", "text": "result", "start": 7, "end": 13},
    }]
    monkeypatch.setattr(retrieval, "PassageGraph", lambda _, **kwargs: graph)
    return points, graph


@pytest.mark.parametrize("stream", [False, True])
def test_reopen_frozen_evidence_offline_after_restart(sources, monkeypatch, stream):
    points, graph = sources
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        monkeypatch.setattr(commentary, "answer", Mock(side_effect=app.AskWorkerUnavailable("offline")))
        response = browser.post("/api/search/stream" if stream else "/api/search",
                                headers=HEADERS, json={"question": QUESTION, "collections": [BOOK]})
        assert response.status_code == 200
        if stream:
            events = [json.loads(line) for line in response.iter_lines()]
            result = next(event["result"] for event in events if event["type"] == "hop")
            session_id = events[0]["session_id"]
        else:
            result = response.json()
            session_id = result["session_id"]
        row, = browser.get("/api/research").json()["sessions"]
        assert row["has_evidence"] and "result" not in row
        assert not row["has_answer"]
        assert row["status"] == ("partial" if stream else "complete")
        assert row["session_id"] == session_id

    points.reverse()
    points[1]["payload"]["text"] = "A new transcription."
    graph.neighbors.return_value.clear()
    offline = Mock(side_effect=AssertionError("unexpected live lookup"))
    for name in ("ready_collections", "_retrieve", "PassageGraph", "lookup", "search"):
        monkeypatch.setattr(retrieval, name, offline)
    monkeypatch.setattr(commentary, "answer", offline)
    with TestClient(app.app, base_url="https://testserver") as browser:
        url = f"/api/research/{session_id}/evidence"
        assert browser.get(url).status_code == 401
        sign_in(browser)
        assert browser.get("/api/workspace?catalog=false").status_code == 200
        record = browser.get(url).json()
        assert record["revision_id"] == row["revision_id"]
        assert record["question"] == QUESTION
        assert record["access_role"] == "normal" and record["acquired_at"]
        assert record["settings"]["collections"] == [BOOK]
        if stream:
            assert record["commentary"]["notice"] == events[-1]["notice"]
            assert "offline" in record["commentary"]["notice"]
            assert record["commentary"]["model"] is None
            assert record["commentary"]["paragraphs"] == record["commentary"]["evidence_ids"] == []
        else:
            assert record["commentary"] is None
        saved = record["result"]
        assert saved["graph"] == result["graph"]
        assert saved["passages"] == result["passages"]
        assert [p["id"] for p in saved["passages"]] == ["z", "a", "evidence-e"]
        first, _, extra = saved["passages"]
        assert first["quote"] == "A quotation  with\nspacing and faith."
        assert first["source"]["text_sha256"] == sha256(first["quote"].encode()).hexdigest()
        assert first["source"]["source_revision"] == "edition-A"
        assert first["source"]["document_id"] == "doc" and first["source"]["verse_start"] == 21
        assert extra["source"]["start"] == 7 and extra["source"]["end"] == 13
        mention, edge = saved["graph"]["edges"]
        assert mention["spans"][0]["passage_id"] == "z"
        assert edge["paths"] == [[mention["id"], edge["id"]]]
        assert [s["text"] for s in edge["spans"]] == ["faith", "result"]
        assert edge["spans"][0]["source"]["start"] == 30
        assert browser.get(url).json() == record
        assert len(browser.get("/api/research").json()["sessions"]) == 1
        sign_in(browser, "other")
        assert browser.get(url).status_code == 404
        assert browser.get("/api/research").json()["sessions"] == []
        offline.assert_not_called()


def test_old_entries_and_empty_results_are_distinct(sources):
    points, _ = sources
    points.clear()
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        old = research.begin("reader", QUESTION, {})
        old.finish("complete")
        assert browser.get(f"/api/research/{old.session_id}/evidence").status_code == 404
        response = browser.post("/api/search/stream", headers=HEADERS, json={"question": QUESTION})
        latest, original = browser.get("/api/research").json()["sessions"]
        assert latest["has_evidence"] and not original["has_evidence"]
        url = f'/api/research/{response.json()["session_id"]}/evidence'
        assert browser.get(url).json()["result"]["passages"] == []
        assert browser.get(url).json()["commentary"] is None


def test_saved_answer_preserves_prompt_order_and_citations_offline(sources, monkeypatch):
    points, _ = sources
    paragraphs = [
        {"text": "The second source qualifies the first.", "citations": ["a", "z"]},
        {"text": "The graph provides another example.", "citations": ["evidence-e"]},
    ]

    def answer(result, *, model, report, emit, cancelled):
        emit(paragraphs[0], model)
        emit(paragraphs[1], model)
        return {"model": model, "explanation": paragraphs, "notice": ""}

    monkeypatch.setattr(commentary, "answer", answer)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        response = browser.post("/api/search/stream", headers=HEADERS,
                                json={"question": QUESTION, "collections": [BOOK], "model": "gemma4:12b"})
        events = [json.loads(line) for line in response.iter_lines()]
        assert [e["paragraph"] for e in events if e["type"] == "commentary_paragraph"] == paragraphs
        assert events[-1]["explanation"] == paragraphs
        row, = browser.get("/api/research").json()["sessions"]
        assert row["has_answer"] and "commentary" not in row
        url = f'/api/research/{row["session_id"]}/evidence'
        before = browser.get(url).json()

    points.reverse()
    points[0]["payload"]["text"] = "Revised text"
    offline = Mock(side_effect=AssertionError("Saved answers must not call live services"))
    monkeypatch.setattr(commentary, "answer", offline)
    monkeypatch.setattr(retrieval, "lookup", offline)
    monkeypatch.setattr(retrieval, "PassageGraph", offline)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        record = browser.get(url).json()
        assert record == before
        assert record["question"] == QUESTION
        assert record["revision_id"] == row["revision_id"]
        saved = record["commentary"]
        assert saved["created_at"] and saved["model"] == "gemma4:12b"
        assert saved["paragraphs"] == paragraphs
        assert saved["evidence_ids"] == ["z", "a", "evidence-e"]
        assert saved["unresolved"] == [] and not saved["notice"]
        passages = {p["id"]: p["quote"] for p in record["result"]["passages"]}
        assert [passages[pid] for pid in saved["paragraphs"][0]["citations"]] == [
            "Second result", "A quotation  with\nspacing and faith.",
        ]
        # Simulate a missing target in only the isolated copy of the old evidence.
        record["result"]["passages"].pop(0)
        with auth.connection() as db:
            db.execute("UPDATE research_evidence SET result=? WHERE revision_id=?",
                       (json.dumps(record["result"]), row["revision_id"]))
        broken = browser.get(url).json()["commentary"]
        assert broken["unresolved"] == ["z"]
        assert broken["paragraphs"] == paragraphs
        assert broken["evidence_ids"] == saved["evidence_ids"]
        assert len(browser.get("/api/research").json()["sessions"]) == 1
        sign_in(browser, "other")
        assert browser.get(url).status_code == 404
        offline.assert_not_called()


def test_partial_commentary_keeps_emitted_text_and_notice(sources, monkeypatch):
    paragraph = {"text": "Only the first paragraph finished.", "citations": ["z"]}

    def answer(result, *, model, report, emit, cancelled):
        emit(paragraph, model)
        raise app.AskWorkerUnavailable("Worker interrupted.")

    monkeypatch.setattr(commentary, "answer", answer)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        response = browser.post("/api/search/stream", headers=HEADERS,
                                json={"question": QUESTION, "model": "gemma4:e4b", "expand": False})
        final = json.loads(list(response.iter_lines())[-1])
        record = browser.get(f'/api/research/{final["session_id"]}/evidence').json()
        assert record["status"] == "partial"
        saved = record["commentary"]
        assert saved["model"] == "gemma4:e4b"
        assert saved["paragraphs"] == final["explanation"] == [paragraph]
        assert saved["notice"] == final["notice"]
        assert "Worker interrupted" in saved["notice"]
        assert saved["evidence_ids"] == ["z", "a"]


def test_trace_query_through_ranking_prompt_and_citation(sources, monkeypatch):
    from unittest.mock import AsyncMock, MagicMock

    import httpx
    from scraper.study_ui import ask_workers, audit, exploration

    _, graph = sources
    model = "gemma4:12b"
    worker = ask_workers.BIG_FOUR[0]
    monkeypatch.setattr(ask_workers, "commentary_models", lambda *_: {worker: model})
    row = graph.neighbors.return_value[0]

    def candidate(number):
        excerpt = row["extra"] | {"id": str(number), "text": f"Candidate words {number}"}
        return row | {"relationship_id": str(number), "excerpts": [{"direct_id": None, "excerpt": excerpt}]}

    graph.candidates.side_effect = [[candidate(1), candidate(1), candidate(2), candidate(3)], []]
    rank_response = Mock()
    rank_response.json.return_value = {"message": {"content": json.dumps({"picks": [
        {"candidate_id": 1, "evidence_ids": [1], "score": 5},
        {"candidate_id": 2, "evidence_ids": [2], "score": 4},
    ]})}}
    rank = AsyncMock(return_value=rank_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", rank)
    response = MagicMock()
    response.__aenter__.return_value = response
    content = json.dumps({"paragraphs": [{"text": "A supported answer.", "citations": [3]}]})
    response.aiter_lines.return_value.__aiter__.return_value = [json.dumps({"message": {"content": content}, "done": True})]
    write = Mock(return_value=response)
    monkeypatch.setattr(httpx.AsyncClient, "stream", write)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        response = browser.post("/api/search/stream", headers=HEADERS, json={
            "question": QUESTION, "collections": [BOOK], "effort": "medium", "model": model})
        events = [json.loads(line) for line in response.iter_lines()]
        assert all(e["type"] != "audit" for e in events)
        url = "/api/research/" + events[0]["session_id"]
        saved = browser.get(url + "/evidence").json()
        trace = saved["run_record"]
        assert trace == browser.get(url + "/record").json()["run_record"]
        assert trace["revision_id"] == saved["revision_id"]
        search, hop, last, answer = trace["operations"]
        assert [op["kind"] for op in trace["operations"]] == ["search", "graph", "graph", "commentary"]
        batch, = hop["batches"]
        assert len({op["operation_id"] for op in [*trace["operations"], batch]}) == 5
        for op in [*trace["operations"], batch]:
            assert op["outcome"] == "complete" and op["started_at"] <= op["ended_at"]
            assert op["input_version"] and op["output_version"]
        for previous, current in zip(trace["operations"], trace["operations"][1:]):
            assert previous["output_version"] == current["input_version"]
        assert search["passage_ids"] == ["z", "a"]
        assert search["sources"][0]["source_revision"] == "edition-A"
        assert search["settings"]["passage_limit"] == 8
        assert hop["settings"]["hop_limit"] == 3 and hop["settings"]["time_limit_seconds"] == 45
        assert hop["seed_ids"] == hop["known_ids"] == search["passage_ids"]
        assert hop["skipped"][0]["decision"] == "duplicate"
        assert batch["model"] == answer["model"] == model
        ranking_input = json.loads(rank.call_args.kwargs["json"]["messages"][1]["content"])
        assert batch["input_version"] == audit.version(ranking_input)
        assert len(ranking_input["candidates"]) == 3
        selected, also_selected, omitted = batch["candidates"]
        assert selected["score"] == 5 and selected["decision"] == "retained"
        assert omitted["decision"] == "omitted" and "score" not in omitted
        assert "Candidate words" not in json.dumps(trace)
        assert omitted["evidence"][0]["id"] == "3"
        pid = selected["evidence"][0]["passage_id"]
        link = next(link for link in hop["links"] if link["edge_id"] == selected["edge_id"])
        assert link["paths"] == [["mention-passage-z-entity-f", "relationship-1"]]
        assert link["passage_ids"] == [pid]
        payload = write.call_args.kwargs["json"]
        prompt = json.loads(payload["messages"][1]["content"])
        assert answer["attempts"][0]["prompt_version"] == audit.version([payload["messages"][0]["content"], prompt])
        assert [p["text"] for p in prompt["excerpts"]] == [" ".join(p["quote"].split()) for p in saved["result"]["passages"]]
        assert answer["evidence_ids"][2] == pid
        assert answer["citations"] == [{"paragraph": 1, "passage_ids": [pid]}]
        assert also_selected["evidence"][0]["passage_id"] in answer["evidence_ids"]
        assert answer["relationship_ids"] == ["relationship-1", "relationship-2"]
        sign_in(browser, "other")
        assert browser.get(url + "/record").status_code == 404

    monkeypatch.setitem(exploration.BUDGETS, "medium", (99, 999))
    with TestClient(app.app, base_url="https://testserver") as browser:
        assert browser.get(url + "/record").status_code == 401
        sign_in(browser)
        assert browser.get(url + "/evidence").json() == saved
        rank.assert_awaited_once()
        write.assert_called_once()


def test_run_record_without_model_ranking_or_confirmed_prompt(sources, monkeypatch):
    monkeypatch.setattr(commentary, "answer", Mock(side_effect=app.AskWorkerUnavailable("offline")))
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        for suffix in ("", "/stream"):
            response = browser.post("/api/search" + suffix, headers=HEADERS, json={
                "question": QUESTION, "collections": [BOOK], "model": "gemma4:12b"})
            url = "/api/research/" + json.loads(next(response.iter_lines()))["session_id"]
            record = browser.get(url + "/record").json()["run_record"]
            search, hop, *other = record["operations"]
            assert search["model"] is hop["model"] is None
            assert hop["settings"]["ranking"] is False
            assert hop["batches"] == [] and '"score"' not in json.dumps(record)
            assert hop["links"][-1]["passage_ids"] == ["z", "evidence-e"]
            if suffix:
                answer, = other
                assert answer["model"] is None and answer["outcome"] == "unavailable"
                assert answer["evidence_ids"] == answer["attempts"] == []
            else:
                assert not other
        with auth.connection() as db:
            db.execute("DELETE FROM research_runs")
        assert browser.get(url + "/evidence").json()["run_record"] is None
        assert browser.get(url + "/record").status_code == 404


def test_locate_passage_and_graph_spans_after_restart(sources, monkeypatch):
    from scraper.study_ui import locations

    points, _ = sources
    payload = points[0]["payload"]
    payload.update(section_id="section", passage_order=4)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        result = browser.post("/api/search", headers=HEADERS,
                              json={"question": QUESTION, "collections": [BOOK]}).json()
        url = "/api/research/" + result["session_id"] + "/passage"
    lookup = Mock(return_value=payload)
    monkeypatch.setattr(locations, "_point", lookup)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser, "other")
        assert browser.get(url, params={"passage_id": "z"}).status_code == 404
        sign_in(browser)
        assert browser.get(url, params={"passage_id": "outsider"}).status_code == 404
        assert browser.get(url, params={"passage_id": "z", "edge_id": "missing"}).status_code == 404
        lookup.assert_not_called()
        direct = browser.get(url, params={"passage_id": "z"}).json()
        assert direct["text"] == payload["text"] and direct["source"]["passage_order"] == 4
        for edge in result["graph"]["edges"]:
            matched = browser.get(url, params={"passage_id": "z", "edge_id": edge["id"]}).json()
            assert matched["source"] == direct["source"]
            assert matched["text"][matched["start"]:matched["end"]] == "faith"
        lookup.return_value = payload | {"source_revision": "edition-B"}
        assert browser.get(url, params={"passage_id": "z"}).status_code == 404
        lookup.return_value = payload | {"text": "faith but different wording"}
        assert browser.get(url, params={"passage_id": "z"}).status_code == 404
