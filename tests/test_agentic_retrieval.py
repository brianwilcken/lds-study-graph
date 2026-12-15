import asyncio
import json
from time import monotonic
from unittest.mock import AsyncMock, Mock

from fastapi import HTTPException
import httpx
import pytest

from scraper.study_ui import app, ask_workers, commentary, exploration, ranking, retrieval
from scripts import worker_pools

BOOK = "book-of-mormon"
TALKS = "general-conference"
MODEL = "gemma4:12b"
A, B, *_ = ask_workers.LLM_ENDPOINTS


def initial():
    return {"question": "Faith?", "graph_expanded": True, "graph": {"nodes": [], "edges": []},
            "explanation": [], "passages": [{"id": "p", "quote": "A seed", "title": "Alma", "detail": "",
                                             "collection": BOOK, "origin": "search", "kind": "scripture"}]}


def entity(name):
    return {"id": name, "name": name, "type": "concept"}


def relation(n, source, target, collection=BOOK):
    return {
        "source": entity(str(source)), "target": entity(str(target)),
        "relationship_id": str(n), "predicate": "teaches",
        "excerpts": [{"direct_id": None, "excerpt": {
            "id": str(n), "collection": collection, "text": f"Excerpt {n}", "title": "Test",
            "kind": "book", "chunk_id": str(n),
        }}],
    }


def graph(monkeypatch):
    db = Mock()
    db.seeds.return_value = [{"passage_id": "p", "entities": [entity("0")]}]
    monkeypatch.setattr(retrieval, "PassageGraph", Mock(return_value=db))
    monkeypatch.setattr(ask_workers, "commentary_models", Mock(return_value={A: MODEL}))
    return db


def test_cross_source_stays_published_and_role_scoped(monkeypatch, research_db):
    monkeypatch.setattr(app, "_MODE", "live")
    monkeypatch.setattr(retrieval, "ready_collections", lambda: {BOOK, TALKS, "imported"})
    lookup = Mock(return_value=(initial(), [{"id": "p"}]))
    monkeypatch.setattr(retrieval, "lookup", lookup)
    reader = {"role": "normal", "username": "reader"}
    request = app.SearchRequest(question="Why?", collections=[BOOK])
    assert request.effort == "low"
    assert app._sources(request, reader) == ([BOOK], [BOOK])
    request.follow_other_sources = True
    assert app._sources(request, reader) == ([BOOK], [TALKS, BOOK])
    assert "imported" in app._sources(request, {"role": "elevated"})[1]
    browser = Mock()
    browser.state.user = reader
    db = graph(monkeypatch)
    db.neighbors.return_value = []
    app.search(request, browser)
    lookup.assert_called_once_with("Why?", [BOOK], True)
    assert db.neighbors.call_args.args[-1] == [TALKS, BOOK]
    with pytest.raises(ValueError):
        app.SearchRequest(question="Why?", effort="unlimited")


@pytest.mark.parametrize(("effort", "depth", "seconds"), [("medium", 3, 45), ("high", 5, 120)])
def test_hops_paths_and_evidence(monkeypatch, effort, depth, seconds):
    db = graph(monkeypatch)

    def neighbors(hits, seeds, collections, terms, visited):
        n = int(seeds[0])
        assert hits == [{"id": "p"}]
        assert collections == [BOOK, TALKS]
        assert n == len(visited)
        row = relation(n, n, n + 1, TALKS if n % 2 else BOOK)
        hidden = relation("private", n, 7, "imported")
        return [row, row, hidden, relation(0, 0, 1)]

    db.candidates.side_effect = neighbors
    paths = []

    async def rank(client, url, model, batch):
        assert url == A and model == MODEL
        candidate, = batch["candidates"]
        paths.append(candidate["path"])
        return [(5, 1, [1])]

    monkeypatch.setattr(ranking, "rank", rank)
    events = []
    run = exploration.Exploration(initial(), [{"id": "p"}], [BOOK, TALKS], effort, MODEL,
                                  asyncio.Event(), events.append)
    assert seconds - 1 < run.deadline - monotonic() <= seconds
    result = asyncio.run(run.run())
    assert result["exploration_reason"] == "complete"
    assert [len(p) for p in paths] == list(range(depth))
    assert paths[-1][0] == ["0", "teaches", "1"]
    assert len(result["graph"]["edges"]) == depth + 1
    edges = result["graph"]["edges"]
    assert edges[-1]["paths"] == [[edge["id"] for edge in edges]]
    assert edges[-1]["spans"][0]["passage_id"] == f"evidence-{depth - 1}"
    assert [p["id"] for p in result["passages"]] == ["p", *(f"evidence-{n}" for n in range(depth))]
    assert [len(e["result"]["passages"]) for e in events if e["type"] == "hop"] == list(range(2, depth + 2))
    ask_workers.commentary_models.assert_called_once_with(commentary.preferred_worker(), MODEL, None)
    assert not worker_pools.snapshot()


