import asyncio
import json
from contextlib import nullcontext
from threading import Event
from unittest.mock import MagicMock, Mock

import pytest
from fastapi import HTTPException
from requests import ReadTimeout

from scraper import corpus_queue, import_store
from scraper.build_corpus import _document, _prose_passages
from scraper.index_qdrant import _MODEL_METADATA
from scraper.study_ui import audit, commentary, delve_search, retrieval, source_catalog
from scraper.study_ui import app as study_app
from scraper.study_ui.app import PreviewRequest, SearchRequest, _search, deletion_preview
from scraper.study_ui.sample import QUESTION
from scripts.worker_pools import worker_pool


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

    audit_events = []
    with audit.capture(audit_events.append):
        assert retrieval._retrieve(session, "Faith", ["book-of-mormon"]) == [{"id": "p1"}]
    assert audit_events[0]["settings"]["dense_model_digest"] == "indexed-model"
    assert audit_events[1]["settings"] == {"method": "reciprocal rank fusion", "prefetch_limit": 40}
    query = session.post.call_args.kwargs["json"]
    assert sparse_encoder.call_args.kwargs["input_type"] == "query"
    assert query["query"] == {"fusion": "rrf"}
    assert query["filter"] == {
        "must": [{"key": "collection", "match": {"any": ["book-of-mormon"]}}],
        "must_not": [{"key": "section_archived", "match": {"value": True}}],
    }
    assert [(row["using"], row["query"], row["filter"]) for row in query["prefetch"]] == [
        ("dense", dense, query["filter"]), ("sparse", sparse, query["filter"]),
    ]


@pytest.mark.parametrize("central", [[], ["book-of-mormon"]])
@pytest.mark.parametrize("sparse", [True, False])
def test_private_filters_scope_each_query_before_ranking(central, sparse, monkeypatch):
    session = Mock()
    session.post.return_value.json.return_value = {"result": {"points": []}}
    session.get.return_value.json.return_value = {"result": {"config": {
        "metadata": {"dense_model_digest": "test"},
    }}}
    monkeypatch.setattr(retrieval, "_validate_collection_config", Mock())
    monkeypatch.setattr(retrieval, "_query_dense", Mock(return_value=[0.5]))
    monkeypatch.setattr(retrieval, "_query_sparse", Mock(return_value={
        "indices": [1] if sparse else [], "values": [1] if sparse else [],
    }))
    retrieval._retrieve(session, "Faith", central, ["mine", "another"])
    query = session.post.call_args.kwargs["json"]
    private = {"must": [{"key": "collection", "match": {"value": "personal"}},
                        {"key": "document_id", "match": {"any": ["mine", "another"]}}]}
    public = {"must": [{"key": "collection", "match": {"any": central}}]}
    expected = {"should": [public, private]} if central else private
    assert query["filter"] == expected | {"must_not": [{"key": "section_archived", "match": {"value": True}}]}
    if sparse:
        assert [item["using"] for item in query["prefetch"]] == ["dense", "sparse"]
        assert all(item["filter"] == query["filter"] for item in query["prefetch"])
    else:
        assert query["using"] == "dense" and "prefetch" not in query
    with pytest.raises(ValueError):
        retrieval._retrieve(session, "Faith", ["personal"])


def test_mixed_search_keeps_private_locators_and_skips_unpublished_graphs(monkeypatch):
    payload = {"document_id": "mine", "chunk_id": "page-3", "kind": "document", "collection": "personal",
               "title": "Draft", "reference": "Draft, PDF page 3", "text": "Journal excerpt",
               "source_revision": "snapshot", "url": "/api/library/mine/source#page=3",
               "source_url": "https://example.org/article.pdf"}
    central = {"collection": "book-of-mormon", "chunk_id": "alma", "kind": "scripture", "text": "Faith"}
    monkeypatch.setattr(retrieval, "_retrieve", Mock(return_value=[
        {"id": "page-3", "payload": payload}, {"id": "alma", "payload": central},
    ]))
    results, seeds = retrieval.lookup("Faith", ["book-of-mormon"], True,
                                      documents={"mine": {"title": "My notes", "revision": "snapshot"}})
    private, scripture = results["passages"]
    assert private["title"] == "My notes, PDF page 3"
    assert private["url"] == payload["url"] and private["source"]["source_url"] == payload["source_url"]
    assert [seed["id"] for seed in seeds] == [scripture["id"]]


