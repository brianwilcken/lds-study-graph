import json
import sqlite3
from contextlib import closing
from threading import Barrier, Event
from time import monotonic

import pytest

from scraper import index_qdrant, knowledge_graph
from scraper.pipeline_control import JobPaused, set_paused
from scraper.study_ui import ask_workers
from scripts import worker_pools as pools


JUPITER = "http://192.168.68.70:11434"
SATURN = "http://192.168.68.68:11434"


def test_remove_is_atomic_run_scoped_and_reversible(monkeypatch):
    with pools.worker_pool("Extraction", [JUPITER]) as graph, pools.worker_pool("Other", [JUPITER]) as other:
        assert graph.start(JUPITER, "chunk 42")
        row = pools.snapshot()[0]
        assert row["worker"] == "Jupiter (192.168.68.70)"
        assert pools.toggle(row)
        assert not pools.toggle(row)
        assert pools.status(pools.snapshot()[0]) == "Draining  chunk 42"
        graph.finish(JUPITER)
        assert not graph.start(JUPITER, "chunk 43")
        assert not graph.start(JUPITER, "model check")
        assert other.start(JUPITER, "batch")
        removed = pools.snapshot()[0]
        assert pools.status(removed) == "Removed"
        assert pools.toggle(removed)
        assert graph.start(JUPITER, "chunk 43")
    assert not pools.snapshot()
    with pools.worker_pool("Extraction", [JUPITER]):
        assert not pools.toggle(row)
        monkeypatch.setattr(pools, "_process_id", lambda pid: "reused")
        assert not pools.snapshot()


def test_ask_drains_only_one_worker_and_releases_it_after_the_request():
    with pools.worker_pool("Graph extraction", [JUPITER, SATURN]) as graph:
        assert graph.start(SATURN, "chunk 42")
        assert graph.start(JUPITER, "chunk 71")
        with pools.worker_pool(pools.ASK_POOL, [SATURN, JUPITER]) as ask:
            assert ask.reserve_for_ask("Writing commentary") == (SATURN, "chunk 42", True)
            with pools.worker_pool(pools.ASK_POOL, [SATURN]) as other:
                assert other.reserve_for_ask("Writing commentary") is None
            ask_row = next(row for row in pools.snapshot() if row["title"] == pools.ASK_POOL)
            assert "chunk 42" in ask_row["task"]
            graph.finish(JUPITER)
            assert graph.start(JUPITER, "chunk 72")
            graph.finish(SATURN)
            assert not graph.start(SATURN, "chunk 43")
            assert ask.reserve_for_ask("Writing commentary") == (SATURN, None, True)
        assert graph.start(SATURN, "chunk 43")


def test_ask_prefers_idle_worker_and_keeps_manual_removals():
    with pools.worker_pool("Graph extraction", [JUPITER, SATURN]) as graph:
        assert graph.start(SATURN, "chunk 42")
        with ask_workers.reserve([SATURN, JUPITER], task="Writing commentary", deadline=monotonic() + 2) as (url, _):
            assert url == JUPITER
            assert not graph.start(JUPITER, "chunk 43")
        row = next(row for row in pools.snapshot() if row["worker"].startswith("Jupiter"))
        assert pools.toggle(row)
        stop = Event()
        with pytest.raises(ask_workers.AskWorkerUnavailable):
            with ask_workers.reserve([JUPITER, SATURN], task="Writing commentary", deadline=monotonic() + 2,
                                     report=lambda _: stop.set(), cancelled=stop):
                pytest.fail("A removed worker was selected")
        assert all(row["title"] != pools.ASK_POOL for row in pools.snapshot())
        assert not graph.start(JUPITER, "chunk 44")
        graph.finish(SATURN)
        assert graph.start(SATURN, "chunk 45")


def test_extraction_drains_one_worker_while_peer_keeps_working(monkeypatch):
    removed = Event()
    calls = []

    def extract(session, url, model, chunk, timeout):
        if url == JUPITER:
            assert chunk == 1
            assert pools.toggle(pools.snapshot()[0])
            removed.set()
        else:
            assert removed.wait(3)
        calls.append((url, chunk))
        return {"chunk": chunk}

    monkeypatch.setattr(knowledge_graph, "_extract", extract)
    results = list(knowledge_graph._completed_extractions(
        None, [JUPITER, SATURN], "model", "digest", enumerate(range(1, 6), 1), 5,
    ))
    assert sorted(index for index, _, _ in results) == [1, 2, 3, 4, 5]
    assert sorted(calls) == sorted([(JUPITER, 1)] + [(SATURN, i) for i in range(2, 6)])