def test_rank_validates_each_pick_and_its_own_evidence():
    picks = [
        {"candidate_id": 1, "score": 5, "evidence_ids": [1, 2, 99]},
        {"candidate_id": 2, "score": 5, "evidence_ids": [1]},
        {"candidate_id": 99, "score": 5, "evidence_ids": [1]},
        {"candidate_id": True, "score": 4, "evidence_ids": [1]},
        {"candidate_id": 2, "score": 11, "evidence_ids": [2]},
        {"candidate_id": 2, "score": 4, "evidence_ids": [2, 2]},
    ]
    response = Mock()
    response.json.return_value = {"message": {"content": json.dumps({"picks": picks})}}
    client = Mock(post=AsyncMock(return_value=response))
    batch = {"candidates": [{"candidate_id": i, "evidence": [{"id": i}]} for i in [1, 2]]}
    assert asyncio.run(ranking.rank(client, A, MODEL, batch)) == [(5, 1, [1]), (4, 2, [2])]
    assert client.post.call_args.kwargs["json"]["model"] == MODEL


def test_pool_retries_dropped_host_and_serializes_overlapping_searches(monkeypatch):
    busy = set()
    calls = []

    async def rank(client, url, model, batch):
        assert url not in busy
        busy.add(url)
        try:
            calls.append((url, batch))
            await asyncio.sleep(.01)
            if url == A:
                raise httpx.ConnectError("offline")
            return [batch]
        finally:
            busy.remove(url)

    monkeypatch.setattr(ranking, "rank", rank)

    async def check():
        stop = asyncio.Event()
        deadline = monotonic() + 4
        results = await asyncio.gather(*(
            ranking.score(batches, [A, B], MODEL, deadline, stop, lambda *_: None)
            for batches in ([1, 2], [3])
        ))
        assert sorted(results[0]) == [1, 2] and results[1] == [3]
        assert (A, 1) in calls and (B, 1) in calls

    asyncio.run(check())
    assert not worker_pools.snapshot()


def test_deadline_preserves_valid_batches_and_releases_all_hosts(monkeypatch):
    closed = []

    async def rank(client, url, model, batch):
        if batch == 1:
            return [batch]
        try:
            await asyncio.sleep(10)
        finally:
            closed.append(url)

    monkeypatch.setattr(ranking, "rank", rank)
    scores = asyncio.run(ranking.score([1, 2], [A, B], MODEL, monotonic() + .3, asyncio.Event(), lambda *_: None))
    assert scores == [1] and closed
    assert not worker_pools.snapshot()


def test_stop_freezes_partial_hop_before_commentary(monkeypatch):
    monkeypatch.setattr(app, "_MODE", "live")
    db = graph(monkeypatch)
    db.candidates.return_value = [relation(n, 0, n) for n in range(1, 22)]
    started = []

    async def rank(client, url, model, batch):
        started.append(model)
        if len(started) > 1:
            await asyncio.sleep(10)
        return [(5, 1, [1])]

    monkeypatch.setattr(ranking, "rank", rank)
    frozen = []

    def answer(result, *, model, cancelled, report, emit):
        assert not cancelled.is_set() and not worker_pools.snapshot()
        frozen.append((result, model))
        return {"explanation": [], "notice": "", "model": model}

    monkeypatch.setattr(commentary, "answer", answer)

    async def check():
        updates = app._search_events(initial(), MODEL, hits=[{"id": "p"}], owner="reader",
                                     collections=[BOOK], effort="high")
        first = json.loads(await anext(updates))
        assert first["result"] == initial() and not started
        db.seeds.assert_not_called()
        stop = app.StopRequest(search_id=first["search_id"])
        browser = Mock()
        browser.state.user = {"username": "other"}
        with pytest.raises(HTTPException) as error:
            await app.stop_exploration(stop, browser)
        assert error.value.status_code == 404
        browser.state.user = {"username": "reader"}
        events = []
        async for line in updates:
            event = json.loads(line)
            events.append(event)
            if event.get("completed_batches") == 1 and event["active_workers"]:
                await app.stop_exploration(stop, browser)
        assert [e["type"] for e in events[-3:]] == ["hop", "writing", "commentary"]
        assert events[-2]["reason"] == "stopped"
        assert frozen[0][0]["passages"] == events[-3]["result"]["passages"]
        assert stop.search_id not in app._active

    asyncio.run(asyncio.wait_for(check(), 3))
    assert started == [MODEL, MODEL]
    assert [row["id"] for row in frozen[0][0]["passages"]] == ["p", "evidence-1"]
    assert frozen[0][1] == MODEL and db.candidates.call_count == 1


