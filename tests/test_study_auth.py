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


def test_http_permissions_for_anonymous_normal_and_elevated(workspace):
    with requests.Session() as browser:
        landing = browser.get(workspace, allow_redirects=False, timeout=3)
        assert landing.status_code == 303 and landing.headers["Location"] == "/login"
        assert "Sign in" in browser.get(workspace + "/login", timeout=3).text
        assert browser.get(workspace + "/assets/login.js", timeout=3).ok
        assert browser.get(workspace + "/assets/index.html", timeout=3).status_code == 401
        assert browser.get(workspace + "/api/workspace", timeout=3).status_code == 401
        assert browser.post(workspace + "/api/search/stream", timeout=3).status_code == 401
        assert login(browser, workspace, "Reader", headers={}).status_code == 403

        assert login(browser, workspace, "Reader").status_code == 204
        assert "Scripture Study Graph" in browser.get(workspace, timeout=3).text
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
