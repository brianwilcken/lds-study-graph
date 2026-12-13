import json
import sqlite3
from threading import Event

import pytest
import requests

from scraper import knowledge_graph
from scraper.export_neo4j import export_neo4j


def test_chunks_remove_shared_navigation_and_keep_original_offsets(tmp_path):
    navigation = "Saturday Morning Session\n\nTalk A\n\nTalk B\n\nPresenter\n\nTalk C\n\n"
    bodies = [
        navigation + "Paul wrote Romans. " * 9,
        navigation + "Nephi appeared in the account. " * 7,
    ]
    input_path = tmp_path / "talks.json"
    input_path.write_text(json.dumps([
        {"conference": "2026/04", "title": title, "body": body}
        for title, body in zip(["A", "B"], bodies)
    ]), encoding="utf-8")

    chunks = knowledge_graph._load_chunks([input_path], 64, 16, "2026/04")
    for title, body in zip(["A", "B"], bodies):
        talk_chunks = [chunk for chunk in chunks if chunk.talk["title"] == title]
        assert len(talk_chunks) > 1
        assert talk_chunks[0].start == len(navigation)
        assert talk_chunks[-1].start + len(talk_chunks[-1].text) == len(body.rstrip())
        for chunk in talk_chunks:
            assert len(chunk.text) <= 64
            assert chunk.text == body[chunk.start:chunk.start + len(chunk.text)]
        for left, right in zip(talk_chunks, talk_chunks[1:]):
            assert right.start < left.start + len(left.text)


def test_graph_extracts_grounded_edges_and_resumes_from_checkpoint(tmp_path, monkeypatch):
    input_path = tmp_path / "talks.json"
    talks = [
        {"title": "First", "url": "https://example.test/first", "body": "Paul wrote Romans."},
        {"title": "Second", "url": "https://example.test/second", "body": "Paul wrote Romans long ago."},
    ]
    input_path.write_text(json.dumps(talks), encoding="utf-8")
    host = "http://192.168.45.1:11434"
    sent_titles = []
    progress = tmp_path / "progress"

    def reply(payload):
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(payload).encode("utf-8")
        return response

    def tags(session, url, **kwargs):
        assert url == f"{host}/api/tags"
        return reply({"models": [{"name": "gemma4:31b", "digest": "test-digest"}]})

    def chat(session, url, *, json, **kwargs):
        assert url == f"{host}/api/chat"
        assert kwargs["headers"]["Connection"] == "close"
        assert json["model"] == "gemma4:31b"
        assert json["format"]["required"] == ["entities", "relations"]
        assert not json["stream"]
        assert int(progress.read_text()) == len(sent_titles)
        sent_titles.append(json["messages"][1]["content"])
        return reply({"message": {"content": payload}, "done_reason": "stop"})

    payload = json.dumps({
        "entities": [
            {"id": "a", "name": "Paul", "type": "person", "mention": "Paul"},
            {"id": "b", "name": "Romans", "type": "scripture", "mention": "Romans"},
            {"id": "c", "name": "Peter", "type": "person", "mention": "Peter"},
        ],
        "relations": [
            {"subject": "a", "predicate": "authored", "object": "b", "evidence": "Paul wrote Romans"},
            {"subject": "a", "predicate": "cited", "object": "b", "evidence": "Paul cited Romans"},
        ],
    })
    monkeypatch.setattr(requests.Session, "get", tags)
    monkeypatch.setattr(requests.Session, "post", chat)

    output = tmp_path / "graph"
    pilot = knowledge_graph.build_knowledge_graph(
        [input_path], output, ollama_url=host, limit_chunks=1, progress_file=progress,
    )
    assert json.loads(pilot.read_text(encoding="utf-8"))["chunks_processed"] == 1
    assert int(progress.read_text()) == 1
    graph_path = knowledge_graph.build_knowledge_graph([input_path], output, ollama_url=host, progress_file=progress)
    assert int(progress.read_text()) == 2
    assert [json.loads(message)["title"] for message in sent_titles] == ["First", "Second"]

    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    assert graph["chunks_processed"] == graph["chunks_total"] == 2
    assert graph["discarded_entities"] == graph["discarded_relations"] == 2
    assert {node["name"] for node in graph["nodes"]} == {"Paul", "Romans"}
    edge, = graph["edges"]
    assert edge["predicate"] == "authored"
    assert {edge["source"], edge["target"]} == {node["id"] for node in graph["nodes"]}
    sources = {talk["id"]: talk["url"] for talk in graph["talks"]}
    original = {talk["url"]: talk["body"] for talk in talks}
    assert len(edge["evidence"]) == 2
    for evidence in edge["evidence"]:
        body = original[sources[evidence["talk_id"]]]
        assert evidence["text"] == body[evidence["start"]:evidence["end"]] == "Paul wrote Romans"

    saved_graph = graph_path.read_bytes()
    restarted = knowledge_graph.build_knowledge_graph([input_path], output, ollama_url=host)
    assert restarted.read_bytes() == saved_graph
    assert len(sent_titles) == 2


