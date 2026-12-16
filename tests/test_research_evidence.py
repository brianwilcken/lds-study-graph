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
    worker = ask_workers.LLM_ENDPOINTS[0]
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
        counts = [event["active_workers"] for event in events if event["type"] == "exploration_progress"]
        assert 1 in counts and all(isinstance(count, int) for count in counts)
        assert ask_workers.worker_name(worker) not in response.text
        url = "/api/research/" + events[0]["session_id"]
        saved = browser.get(url + "/evidence").json()
        trace = saved["run_record"]
        assert trace == browser.get(url + "/record").json()["run_record"]
        assert trace["revision_id"] == saved["revision_id"]
        search, hop, last, answer = trace["operations"]
        assert [op["kind"] for op in trace["operations"]] == ["search", "graph", "graph", "commentary"]
        batch, = hop["batches"]
        assert all("worker" not in attempt for op in (batch, answer) for attempt in op["attempts"])
        # Records saved by earlier releases must also be safe to reopen or inherit.
        legacy = json.loads(json.dumps(trace))
        for step in (legacy["operations"][1]["batches"][0], legacy["operations"][-1]):
            step["attempts"][0]["worker"] = ask_workers.worker_name(worker)
        with auth.connection() as db:
            db.execute("UPDATE research_runs SET record=? WHERE revision_id=?",
                       (json.dumps(legacy), saved["revision_id"]))
        for endpoint in ("/record", "/evidence"):
            assert browser.get(url + endpoint).json()["run_record"] == trace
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
        child = browser.post(url + "/branches", headers=HEADERS, json={
            "parent_revision_id": saved["revision_id"], "passage_id": "z"}).json()
        inherited = browser.get(url + "/branches/" + child["branch_id"]).json()
        assert inherited["settings"] == saved["settings"] and inherited["model"] == model
        assert inherited["excluded"] == [{"edge_id": omitted["edge_id"], "evidence": omitted["evidence"][0],
                                         "decision": "omitted"}]
        assert inherited["run_record"] == trace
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


def test_context_in_unsorted_ten_passage_document_from_search_and_graph(sources, monkeypatch):
    from scraper.study_ui import locations

    points, _ = sources
    anchor = points[0]["payload"]
    anchor.update(passage_order=2, section_type="unknown")
    rows = [anchor if i == 2 else anchor | {"passage_order": i, "text": f"Paragraph {i}", "chunk_id": str(i)}
            for i in range(10, 0, -1)]

    def read(path, query):
        if path == "/points":
            assert query["ids"] == [anchor["chunk_id"]]
            return [{"id": anchor["chunk_id"], "payload": anchor}]
        assert path == "/points/scroll"
        must = query["filter"]["must"]
        assert {"is_empty": {"key": "section_id"}} in must
        assert {"key": "document_id", "match": {"value": "doc"}} in must
        assert {"key": "source_revision", "match": {"value": "edition-A"}} in must
        bounds = next(c["range"] for c in must if c.get("key") == "passage_order")
        assert bounds["gte"] == 1 and query["limit"] == 2 * (bounds["lte"] - 2) + 1
        return {"points": [{"payload": r} for r in rows if r["passage_order"] <= bounds["lte"]]}

    lookup = Mock(side_effect=read)
    monkeypatch.setattr(locations, "_read", lookup)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        result = browser.post("/api/search", headers=HEADERS,
                              json={"question": QUESTION, "collections": [BOOK]}).json()
        url = "/api/research/" + result["session_id"]
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        for n in (-1, 11):
            assert browser.get(url + f"/passage?passage_id=z&window={n}").status_code == 422
        lookup.assert_not_called()
        direct = browser.get(url + "/passage?passage_id=z&window=0").json()
        assert direct["before"] == direct["after"] == [] and lookup.call_count == 1
        edges = [e["id"] for e in result["graph"]["edges"] if "z" in e["evidence"]]
        assert len(edges) == 2
        for edge in [None, *edges]:
            params = {"passage_id": "z", "window": 3}
            if edge:
                params["edge_id"] = edge
            hit = browser.get(url + "/passage", params=params).json()
            assert [r["text"] for r in hit["before"]] == ["Paragraph 1"]
            assert [r["passage_order"] for r in hit["after"]] == [3, 4, 5]
            assert hit["text"][hit["start"]:hit["end"]] == ("faith" if edge else anchor["text"])
        assert "Paragraph 1" not in browser.get(url + "/evidence").text


@pytest.mark.parametrize("barrier", [
    {"section_id": "other"}, {"section_id": None}, {"source_revision": "other"},
    {"document_id": "other"}, {"collection": "personal"}, {"section_archived": True},
])
def test_context_stops_at_boundaries_even_if_more_distant_passages_match(monkeypatch, barrier):
    from scraper.study_ui import locations

    anchor = dict(document_id="doc", collection=BOOK, source_revision="A", section_id="chapter",
                  chunk_id="page5", passage_order=5, text="Chosen")
    rows = [anchor | {"passage_order": i, "chunk_id": f"page{i}"} for i in (6, 3, 5, 2, 7, 4)]
    rows[0].update(barrier)
    read = Mock(return_value={"points": [{"payload": row} for row in rows]})
    monkeypatch.setattr(locations, "_read", read)
    before, after = locations._neighbors(anchor, 3)
    assert [p["passage_order"] for p in before] == [2, 3, 4]
    assert after == []
    query = read.call_args.args[1]["filter"]
    assert {"key": "section_id", "match": {"value": "chapter"}} in query["must"]
    assert {"key": "section_archived", "match": {"value": True}} in query["must_not"]
    read.return_value["points"].append({"payload": rows[-1].copy()})
    assert locations._neighbors(anchor, 3) == ([], [])
    read.reset_mock()
    assert locations._neighbors(anchor | {"section_archived": True}, 3) == ([], [])
    read.assert_not_called()


def test_context_trims_only_verified_conference_overlap(monkeypatch):
    from scraper.study_ui import locations

    body = "Beginning 🌿 faith and hope repeated faith end"
    base = dict(collection="general-conference", source_revision="A", talk_id="talk", section_id="speech")
    rows = [base | dict(chunk_id=str(i), passage_order=i, text=body[a:b], start=a, end=b)
            for i, (a, b) in enumerate([(0, 17), (10, 30), (22, len(body))], 1)]
    read = Mock(return_value={"points": [{"payload": row} for row in rows]})
    monkeypatch.setattr(locations, "_read", read)
    before, after = locations._neighbors(rows[1], 3)
    assert before[0]["text"] + rows[1]["text"] + after[0]["text"] == body
    assert {"key": "talk_id", "match": {"value": "talk"}} in read.call_args.args[1]["filter"]["must"]
    rows[2]["talk_id"] = "another"
    rows[0]["text"] = "unexpected wording"
    assert locations._neighbors(rows[1], 3) == ([], [])


