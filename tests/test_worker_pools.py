import json
from threading import Event

from scraper import index_qdrant, knowledge_graph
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