def test_newest_first_publishes_completed_conferences_and_resumes_partial_one(tmp_path, monkeypatch):
    input_path = tmp_path / "talks.json"
    input_path.write_text(json.dumps([
        {"conference": date, "title": title, "body": "Paul wrote Romans."}
        for date, title in [
            ("2025/04", "Oldest"), ("2026/04", "April 2026"),
            ("2025/10", "October first"), ("2026/10", "October 2026"),
            ("2025/10", "October second"),
        ]
    ]), encoding="utf-8")

    output = tmp_path / "graph"
    backfill = output / "knowledge-graph-backfill.json"
    attempted = []
    interrupt = True

    def extract(session, url, model, chunk, timeout):
        title = chunk.talk["title"]
        attempted.append(title)
        if title == "October second" and interrupt:
            raise RuntimeError("Interrupted")
        if title == "Oldest" and backfill.exists():
            published = json.loads(backfill.read_text(encoding="utf-8"))
            assert published["chunks_processed"] == 4
        return knowledge_graph._clean_extraction({
            "entities": [{"id": "a", "name": "Paul", "type": "person", "mention": "Paul"}],
            "relations": [],
        }, chunk.text)

    monkeypatch.setattr(knowledge_graph, "_get_model_digest", lambda *args: "test-digest")
    monkeypatch.setattr(knowledge_graph, "_extract", extract)
    knowledge_graph.build_knowledge_graph([input_path], output, conference="2026/04")
    existing_graph = knowledge_graph.build_knowledge_graph([input_path], output, conference="2026/10")
    original = existing_graph.read_bytes()
    attempted.clear()

    with pytest.raises(RuntimeError, match="October second"):
        knowledge_graph.build_knowledge_graph([input_path], output, newest_first=True)
    assert attempted == ["October first", "October second"]
    published = json.loads(backfill.read_text(encoding="utf-8"))
    assert published["chunks_processed"] == 2
    assert published["chunks_total"] == 5
    assert [talk["title"] for talk in published["talks"]] == ["October 2026", "April 2026"]

    interrupt = False
    attempted.clear()
    assert knowledge_graph.build_knowledge_graph([input_path], output, newest_first=True) == backfill
    assert attempted == ["October second", "Oldest"]
    published = json.loads(backfill.read_text(encoding="utf-8"))
    assert published["chunks_processed"] == 5
    assert [talk["title"] for talk in published["talks"]] == [
        "October 2026", "April 2026", "October first", "October second", "Oldest",
    ]
    node, = published["nodes"]
    assert len(node["mentions"]) == 5
    assert existing_graph.read_bytes() == original

    saved_graph = backfill.read_bytes()
    attempted.clear()
    knowledge_graph.build_knowledge_graph([input_path], output, newest_first=True)
    assert backfill.read_bytes() == saved_graph
    assert attempted == []