def test_missing_model_keeps_direct_evidence_without_substitution(monkeypatch):
    db = graph(monkeypatch)
    db.candidates.return_value = [relation(1, 0, 1)]
    ask_workers.commentary_models.return_value = {}
    rank = AsyncMock()
    monkeypatch.setattr(ranking, "rank", rank)
    run = exploration.Exploration(initial(), [{"id": "p"}], [BOOK], "medium", MODEL,
                                  asyncio.Event(), lambda _: None)
    result = asyncio.run(run.run())
    assert result["exploration_reason"] == "unavailable"
    assert result["passages"] == initial()["passages"]
    rank.assert_not_called()


def test_disconnect_aborts_ranking_without_starting_commentary(monkeypatch):
    monkeypatch.setattr(app, "_MODE", "live")
    db = graph(monkeypatch)
    db.candidates.return_value = [relation(1, 0, 1)]
    answer = Mock()
    monkeypatch.setattr(commentary, "answer", answer)

    async def blocked(*args):
        await asyncio.sleep(10)

    monkeypatch.setattr(ranking, "rank", blocked)

    async def check():
        stream = app._search_events(initial(), MODEL, hits=[{"id": "p"}], owner="reader",
                                    collections=[BOOK], effort="medium")
        search_id = json.loads(await anext(stream))["search_id"]
        async for line in stream:
            if json.loads(line).get("active_workers"):
                await stream.aclose()
                break
        assert search_id not in app._active

    asyncio.run(asyncio.wait_for(check(), 2))
    answer.assert_not_called()
    assert not worker_pools.snapshot()


def test_direct_passage_and_repeated_spans_keep_stable_citation_ids(monkeypatch):
    graph(monkeypatch)
    run = exploration.Exploration(initial(), [{"id": "p"}], [BOOK, TALKS], "medium", MODEL,
                                  asyncio.Event(), lambda _: None)
    first, second = relation(1, 0, 1), relation(2, 0, 2)
    first["excerpts"][0]["direct_id"] = "p"
    shared = relation(3, 0, 1, TALKS)["excerpts"][0]
    first["excerpts"].append(shared)
    second["excerpts"] = [{"direct_id": None, "excerpt": shared["excerpt"] | {"id": "different-id"}}]
    candidates = run.candidates([first, second], {"0": []})
    asyncio.run(run.merge({"hop": 1, "candidates": candidates, "scores": [
        (4, 1, [1]), (5, 1, [2]), (4, 2, [3]),
    ]}))
    result = run.graph.snapshot()
    assert [p["id"] for p in result["passages"]] == ["p", "evidence-3"]
    assert result["passages"][0]["quote"] == "A seed"
    assert [e["evidence"] for e in result["graph"]["edges"]] == [["p", "evidence-3"], ["evidence-3"]]
    first_edge, second_edge = result["graph"]["edges"]
    assert first_edge["spans"][0]["text"] == "Excerpt 1"
    assert first_edge["spans"][1]["source"]["id"] == "3"
    assert second_edge["spans"][0]["source"]["id"] == "different-id"


def test_search_history_records_model_only_after_ranking_starts(monkeypatch, research_db):
    from scraper.study_ui import research

    monkeypatch.setattr(app, "_MODE", "live")
    monkeypatch.setattr(retrieval, "ready_collections", lambda: {BOOK})
    monkeypatch.setattr(retrieval, "lookup", lambda *_: (initial(), [{"id": "p"}]))
    db = graph(monkeypatch)
    db.candidates.return_value = [relation(1, 0, 1)]
    monkeypatch.setattr(ranking, "rank", AsyncMock(return_value=[]))
    browser = Mock()
    browser.state.user = {"username": "reader", "role": "normal"}
    request = app.SearchRequest(question="Faith?", collections=[BOOK], effort="medium", model=MODEL)
    item = research.session(app.search(request, browser)["session_id"], browser)
    assert item["model"] == MODEL
    assert item["status"] == "complete"

    db.candidates.return_value = []
    item = research.session(app.search(request, browser)["session_id"], browser)
    assert item["model"] is None
    assert item["settings"]["model"] == MODEL