def test_renamed_import_keeps_its_source_link_and_citation_location():
    url = "http://localhost:8080/api/imports/source-id/source#page=4"
    payload = {"url": url, "kind": "document", "collection": "imported", "text": "A passage about faith.",
               "title": "A sample", "reference": "A sample, PDF page 4"}
    for origin in ("search", "graph"):
        passage = retrieval._passage("p1", payload, origin, {"source-id": "A New Title"})
        assert passage["title"] == "A New Title, PDF page 4"
        assert passage["url"] == url
        assert passage["id"] == "p1"


def test_live_catalog_waits_for_graph_publication_and_all_expected_points(tmp_path, monkeypatch):
    root = tmp_path / "imports"
    queue = tmp_path / "queue"
    monkeypatch.setattr(source_catalog, "ROOT", tmp_path)
    monkeypatch.setattr(source_catalog, "DEFAULT_QUEUE", queue)
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(root))
    document = _document("A source", "imported", "book", "https://example.test/book", "https://example.test/book")
    passages = list(_prose_passages(document, "Chapter 1", document["url"], "A new passage."))
    ids = {passages[0]["id"]}
    job, _ = corpus_queue.enqueue(queue, {"documents": [document], "chunks": passages})
    (record_path,) = import_store.register_prepared_jobs(root, queue)
    for stage in corpus_queue.STAGES:
        corpus_queue.marker(job, stage, "done").touch()

    key = "imported:" + document["id"]
    db = Mock()
    db.published_chunks.return_value = {key: ids}
    factory = Mock(return_value=db)
    monkeypatch.setattr(source_catalog, "PassageGraph", factory)
    count = Mock(return_value=False)
    monkeypatch.setattr(source_catalog, "_indexed", count)
    supported = frozenset({"imported"})

    def uncached():
        return source_catalog._ready.__wrapped__(supported, "index", 0, source_catalog._published())

    assert uncached() == frozenset()
    factory.assert_not_called()

    state = record_path / "state.json"
    record = json.loads(state.read_text())
    import_store.save_json(state, record | {"neo4j": "done"})
    db.published_chunks.return_value = {key: {"unrelated-id"}}
    assert uncached() == frozenset()
    count.assert_not_called()
    db.published_chunks.return_value = {key: ids}
    assert uncached() == frozenset()
    assert count.call_args.args[1:] == ("index", key, ids)
    count.return_value = True
    assert uncached() == {key}


def test_workspace_and_search_use_the_same_ready_sources(monkeypatch, research_db):
    monkeypatch.setattr(study_app, "_MODE", "live")
    monkeypatch.setattr(retrieval, "ready_collections", lambda: frozenset({"book-of-mormon"}))
    search = Mock(return_value=({"passages": []}, []))
    monkeypatch.setattr(retrieval, "lookup", search)
    browser = Mock()
    browser.state.user = {"username": "admin", "role": "elevated"}
    result = study_app.workspace_data(browser)
    assert result["collections"] == {"book-of-mormon": "Book of Mormon"}
    with pytest.raises(HTTPException) as error:
        study_app.search(SearchRequest(question="Faith", collections=["historical-conference-reports"]), browser)
    assert error.value.status_code == 409
    search.assert_not_called()
    study_app.search(SearchRequest(question="Faith"), browser)
    search.assert_called_once_with("Faith", ["book-of-mormon"], True)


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