def test_extract_changes_sampling_after_ollama_repeat_limit(monkeypatch):
    options = []

    def post(session, url, *, json, **kwargs):
        options.append(json["options"].copy())
        response = requests.Response()
        response.url = url
        if len(options) == 1:
            response.status_code = 500
            response._content = b'{"error":"prediction aborted, token repeat limit reached"}'
        else:
            response.status_code = 200
            response._content = b'{"message":{"content":"{\\"entities\\":[],\\"relations\\":[]}"}}'
        return response

    monkeypatch.setattr(requests.Session, "post", post)
    monkeypatch.setattr(knowledge_graph.time, "sleep", lambda seconds: None)
    chunk = knowledge_graph.Chunk("id", {"title": "Talk", "author": "", "conference": "2025/10"}, 0, "Text")
    with requests.Session() as session:
        result = knowledge_graph._extract(session, "http://example.test", "gemma4:31b", chunk, 5)
    assert result["entities"] == result["relations"] == []
    assert options[0] == knowledge_graph._OPTIONS
    assert options[1]["temperature"] > options[0]["temperature"]
    assert options[1]["seed"] != options[0]["seed"]
    assert knowledge_graph._OPTIONS["temperature"] == 0


def test_extract_retries_colliding_entity_ids_with_numbered_ids(monkeypatch):
    prompts = []
    entities = [
        {"id": "smith", "name": "Joseph F. Smith", "type": "person", "mention": "Joseph F. Smith"},
        {"id": "smith", "name": "Joseph Fielding Smith", "type": "person", "mention": "Joseph Fielding Smith"},
    ]

    def post(session, url, *, json: dict, **kwargs):
        prompts.append(json["messages"][0]["content"])
        if len(prompts) > 1:
            entities[0]["id"], entities[1]["id"] = "e1", "e2"
        response = requests.Response()
        response.status_code = 200
        response._content = encode_reply()
        return response

    def encode_reply():
        return json.dumps({"message": {"content": json.dumps({"entities": entities, "relations": []})}}).encode()

    monkeypatch.setattr(requests.Session, "post", post)
    monkeypatch.setattr(knowledge_graph.time, "sleep", lambda _: None)
    chunk = knowledge_graph.Chunk("id", {"title": "Talk", "author": "", "conference": "1972/10"}, 0,
                                  "Joseph F. Smith and Joseph Fielding Smith")
    with requests.Session() as session:
        result = knowledge_graph._extract(session, "http://example.test", "gemma4:26b", chunk, 5)
    assert [item["id"] for item in result["entities"]] == ["e1", "e2"]
    assert len(prompts) == 2 and "unique ID using numbered strings" in prompts[1]


def test_backfill_defers_an_isolated_failure_and_retries_it_on_restart(tmp_path, monkeypatch):
    input_path = tmp_path / "talks.json"
    input_path.write_text(json.dumps([
        {"conference": "2025/10", "title": "Fails once", "body": "Paul wrote Romans."},
        {"conference": "2025/10", "title": "Continues", "body": "Paul wrote Romans."},
        {"conference": "2025/04", "title": "Oldest", "body": "Paul wrote Romans."},
    ]), encoding="utf-8")
    attempted = []
    should_fail = True

    def extract(session, url, model, chunk, timeout):
        title = chunk.talk["title"]
        attempted.append(title)
        if title == "Fails once" and should_fail:
            raise knowledge_graph.ChunkExtractionError("repeat limit")
        return knowledge_graph._clean_extraction({"entities": [], "relations": []}, chunk.text)

    monkeypatch.setattr(knowledge_graph, "_get_model_digest", lambda *args: "test-digest")
    monkeypatch.setattr(knowledge_graph, "_extract", extract)
    output = tmp_path / "graph"
    graph = knowledge_graph.build_knowledge_graph([input_path], output, newest_first=True)
    published = json.loads(graph.read_text(encoding="utf-8"))
    assert attempted == ["Fails once", "Continues", "Oldest"]
    assert published["chunks_processed"] == 2
    assert [talk["title"] for talk in published["talks"]] == ["Continues", "Oldest"]
    failure, = published["failed_chunks"]
    assert (failure["index"], failure["title"], failure["error"]) == (1, "Fails once", "repeat limit")

    should_fail = False
    attempted.clear()
    knowledge_graph.build_knowledge_graph([input_path], output, newest_first=True)
    published = json.loads(graph.read_text(encoding="utf-8"))
    assert attempted == ["Fails once"]
    assert published["chunks_processed"] == 3
    assert published["failed_chunks"] == []
    with sqlite3.connect(output / "extractions.sqlite3") as checkpoint:
        assert checkpoint.execute("SELECT COUNT(*) FROM extraction_failures").fetchone() == (0,)