def test_graph_span_in_conference_overlap_uses_the_cited_search_window(monkeypatch):
    from scraper.study_ui import locations

    base = dict(collection="general-conference", source_revision="talk", talk_id="talk",
                section_id="speech", kind="conference_talk")
    first = base | dict(chunk_id="a", passage_order=1, text="Intro 🌿 faith", start=0, end=13)
    second = base | dict(chunk_id="b", passage_order=2, text="faith and hope", start=8, end=22)
    selected = retrieval._passage("search", first, "search")
    evidence = retrieval._source(second | dict(text="faith", start=8, end=13))
    edge = dict(id="relationship", spans=[dict(passage_id="search", text="faith", source=evidence)])
    saved = {"passages": [selected], "graph": {"edges": [edge]}}
    monkeypatch.setattr(locations, "_point", Mock(return_value=first))
    monkeypatch.setattr(locations, "_read", Mock(return_value={"points": [{"payload": first}, {"payload": second}]}))
    hit = locations.resolve(saved, {"role": "normal"}, "search", window=3)
    span = locations.resolve(saved, {"role": "normal"}, "search", "relationship", window=3)
    assert hit["passage_id"] == span["passage_id"]
    assert hit["after"] == span["after"] and hit["after"][0]["text"] == " and hope"
    assert span["text"][span["start"]:span["end"]] == "faith"
    assert evidence["chunk_id"] == "b"


def test_context_lists_overlapping_verses_once_and_preserves_selected_reference(monkeypatch):
    from scraper.study_ui import locations

    base = dict(collection=BOOK, kind="scripture", document_id="doc", section_id="chapter",
                source_revision="A", chapter=32)
    rows = [base | dict(chunk_id=str(i), passage_order=i, verse_start=a, verse_end=b,
                        text="\n".join(f"{n} Verse text." for n in range(a, b + 1)),
                        reference=f"Alma 32:{a}–{b}") for i, (a, b) in enumerate([(1, 3), (3, 5), (5, 6)], 1)]
    monkeypatch.setattr(locations, "_read", Mock(return_value={"points": [{"payload": r} for r in rows]}))
    before, after = locations._neighbors(rows[1], 3)
    assert before[0]["reference"] == "Alma 32:1–2" and after[0]["reference"] == "Alma 32:6"
    assert rows[1]["reference"] == "Alma 32:3–5"
    assert "\n".join([before[0]["text"], rows[1]["text"], after[0]["text"]]) == "\n".join(
        f"{n} Verse text." for n in range(1, 7))