def test_sparse_query_tries_three_embedding_workers_before_borrowing_an_llm_worker(monkeypatch):
    monkeypatch.delenv("LDS_STUDY_FASTEMBED_URL", raising=False)
    sparse = {"indices": [1], "values": [0.3]}
    encode = Mock(side_effect=[ReadTimeout(), ReadTimeout(), ReadTimeout(), [sparse]])
    monkeypatch.setattr(retrieval, "_sparse_vectors", encode)
    lease = Mock(return_value=nullcontext())
    monkeypatch.setattr(retrieval.ask_workers, "reserve", lease)

    assert retrieval._query_sparse(Mock(), "Faith") == sparse
    endpoints = [f"http://192.168.68.{host}:8001" for host in (59, 74, 68, 70)]
    assert [call.args[1] for call in encode.call_args_list] == endpoints
    assert [call.args for call in lease.call_args_list] == [((endpoints[-1],),)]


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
    db.seeds.assert_called_once_with(hits, collections)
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
    entries = [
        {"text": "Alma distinguishes faith from perfect knowledge [1, 99] (4).", "citations": [1, 1]},
        {"text": "A paragraph citing a missing source.", "citations": [2, 99]},
        {"text": "Alma compares the word to a seed.", "citations": [2]},
    ]
    emitted = []

    async def chunks(**kwargs):
        first = json.dumps(entries[0])
        yield json.dumps({"message": {"content": '{"paragraphs":[' + first[:-1]}, "done": False})
        assert not emitted
        yield json.dumps({"message": {"content": first[-1:]}, "done": False})
        assert len(emitted) == 1
        yield json.dumps({"message": {"content": "," + json.dumps(entries[1])}, "done": False})
        assert len(emitted) == 1
        yield json.dumps({"message": {"content": "," + json.dumps(entries[2]) + "]}"}, "done": False})
        assert len(emitted) == 2
        yield json.dumps({"message": {"content": ""}, "done": True})

    response = MagicMock()
    response.__aenter__.return_value = response
    response.aiter_lines.side_effect = chunks
    post = Mock(return_value=response)
    monkeypatch.setattr(commentary.httpx.AsyncClient, "stream", post)

    generated = commentary.generate(result, emit=lambda paragraph, _: emitted.append(paragraph))

    assert [paragraph["citations"] for paragraph in generated["explanation"]] == [["alma"], ["seed"]]
    assert generated["explanation"] == emitted
    assert generated["explanation"][0]["text"] == "Alma distinguishes faith from perfect knowledge."
    payload = post.call_args.kwargs["json"]
    assert post.call_args.args[0] == "POST" and payload["stream"] is True
    assert payload["options"]["num_ctx"] == 16384
    prompt = json.loads(payload["messages"][1]["content"])
    assert [row["number"] for row in prompt["excerpts"]] == [1, 2]
    assert prompt["related_graph_edges"] == [{
        "subject": "Alma", "predicate": "teaches about", "object": "Faith", "citations": [1],
    }]


def test_commentary_stream_returns_retrieval_before_any_model_call(monkeypatch):
    monkeypatch.setattr(study_app, "_MODE", "live")
    def unavailable(_, *, model, report, cancelled, emit):
        assert model == "gemma4:12b"
        assert not cancelled.is_set()
        report("Waiting for the current task to finish…")
        raise ReadTimeout()

    answer = Mock(side_effect=unavailable)
    monkeypatch.setattr(commentary, "answer", answer)
    result = {"question": "Faith", "passages": [{"id": "passage"}], "graph": {"nodes": [], "edges": []}}

    async def check():
        updates = study_app._search_events(result, "gemma4:12b")
        assert json.loads(await anext(updates)) == {"type": "retrieval", "result": result}
        answer.assert_not_called()
        assert json.loads(await anext(updates))["type"] == "writing"
        status = json.loads(await anext(updates))
        assert status["type"] == "status"
        assert status["message"] == "Waiting for the current task to finish…"
        failed = json.loads(await anext(updates))
        assert failed["type"] == "commentary"
        assert not failed["explanation"] and "unavailable" in failed["notice"]
        assert [item async for item in updates] == []

    asyncio.run(check())


