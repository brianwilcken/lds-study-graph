import json
from unittest.mock import Mock

from requests import ReadTimeout

from scraper.index_qdrant import _MODEL_METADATA
from scraper.study_ui import commentary, retrieval
from scraper.study_ui import app as study_app
from scraper.study_ui.app import PreviewRequest, SearchRequest, _search, deletion_preview
from scraper.study_ui.sample import QUESTION


def test_graph_expansion_finds_additional_sample_passage_and_honors_source_filter():
    direct = _search(SearchRequest(question=QUESTION, expand=False))
    full = _search(SearchRequest(question=QUESTION))
    restricted = _search(SearchRequest(question=QUESTION, collections=["book-of-mormon"]))

    assert [passage["id"] for passage in direct["passages"]] == ["nephi", "eyring"]
    assert [passage["id"] for passage in full["passages"] if passage["origin"] == "graph"] == ["cook"]
    assert [passage["id"] for passage in restricted["passages"]] == ["nephi"]
    assert all(paragraph["citations"] == ["nephi"] for paragraph in restricted["explanation"])


def test_preview_prunes_the_orphan_topic_and_keeps_the_source_node():
    request = PreviewRequest(kind="edge", id="nephi-obedience")
    preview = deletion_preview(request)

    assert preview["nodes"] == ["Obedience"]
    assert preview["edges"] == ["1 Nephi 3:7 → Obedience"]
    assert preview["evidence_links"] == 1
    assert deletion_preview(request) == preview


def test_live_query_applies_source_filter_to_both_fusion_inputs(monkeypatch):
    dense = [0.1] * 1024
    sparse = {"indices": [12], "values": [0.4]}
    sparse_encoder = Mock(return_value=[sparse])
    monkeypatch.setattr(retrieval, "_dense_vectors", Mock(return_value=[dense]))
    monkeypatch.setattr(retrieval, "_sparse_vectors", sparse_encoder)
    session = Mock()
    session.get.side_effect = [
        Mock(**{"json.return_value": {"result": {"config": {
            "params": {
                "vectors": {"dense": {"size": 1024, "distance": "Cosine"}},
                "sparse_vectors": {"sparse": {}},
            },
            "metadata": {**_MODEL_METADATA, "dense_model_digest": "indexed-model"},
        }}}}),
        Mock(**{"json.return_value": {
            "models": [{"name": retrieval.DENSE_MODEL, "digest": "indexed-model"}],
        }}),
    ]
    session.post.return_value.json.return_value = {"result": {"points": [{"id": "p1"}]}}

    assert retrieval._retrieve(session, "Faith", ["book-of-mormon"]) == [{"id": "p1"}]
    query = session.post.call_args.kwargs["json"]
    assert sparse_encoder.call_args.kwargs["input_type"] == "query"
    assert query["query"] == {"fusion": "rrf"}
    assert query["filter"] == {"must": [{"key": "collection", "match": {"any": ["book-of-mormon"]}}]}
    assert [(row["using"], row["query"], row["filter"]) for row in query["prefetch"]] == [
        ("dense", dense, query["filter"]), ("sparse", sparse, query["filter"]),
    ]


def test_dense_search_falls_back_to_the_same_model_on_another_host(monkeypatch):
    monkeypatch.setenv("LDS_STUDY_OLLAMA_URL", "http://primary.test")
    monkeypatch.setenv("LDS_STUDY_OLLAMA_FALLBACK_URL", "http://backup.test")
    dense = [0.1] * 1024
    encoder = Mock(side_effect=[ReadTimeout(), [dense]])
    monkeypatch.setattr(retrieval, "_dense_vectors", encoder)
    session = Mock()
    session.get.return_value.json.return_value = {
        "models": [{"name": retrieval.DENSE_MODEL, "digest": "indexed-model"}],
    }

    assert retrieval._query_dense(session, "Faith", "indexed-model") == dense
    assert [call.args[1] for call in encoder.call_args_list] == ["http://primary.test", "http://backup.test"]