def test_backfill_continues_with_new_model_and_tracks_reused_chunks(tmp_path, monkeypatch):
    input_path = tmp_path / "talks.json"
    input_path.write_text(json.dumps([
        {"conference": date, "title": date, "body": "Paul wrote Romans."}
        for date in ("2025/04", "2026/10", "2025/10")
    ]), encoding="utf-8")
    models = {"gemma4:31b": "old-digest", "gemma4:26b": "new-digest"}
    called = []

    def extract(session, url, model, chunk, timeout):
        called.append((model, chunk.talk["conference"], chunk.id))
        return knowledge_graph._clean_extraction({"entities": [], "relations": []}, chunk.text)

    monkeypatch.setattr(knowledge_graph, "_get_model_digest", lambda session, url, model: models[model])
    monkeypatch.setattr(knowledge_graph, "_extract", extract)
    output = tmp_path / "graph"
    knowledge_graph.build_knowledge_graph([input_path], output, newest_first=True, limit_chunks=2)
    prior_ids = [chunk_id for _, _, chunk_id in called]
    called.clear()

    kwargs = {"newest_first": True, "model": "gemma4:26b", "reuse_checkpoint": ("gemma4:31b", "old-digest")}
    graph_path = knowledge_graph.build_knowledge_graph([input_path], output, **kwargs)
    assert [(model, date) for model, date, _ in called] == [("gemma4:26b", "2025/04")]
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    assert graph["chunks_processed"] == 3
    assert graph["model"] == "gemma4:26b"
    assert graph["reused_checkpoint"] == {
        "model": "gemma4:31b", "model_digest": "old-digest", "chunk_ids": prior_ids,
    }
    saved_graph = graph_path.read_bytes()
    called.clear()
    knowledge_graph.build_knowledge_graph([input_path], output, **kwargs)
    assert called == []
    assert graph_path.read_bytes() == saved_graph


def test_available_ollama_server_takes_the_next_chunk(tmp_path, monkeypatch):
    input_path = tmp_path / "talks.json"
    input_path.write_text(json.dumps([
        {"conference": date, "title": title, "body": "Paul wrote Romans."}
        for date, title in (("2026/10", "First"), ("2026/10", "Second"), ("2026/04", "Third"))
    ]), encoding="utf-8")
    slow, fast = "http://slow:11434", "http://fast:11434"
    fast_started_third = Event()
    calls = []

    def extract(session, url, model, chunk, timeout):
        title = chunk.talk["title"]
        calls.append((title, url))
        if title == "First":
            assert fast_started_third.wait(5)
        if title == "Third":
            fast_started_third.set()
        return knowledge_graph._clean_extraction({"entities": [], "relations": []}, chunk.text)

    monkeypatch.setattr(knowledge_graph, "_get_model_digest", lambda *args: "test-digest")
    monkeypatch.setattr(knowledge_graph, "_extract", extract)
    output = tmp_path / "graph"
    kwargs = {"ollama_url": [slow, fast], "newest_first": True}
    graph = knowledge_graph.build_knowledge_graph([input_path], output, **kwargs)
    assert sorted(calls) == [("First", slow), ("Second", fast), ("Third", fast)]
    assert [talk["title"] for talk in json.loads(graph.read_bytes())["talks"]] == ["First", "Second", "Third"]
    saved = graph.read_bytes()
    calls.clear()
    knowledge_graph.build_knowledge_graph([input_path], output, **kwargs)
    assert calls == []
    assert graph.read_bytes() == saved