def test_commentary_stream_preserves_complete_paragraphs_on_truncation(monkeypatch):
    response = MagicMock()
    response.__aenter__.return_value = response
    response.aiter_lines.return_value.__aiter__.return_value = [
        json.dumps({"message": {"content": '{"paragraphs":[{"text":"A cited point.","citations":[1]}'}, "done": False}),
        json.dumps({"message": {"content": ',{"text":"An unfinished paragraph'}, "done": False}),
        json.dumps({"done": True, "done_reason": "length"}),
    ]
    monkeypatch.setattr(commentary.httpx.AsyncClient, "stream", Mock(return_value=response))
    result = {
        "question": "Faith", "passages": [{"id": "p1", "title": "Title", "detail": "", "quote": "Faith."}],
        "graph": {"nodes": [], "edges": []},
    }
    emitted = []
    completed = commentary.generate(result, emit=lambda paragraph, _: emitted.append(paragraph))
    assert completed["explanation"] == emitted == [{"text": "A cited point.", "citations": ["p1"]}]
    assert "ended early" in completed["notice"]


def test_search_delivers_a_paragraph_before_commentary_completes(monkeypatch):
    monkeypatch.setattr(study_app, "_MODE", "live")
    finish = Event()
    paragraph = {"text": "A cited point.", "citations": ["p1"]}

    def answer(_, *, model, report, cancelled, emit):
        emit(paragraph, "gemma4:e4b")
        assert finish.wait(3)
        return {"explanation": [paragraph], "model": "gemma4:e4b", "notice": ""}

    monkeypatch.setattr(commentary, "answer", answer)
    result = {"question": "Faith", "passages": [{"id": "p1"}]}

    async def check():
        updates = study_app._search_events(result)
        assert json.loads(await anext(updates))["type"] == "retrieval"
        assert json.loads(await anext(updates))["type"] == "writing"
        assert json.loads(await anext(updates)) == {"type": "commentary_paragraph", "paragraph": paragraph, "model": "gemma4:e4b"}
        finish.set()
        assert json.loads(await anext(updates))["type"] == "commentary"
        assert [item async for item in updates] == []

    asyncio.run(check())


@pytest.mark.parametrize("model", ["gemma4:e4b", "gemma4:12b", "gemma4:26b"])
def test_explicit_commentary_model_is_never_substituted(monkeypatch, model):
    worker = "http://192.168.68.70:11434"
    models = Mock(return_value={worker: model})
    monkeypatch.setattr(commentary.ask_workers, "commentary_models", models)
    generate = Mock(return_value={"model": model})
    monkeypatch.setattr(commentary, "generate", generate)
    result = {"question": "Faith"}
    report = Mock()
    stop = Event()
    assert commentary.answer(result, model=model, report=report, cancelled=stop) == {"model": model}
    assert models.call_args.args[1:] == (model, None)
    generate.assert_called_once_with(result, url=worker, model=model, keep_alive="10m",
                                     emit=None, report=report, cancelled=stop)


@pytest.mark.parametrize("primary_busy", [False, True])
def test_ask_prefers_primary_without_naming_hosts(monkeypatch, primary_busy):
    primary, fallback, *_ = commentary.ask_workers.LLM_ENDPOINTS
    monkeypatch.delenv("LDS_STUDY_COMMENTARY_URL", raising=False)
    monkeypatch.setattr(commentary.ask_workers, "_installed_models", lambda url: {"gemma4:e4b"})
    generate = Mock(return_value={"model": "gemma4:e4b"})
    monkeypatch.setattr(commentary, "generate", generate)
    result = {"question": "Faith"}
    background = worker_pool("Graph extraction", [primary]) if primary_busy else nullcontext()
    progress = []
    with background as graph:
        if graph is not None:
            assert graph.start(primary, "chunk 42")
        commentary.answer(result, model="gemma4:e4b", report=progress.append, cancelled=Event())
    assert generate.call_args.kwargs["url"] == (fallback if primary_busy else primary)
    assert progress == ["Preparing commentary…", "Writing commentary…"]