def test_history_stream_disconnect_partial_answer_and_restart(monkeypatch, research_db):
    from scraper.study_ui import research

    monkeypatch.setattr(app, "_MODE", "live")
    browser = Mock()
    browser.state.user = {"username": "reader", "role": "normal"}

    async def check():
        run = research.begin("reader", "Faith?", {})
        updates = app._search_events(initial(), saved=run)
        assert json.loads(await anext(updates))["session_id"] == run.session_id
        assert research.session(run.session_id, browser)["status"] == "running"
        await updates.aclose()
        assert research.session(run.session_id, browser)["status"] == "interrupted"

        run = research.begin("reader", "Hope?", {})
        monkeypatch.setattr(commentary, "answer", Mock(side_effect=ask_workers.AskWorkerUnavailable("Busy")))
        updates = app._search_events(initial(), saved=run)
        events = [json.loads(line) async for line in updates]
        assert events[-1]["type"] == "commentary"
        item = research.session(run.session_id, browser)
        assert item["status"] == "partial" and item["model"] is None
        return run.session_id

    finished = asyncio.run(check())
    stale = research.begin("reader", "Another question", {})
    research.initialize()
    assert research.session(finished, browser)["status"] == "partial"
    assert research.session(stale.session_id, browser)["status"] == "interrupted"


@pytest.mark.parametrize(("ending", "status"), [
    ("disconnect", "interrupted"), ("stop", "stopped"), ("deadline", "partial"),
])
def test_recover_completed_batch_mid_hop(monkeypatch, research_db, ending, status):
    from scraper.study_ui import research

    monkeypatch.setattr(app, "_MODE", "live")
    db = graph(monkeypatch)
    db.candidates.return_value = [relation(n, 0, n) for n in range(1, 8)]
    if ending == "deadline":
        monkeypatch.setitem(exploration.BUDGETS, "medium", (3, 0.9))
    run = research.begin("reader", "Faith?", {})
    reader = Mock()
    reader.state.user = {"username": "reader"}
    admin = Mock()
    admin.state.user = {"username": "admin"}
    second = asyncio.Event()
    requests = []

    async def rank(client, url, model, batch):
        requests.append(batch)
        if len(requests) == 1:
            return [(5, 1, [1])]
        second.set()
        await asyncio.sleep(10)

    monkeypatch.setattr(ranking, "rank", rank)
    paragraph = {"text": "A supported point.", "citations": ["evidence-1"]}

    def answer(result, *, model, cancelled, report, emit):
        assert not worker_pools.snapshot()
        assert [p["id"] for p in result["passages"]] == ["p", "evidence-1"]
        emit(paragraph, model)
        return {"explanation": [paragraph], "model": model, "notice": ""}

    writer = Mock(side_effect=answer)
    monkeypatch.setattr(commentary, "answer", writer)

    async def check():
        updates = app._search_events(initial(), MODEL, hits=[{"id": "p"}], owner="reader",
                                     collections=[BOOK], effort="medium", saved=run)
        first = json.loads(await anext(updates))
        assert research.evidence(run.session_id, reader)["result"]["passages"] == initial()["passages"]
        stop = app.StopRequest(search_id=first["search_id"])
        async for line in updates:
            if json.loads(line).get("completed_batches") != 1:
                continue
            await second.wait()
            during = research.evidence(run.session_id, reader)
            assert during["revision_id"] == run.revision_id and during["status"] == "running"
            assert during["result"]["progress"] == {"hop": 1, "completed_batches": 1, "total_batches": 2}
            assert during["result"]["graph"]["edges"][-1]["paths"] == [
                ["mention-passage-p-entity-0", "relationship-1"]]
            assert research.session(run.session_id, reader)["model"] == MODEL
            with pytest.raises(HTTPException) as error:
                await app.stop_exploration(stop, admin)
            assert error.value.status_code == 404
            if ending == "disconnect":
                await updates.aclose()
            else:
                if ending == "stop":
                    assert await app.stop_exploration(stop, reader) == {"stopped": True}
                rest = [json.loads(event) async for event in updates]
                assert rest[-1]["explanation"] == [paragraph]
            assert stop.search_id not in app._active
            return during["result"]
        pytest.fail("No batch checkpoint was reported")

    snapshot = asyncio.run(asyncio.wait_for(check(), 4))
    assert not worker_pools.snapshot()
    assert len(requests) == 2
    after = research.evidence(run.session_id, reader)
    assert after["status"] == status
    hop = after["run_record"]["operations"][1]
    complete, unfinished = hop["batches"]
    assert complete["outcome"] == "complete"
    assert complete["candidates"][0]["decision"] == "retained"
    assert complete["candidates"][0]["score"] == 5
    assert unfinished["outcome"] == {"disconnect": "interrupted", "stop": "stopped", "deadline": "deadline"}[ending]
    assert unfinished["attempts"][0]["outcome"] == unfinished["outcome"]
    assert all("score" not in item and "decision" not in item for item in unfinished["candidates"])
    assert after["result"]["graph"] == snapshot["graph"]
    assert after["result"]["passages"] == snapshot["passages"]
    if ending == "disconnect":
        writer.assert_not_called()
        assert after["commentary"] is None
    else:
        writer.assert_called_once()
        assert after["commentary"]["paragraphs"] == [paragraph]
        assert after["result"]["exploration_reason"] == ("stopped" if ending == "stop" else "deadline")
    research.initialize()
    assert research.evidence(run.session_id, reader) == after
    assert len(research.history(reader, limit=25)["sessions"]) == 1