def test_ollama_server_failure_requeues_the_chunk(tmp_path, monkeypatch):
    input_path = tmp_path / "talks.json"
    input_path.write_text(json.dumps([
        {"title": title, "body": "Paul wrote Romans."}
        for title in ("First", "Second", "Third")
    ]), encoding="utf-8")
    unavailable, available = "http://unavailable:11434", "http://available:11434"
    calls = []

    def extract(session, url, model, chunk, timeout):
        calls.append((chunk.talk["title"], url))
        if url == unavailable:
            raise RuntimeError("Connection lost")
        return knowledge_graph._clean_extraction({"entities": [], "relations": []}, chunk.text)

    monkeypatch.setattr(knowledge_graph, "_get_model_digest", lambda *args: "test-digest")
    monkeypatch.setattr(knowledge_graph, "_extract", extract)
    graph = knowledge_graph.build_knowledge_graph(
        [input_path], tmp_path / "graph", ollama_url=[unavailable, available],
    )
    assert sorted(calls) == [
        ("First", available), ("First", unavailable), ("Second", available), ("Third", available),
    ]
    assert json.loads(graph.read_bytes())["chunks_processed"] == 3


def test_ollama_worker_rejoins_only_after_its_model_matches(monkeypatch, capsys):
    recovering, healthy = "http://recovering:11434", "http://healthy:11434"
    chunks = [knowledge_graph.Chunk(str(i), {"title": str(i)}, 0, "Paul wrote Romans.") for i in range(1, 6)]
    rejoined = Event()
    probes = []

    def extract(session, url, model, chunk, timeout):
        if url == recovering:
            if not probes:
                raise RuntimeError("Connection lost")
            assert probes == ["different-digest", "expected-digest"]
            rejoined.set()
        elif chunk.id != "2":
            assert rejoined.wait(5)
        return {"id": chunk.id}

    def model_digest(session, url, model):
        assert url == recovering
        digest = "different-digest" if not probes else "expected-digest"
        probes.append(digest)
        return digest

    monkeypatch.setattr(knowledge_graph, "_WORKER_RECONNECT_SECONDS", 0.01)
    monkeypatch.setattr(knowledge_graph, "_get_model_digest", model_digest)
    monkeypatch.setattr(knowledge_graph, "_extract", extract)
    with requests.Session() as session:
        results = list(knowledge_graph._completed_extractions(
            session, [recovering, healthy], "gemma", "expected-digest", enumerate(chunks, 1), 5,
        ))

    assert sorted(index for index, _, _ in results) == [1, 2, 3, 4, 5]
    assert any(url == recovering for _, url, _ in results)
    assert "different gemma digest" in capsys.readouterr().err


def test_extraction_waits_when_all_workers_are_offline(monkeypatch):
    urls = ["http://one:11434", "http://two:11434"]
    chunks = [knowledge_graph.Chunk(str(i), {"title": str(i)}, 0, "Paul wrote Romans.") for i in range(1, 4)]
    pending = set(urls)

    def extract(session, url, model, chunk, timeout):
        if url in pending:
            pending.remove(url)
            raise RuntimeError("Temporary outage")
        return {"id": chunk.id}

    monkeypatch.setattr(knowledge_graph, "_WORKER_RECONNECT_SECONDS", 0.01)
    monkeypatch.setattr(knowledge_graph, "_get_model_digest", lambda *args: "expected-digest")
    monkeypatch.setattr(knowledge_graph, "_extract", extract)
    with requests.Session() as session:
        results = list(knowledge_graph._completed_extractions(
            session, urls, "gemma", "expected-digest", enumerate(chunks, 1), 5,
        ))

    assert sorted(index for index, _, _ in results) == [1, 2, 3]
    assert not pending


