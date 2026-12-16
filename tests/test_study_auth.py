import json
import socket
from stat import S_IMODE
import sys
from threading import Thread
from time import monotonic, sleep

import pytest
import requests
import uvicorn

from scraper.study_ui import app as study_app, auth, imports_api, retrieval


PASSWORD = "test credentials only"
WRITE = {"X-Study-Request": "1"}


def account(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["auth", *args])
    monkeypatch.setattr(auth, "getpass", lambda _: PASSWORD)
    auth.main()


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    database = tmp_path / "auth.sqlite3"
    monkeypatch.setenv("LDS_STUDY_AUTH_DB", str(database))
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(tmp_path / "imports"))
    monkeypatch.setattr(imports_api, "DEFAULT_QUEUE", tmp_path / "queue")
    monkeypatch.setattr(study_app, "_MODE", "live")
    monkeypatch.setattr(retrieval, "ready_collections", lambda: frozenset({"book-of-mormon", "imported"}))
    monkeypatch.setattr(retrieval, "search", lambda question, collections, expand: {
        "question": question, "passages": [], "graph_expanded": expand, "collections": collections,
    })
    monkeypatch.setattr(retrieval, "lookup", lambda *args: (retrieval.search(*args), []))
    account(monkeypatch, "create", "Reader", "normal")
    account(monkeypatch, "create", "Editor", "elevated")
    assert S_IMODE(database.stat().st_mode) == 0o600
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(study_app.app, log_level="error"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        deadline = monotonic() + 5
        try:
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(0.02)
            assert server.started
            yield base
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive()


def login(client, base, username, password=PASSWORD, headers=WRITE):
    return client.post(base + "/api/auth/login", json={"username": username, "password": password},
                       headers=headers, timeout=3)


def test_public_about_and_attribution(workspace):
    with requests.Session() as browser:
        def page(path):
            response = browser.get(workspace + path, allow_redirects=False, timeout=3)
            assert response.status_code == 200
            assert "© 2026 Brian M. Wilcken" in response.text
            return response.text

        for path in ("/login", "/register"):
            content = page(path)
            assert 'href="/about"' in content
            assert "An independent, noncommercial research initiative dedicated to advancing Restoration scholarship." in content
        about = page("/about")
        assert "Research Purpose and Independence" in about
        assert "noncommercial research initiative developed exclusively" in about
        assert "neither affiliated with nor endorsed by" in about
        assert "copyrights, licensing agreements" in about
        assert 'href="mailto:bmwinutah@gmail.com"' in about
        assert 'src="/assets/brian-wilcken.jpg"' in about
        photo = browser.get(workspace + "/assets/brian-wilcken.jpg", timeout=3)
        assert photo.status_code == 200 and photo.headers["Content-Type"] == "image/jpeg"
        assert photo.content.startswith(b"\xff\xd8")
        assert browser.head(workspace + "/about", timeout=3).status_code == 200
        for path in ("/assets/index.html", "/assets/workspace.js", "/api/research"):
            assert browser.get(workspace + path, timeout=3).status_code == 401
        assert login(browser, workspace, "Reader").status_code == 204
        assert 'href="/about"' in page("/")
        assert page("/about") == about


def test_http_permissions_for_anonymous_normal_and_elevated(workspace):
    with requests.Session() as browser:
        landing = browser.get(workspace, allow_redirects=False, timeout=3)
        assert landing.status_code == 303 and landing.headers["Location"] == "/login"
        sign_in = browser.get(workspace + "/login", timeout=3).text
        assert "<title>Sign in | PONDER Restoration Studies</title>" in sign_in
        expansion = "Platform for Organizing and Navigating Documentary Evidence of the Restoration"
        assert expansion in sign_in
        assert browser.get(workspace + "/assets/login.js", timeout=3).ok
        assert browser.get(workspace + "/assets/index.html", timeout=3).status_code == 401
        assert browser.get(workspace + "/api/workspace", timeout=3).status_code == 401
        assert browser.post(workspace + "/api/search/stream", timeout=3).status_code == 401
        assert login(browser, workspace, "Reader", headers={}).status_code == 403

        assert login(browser, workspace, "Reader").status_code == 204
        home = browser.get(workspace, timeout=3).text
        assert study_app.app.title == "PONDER Restoration Studies"
        assert f"<title>{study_app.app.title}</title>" in home
        assert expansion in home
        steps = ("Pose", "Observe", "Navigate", "Delve", "Evaluate", "Record")
        positions = [home.index(f"<li><strong>{step}</strong>") for step in steps]
        assert positions == sorted(positions)
        catalog = browser.get(workspace + "/api/workspace", timeout=3).json()
        assert catalog["user"] == {"username": "reader", "role": "normal"}
        assert catalog["collections"] == {"book-of-mormon": "Book of Mormon"}
        assert not catalog["imports"]
        for method, path in [("GET", "/api/imports"), ("GET", "/api/imports/file/source"),
                             ("POST", "/api/imports?filename=file.txt"), ("POST", "/api/imports/url"),
                             ("POST", "/api/imports/file/title"), ("POST", "/api/imports/file/pause"),
                             ("POST", "/api/imports/file/retry"), ("POST", "/api/imports/file/publish"),
                             ("POST", "/api/imports/pipeline"),
                             ("POST", "/api/graph/preview"), ("GET", "/openapi.json")]:
            assert browser.request(method, workspace + path, headers=WRITE, timeout=3).status_code == 403
        query = {"question": "Faith", "expand": True}
        search = browser.post(workspace + "/api/search", json=query, headers=WRITE, timeout=3)
        assert search.json()["collections"] == ["book-of-mormon"]
        assert search.json()["graph_expanded"] is True
        stream = browser.post(workspace + "/api/search/stream", json=query, headers=WRITE, timeout=3)
        assert stream.json()["type"] == "retrieval"
        for path in ("/api/search", "/api/search/stream"):
            assert browser.post(workspace + path, json=query | {"collections": ["imported"]},
                                headers=WRITE, timeout=3).status_code == 403

        signed_in = login(browser, workspace, "Editor")
        assert signed_in.status_code == 204
        assert "HttpOnly" in signed_in.headers["Set-Cookie"] and "SameSite=strict" in signed_in.headers["Set-Cookie"]
        catalog = browser.get(workspace + "/api/workspace", timeout=3).json()
        assert catalog["user"]["role"] == "elevated" and catalog["imports"] and "imported" in catalog["collections"]
        token = browser.cookies[auth.COOKIE]
        remote = WRITE | {"Host": "study.example.org", "X-Forwarded-Proto": "https",
                          "Cookie": f"{auth.SECURE_COOKIE}={token}"}
        assert browser.get(workspace + "/api/imports", headers=remote, timeout=3).status_code == 200
        upload = browser.post(workspace + "/api/imports?filename=notes.txt", headers=remote, data=b"Notes", timeout=3)
        assert upload.status_code == 202
        assert browser.post(workspace + "/api/graph/preview", json={"kind": "node", "id": "nephi"},
                            headers=WRITE, timeout=3).status_code == 200
        assert browser.post(workspace + "/api/auth/logout", headers=WRITE | {"Sec-Fetch-Site": "cross-site"},
                            timeout=3).status_code == 403
        assert browser.post(workspace + "/api/auth/logout", headers=WRITE, timeout=3).status_code == 204
        assert browser.get(workspace + "/api/imports", headers=remote, timeout=3).status_code == 401


def test_sessions_expire_and_role_changes_revoke_sessions(workspace, monkeypatch):
    with requests.Session() as browser:
        assert login(browser, workspace, "Editor").status_code == 204
        token = browser.cookies[auth.COOKIE]
        auth.initialize()
        assert auth.session_user(token)["role"] == "elevated"
        account(monkeypatch, "set-role", "Editor", "normal")
        assert browser.get(workspace + "/api/workspace", timeout=3).status_code == 401
        assert login(browser, workspace, "Editor").status_code == 204
        assert browser.get(workspace + "/api/imports", timeout=3).status_code == 403
        with auth.connection() as db:
            db.execute("UPDATE sessions SET expires = 0")
        assert browser.get(workspace + "/api/workspace", timeout=3).status_code == 401


def test_tunnel_requires_https_before_sign_in(workspace):
    headers = {"Host": "ponder-research.org:80", "CF-Connecting-IP": "192.0.2.1", "X-Forwarded-Proto": "http"}
    with requests.Session() as browser:
        response = browser.get(workspace + "/login?demo=1", headers=headers, allow_redirects=False, timeout=3)
        assert response.status_code == 308
        assert response.headers["Location"] == "https://ponder-research.org/login?demo=1"
        denied = browser.post(workspace + "/api/auth/login", headers=headers | WRITE, allow_redirects=False,
                              json={"username": "reader", "password": PASSWORD}, timeout=3)
        assert denied.status_code == 403 and "Set-Cookie" not in denied.headers
        assert browser.get(workspace + "/login", timeout=3).status_code == 200
        secure = headers | {"Host": "ponder-research.org", "X-Forwarded-Proto": "https"}
        assert browser.get(workspace + "/login", headers=secure, timeout=3).status_code == 200
        assert login(browser, workspace, "Reader", headers=secure | WRITE).status_code == 204


def test_public_login_sets_secure_cookie_and_limits_failed_attempts(workspace, monkeypatch):
    monkeypatch.setattr(auth, "LOGIN_LIMITS", (2, 100))
    with requests.Session() as browser:
        wrong = login(browser, workspace, "Reader", "wrong password")
        assert wrong.status_code == 401
        assert login(browser, workspace, "missing", "wrong password").json() == wrong.json()
        assert login(browser, workspace, "Reader", "wrong password").status_code == 401
        blocked = login(browser, workspace, "Reader")
        assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
        signed_in = login(browser, workspace, "Editor", headers=WRITE | {
            "Host": "study.example.org", "X-Forwarded-Proto": "https",
        })
        assert signed_in.status_code == 204
        assert signed_in.headers["Set-Cookie"].startswith(auth.SECURE_COOKIE + "=")
        assert "Secure" in signed_in.headers["Set-Cookie"]
        assert signed_in.headers["Cache-Control"] == "no-store"


def test_live_ask_history_is_private_and_survives_sign_out(workspace, monkeypatch):
    def lookup(question, collections, expand):
        return {"question": question, "passages": [{"id": "a"}], "graph_expanded": expand,
                "graph": {"nodes": [], "edges": []}}, [{"id": "a"}]

    monkeypatch.setattr(retrieval, "lookup", lookup)
    monkeypatch.setattr(retrieval, "search", lambda *args: lookup(*args)[0])
    monkeypatch.setattr(retrieval, "expand_low", lambda result, *_: result)

    def answer(result, *, model, report, emit, cancelled):
        paragraph = {"text": "An answer.", "citations": ["a"]}
        emit(paragraph, model)
        return {"explanation": [paragraph], "model": model, "notice": ""}

    monkeypatch.setattr(study_app.commentary, "answer", answer)
    query = {"question": " Faith & hope? ", "collections": ["book-of-mormon"],
             "expand": True, "effort": "low", "follow_other_sources": False, "model": "gemma4:12b"}
    history = workspace + "/api/research"
    with requests.Session() as browser:
        assert browser.get(history, timeout=3).status_code == 401
        assert login(browser, workspace, "Reader").ok
        assert browser.get(history, timeout=3).json()["sessions"] == []
        url = workspace + "/api/search"
        first = browser.post(url, headers=WRITE, json=query, timeout=3).json()["session_id"]
        response = browser.post(url + "/stream", headers=WRITE, json=query, timeout=5)
        events = [json.loads(line) for line in response.iter_lines()]
        second = events[0]["session_id"]
        assert first != second != events[0]["search_id"]
        assert {event["session_id"] for event in events} == {second}
        assert events[-1]["type"] == "commentary"
        assert browser.post(workspace + "/api/auth/logout", headers=WRITE, timeout=3).ok
        assert login(browser, workspace, "Reader").ok
        page = browser.get(history + "?limit=1", timeout=3).json()
        assert page["has_more"]
        latest, = page["sessions"]
        assert latest["session_id"] == second
        assert latest["created_at"] and latest["status"] == "complete"
        assert latest["question"] == query["question"]
        assert latest["model"] == query["model"]
        assert latest["settings"] == {k: v for k, v in query.items() if k != "question"} | {
            "graph_collections": query["collections"]}
        older = browser.get(history + "?before=" + second, timeout=3).json()
        assert not older["has_more"]
        original, = older["sessions"]
        assert original["session_id"] == first and original["model"] is None
        assert original["revision_id"] != latest["revision_id"]
        assert browser.get(history + "/" + first, timeout=3).json() == original
        with auth.connection() as db:
            assert db.execute("SELECT count(*) FROM research_sessions WHERE owner='reader'").fetchone()[0] == 2
            assert db.execute("SELECT count(*) FROM research_revisions").fetchone()[0] == 2
        assert login(browser, workspace, "Editor").ok
        assert browser.get(history, timeout=3).json()["sessions"] == []
        assert browser.get(history + "/" + second, timeout=3).status_code == 404
        assert browser.get(history + "?before=" + first, timeout=3).json()["sessions"] == []


@pytest.mark.parametrize("endpoint", ["/api/search", "/api/search/stream"])
def test_history_only_records_accepted_live_requests(workspace, endpoint, monkeypatch):
    with requests.Session() as browser:
        assert login(browser, workspace, "reader").ok
        def ask(**options):
            return browser.post(workspace + endpoint, headers=WRITE,
                                json={"question": "Faith?"} | options, timeout=3)

        def history():
            return browser.get(workspace + "/api/research", timeout=3).json()["sessions"]

        assert ask(question="   ").status_code == 422
        assert ask(collections=[]).status_code == 422
        assert ask(collections=["imported"]).status_code == 403
        assert ask(collections=["general-conference"]).status_code == 409
        assert ask(effort="unknown").status_code == 422
        monkeypatch.setattr(study_app, "_MODE", "sample")
        assert "session_id" not in ask().json()
        assert history() == []
        monkeypatch.setattr(study_app, "_MODE", "live")
        empty = ask().json()
        saved, = history()
        assert saved["session_id"] == empty["session_id"]
        assert saved["model"] is None and saved["status"] == "no_results"
        assert saved["settings"]["collections"] == ["book-of-mormon"]

        def unavailable(*args):
            raise retrieval.RetrievalUnavailable("Test outage")

        monkeypatch.setattr(retrieval, "search", unavailable)
        for method in ("lookup", "ready_collections"):
            monkeypatch.setattr(retrieval, method, unavailable)
            failed = ask()
            assert failed.status_code == 503
            latest = history()[0]
            assert latest["session_id"] == failed.json()["session_id"]
            assert latest["status"] == "failed"
            failure = browser.get(workspace + "/api/research/" + latest["session_id"] + "/record", timeout=3).json()
            search, = failure["run_record"]["operations"]
            assert search["outcome"] == "failed" and search["output_version"] is None
            assert "imported" not in latest["settings"]["collections"]
        assert len(history()) == 3


def test_user_recreation_cannot_inherit_history(workspace, monkeypatch):
    with requests.Session() as browser:
        assert login(browser, workspace, "reader").ok
        session_id = browser.post(workspace + "/api/search", headers=WRITE,
                                  json={"question": "A private question"}, timeout=3).json()["session_id"]
        account(monkeypatch, "remove", "reader")
        account(monkeypatch, "create", "reader", "elevated")
        assert login(browser, workspace, "reader").ok
        assert browser.get(workspace + "/api/research", timeout=3).json()["sessions"] == []
        assert browser.get(workspace + "/api/research/" + session_id, timeout=3).status_code == 404


@pytest.mark.parametrize("ending", ["disconnect", "timeout", "restart"])
def test_recover_validated_paragraph_from_stalled_worker(workspace, monkeypatch, ending):
    import asyncio
    from threading import Event
    from unittest.mock import MagicMock, Mock

    import httpx
    from scraper.study_ui import ask_workers, research
    from scripts import worker_pools

    passages = [{"id": pid, "title": "Title", "detail": "", "quote": pid} for pid in ["b", "a"]]
    result = {"question": "Faith?", "passages": passages, "graph_expanded": False,
              "graph": {"nodes": [], "edges": []}}
    lookup = Mock(return_value=(result, []))
    monkeypatch.setattr(retrieval, "lookup", lookup)
    model = "gemma4:12b"
    monkeypatch.setattr(ask_workers, "commentary_models", lambda *_: dict.fromkeys(ask_workers.LLM_ENDPOINTS, model))
    release = Event()
    closed = Event()

    async def chunks():
        try:
            yield json.dumps({"message": {"content": '{"paragraphs":[{"text":"Invalid","citations":[99]},'}})
            yield json.dumps({"message": {"content": '{"text":"Valid","citations":[2]},{"text":"Unfinished'}})
            while not release.is_set():
                await asyncio.sleep(0.01)
            if ending == "timeout":
                raise httpx.ReadTimeout("stalled")
            yield json.dumps({"message": {"content": '","citations":[1]}]}'}, "done": True})
        finally:
            closed.set()

    response = MagicMock()
    response.__aenter__.return_value = response
    response.aiter_lines.side_effect = chunks
    call = Mock(return_value=response)
    monkeypatch.setattr(httpx.AsyncClient, "stream", call)
    with requests.Session() as browser:
        assert login(browser, workspace, "reader").ok
        history = workspace + "/api/research"
        try:
            with browser.post(workspace + "/api/search/stream", headers=WRITE, stream=True, timeout=5,
                              json={"question": "Faith?", "expand": False, "model": model}) as stream:
                events = (json.loads(line) for line in stream.iter_lines(chunk_size=1))
                event = next(e for e in events if e["type"] == "commentary_paragraph")
                url = history + "/" + event["session_id"] + "/evidence"
                saved = browser.get(url, timeout=3).json()
                assert saved["status"] == "running" and worker_pools.snapshot()
                assert saved["commentary"]["evidence_ids"] == ["b", "a"]
                assert saved["commentary"]["paragraphs"] == [{"text": "Valid", "citations": ["a"]}]
                assert saved["commentary"]["model"] == model
                if ending == "restart":
                    # Simulate startup while an old worker still has a late write queued.
                    research.initialize()
                if ending != "disconnect":
                    release.set()
                    list(events)
            assert closed.wait(2)
            deadline = monotonic() + 3
            while True:
                final = browser.get(url, timeout=3).json()
                if final["status"] != "running" and not worker_pools.snapshot():
                    break
                assert monotonic() < deadline, final
                sleep(0.02)
        finally:
            release.set()
        if ending == "timeout":
            assert final["status"] == "partial"
            assert "timed out" in final["commentary"]["notice"]
        else:
            assert final["status"] == "interrupted"
        assert final["commentary"]["paragraphs"] == saved["commentary"]["paragraphs"]
        assert final["revision_id"] == saved["revision_id"]
        op = final["run_record"]["operations"][-1]
        assert op["outcome"] == final["status"]
        assert op["evidence_ids"] == ["b", "a"]
        assert op["citations"] == [{"paragraph": 1, "passage_ids": ["a"]}]
        research.initialize()
        assert browser.get(url, timeout=3).json() == final
        row, = browser.get(history, timeout=3).json()["sessions"]
        assert row["status"] == final["status"] and row["has_answer"]
        lookup.assert_called_once()
        call.assert_called_once()
