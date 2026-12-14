"""D002 round trips through real HTTP routes and a persistent, isolated SQLite file."""

from hashlib import sha256
import json
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from scraper.study_ui import app, auth, commentary, research, retrieval


BOOK = "book-of-mormon"
QUESTION = "What did Alma teach about faith?"
HEADERS = {"X-Study-Request": "1"}


def sign_in(browser, username="reader"):
    response = browser.post("/api/auth/login", headers=HEADERS,
                            json={"username": username, "password": "test password only"})
    assert response.status_code == 204


@pytest.fixture
def sources(tmp_path, monkeypatch):
    monkeypatch.setenv("LDS_STUDY_AUTH_DB", str(tmp_path / "workspace.sqlite3"))
    monkeypatch.setattr(app, "_MODE", "live")
    auth.initialize()
    with auth.connection() as db:
        for name, role in [("reader", "normal"), ("other", "elevated")]:
            salt = name.encode()
            db.execute("INSERT INTO users VALUES (?, ?, ?, ?)",
                       (name, role, salt, auth.password_hash("test password only", salt)))
    # Start with an existing account database, before any research tables.
    monkeypatch.setattr(retrieval, "ready_collections", lambda: {BOOK})
    first = {"title": "Alma", "reference": "Alma 32:21", "document_id": "doc",
             "collection": BOOK, "kind": "scripture", "chunk_id": "32-21",
             "chapter": 32, "verse_start": 21, "verse_end": 21, "source_revision": "edition-A",
             "text": "A quotation  with\nspacing and faith.", "content_hash": "index-version"}
    second = first | {"chunk_id": "32-22", "text": "Second result", "reference": "Alma 32:22"}
    points = [{"id": "z", "payload": first}, {"id": "a", "payload": second}]
    monkeypatch.setattr(retrieval, "_retrieve", lambda *_: points)

    faith = {"id": "f", "name": "Faith", "type": "concept"}
    hope = {"id": "h", "name": "Hope", "type": "concept"}
    graph = Mock()
    mention = {"id": "m", "text": "faith", "start": 30, "end": 35}
    graph.seeds.return_value = [{"passage_id": "z", "entities": [faith | {"mention": mention}]}]
    graph.neighbors.return_value = [{
        "source": faith, "target": hope, "relationship_id": "r", "predicate": "related_to",
        "direct_id": "z", "direct_span": first | mention,
        "extra": second | {"id": "e", "text": "result", "start": 7, "end": 13},
    }]
    monkeypatch.setattr(retrieval, "PassageGraph", lambda _: graph)
    return points, graph


@pytest.mark.parametrize("stream", [False, True])
def test_reopen_frozen_evidence_offline_after_restart(sources, monkeypatch, stream):
    points, graph = sources
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        monkeypatch.setattr(commentary, "answer", Mock(side_effect=app.AskWorkerUnavailable("offline")))
        response = browser.post("/api/search/stream" if stream else "/api/search",
                                headers=HEADERS, json={"question": QUESTION, "collections": [BOOK]})
        assert response.status_code == 200
        if stream:
            events = [json.loads(line) for line in response.iter_lines()]
            result = next(event["result"] for event in events if event["type"] == "hop")
            session_id = events[0]["session_id"]
        else:
            result = response.json()
            session_id = result["session_id"]
        row, = browser.get("/api/research").json()["sessions"]
        assert row["has_evidence"] and "result" not in row
        assert row["status"] == ("partial" if stream else "complete")
        assert row["session_id"] == session_id

    points.reverse()
    points[1]["payload"]["text"] = "A new transcription."
    graph.neighbors.return_value.clear()
    offline = Mock(side_effect=AssertionError("unexpected live lookup"))
    for name in ("ready_collections", "_retrieve", "PassageGraph", "lookup", "search"):
        monkeypatch.setattr(retrieval, name, offline)
    monkeypatch.setattr(commentary, "answer", offline)
    with TestClient(app.app, base_url="https://testserver") as browser:
        url = f"/api/research/{session_id}/evidence"
        assert browser.get(url).status_code == 401
        sign_in(browser)
        assert browser.get("/api/workspace?catalog=false").status_code == 200
        record = browser.get(url).json()
        assert record["revision_id"] == row["revision_id"]
        assert record["question"] == QUESTION
        assert record["access_role"] == "normal" and record["acquired_at"]
        assert record["settings"]["collections"] == [BOOK]
        saved = record["result"]
        assert saved["graph"] == result["graph"]
        assert saved["passages"] == result["passages"]
        assert [p["id"] for p in saved["passages"]] == ["z", "a", "evidence-e"]
        first, _, extra = saved["passages"]
        assert first["quote"] == "A quotation  with\nspacing and faith."
        assert first["source"]["text_sha256"] == sha256(first["quote"].encode()).hexdigest()
        assert first["source"]["source_revision"] == "edition-A"
        assert first["source"]["document_id"] == "doc" and first["source"]["verse_start"] == 21
        assert extra["source"]["start"] == 7 and extra["source"]["end"] == 13
        mention, edge = saved["graph"]["edges"]
        assert mention["spans"][0]["passage_id"] == "z"
        assert edge["paths"] == [[mention["id"], edge["id"]]]
        assert [s["text"] for s in edge["spans"]] == ["faith", "result"]
        assert edge["spans"][0]["source"]["start"] == 30
        assert browser.get(url).json() == record
        assert len(browser.get("/api/research").json()["sessions"]) == 1
        sign_in(browser, "other")
        assert browser.get(url).status_code == 404
        assert browser.get("/api/research").json()["sessions"] == []
        offline.assert_not_called()


def test_old_entries_and_empty_results_are_distinct(sources):
    points, _ = sources
    points.clear()
    with TestClient(app.app, base_url="https://testserver") as browser:
        sign_in(browser)
        old = research.begin("reader", QUESTION, {})
        old.finish("complete")
        assert browser.get(f"/api/research/{old.session_id}/evidence").status_code == 404
        response = browser.post("/api/search/stream", headers=HEADERS, json={"question": QUESTION})
        latest, original = browser.get("/api/research").json()["sessions"]
        assert latest["has_evidence"] and not original["has_evidence"]
        url = f'/api/research/{response.json()["session_id"]}/evidence'
        assert browser.get(url).json()["result"]["passages"] == []