def test_commentary_window_matches_evidence_and_configured_worker_capacity():
    short = {"question": "Compare these teachings.", "graph": {"nodes": [], "edges": []},
             "passages": [{"id": "a", "title": "Title", "detail": "", "quote": "Faith."}]}
    big = short | {"passages": [short["passages"][0] | {"id": str(i), "quote": "Faith hope " * 800}
                               for i in range(8)]}
    for worker in commentary.ask_workers.LLM_ENDPOINTS:
        for model in commentary.MODEL_OPTIONS:
            prompt, options = commentary._plan(big, model, worker)
            assert options["num_ctx"] == 32768
            assert options["num_predict"] == 4096
            assert all(5900 < len(p["text"]) <= 6000 for p in prompt["excerpts"])
            assert sum(len(p["text"]) for p in prompt["excerpts"]) <= 48000
            assert commentary._plan(short, model, worker)[1]["num_ctx"] < 32768
    for worker in ("http://saturn:11434", "http://neptune:11434", "http://unmeasured"):
        for model, size in (("gemma4:e4b", 16384), ("gemma4:26b", 8192)):
            prompt, options = commentary._plan(big, model, worker)
            assert options["num_ctx"] == size
            assert commentary._estimated_tokens(prompt) + 1024 + options["num_predict"] <= size
            assert [item["number"] for item in prompt["excerpts"]] == list(range(1, 9))
    large_graph = short | {"passages": [short["passages"][0] | {"id": str(i), "quote": "Faith. " * 100}
                                        for i in range(98)]}
    prompt, options = commentary._plan(large_graph, "gemma4:26b", "http://unmeasured")
    assert [item["number"] for item in prompt["excerpts"]] == list(range(1, 99))
    assert all(item["text"] for item in prompt["excerpts"])
    assert commentary._estimated_tokens(prompt) + 1024 + options["num_predict"] <= 8192
    assert 1024 <= options["num_predict"] < 4096


def test_unfinished_continuation_cannot_duplicate_or_publish_fragments(monkeypatch):
    result = {"question": "Faith", "passages": [{"id": "p", "title": "Title", "detail": "", "quote": "Faith."}],
              "graph": {"nodes": [], "edges": []}}
    complete = {"text": "Faith is a principle.", "citations": [1]}
    fragment = {"text": "Incomplete sentence ending with", "citations": [1]}
    content = json.dumps({"paragraphs": [complete, fragment]})
    response = MagicMock()
    response.__aenter__.return_value = response
    response.aiter_lines.return_value.__aiter__.return_value = [
        json.dumps({"message": {"content": content}, "done": True, "done_reason": "stop"})]
    call = Mock(return_value=response)
    monkeypatch.setattr(commentary.httpx.AsyncClient, "stream", call)
    emitted = []
    answer = commentary.generate(result, emit=lambda p, _: emitted.append(p))
    assert call.call_count == 2
    assert answer["explanation"] == emitted == [complete | {"citations": ["p"]}]
    assert "ended early" in answer["notice"]