def test_corpus_extracts_and_exports_passage_evidence_with_stable_ids(tmp_path, monkeypatch):
    corpus_path = tmp_path / "corpus.json"
    documents = [
        {"id": "nt", "title": "New Testament", "kind": "scripture", "collection": "new-testament"},
        {"id": "jtc", "title": "Jesus the Christ", "kind": "book", "collection": "jesus-the-christ"},
    ]
    passages = [
        {"id": "verse-chunk", "document_id": "nt", "reference": "Romans 1:1", "chapter": 1,
         "kind": "scripture", "collection": "new-testament", "text": "Paul wrote Romans."},
        {"id": "book-chunk", "document_id": "jtc", "reference": "Jesus the Christ, chapter 1", "chapter": 1,
         "kind": "book", "collection": "jesus-the-christ", "text": "Paul wrote Romans."},
    ]
    corpus_path.write_text(json.dumps({"documents": documents, "chunks": passages}), encoding="utf-8")
    payload = {
        "entities": [
            {"id": "p", "name": "Paul", "type": "person", "mention": "Paul"},
            {"id": "r", "name": "Romans", "type": "scripture", "mention": "Romans"},
        ],
        "relations": [
            {"subject": "p", "object": "r", "predicate": "authored", "evidence": "Paul wrote Romans."},
        ],
    }
    calls = []

    def post(session, url, **kwargs):
        messages = kwargs["json"]["messages"]
        assert "scripture or book passage" in messages[0]["content"]
        context = json.loads(messages[1]["content"])
        calls.append((context["title"], context["kind"], context["reference"]))
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps({
            "message": {"content": json.dumps(payload)}, "done_reason": "stop",
        }).encode("utf-8")
        return response

    monkeypatch.setattr(knowledge_graph, "_get_model_digest", lambda *args: "test-digest")
    monkeypatch.setattr(requests.Session, "post", post)
    graph_path = knowledge_graph.build_knowledge_graph([], tmp_path / "kg", corpus=corpus_path)
    assert calls == [
        ("New Testament", "scripture", "Romans 1:1"),
        ("Jesus the Christ", "book", "Jesus the Christ, chapter 1"),
    ]
    graph_bytes = graph_path.read_bytes()
    graph = json.loads(graph_bytes)
    assert graph["chunks"] == passages
    assert graph["documents"] == documents
    assert graph["chunks_processed"] == graph["chunks_total"] == 2
    edge, = graph["edges"]
    assert edge["evidence"] == [
        {"chunk_id": passage["id"], "start": 0, "end": 18, "text": "Paul wrote Romans."}
        for passage in passages
    ]

    calls.clear()
    knowledge_graph.build_knowledge_graph([], tmp_path / "kg", corpus=corpus_path)
    assert calls == []
    assert graph_path.read_bytes() == graph_bytes

    output_path = tmp_path / "import.cypher"
    counts = export_neo4j(graph_path, output_path)
    assert counts == {
        "entities": 2, "corpus documents": 2, "corpus chunks": 2,
        "relationships": 1, "mentions": 4, "evidence spans": 2,
    }
    script = output_path.read_text(encoding="utf-8")
    assert "MERGE (evidence)-[:FROM_CORPUS_CHUNK]->(chunk)" in script
    assert "MERGE (evidence)-[:EVIDENCE_SUBJECT]->(subject)" in script
    assert "MERGE (evidence)-[:EVIDENCE_OBJECT]->(object)" in script
    assert 'chunk_id: "verse-chunk", start: 0, end: 18' in script
    assert 'chunk_id: "book-chunk", start: 0, end: 18' in script

    passages[1]["text"] = "In the text, Paul wrote Romans."
    corpus_path.write_text(json.dumps({"documents": documents, "chunks": passages}), encoding="utf-8")
    knowledge_graph.build_knowledge_graph([], tmp_path / "kg", corpus=corpus_path)
    assert calls == [("Jesus the Christ", "book", "Jesus the Christ, chapter 1")]