@pytest.mark.parametrize("reason", ["length", "stop"])
def test_commentary_recovers_cutoff_once_and_records_usage(sources, monkeypatch, reason):
    from unittest.mock import MagicMock

    from scraper.study_ui import ask_workers

    worker = ask_workers.LLM_ENDPOINTS[0]
    monkeypatch.setattr(ask_workers, "commentary_models", lambda *_: {worker: "gemma4:e4b"})
    first = {"text": "Alma teaches about faith.", "citations": [1]}
    cut = {"text": "The first principle leads us to", "citations": [2]}
    finished = {"text": "The first principle leads us to act.", "citations": [2]}

    def response(text, stop, tokens):
        stream = MagicMock()
        stream.__aenter__.return_value = stream
        stream.aiter_lines.return_value.__aiter__.return_value = [
            json.dumps({"message": {"content": text}, "done": True, "done_reason": stop,
                        "prompt_eval_count": tokens, "eval_count": tokens // 2})]
        return stream

    initial = json.dumps({"paragraphs": [first, cut]})
    if reason == "length":
        initial = initial[:initial.index('to",') + 2]
    repaired = json.dumps({"paragraphs": [first, {"text": "Unsupported.", "citations": [99]}, finished]})
    post = Mock(side_effect=[response(initial, reason, 220), response(repaired, "stop", 310)])
    monkeypatch.setattr(commentary.httpx.AsyncClient, "stream", post)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        response = browser.post("/api/search/stream", headers=HEADERS, json={
            "question": QUESTION, "collections": [BOOK], "expand": False})
        events = [json.loads(line) for line in response.iter_lines()]
        streamed = [e["paragraph"] for e in events if e["type"] == "commentary_paragraph"]
        assert events[-1]["explanation"] == streamed == [
            {"text": first["text"], "citations": ["z"]}, {"text": finished["text"], "citations": ["a"]}]
        assert events[-1]["notice"] == ""
        url = "/api/research/" + events[0]["session_id"]
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        saved = browser.get(url + "/evidence").json()
        assert saved["commentary"]["paragraphs"] == streamed
        assert saved["status"] == "complete"
        op = saved["run_record"]["operations"][-1]
        original, retry = op["attempts"]
        assert original["done_reason"] == reason and retry["done_reason"] == "stop"
        assert original["outcome"] == ("output_limit" if reason == "length" else "unfinished_sentence")
        assert retry["outcome"] == "complete" and retry["continuation"] and not original["continuation"]
        assert original["input_tokens"] == 220 and original["output_tokens"] == 110
        assert retry["input_tokens"] == 310 and retry["output_tokens"] == 155
        assert cut["text"] not in json.dumps(op)
        assert retry["prompt_version"] != original["prompt_version"]
        sent, resumed = [call.kwargs["json"] for call in post.call_args_list]
        assert sent["options"]["num_predict"] == 4096
        assert sent["format"]["properties"]["paragraphs"]["maxItems"] == 16
        assert resumed["format"]["properties"]["paragraphs"]["maxItems"] == 15
        more = json.loads(resumed["messages"][1]["content"])
        assert cut["text"] in more.pop("continuation")["unfinished"]
        assert more == json.loads(sent["messages"][1]["content"])


def test_delve_tree_freezes_the_launching_revision_and_reopens_offline(sources, monkeypatch):
    from scraper.study_ui import locations

    def answer(result, **kwargs):
        return {"model": kwargs["model"], "explanation": [{"text": "Answer.", "citations": ["z"]}], "notice": ""}

    monkeypatch.setattr(commentary, "answer", answer)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        response = browser.post("/api/search/stream", headers=HEADERS,
                                json={"question": QUESTION, "collections": [BOOK], "model": "gemma4:12b"})
        sid = json.loads(response.text.splitlines()[0])["session_id"]
        base = "/api/research/" + sid
        url = base + "/branches"
        root = browser.get(base + "/evidence").json()
        assert browser.get(url).json()["branches"] == []
        parent = {"parent_revision_id": root["revision_id"], "passage_id": "z"}
        assert browser.post(url, json=parent).status_code == 403
        for extra, code in [({"parent_revision_id": "0" * 32}, 409), ({"edge_id": "absent"}, 404),
                            ({"passage_id": "absent"}, 404), ({"follow_up": "x" * 1201}, 422),
                            ({"quote": "fake"}, 422), ({"settings": {}}, 422), ({"window": 11}, 422)]:
            assert browser.post(url, headers=HEADERS, json=parent | extra).status_code == code

        offline = Mock(side_effect=AssertionError("Saving a branch must not start any retrieval or inference"))
        for module, method in [(retrieval, "lookup"), (retrieval, "PassageGraph"),
                               (locations, "_point"), (commentary, "answer")]:
            monkeypatch.setattr(module, method, offline)

        def create(payload):
            response = browser.post(url, headers=HEADERS, json=payload)
            assert response.status_code == 201, response.text
            return browser.get(url + "/" + response.json()["branch_id"]).json()

        first = create(parent | {"follow_up": "  What does Alma say?  ", "window": 5})
        assert first["status"] == "pending" and first["question"] == "What does Alma say?"
        assert first["original_question"] == first["parent_question"] == QUESTION
        assert first["parent_revision_id"] == root["revision_id"] and first["parent_id"] is None
        assert first["start"]["quote"] == root["result"]["passages"][0]["quote"]
        assert first["start"]["source"]["end"] == len(first["start"]["quote"])
        assert first["model"] == "gemma4:12b" and first["settings"] == root["settings"]
        assert first["result"] == root["result"] and first["run_record"] == root["run_record"]
        assert first["commentary"] == root["commentary"] and first["commentary_ref"]
        assert first["included"] == ["z", "a", "evidence-e"]
        assert first["excluded"] == [] and first["overrides"] == {}
        second = create(parent | {"passage_id": "evidence-e", "follow_up": "Another angle?"})
        assert second["start"]["origin"] == "graph" and second["start"]["quote"] == "result"
        assert browser.get(base + "/evidence").json() == root
        # Simulate an edit and a later commentary version with the same underlying root row.
        with auth.connection() as db:
            assert db.execute("SELECT count(*) FROM research_snapshots").fetchone()[0] == 1
            db.execute("UPDATE research_revisions SET question='Changed', settings='{}'")
            db.execute("UPDATE research_commentary SET paragraphs='[]'")
            db.execute("UPDATE research_evidence SET result=?", (json.dumps({
                "passages": [], "graph": {"nodes": [], "edges": []}}),))
        edge = next(e["id"] for e in root["result"]["graph"]["edges"] if e["id"].startswith("relationship-"))
        grand = create({"parent_id": first["branch_id"], "parent_revision_id": first["revision_id"],
                        "passage_id": "z", "edge_id": edge, "follow_up": "  "})
        assert grand["question"] == first["question"] and grand["follow_up"] is None
        assert grand["original_question"] == QUESTION
        assert grand["parent_question"] == first["question"] and grand["context_window"] == 5
        assert grand["start"]["quote"] == "faith" and grand["start"]["source"]["start"] == 30
        assert grand["snapshot_id"] == first["snapshot_id"] == second["snapshot_id"]
        assert grand["result"] == root["result"] and grand["commentary_ref"] == first["commentary_ref"]
        assert len(browser.get("/api/research").json()["sessions"]) == 1

    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        tree = browser.get(url).json()
        assert tree["root"]["question"] == "Changed"
        assert [b["branch_id"] for b in tree["branches"]] == [b["branch_id"] for b in (first, second, grand)]
        assert [b["parent_id"] for b in tree["branches"]] == [None, None, first["branch_id"]]
        for saved in first, second, grand:
            assert browser.get(url + "/" + saved["branch_id"]).json() == saved
        offline.assert_not_called()
        monkeypatch.setattr(locations, "_point", Mock(return_value=sources[0][0]["payload"]))
        hit = browser.get(base + "/passage", params={"branch_id": grand["branch_id"],
                          "passage_id": "z", "edge_id": edge}).json()
        assert hit["text"][hit["start"]:hit["end"]] == "faith"
        sign_in(browser, "other")
        assert browser.get(url).status_code == 404
        assert browser.get(url + "/" + first["branch_id"]).status_code == 404
        assert browser.post(url, headers=HEADERS, json=parent).status_code == 404
        assert browser.post(url, headers=HEADERS, json=parent | {"parent_id": first["branch_id"]}).status_code == 404


def test_delve_preserves_overrides_and_rejects_another_session_as_parent(sources):
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        query = {"question": QUESTION, "collections": [BOOK], "follow_other_sources": True}
        sessions = [browser.post("/api/search", headers=HEADERS, json=query).json()["session_id"]
                    for _ in range(2)]
        first, second = ("/api/research/" + sid for sid in sessions)
        with auth.connection() as db:
            db.execute("""UPDATE research_revisions
                          SET settings = json_set(settings, '$.overrides', json(?))
                          WHERE session_id = ?""", (json.dumps({"context_window": 4}), sessions[0]))
        root = browser.get(first + "/evidence").json()
        mention = next(e for e in root["result"]["graph"]["edges"] if e["label"] == "mentions")
        request = {"passage_id": "z", "edge_id": mention["id"], "parent_revision_id": root["revision_id"]}
        child = browser.post(first + "/branches", headers=HEADERS, json=request).json()
        saved = browser.get(first + "/branches/" + child["branch_id"]).json()
        assert saved["question"] == saved["original_question"] == QUESTION
        assert saved["start"]["quote"] == "faith" and saved["start"]["source"]["end"] == 35
        assert saved["settings"]["follow_other_sources"] and saved["overrides"] == {"context_window": 4}
        assert saved["context_window"] == 4
        assert saved["model"] == commentary.default_model()
        assert browser.get(second + "/branches/" + child["branch_id"]).status_code == 404
        request.update(parent_id=child["branch_id"], parent_revision_id=child["revision_id"])
        assert browser.post(second + "/branches", headers=HEADERS, json=request).status_code == 404
        assert browser.get(second + "/branches").json()["branches"] == []


def test_delve_settings_survive_new_presets_and_parent_revisions(sources, monkeypatch):
    monkeypatch.delenv("LDS_DELVE_PRESETS", raising=False)

    def create(parent, **choices):
        data = {"passage_id": "z", "parent_revision_id": parent["revision_id"],
                "parent_id": parent.get("branch_id"), **choices}
        response = browser.post(url, headers=HEADERS, json=data)
        assert response.status_code == 201, response.text
        return browser.get(url + "/" + response.json()["branch_id"]).json()

    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        result = browser.post("/api/search", headers=HEADERS, json={
            "question": QUESTION, "collections": [BOOK], "follow_other_sources": True, "model": "gemma4:12b",
        }).json()
        base = "/api/research/" + result["session_id"]
        url = base + "/branches"
        root = browser.get(base + "/evidence").json()
        catalog = browser.get("/api/workspace?catalog=false").json()["delve"]
        presets = catalog["presets"]
        assert set(presets) == {"low", "medium", "high"}
        assert len(catalog["controls"]) == 6
        assert create(root)["retrieval"]["effective"] == presets["low"]
        assert create(root, preset="high")["retrieval"]["effective"] == presets["high"]
        custom = {"semantic_depth": 25, "context_window": 0}
        parent = create(root, preset="medium", overrides=custom)
        assert parent["retrieval"] == {
            "preset": "medium", "defaults": presets["medium"], "overrides": custom,
            "effective": presets["medium"] | custom, "model": "gemma4:12b",
        }
        original = create(parent)
        assert original["retrieval"] == parent["retrieval"]
        changes = {"graph_hops": 2, "candidate_limit": 52}
        revised = create(parent, overrides=changes)
        assert revised["retrieval"]["overrides"] == custom | changes
        assert revised["retrieval"]["effective"] == presets["medium"] | custom | changes
        assert browser.get(base + "/evidence").json() == root
        edit = url + "/" + parent["branch_id"] + "/settings"
        update = {"revision_id": parent["revision_id"], "model": "gemma4:26b",
                  "overrides": {"time_limit_seconds": 180, "relevance_threshold": 5}}
        assert browser.post(edit, json=update).status_code == 403
        response = browser.post(edit, headers=HEADERS, json=update)
        assert response.status_code == 200
        assert response.json()["revision_id"] != parent["revision_id"]
        assert browser.post(edit, headers=HEADERS, json=update).status_code == 409
        assert browser.post(url, headers=HEADERS, json={
            "parent_id": parent["branch_id"], "parent_revision_id": parent["revision_id"],
            "passage_id": "z"}).status_code == 409
        sign_in(browser, "other")
        assert browser.post(edit, headers=HEADERS, json=update).status_code == 404

    monkeypatch.setenv("LDS_DELVE_PRESETS", json.dumps({"medium": {"graph_hops": 6, "context_window": 6}}))
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        for child in (original, revised):
            assert browser.get(url + "/" + child["branch_id"]).json() == child
            assert child["settings"] == root["settings"] and child["settings"]["follow_other_sources"]
            assert child["model"] == "gemma4:12b" and child["context_window"] == 0
            assert child["parent_revision_id"] == parent["revision_id"]
            assert create(child)["retrieval"] == child["retrieval"]
        latest = browser.get(url + "/" + parent["branch_id"]).json()
        future = create(latest)
        assert future["model"] == "gemma4:26b"
        assert future["retrieval"]["effective"] == presets["medium"] | custom | update["overrides"]
        assert future["parent_revision_id"] == latest["revision_id"]
        reset = create(revised, preset="medium")
        assert reset["retrieval"]["overrides"] == {}
        assert reset["retrieval"]["effective"] == presets["medium"] | {"graph_hops": 6, "context_window": 6}
        assert reset["context_window"] == 6
        with auth.connection() as db:
            previous = db.execute("SELECT retrieval FROM research_branch_settings WHERE revision_id=?",
                                  (parent["revision_id"],)).fetchone()
            assert json.loads(previous[0]) == parent["retrieval"]
            assert db.execute("SELECT count(*) FROM research_snapshots").fetchone()[0] == 1


def test_delve_validates_controls_and_upgrades_legacy_context_once(sources, monkeypatch):
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        result = browser.post("/api/search", headers=HEADERS, json={
            "question": QUESTION, "collections": [BOOK], "effort": "medium", "expand": False,
        }).json()
        base = "/api/research/" + result["session_id"]
        url = base + "/branches"
        root = browser.get(base + "/evidence").json()
        data = {"passage_id": "z", "parent_revision_id": root["revision_id"]}
        catalog = browser.get("/api/workspace").json()["delve"]
        invalid = [{"preset": "huge"}, {"model": "unknown"}, {"scope": {}}, {"overrides": {"extra": 1}},
                   {"window": 2, "overrides": {"context_window": 1}}]
        for key, spec in catalog["controls"].items():
            invalid.extend({"overrides": {key: value}} for value in
                           [spec["minimum"] - 1, spec["maximum"] + 1, None, True, "3", 1.5])
        for extra in invalid:
            assert browser.post(url, headers=HEADERS, json=data | extra).status_code == 422, extra
        stale = data | {"preview": catalog["presets"]["high"]}
        assert browser.post(url, headers=HEADERS, json=stale).status_code == 409
        assert browser.get(url).json()["branches"] == []
        new = browser.post(url, headers=HEADERS, json=data | {"window": 7}).json()
        child = url + "/" + new["branch_id"]
        with auth.connection() as db:
            db.execute("DROP TABLE research_branch_settings")

    monkeypatch.setenv("LDS_DELVE_PRESETS", '{"medium":{"candidate_limit":60}}')
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        saved = browser.get(child).json()
        assert saved["revision_id"] == new["revision_id"]
        assert saved["retrieval"]["preset"] == "medium"
        assert saved["retrieval"]["effective"]["candidate_limit"] == 60
        assert saved["retrieval"]["overrides"] == {"context_window": 7}
        assert saved["context_window"] == 7
    monkeypatch.delenv("LDS_DELVE_PRESETS")
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        assert browser.get(child).json() == saved


@pytest.mark.parametrize("config", ['{"low":{"unknown":3}}', '{"medium":{"graph_hops":0}}',
                                    '{"high":{"context_window":true}}', '{"extreme":{}}', '[]'])
def test_delve_rejects_invalid_operator_defaults(monkeypatch, config):
    from scraper.study_ui import delve_settings

    monkeypatch.setenv("LDS_DELVE_PRESETS", config)
    with pytest.raises(ValueError):
        delve_settings.presets()


def _passage_branch(browser, *, edge=False, **limits):
    response = browser.post("/api/search", headers=HEADERS, json={
        "question": QUESTION, "collections": [BOOK], "expand": edge, "follow_other_sources": True})
    base = "/api/research/" + response.json()["session_id"]
    root = browser.get(base + "/evidence").json()
    data = {"parent_revision_id": root["revision_id"], "passage_id": "z", "overrides": limits,
            "follow_up": "An entirely different question?"}
    if edge:
        data["edge_id"] = next(e["id"] for e in root["result"]["graph"]["edges"] if e["label"] == "mentions")
    branch = browser.post(base + "/branches", headers=HEADERS, json=data).json()
    return base + "/branches/" + branch["branch_id"], {"revision_id": branch["revision_id"]}


def _vectors(monkeypatch):
    encode = Mock(return_value=([0.1], {"indices": [2], "values": [0.2]}, "verified-digest"))
    monkeypatch.setattr(retrieval, "encode_query", encode)
    return encode


def test_delve_parallel_prefiltered_routes_from_page_three_and_reopen(sources, monkeypatch):
    from threading import Barrier

    points, _ = sources
    source = points[0]["payload"]
    source.update(section_id="speech", passage_order=3, page_start=3)
    encode = _vectors(monkeypatch)
    barrier = Barrier(2, timeout=3)
    queries = {}

    def hit(page, section="speech", revision="edition-A"):
        return {"id": str(page), "score": 0.75, "payload": source | {
            "section_id": section, "passage_order": page, "page_start": page, "chunk_id": str(page),
            "source_revision": revision, "text": f"Page {page}"}}

    def read(session, query, **kwargs):
        scope = query["filter"]
        local = "must" in scope
        queries[local] = query
        barrier.wait()  # Sequential execution would time out.
        if local:
            return [hit(28), hit(4), hit(41, "next speech")]
        return [hit(41, "next speech"), hit(4), hit(4, revision="edition-B")]

    monkeypatch.setattr(retrieval, "query_points", read)
    monkeypatch.setattr(retrieval, "ready_collections", lambda: {BOOK, "imported", "old-testament"})
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        url, data = _passage_branch(browser, semantic_depth=3)
        base = url.split("/branches")[0]
        original = browser.get(base + "/evidence").json()
        search = url + "/search"
        assert browser.post(search, json=data).status_code == 403
        for extra in [{"quote": "forged"}, {"collections": ["imported"]}, {"window": 10}]:
            assert browser.post(search, headers=HEADERS, json=data | extra).status_code == 422
        assert browser.post(search, headers=HEADERS, json={"revision_id": "0" * 32}).status_code == 409
        sign_in(browser, "other")
        assert browser.post(search, headers=HEADERS, json=data).status_code == 404
        encode.assert_not_called()
        sign_in(browser)
        assert browser.post(search, headers=HEADERS, json=data).json()["status"] == "complete"
        assert browser.post(search, headers=HEADERS, json=data).status_code == 409
        assert browser.post(url + "/settings", headers=HEADERS, json=data).status_code == 409
        assert encode.call_count == 1 and encode.call_args.args[1] == source["text"]
        for query in queries.values():
            assert query["limit"] == 3 and query["query"] == {"fusion": "rrf"}
            assert [q["using"] for q in query["prefetch"]] == ["dense", "sparse"]
            assert all(q["filter"] == query["filter"] for q in query["prefetch"])
            archived, seed = query["filter"]["must_not"]
            assert archived == {"key": "section_archived", "match": {"value": True}}
            assert {"key": "chunk_id", "match": {"value": source["chunk_id"]}} in seed["must"]
        assert {c["key"]: c["match"]["value"] for c in queries[True]["filter"]["must"]} == {
            "collection": BOOK, "document_id": "doc", "source_revision": "edition-A", "section_id": "speech"}
        assert queries[False]["filter"]["should"] == [{"must": [{"key": "collection", "match": {"any": [BOOK]}}]}]
        saved = browser.get(url).json()
        assert saved["search"]["revision_id"] == data["revision_id"]
        assert saved["search"]["encoding"]["dense_model_digest"] == "verified-digest"
        passages = {p["id"]: p for p in saved["result"]["passages"]}
        matches = saved["search"]["matches"]
        assert [passages[m["passage_id"]]["quote"] for m in matches] == ["Page 28", "Page 4", "Page 41", "Page 4"]
        assert [[(r["route"], r["rank"]) for r in m["routes"]] for m in matches] == [
            [("local", 1)], [("local", 2), ("corpus", 2)], [("corpus", 1)], [("corpus", 3)]]
        assert browser.get(base + "/evidence").json() == original
        assert saved["commentary"] == original["commentary"]
        assert saved["run_record"] == original["run_record"]

    monkeypatch.setattr(retrieval, "encode_query", Mock(side_effect=AssertionError("Unexpected embedding")))
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        assert browser.get(url).json() == saved
        child = browser.post(base + "/branches", headers=HEADERS, json={
            "parent_revision_id": saved["revision_id"], "parent_id": saved["branch_id"],
            "passage_id": matches[0]["passage_id"]}).json()
        nested = browser.get(base + "/branches/" + child["branch_id"]).json()
        assert nested["start"]["quote"] == "Page 28" and nested["status"] == "pending"
        assert nested["result"] == saved["result"]


@pytest.mark.parametrize("boundary,expected", [(None, ["1", "3", "4", "5"]), (4, ["1", "3"])])
def test_delve_unknown_section_uses_contiguous_neighbors_and_exact_graph_span(sources, monkeypatch, boundary, expected):
    from scraper.study_ui import locations

    anchor = sources[0][0]["payload"]
    anchor.update(passage_order=2, section_type="unknown")
    rows = [anchor if n == 2 else anchor | {"passage_order": n, "text": str(n), "chunk_id": str(n)}
            for n in range(1, 11)]
    if boundary:
        rows[boundary - 1]["section_id"] = "another"
    monkeypatch.setattr(locations, "_point", Mock(return_value=anchor))
    monkeypatch.setattr(locations, "_read", Mock(return_value={"points": [
        {"payload": row} for row in rows if not row.get("section_id")]}))
    encode = _vectors(monkeypatch)
    queries = []

    def read(session, query, **kwargs):
        queries.append(query)
        return [{"id": str(n), "payload": rows[n - 1]} for n in (8, 3, 5)]

    monkeypatch.setattr(retrieval, "query_points", read)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        url, data = _passage_branch(browser, edge=True, context_window=3)
        assert browser.post(url + "/search", headers=HEADERS, json=data).json()["status"] == "complete"
        assert encode.call_args.args[1] == "faith"
        must = next(q["filter"]["must"] for q in queries if "must" in q["filter"])
        assert {"is_empty": {"key": "section_id"}} in must
        assert {"key": "chunk_id", "match": {"any": expected}} in must
        matches = browser.get(url).json()["search"]["matches"]
        assert {r["point_id"] for m in matches for r in m["routes"] if r["route"] == "local"} == (
            {"3"} if boundary else {"3", "5"})
        assert any(r["point_id"] == "8" and r["route"] == "corpus" for m in matches for r in m["routes"])


@pytest.mark.parametrize("timeout", ["local", "corpus"])
def test_delve_timeout_preserves_the_other_route(sources, monkeypatch, timeout):
    import requests

    first, second = sources[0]
    first["payload"]["section_id"] = second["payload"]["section_id"] = "chapter"
    _vectors(monkeypatch)

    def read(session, query, **kwargs):
        if ("must" in query["filter"]) == (timeout == "local"):
            raise requests.ReadTimeout()
        return [second]

    monkeypatch.setattr(retrieval, "query_points", read)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        url, data = _passage_branch(browser)
        assert browser.post(url + "/search", json=data, headers=HEADERS).json()["status"] == "partial"
        saved = browser.get(url).json()
        assert saved["status"] == "partial"
        assert len(saved["result"]["passages"]) == 2
        match, = saved["search"]["matches"]
        assert match["passage_id"] == "a"
        assert [op["route"] for op in saved["search"]["operations"] if op["outcome"] == "timeout"] == [timeout]
        assert match["routes"][0]["route"] != timeout


def test_delve_search_failure_retry_and_interrupted_restart(sources, monkeypatch):
    points, _ = sources
    points[0]["payload"]["section_id"] = "chapter"
    encode = _vectors(monkeypatch)
    encode.side_effect = retrieval.RetrievalUnavailable("offline")
    query = Mock(return_value=[])
    monkeypatch.setattr(retrieval, "query_points", query)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        url, data = _passage_branch(browser)
        assert browser.post(url + "/search", json=data, headers=HEADERS).json()["status"] == "failed"
        assert browser.get(url).json()["search"]["error"] == "unavailable"
        query.assert_not_called()
        with auth.connection() as db:
            db.execute("UPDATE research_branches SET status='running'")
        assert browser.post(url + "/search", json=data, headers=HEADERS).status_code == 409

    encode.side_effect = None
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        assert browser.get(url).json()["status"] == "interrupted"
        assert browser.post(url + "/search", json=data, headers=HEADERS).json()["status"] == "complete"
        assert browser.get(url).json()["search"]["matches"] == []


def test_delve_deadline_keeps_fast_route_and_ignores_late_points(sources, monkeypatch):
    from threading import Event

    first, second = sources[0]
    first["payload"]["section_id"] = second["payload"]["section_id"] = "chapter"
    _vectors(monkeypatch)
    release = Event()

    def read(session, query, **kwargs):
        if "must" in query["filter"]:
            release.wait(timeout=4)
            return [second | {"payload": second["payload"] | {"chunk_id": "late", "text": "Late result"}}]
        return [second]

    monkeypatch.setattr(retrieval, "query_points", read)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        url, data = _passage_branch(browser, time_limit_seconds=1)
        try:
            assert browser.post(url + "/search", json=data, headers=HEADERS).json()["status"] == "partial"
        finally:
            release.set()
        saved = browser.get(url).json()
        assert [op["outcome"] for op in saved["search"]["operations"]] == ["timeout", "complete"]
        assert [p["id"] for p in saved["result"]["passages"]] == ["z", "a"]


def test_delve_from_conference_graph_span_keeps_talk_local_and_corpus_separate(sources, monkeypatch):
    from scraper.study_ui import delve_search

    talk = {"collection": "general-conference", "kind": "conference_talk", "chunk_id": "chunk-3",
            "talk_id": "talk", "section_id": "speech", "source_revision": "A", "text": "hope",
            "start": 250, "end": 254, "title": "A talk"}
    excerpt = retrieval._passage("evidence", talk, "graph")
    snapshot = {"result": {"passages": [excerpt]}, "settings": {
        "collections": [BOOK], "follow_other_sources": True, "graph_collections": [BOOK, "general-conference"]}}
    branch = {"start": {"passage_id": excerpt["id"], "edge_id": None, **excerpt},
              "retrieval": {"effective": {"semantic_depth": 100}}}
    user = {"username": "reader", "role": "normal"}
    scope = delve_search.authorized_scope(snapshot, branch["start"], user)
    ready = {"general-conference", BOOK}
    same = talk | {"chunk_id": "chunk-28"}
    other = same | {"talk_id": "another"}
    query = Mock(return_value=[{"id": "same", "payload": same}, {"id": "other", "payload": other}, sources[0][0]])
    monkeypatch.setattr(retrieval, "query_points", query)
    vectors = ([1.0], {"indices": [1], "values": [1.0]}, "digest")
    local, corpus = [delve_search._search(name, snapshot, branch, user, scope, ready, vectors, None)
                     for name in ("local", "corpus")]
    assert [hit["point_id"] for _, hit in local[1]] == ["same"]
    assert [hit["point_id"] for _, hit in corpus[1]] == ["z"]
    body = query.call_args_list[0].args[1]
    assert {"key": "talk_id", "match": {"value": "talk"}} in body["filter"]["must"]
    assert all(item["limit"] >= body["limit"] == 100 for item in body["prefetch"])


@pytest.fixture
def investigation(sources, monkeypatch):
    """Exercise full HTTP, real worker reservations, prompt construction and citation validation."""
    from scraper.study_ui import ask_workers, delve_review, locations

    points, graph = sources
    first, second = [p["payload"] for p in points]
    first.update(section_id="s", passage_order=2)
    second.update(section_id="s", passage_order=3)
    neighbor = first | {"chunk_id": "previous", "passage_order": 1, "text": "Nearby teaching."}
    monkeypatch.setattr(locations, "_point", Mock(return_value=first))
    monkeypatch.setattr(locations, "_read", Mock(return_value={"points": [{"payload": neighbor}, {"payload": first}]}))
    encode = _vectors(monkeypatch)
    monkeypatch.setattr(retrieval, "query_points", Mock(return_value=[points[1]]))
    host = ask_workers.LLM_ENDPOINTS[0]
    monkeypatch.setattr(ask_workers, "commentary_models", lambda _, model, fallback: {host: model})
    seed = graph.seeds.return_value[0]

    def seeds(hits, collections):
        return [seed | {"passage_id": hits[0]["id"]}]

    graph.seeds.side_effect = seeds

    def dense(hits, ids, collections, terms, visited):
        assert collections == [BOOK]
        parent = ids[0]
        rows = []
        for index in range(20):
            key = f"{parent}-{index}"
            span = second | {"id": key, "start": 0, "end": len(second["text"])}
            if index:
                span.update(chunk_id=key, text=f"Another witness {key}", end=len(f"Another witness {key}"))
            rows.append({"source": {"id": parent, "name": parent, "type": "concept"},
                         "target": {"id": key, "name": key, "type": "concept"},
                         "relationship_id": key, "predicate": "clarifies",
                         "excerpts": [{"direct_id": None, "excerpt": span}]})
        # Even if a provider ignores the filter, do not leak out-of-scope evidence.
        rows[-1]["excerpts"][0]["excerpt"].update(collection="personal", text="private words")
        return rows

    graph.candidates.side_effect = dense
    state = {"prompts": [], "batches": [], "graph": graph, "encode": encode,
             "discussion": {"assessment": "inconclusive",
                            "explanation": "The excerpt mentions faith but leaves the comparison unresolved."}}

    async def evaluate(client, url, model, batch):
        state["batches"].append(batch)
        assert url == host
        return [(1 if item.get("text") in (first["text"], "faith") else 4, item["candidate_id"], "Reason")
                for item in batch["candidates"]]

    async def receive(url, payload, consume, cancelled, received):
        received()
        state["prompts"].append(json.loads(payload["messages"][1]["content"]))
        consume(json.dumps({"paragraphs": [{"text": "Other passages qualify the claim. Alma 32:21–26, 3:21–26",
                                              "citations": [1, 2]},
                                           {"text": "Unknown citation.", "citations": [9999]}],
                            "starting_excerpt": state["discussion"]}))
        return {"done_reason": "stop"}

    monkeypatch.setattr(delve_review, "evaluate", evaluate)
    monkeypatch.setattr(commentary, "_receive", receive)
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        question = "Was Joseph Smith a true prophet of God?"
        root = browser.post("/api/search", headers=HEADERS, json={
            "question": question, "collections": [BOOK], "effort": "low", "expand": True}).json()
        base = "/api/research/" + root["session_id"]
        saved = browser.get(base + "/evidence").json()
        assert not state["batches"] and not graph.candidates.called

        def launch(**data):
            response = browser.post(base + "/branches", headers=HEADERS, json={
                "parent_revision_id": saved["revision_id"], "passage_id": "z", **data})
            assert response.status_code == 201, response.text
            branch = response.json()
            return base + "/branches/" + branch["branch_id"], {"revision_id": branch["revision_id"]}

        state.update(base=base, question=question, launch=launch, root=saved)
        yield browser, state


@pytest.mark.parametrize("preset", ["low", "medium", "high"])
def test_delve_dense_hops_budget_routes_and_replay(investigation, preset):
    browser, state = investigation
    path, data = state["launch"](preset=preset, model="gemma4:12b")
    assert browser.post(path + "/run", headers=HEADERS, json=data).json()["status"] == "complete"
    saved = browser.get(path).json()
    search = saved["search"]
    limits = saved["retrieval"]["effective"]
    assert search["model"] == "gemma4:12b" == saved["commentary"]["model"]
    assert len(search["hops"]) == limits["graph_hops"]
    assert sum(len(b["ids"]) for b in search["batches"]) == limits["candidate_limit"]
    assert len({key for b in search["batches"] for key in b["ids"]}) == limits["candidate_limit"]
    assert {item["kind"] for batch in state["batches"] for item in batch["candidates"]} == {"passage", "relationship"}
    assert search["decisions"]["z"]["decision"] == "below_threshold"
    assert search["included"][0] == "z"
    assert "private words" not in json.dumps([saved, state["batches"]])
    assert any(d["decision"] == "candidate_limit" for d in search["decisions"].values())
    merged, = [m for m in search["matches"] if m["passage_id"] == "a"]
    assert {r["route"] for r in merged["routes"]} == {"graph", "local", "corpus"}
    edges = saved["result"]["graph"]["edges"]
    assert any(e["label"] == "clarifies" and e["evidence"] == ["a"] for e in edges)
    assert all(set(e["evidence"]) <= set(saved["included"]) for e in edges)
    assert any(len(p) == limits["graph_hops"] + 1 for e in edges for p in e.get("paths", []))
    assert data["revision_id"] == saved["commentary"]["revision_id"] == search["revision_id"]
    assert saved["commentary"]["discussion_paragraph"] == 1
    assert saved["commentary"]["paragraphs"][0]["citations"] == ["z"]
    assert browser.post(path + "/run", headers=HEADERS, json=data).status_code == 409
    assert browser.get(path).json() == saved
    assert len(state["prompts"]) == 1
    assert all("worker" not in attempt for batch in search["batches"] for attempt in batch["attempts"])
    with auth.connection() as db:
        db.execute("""UPDATE research_branch_searches
                      SET record=json_set(record, '$.batches[0].attempts[0].worker', 'old-host')
                      WHERE revision_id=?""", (data["revision_id"],))
    assert browser.get(path).json() == saved


def test_delve_counterarguments_require_explicit_opt_in(investigation):
    browser, state = investigation
    for explicit in (False, True):
        path, data = state["launch"](counterarguments=explicit)
        assert browser.post(path + "/run", headers=HEADERS, json=data).is_success
        saved = browser.get(path).json()
        record = saved["search"]
        assert record["counterarguments"] is explicit
        assert state["prompts"][-1]["counterarguments_requested"] is explicit
        assert "a" in record["included"]
        routes = {op["route"]: op["scope"] for op in record["operations"]}
        assert ("counterarguments" in routes) is explicit
        if explicit:
            assert routes["counterarguments"] == routes["corpus"]
        else:
            assert len(state["encode"].call_args_list) == 1
    assert len(state["encode"].call_args_list) == 3
    assert state["question"] in state["encode"].call_args.args[1]
    child, _ = state["launch"](parent_id=saved["branch_id"], parent_revision_id=data["revision_id"])
    assert browser.get(child).json()["counterarguments"] is False


@pytest.mark.parametrize("discussion", [True, False])
def test_delve_exact_graph_span_context_and_citation_alone(investigation, discussion):
    browser, state = investigation
    if not discussion:
        state["discussion"] = None
    edge = next(e for e in state["root"]["result"]["graph"]["edges"] if e["label"] == "mentions")
    follow = "What does this comparison show?"
    path, data = state["launch"](edge_id=edge["id"], follow_up=follow, overrides={"context_window": 1})
    response = browser.post(path + "/run", headers=HEADERS, json=data)
    saved = browser.get(path).json()
    assert response.json()["status"] == ("complete" if discussion else "partial")
    answer = saved["commentary"]
    seed = saved["search"]["seed_id"]
    assert seed != "z" and answer["evidence_ids"].count(seed) == 1
    assert answer["discussion_paragraph"] == (1 if discussion else None)
    assert seed in answer["paragraphs"][-1]["citations"]
    assert answer["paragraphs"][-1]["text"] == "Other passages qualify the claim."
    assert "Unknown citation" not in str(answer)
    prompt, = state["prompts"]
    assert [p["text"] for p in prompt["excerpts"]].count("faith") == 1
    assert "Nearby teaching." in prompt["context"]["before"]
    assert prompt["context"]["after"] == "."
    assert saved["original_question"] == state["question"]
    assert prompt["question"] == follow
    assert "original_question" not in prompt and state["question"] not in str(prompt)
    hit = state["graph"].seeds.call_args.args[0][0]
    assert (hit["span_start"], hit["span_end"]) == (30, 35)
    # A nested branch gets source text, never the parent's interpretation.
    child, revision = state["launch"](parent_id=saved["branch_id"], parent_revision_id=data["revision_id"],
                                      passage_id=seed)
    assert browser.post(child + "/run", headers=HEADERS, json=revision).is_success
    assert state["prompts"][-1]["question"] == follow
    assert "original_question" not in state["prompts"][-1]
    assert state["question"] not in str(state["prompts"][-1])
    assert "Other passages qualify" not in str(state["prompts"][-1])
    assert browser.get(path).json() == saved


def test_delve_failed_commentary_keeps_review(investigation, monkeypatch):
    browser, state = investigation
    path, data = state["launch"](overrides={"candidate_limit": 4, "relevance_threshold": 5})
    monkeypatch.setattr(commentary, "answer", Mock(side_effect=RuntimeError("offline")))
    assert browser.post(path + "/run", headers=HEADERS, json=data).json()["status"] == "partial"
    saved = browser.get(path).json()
    assert saved["included"] == ["z"] and saved["search"]["matches"]
    assert saved["commentary"]["paragraphs"] == [] and "unavailable" in saved["commentary"]["notice"]
    assert len(saved["search"]["batches"][0]["ids"]) == 4


@pytest.mark.parametrize("preset", ["low", "medium", "high"])
@pytest.mark.parametrize("stop", [True, False])
def test_delve_stops_keep_completed_batches_and_release_workers(investigation, monkeypatch, preset, stop):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    import sqlite3
    from threading import Event
    from scraper.study_ui import delve_review
    from scripts import worker_pools

    browser, state = investigation
    path, data = state["launch"](preset=preset, overrides={"time_limit_seconds": 10 if stop else 1})
    original = delve_review.evaluate
    blocked = Event()

    async def stall(*args):
        if not state["batches"]:
            return await original(*args)
        blocked.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(delve_review, "evaluate", stall)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(browser.post, path + "/run", headers=HEADERS, json=data)
        assert blocked.wait(3)
        progress = browser.get(path + "/progress").json()
        assert progress["running"] and progress["completed"] == 1
        assert progress["workers"] == 1
        if stop:
            assert browser.post(path + "/stop", headers=HEADERS, json={"revision_id": "a"*32}).status_code == 404
            assert browser.post(path + "/stop", headers=HEADERS, json=data).is_success
        status = result.result(timeout=4).json()["status"]
        assert status == ("stopped" if stop else "partial")
    assert not browser.get(path + "/progress").json()["running"]
    saved = browser.get(path).json()
    reason = "stopped" if stop else "deadline"
    assert saved["search"]["exploration_reason"] == reason
    assert saved["search"]["batches"][0]["outcome"] == "complete"
    assert saved["search"]["batches"][1]["outcome"] == reason
    assert sum("score" in item for item in saved["search"]["decisions"].values()) == 6
    assert bool(state["prompts"]) is not stop
    with sqlite3.connect(worker_pools.DATABASE) as db:
        assert not db.execute("SELECT task FROM slots WHERE task IS NOT NULL").fetchall()


def test_delve_offline_restart_and_revision_guard(investigation, monkeypatch):
    from scraper.study_ui import ask_workers

    browser, state = investigation
    path, old = state["launch"]()
    changed = browser.post(path + "/settings", headers=HEADERS, json=old | {"counterarguments": True}).json()
    assert old != changed
    assert browser.post(path + "/run", headers=HEADERS, json=old).status_code == 409
    assert not state["encode"].called
    assert browser.post(path + "/run", headers=HEADERS, json=changed).is_success
    saved = browser.get(path).json()
    assert saved["search"]["counterarguments"]
    offline = Mock(side_effect=AssertionError("Unexpected lookup on reopen"))
    monkeypatch.setattr(retrieval, "encode_query", offline)
    monkeypatch.setattr(retrieval, "PassageGraph", offline)
    monkeypatch.setattr(ask_workers, "commentary_models", offline)
    with TestClient(app.app, base_url="https://testserver") as restarted:
        sign_in(restarted, "other")
        assert restarted.get(path).status_code == 404
        assert restarted.get(path + "/progress").json() == {"running": False}
        sign_in(restarted)
        assert restarted.get(path).json() == saved
        offline.assert_not_called()


def test_delve_review_schema_ignores_unknown_and_invalid_scores():
    import asyncio
    from unittest.mock import AsyncMock
    from scraper.study_ui import delve_review

    client = Mock()
    response = Mock()
    result = {"1": {"score": 3, "reason": "A useful qualification."},
              "2": {"score": 9, "reason": "Invalid score."}, "4": {"score": 5, "reason": "Unknown ID."}}
    response.json.return_value = {"message": {"content": json.dumps(result)}}
    client.post = AsyncMock(return_value=response)
    batch = {"candidates": [{"candidate_id": i} for i in range(1, 4)]}
    scores = asyncio.run(delve_review.evaluate(client, "http://worker", "gemma4:12b", batch))
    assert scores == [(3, 1, "A useful qualification.")]
    payload = client.post.call_args.kwargs["json"]
    assert payload["format"]["required"] == ["1", "2", "3"]
    assert payload["model"] == "gemma4:12b"


def test_delve_graph_overlaps_both_queries_and_disabled_graph_stays_off(investigation, monkeypatch):
    from threading import Barrier

    browser, state = investigation
    barrier = Barrier(3, timeout=3)
    graph = state["graph"]
    dense = graph.candidates.side_effect

    def query(*args, **kwargs):
        barrier.wait()
        return []

    def graph_call(*args):
        barrier.wait()
        return dense(*args)

    monkeypatch.setattr(retrieval, "query_points", query)
    graph.candidates.side_effect = graph_call
    path, data = state["launch"](overrides={"graph_hops": 1})
    assert browser.post(path + "/run", headers=HEADERS, json=data).json()["status"] == "complete"
    saved = browser.get(path).json()
    compact = [d for d in saved["search"]["decisions"].values() if d.get("reference")]
    assert compact and all(d["decision"] == "candidate_limit" for d in compact)
    graph.reset_mock()
    monkeypatch.setattr(retrieval, "query_points", Mock(return_value=[]))
    path, data = _passage_branch(browser)
    assert browser.post(path + "/run", headers=HEADERS, json=data).is_success
    assert not graph.seeds.called and not graph.candidates.called


@pytest.mark.parametrize("action", ["run", "search"])
def test_background_delve_claims_once_and_saves_after_response(investigation, monkeypatch, action):
    import asyncio
    from threading import Event
    from time import monotonic, sleep
    from scraper.study_ui import delve_run, delve_search

    browser, state = investigation
    path, data = state["launch"]()
    url = path + "/" + action + "?background=true"
    module, method = (delve_run, "investigate") if action == "run" else (delve_search, "search")
    original = getattr(module, method)
    started, release = Event(), Event()
    calls = []

    async def blocked(*args, **kwargs):
        calls.append(1)
        started.set()
        async with asyncio.timeout(5):
            while not release.is_set():
                await asyncio.sleep(.02)
        return await original(*args, **kwargs)

    monkeypatch.setattr(module, method, blocked)
    assert browser.post(url, headers=HEADERS, json={"revision_id": "0" * 32}).status_code == 409
    try:
        response = browser.post(url, headers=HEADERS, json=data)
        assert response.status_code == 202 and response.json() == data | {"status": "running"}
        assert started.wait(2)
        assert browser.get(path).json()["status"] == "running"
        progress = browser.get(path + "/progress").json()
        assert progress["running"] and progress["revision_id"] == data["revision_id"]
        assert progress["can_stop"] == (action == "run")
        assert browser.post(url, headers=HEADERS, json=data).status_code == 409
        sign_in(browser, "other")
        assert browser.get(path + "/progress").json() == {"running": False}
        assert browser.post(url, headers=HEADERS, json=data).status_code == 404
        assert browser.post(path + "/stop", headers=HEADERS, json=data).status_code == 404
        sign_in(browser)
    finally:
        release.set()
    deadline = monotonic() + 5
    while browser.get(path + "/progress").json()["running"]:
        assert monotonic() < deadline
        sleep(.03)
    saved = browser.get(path).json()
    assert saved["status"] == "complete" and saved["search"]["matches"]
    assert calls == [1]


def test_background_delve_unexpected_failure_can_be_retried(investigation, monkeypatch):
    from time import monotonic, sleep
    from scraper.study_ui import delve_run

    browser, state = investigation
    path, data = state["launch"]()

    async def fail(*args):
        raise RuntimeError("injected failure")

    with monkeypatch.context() as patch:
        patch.setattr(delve_run, "investigate", fail)
        assert browser.post(path + "/run?background=true", headers=HEADERS, json=data).status_code == 202
        deadline = monotonic() + 3
        while browser.get(path + "/progress").json()["running"]:
            assert monotonic() < deadline
            sleep(.03)
        assert browser.get(path).json()["status"] == "interrupted"
    assert browser.post(path + "/run", headers=HEADERS, json=data).json()["status"] == "complete"
