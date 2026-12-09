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
