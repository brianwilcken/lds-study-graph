import json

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