def test_live_graph_links_direct_passages_and_neighbor_evidence(monkeypatch):
    talk = {
        "talk_id": "talk", "chunk_id": "chunk", "start": 200, "end": 240,
        "kind": "conference_talk", "text": "Faith in Jesus Christ", "title": "Faith",
        "collection": "general-conference", "url": "https://example.org/talk",
    }
    faith = {"id": "faith", "name": "Faith", "type": "concept"}
    christ = {"id": "christ", "name": "Jesus Christ", "type": "person"}
    book = {
        "id": "span", "kind": "scripture", "reference": "Alma 32:21",
        "title": "Alma", "text": "Faith is not to have a perfect knowledge of things.",
        "collection": "book-of-mormon", "url": "https://example.org/alma#p21",
    }
    monkeypatch.setattr(retrieval, "_retrieve", Mock(return_value=[{"id": "p1", "payload": talk}]))
    db = Mock()
    db.seeds.return_value = [{"passage_id": "p1", "entities": [faith]}]
    db.neighbors.return_value = [{
        "relationship_id": "r1", "predicate": "directed_toward",
        "source": faith, "target": christ, "direct_id": "p1", "extra": book,
    }]
    monkeypatch.setattr(retrieval, "PassageGraph", Mock(return_value=db))

    collections = ["general-conference", "book-of-mormon"]
    result = retrieval.search("Faith", collections, expand=True)

    hits = [{"id": "p1", "talk_id": "talk", "chunk_id": "chunk", "start": 200, "end": 240}]
    db.seeds.assert_called_once_with(hits)
    db.neighbors.assert_called_once_with(hits, ["faith"], collections)
    assert [(row["id"], row["origin"]) for row in result["passages"]] == [
        ("p1", "search"), ("evidence-span", "graph"),
    ]
    assert result["graph"]["edges"][1]["evidence"] == ["p1", "evidence-span"]
    assert {node["id"] for node in result["graph"]["nodes"]} == {"passage-p1", "entity-faith", "entity-christ"}

    db.seeds.reset_mock()
    direct = retrieval.search("Faith", collections, expand=False)
    db.seeds.assert_not_called()
    assert [row["id"] for row in direct["passages"]] == ["p1"]
    assert direct["graph"] == {"nodes": [], "edges": []}


def test_commentary_citations_resolve_only_to_provided_passages(monkeypatch):
    result = {
        "question": "What does Alma teach about faith?",
        "passages": [
            {"id": "alma", "title": "Alma 32:21", "detail": "Alma", "quote": "Faith is not to have a perfect knowledge."},
            {"id": "seed", "title": "Alma 32:28", "detail": "Alma", "quote": "Compare the word unto a seed."},
        ],
        "graph": {"nodes": [
            {"id": "alma-entity", "label": "Alma"},
            {"id": "faith-entity", "label": "Faith"},
        ], "edges": [{
            "id": "relationship-example", "source": "alma-entity", "target": "faith-entity",
            "label": "teaches about", "evidence": ["alma"],
        }]},
    }
    response = Mock()
    response.json.return_value = {"done": True, "message": {"content": json.dumps({
        "paragraphs": [
            {"text": "Alma distinguishes faith from perfect knowledge [1, 99].", "citations": [1, 1]},
            {"text": "A paragraph citing a missing source.", "citations": [2, 99]},
            {"text": "Alma compares the word to a seed.", "citations": [2]},
        ],
    })}}
    post = Mock(return_value=response)
    monkeypatch.setattr(commentary.requests.Session, "post", post)

    generated = commentary.generate(result)

    assert [paragraph["citations"] for paragraph in generated["explanation"]] == [["alma"], ["seed"]]
    assert generated["explanation"][0]["text"] == "Alma distinguishes faith from perfect knowledge."
    payload = post.call_args.kwargs["json"]
    assert payload["options"]["num_ctx"] == 16384
    prompt = json.loads(payload["messages"][1]["content"])
    assert [row["number"] for row in prompt["excerpts"]] == [1, 2]
    assert prompt["related_graph_edges"] == [{
        "subject": "Alma", "predicate": "teaches about", "object": "Faith", "citations": [1],
    }]


def test_commentary_stream_returns_retrieval_before_any_model_call(monkeypatch):
    monkeypatch.setattr(study_app, "_MODE", "live")
    generate = Mock(side_effect=ReadTimeout())
    monkeypatch.setattr(commentary, "generate", generate)
    result = {"question": "Faith", "passages": [{"id": "passage"}], "graph": {"nodes": [], "edges": []}}

    updates = study_app._search_events(result)
    assert json.loads(next(updates)) == {"type": "retrieval", "result": result}
    generate.assert_not_called()
    failed = json.loads(next(updates))
    assert failed["type"] == "commentary"
    assert not failed["explanation"] and "unavailable" in failed["notice"]
    assert list(updates) == []