def test_partial_import_cannot_hide_or_join_a_complete_import(tmp_path, monkeypatch, research_db):
    root, queue = tmp_path / "imports", tmp_path / "queue"
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(root))
    monkeypatch.setattr(source_catalog, "ROOT", tmp_path)
    monkeypatch.setattr(source_catalog, "DEFAULT_QUEUE", queue)
    monkeypatch.setattr(study_app, "_MODE", "live")
    db = Mock()
    db.published_chunks.return_value = {}
    monkeypatch.setattr(source_catalog, "PassageGraph", Mock(return_value=db))
    indexed = Mock(return_value=True)
    monkeypatch.setattr(source_catalog, "_indexed", indexed)
    monkeypatch.setattr(source_catalog, "monotonic", lambda: 0)
    keys, paths = [], []
    for title in ("First", "Second"):
        url = "https://example.test/" + title
        doc = _document(title, "imported", "book", url, url)
        chunks = list(_prose_passages(doc, "Chapter 1", url, "Test passage."))
        job, _ = corpus_queue.enqueue(queue, {"documents": [doc], "chunks": chunks})
        directory, = import_store.register_prepared_jobs(root, queue)
        for stage in corpus_queue.STAGES:
            corpus_queue.marker(job, stage, "done").touch()
        paths.append(directory / "state.json")
        keys.append("imported:" + doc["id"])
        db.published_chunks.return_value[keys[-1]] = {p["id"] for p in chunks}
    first, second = keys
    import_store.save_json(paths[0], json.loads(paths[0].read_text()) | {"neo4j": "done", "original": "First.pdf"})
    import_store.save_json(paths[1], json.loads(paths[1].read_text()) | {"neo4j": "partial"})
    assert import_store.rename_source(root, paths[0].parent.name, "My first book")
    browser = Mock()
    admin = browser.state.user = {"username": "admin", "role": "elevated"}
    assert study_app.workspace_data(browser)["collections"] == {first: "My first book"}
    assert indexed.call_args.args[2] == first
    query = SearchRequest(question="Faith", collections=[first])
    assert study_app._sources(query, admin) == ([first], [first])
    assert study_app._sources(SearchRequest(question="Faith", collections=["imported"]), admin) == ([first], [first])
    with pytest.raises(HTTPException) as error:
        study_app._sources(SearchRequest(question="Faith", collections=keys), admin)
    assert error.value.status_code == 409
    reader = browser.state.user = {"username": "reader", "role": "normal"}
    assert not study_app.workspace_data(browser)["collections"]
    with pytest.raises(HTTPException) as error:
        study_app._sources(query, reader)
    assert error.value.status_code == 403
    # Final publication invalidates the inventory, even within its normal cache window.
    import_store.save_json(paths[1], json.loads(paths[1].read_text()) | {"neo4j": "done"})
    assert retrieval.ready_collections() == set(keys)
    query.follow_other_sources = True
    assert study_app._sources(query, admin) == ([first], sorted(keys))
    assert study_app._sources(SearchRequest(question="Faith", follow_other_sources=True), reader) == ([], [])


def test_imported_document_scope_is_applied_before_and_after_ranking(monkeypatch):
    first, second = "imported:first", "imported:second"
    selected = ["book-of-mormon", first]
    imported = {"must": [{"key": "collection", "match": {"value": "imported"}},
                         {"key": "document_id", "match": {"any": ["first"]}}]}
    assert retrieval._source_filter([first], []) == imported
    filters = retrieval._source_filter(selected, ["mine"])["should"]
    assert filters[0]["must"][0]["match"]["any"] == ["book-of-mormon"]
    assert filters[1] == imported and filters[2]["must"][0]["match"]["value"] == "personal"
    with pytest.raises(ValueError):
        retrieval._source_filter(["imported"], [])

    payload = {"collection": "imported", "document_id": "first", "chunk_id": "one", "title": "First",
               "kind": "document", "text": "Passage", "section_id": "section", "source_revision": "original"}
    other = payload | {"document_id": "second", "chunk_id": "two"}
    monkeypatch.setattr(retrieval, "_retrieve", Mock(return_value=[
        {"id": "1", "payload": payload}, {"id": "2", "payload": other}]))
    result, hits = retrieval.lookup("faith", selected, True)
    assert [p["id"] for p in result["passages"]] == [h["id"] for h in hits] == ["1"]
    graph = retrieval.EvidenceGraph(result, selected)
    assert graph.permits(payload) and not graph.permits(other)
    scope = delve_search.Scope(selected, {}, None, 0, selected, {})
    ready = set(selected + [second])
    query, accepts, details = delve_search._corpus(scope, ready)
    assert query["should"] == filters[:2] and accepts(payload) and not accepts(other)
    branch = {"start": {"collection": "imported", "source": payload}}
    local, accepts, details = delve_search._local({}, branch, {}, ready)
    assert accepts(payload) and not accepts(other)
    with pytest.raises(retrieval.RetrievalUnavailable):
        delve_search._local({}, branch, {}, {second})


