from contextlib import contextmanager
from unittest.mock import Mock

from scraper import index_qdrant


def test_sparse_vectors_combine_long_passage_windows_without_mixing_documents(monkeypatch):
    monkeypatch.setattr(index_qdrant, "SPARSE_WINDOW_CHARS", 5)
    monkeypatch.setattr(index_qdrant, "SPARSE_REQUEST_SIZE", 2)
    posted = []

    class Response:
        def __init__(self, rows):
            self.rows = rows

        def raise_for_status(self):
            pass

        def json(self):
            return {"model": index_qdrant.SPARSE_MODEL, "data": self.rows}

    class Session:
        def post(self, url, *, json, timeout):
            assert url.endswith("/v1/sparse-embeddings")
            assert json["input_type"] == "passage"
            posted.append(json["input"])
            weights = {
                "faith": ([3, 2], [0.5, 0.2]), "light": ([3, 7], [0.8, 0.1]),
                "hope": ([3], [0.4]),
            }
            return Response([
                {"index": index, "indices": weights[text][0], "values": weights[text][1]}
                for index, text in enumerate(json["input"])
            ])

    assert index_qdrant._sparse_vectors(Session(), "http://example.test", ["faith light", "hope"]) == [
        {"indices": [2, 3, 7], "values": [0.2, 0.8, 0.1]},
        {"indices": [3], "values": [0.4]},
    ]
    assert posted == [["faith", "light"], ["hope"]]


def test_embedding_pool_reassigns_a_failed_batch_and_preserves_reuse_count(monkeypatch):
    unavailable = ("unavailable", "unavailable")
    healthy = ("healthy", "healthy")
    batches = iter([({"a": {}}, 2), ({"b": {}}, 0), ({}, 1)])
    written = []

    def embed(worker, pending, via_windows):
        if worker == unavailable:
            raise RuntimeError("worker disconnected")
        return [{"id": point_id} for point_id in pending]

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"result": {"status": "completed"}}

    class Session:
        def put(self, url, *, params, json, timeout):
            written.extend(point["id"] for point in json["points"])
            return Response()

    monkeypatch.setattr(index_qdrant, "_embed_batch", embed)
    assert index_qdrant._index_batches(Session(), "points", batches, [unavailable, healthy], False, "passages") == (2, 3)
    assert sorted(written) == ["a", "b"]

    progress = []
    pending = index_qdrant._embedding_batches({"c": {}, "d": {}}, 1)
    assert index_qdrant._index_batches(Session(), "points", pending, [healthy], False, "passages",
                                       initial_reused=3, report=progress.append) == (2, 3)
    assert progress == [4, 5]


def test_cluster_uses_fallback_until_a_primary_recovers(monkeypatch):
    neptune, callisto, saturn = index_qdrant.embedding_endpoints(index_qdrant.EMBEDDING_PRIMARY)
    fallbacks = index_qdrant.embedding_endpoints(index_qdrant.EMBEDDING_FALLBACK)
    clock = Mock(return_value=100)
    monkeypatch.setattr(index_qdrant.time, "monotonic", clock)
    monkeypatch.setattr(index_qdrant, "_worker_ready", lambda worker, digest: worker == neptune and clock() > 100)

    def fallback(workers, batch, digest):
        assert workers == fallbacks and digest == "bge"
        assert list(batch) == ["a"]
        clock.return_value = 200
        return fallbacks[0], [{"id": "a"}]

    fallback_call = Mock(side_effect=fallback)
    monkeypatch.setattr(index_qdrant, "_fallback_batch", fallback_call)
    primary_call = Mock(return_value=[{"id": "b"}])
    monkeypatch.setattr(index_qdrant, "_embed_batch", primary_call)
    session = Mock()
    session.put.return_value.json.return_value = {"result": {"status": "completed"}}
    batches = iter([({"a": {}}, 0), ({"b": {}}, 0)])

    assert index_qdrant._index_batches(session, "points", batches, [neptune, callisto, saturn], False, "passages",
                                      fallback_workers=fallbacks, digest="bge") == (2, 0)
    fallback_call.assert_called_once()
    primary_call.assert_called_once_with(neptune, {"b": {}}, False, cluster=True)
    assert sorted(call.kwargs["json"]["points"][0]["id"] for call in session.put.call_args_list) == ["a", "b"]


def test_cluster_fallback_reserves_jupiter_then_tries_another_worker(monkeypatch):
    workers = index_qdrant.embedding_endpoints(index_qdrant.EMBEDDING_FALLBACK)
    monkeypatch.setattr(index_qdrant, "_worker_ready", lambda worker, digest: True)
    embedded = Mock(side_effect=[RuntimeError("Jupiter disconnected"), [{"id": "a"}]])
    monkeypatch.setattr(index_qdrant, "_embed_batch", embedded)
    leased = []

    @contextmanager
    def reserve(urls, **kwargs):
        leased.append(urls)
        yield urls[0], True

    monkeypatch.setattr(index_qdrant.ask_workers, "reserve", reserve)
    assert index_qdrant._fallback_batch(workers, {"a": {}}, "bge") == (workers[1], [{"id": "a"}])
    assert leased == [(workers[0][0],), (workers[1][0],)]