def test_extraction_starts_with_offline_peer(tmp_path, monkeypatch):
    source = tmp_path / "talks.json"
    source.write_text(json.dumps([{"title": "Test", "body": "Paul wrote Romans."}]))

    def digest(session, url, model):
        if url == JUPITER:
            raise RuntimeError("Offline")
        return "expected"

    def extract(session, url, model, chunk, timeout):
        assert url == SATURN
        assert pools.status(pools.snapshot()[0]) == "Waiting for Ollama"
        return knowledge_graph._clean_extraction({"entities": [], "relations": []}, chunk.text)

    monkeypatch.setattr(knowledge_graph, "_get_model_digest", digest)
    monkeypatch.setattr(knowledge_graph, "_extract", extract)
    graph = knowledge_graph.build_knowledge_graph([source], tmp_path / "out", ollama_url=[JUPITER, SATURN])
    assert json.loads(graph.read_text())["chunks_processed"] == 1


def test_embedding_last_worker_waits_for_restore_and_preserves_batch(monkeypatch):
    written = []
    worker = (JUPITER, "http://192.168.68.70:8001")

    def embed(pair, pending, via_windows):
        if "a" in pending:
            assert pools.toggle(pools.snapshot()[0])
        return [{"id": key} for key in pending]

    class Session:
        def put(self, url, *, params, json, timeout):
            written.extend(point["id"] for point in json["points"])
            return self

        def raise_for_status(self):
            pass

        def json(self):
            return {"result": {"status": "completed"}}

    def restore(seconds):
        assert written == ["a"]
        row, = pools.snapshot()
        assert pools.status(row) == "Removed"
        assert pools.toggle(row)

    monkeypatch.setattr(index_qdrant, "_embed_batch", embed)
    monkeypatch.setattr(index_qdrant.time, "sleep", restore)
    batches = iter([({"a": {}}, 1), ({"b": {}}, 2)])
    assert index_qdrant._index_batches(Session(), "url", batches, [worker], False, "test") == (2, 3)
    assert written == ["a", "b"]


@pytest.mark.parametrize("endpoints", [[JUPITER], [JUPITER, SATURN]])
def test_paused_graph_checkpoints_every_accepted_chunk(tmp_path, monkeypatch, endpoints):
    pause = tmp_path / "paused"
    output = tmp_path / "graph"
    source = tmp_path / "talks.json"
    source.write_text(json.dumps([
        {"title": f"Talk {n}", "url": f"https://example.test/{n}", "body": "Paul wrote Romans."}
        for n in range(3)
    ]))
    calls = []
    initial = Barrier(len(endpoints))

    def extract(session, url, model, chunk, timeout):
        calls.append(chunk.title)
        if len(calls) == len(endpoints):
            set_paused(pause, True)
        if len(calls) <= len(endpoints):
            initial.wait(3)
        return knowledge_graph._clean_extraction({"entities": [], "relations": []}, chunk.text)

    monkeypatch.setattr(knowledge_graph, "_get_model_digest", lambda *a: "digest")
    monkeypatch.setattr(knowledge_graph, "_extract", extract)
    with pytest.raises(JobPaused):
        knowledge_graph.build_knowledge_graph([source], output, ollama_url=endpoints, pause_files=(pause,))
    with closing(sqlite3.connect(output / "extractions.sqlite3")) as db:
        assert db.execute("SELECT count(*) FROM extractions").fetchone() == (len(endpoints),)
    assert len(calls) == len(endpoints)
    set_paused(pause, False)
    graph = knowledge_graph.build_knowledge_graph([source], output, ollama_url=endpoints, pause_files=(pause,))
    assert json.loads(graph.read_text())["chunks_processed"] == 3
    assert sorted(calls) == ["Talk 0", "Talk 1", "Talk 2"]


def test_paused_embedding_saves_the_confirmed_upsert(tmp_path, monkeypatch):
    pause = tmp_path / "paused"
    worker = (JUPITER, "http://192.168.68.70:8001")
    written = []

    def embed(pair, pending, via_windows):
        set_paused(pause, True)
        return [{"id": key} for key in pending]

    class Session:
        def put(self, url, *, params, json, timeout):
            assert params == {"wait": "true"}
            written.extend(point["id"] for point in json["points"])
            return self

        def raise_for_status(self):
            pass

        def json(self):
            return {"result": {"status": "completed"}}

    monkeypatch.setattr(index_qdrant, "_embed_batch", embed)
    confirmed = []
    batches = iter([({"a": {}}, 0), ({"b": {}}, 0)])
    with pytest.raises(JobPaused):
        index_qdrant._index_batches(Session(), "url", batches, [worker], False, "test",
                                    report=confirmed.append, pause_files=(pause,))
    assert written == ["a"] and confirmed == [1]