@pytest.mark.parametrize("collection", ["historical-conference-reports", "imported"])
def test_partial_graph_keeps_every_indexed_passage_searchable(tmp_path, monkeypatch, research_db, collection):
    root, queue = tmp_path / "imports", tmp_path / "queue"
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(root))
    monkeypatch.setattr(source_catalog, "ROOT", tmp_path)
    monkeypatch.setattr(source_catalog, "DEFAULT_QUEUE", queue)
    monkeypatch.setattr(study_app, "_MODE", "live")
    url = "https://example.test/reports"
    doc = _document("Reports", collection, "book", url, url)
    passages = [next(_prose_passages(doc, title, url, title)) for title in ("Excerpts", "Appendix")]
    job, _ = corpus_queue.enqueue(queue, {"documents": [doc], "chunks": passages})
    directory, = import_store.register_prepared_jobs(root, queue)
    state = directory / "state.json"
    record = json.loads(state.read_text())
    corpus_queue.marker(job, "graph", "partial").touch()
    key = source_catalog.source_key(collection, doc["id"])
    ids = {p["id"] for p in passages}
    graph = Mock()
    graph.published_chunks.return_value = {key: {passages[0]["id"], "unexpected-id"}}
    monkeypatch.setattr(source_catalog, "PassageGraph", Mock(return_value=graph))
    indexed = Mock(return_value=False)
    monkeypatch.setattr(source_catalog, "_indexed", indexed)
    window = [100]
    monkeypatch.setattr(source_catalog, "monotonic", lambda: window[0])
    browser = Mock()
    browser.state.user = {"username": "reader", "role": "normal"}
    assert not retrieval.ready_collections()
    import_store.save_json(state, record | {"neo4j": "partial"})
    assert not retrieval.ready_collections()  # No completed embedding stage.
    corpus_queue.marker(job, "embeddings", "done").touch()
    window[0] += 16
    assert not retrieval.ready_collections()  # Missing expected Qdrant points.
    assert indexed.call_args.args[2:] == (key, ids)
    indexed.return_value = True
    window[0] += 16
    query = SearchRequest(question="Appendix", collections=[key])
    if collection == "imported":
        hidden = study_app.workspace_data(browser)
        assert not hidden["collections"] and not hidden["partial_graphs"]
        with pytest.raises(HTTPException) as denied:
            study_app.search(query, browser)
        assert denied.value.status_code == 403
        browser.state.user = {"username": "admin", "role": "elevated"}

    snapshot = study_app.workspace_data(browser)
    gaps = {key: {"covered": 1, "total": 2}}
    assert list(snapshot["collections"]) == [key] and snapshot["partial_graphs"] == gaps
    assert study_app._sources(query, browser.state.user) == ([key], [key])
    # The passage absent from Neo4j still makes it into Ask and Delve.
    point = {"id": passages[1]["id"], "payload": passages[1]}
    monkeypatch.setattr(retrieval, "_retrieve", Mock(return_value=[point]))
    monkeypatch.setattr(study_app, "_explore", lambda request, result, *args: result)
    answer = study_app.search(query, browser)
    assert answer["passages"][0]["id"] == point["id"]
    scope = delve_search.Scope([key], {}, None, 0, [key], {})
    _, accepts, _ = delve_search._corpus(scope, retrieval.ready_collections())
    assert accepts(point["payload"])

    # Replacing a published graph keeps the previous coverage available.
    import_store.save_json(state, record | {"neo4j": "running", "neo4j_graph_version": "previous"})
    assert study_app.workspace_data(browser)["partial_graphs"] == gaps
    corpus_queue.marker(job, "graph", "partial").unlink()
    corpus_queue.marker(job, "graph", "done").touch()
    graph.published_chunks.return_value = {key: ids}
    import_store.save_json(state, record | {"neo4j": "done"})
    assert study_app.workspace_data(browser)["partial_graphs"] == {}
    assert study_app.research.session(answer["session_id"], browser)["settings"]["partial_graphs"] == gaps
