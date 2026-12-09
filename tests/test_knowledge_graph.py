import json
import sqlite3

import pytest
import requests

from scraper import knowledge_graph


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
    pilot = knowledge_graph.build_knowledge_graph([input_path], output, ollama_url=host, limit_chunks=1)
    assert json.loads(pilot.read_text(encoding="utf-8"))["chunks_processed"] == 1
    graph_path = knowledge_graph.build_knowledge_graph([input_path], output, ollama_url=host)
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