@pytest.mark.parametrize("broken_send", ["http.response.start", "http.response.body"])
def test_disconnect_at_first_send_preserves_retrieval(monkeypatch, research_db, broken_send):
    from scraper.study_ui import research

    monkeypatch.setattr(app, "_MODE", "live")
    reader = Mock()
    reader.state.user = {"username": "reader"}
    run = research.begin("reader", "Faith?", {})
    stream = app._SearchStream(initial(), owner="reader", saved=run, hits=[{"id": "p"}])

    async def send(message):
        if message["type"] == broken_send:
            raise OSError("client went away")

    with pytest.raises(OSError):
        asyncio.run(stream.stream_response(send))
    record = research.evidence(run.session_id, reader)
    assert record["status"] == "interrupted"
    assert record["result"]["passages"] == initial()["passages"]
    assert not app._active and not worker_pools.snapshot()


def test_run_record_distinguishes_branch_cap_candidate_cap_and_unsent(monkeypatch, research_db):
    from scraper.study_ui import research

    monkeypatch.setattr(app, "_MODE", "live")
    monkeypatch.setattr(retrieval, "ready_collections", lambda: {BOOK})
    monkeypatch.setattr(retrieval, "lookup", lambda *_: (initial(), [{"id": "p"}]))
    monkeypatch.setattr(exploration, "_BRANCHES", 1)
    monkeypatch.setattr(exploration, "_MAX_BATCHES", 1)
    db = graph(monkeypatch)
    rows = [relation(n, 0, n) for n in range(1, 8)] + [relation("private", 0, 8, "imported")]
    db.candidates.side_effect = [rows, [], rows]
    rank = AsyncMock(return_value=[(5, 1, [1]), (4, 2, [2])])
    monkeypatch.setattr(ranking, "rank", rank)
    browser = Mock()
    browser.state.user = {"username": "reader", "role": "normal"}
    request = app.SearchRequest(question="Faith?", collections=[BOOK], effort="medium", model=MODEL)

    def run():
        result = app.search(request, browser)
        record = research.record(result["session_id"], browser)["run_record"]
        assert "private" not in json.dumps(record)
        return record["operations"][1]

    hop = run()
    assert hop["settings"]["candidate_limit"] == 6
    assert hop["skipped"] == [{"edge_id": "relationship-7", "source_ids": ["7"], "decision": "candidate_limit"}]
    first, second, *_ = hop["batches"][0]["candidates"]
    assert first["decision"] == "retained" and first["score"] == 5
    assert second["decision"] == "branch_limit" and second["score"] == 4
    ask_workers.commentary_models.return_value = {}
    unavailable = run()
    batch, = unavailable["batches"]
    assert unavailable["outcome"] == batch["outcome"] == "unavailable"
    assert batch["attempts"] == [] and batch["model"] is None
    assert all("score" not in row and "decision" not in row for row in batch["candidates"])
    rank.assert_awaited_once()
