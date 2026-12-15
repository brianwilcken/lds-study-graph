"""Demo applicants cannot sign in or choose their own privileges."""
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
import pytest

from scraper.study_ui import access_requests, app, auth

HEADERS = {"X-Study-Request": "1"}
PASSWORD = "a sufficiently long test passphrase"
APPLICATION = {"full_name": "Alex García", "email": "Alex@Example.org", "username": "Alex.G",
               "password": PASSWORD, "justification": "I am comparing historic sermons."}
QUEUE = "/api/auth/requests"


@pytest.fixture
def client(research_db, monkeypatch):
    monkeypatch.setattr(app, "_MODE", "live")
    with TestClient(app.app, base_url="https://testserver", headers=HEADERS) as browser:
        with auth.connection() as db:
            db.execute("UPDATE users SET password_hash=?", (auth.password_hash(PASSWORD, b""),))
        yield browser


def login(client, username, status=204, password=PASSWORD):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == status, response.text


def apply(client, **fields):
    response = client.post("/api/auth/register", json=APPLICATION | fields)
    assert response.status_code == 202 and response.json() == {"received": True}
    assert "set-cookie" not in response.headers


def queue(client):
    response = client.get(QUEUE)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    return response.json()["applications"]


def test_full_approval_lifecycle(client):
    assert client.get("/register").status_code == client.get("/assets/register.js").status_code == 200
    assert 'href="/register"' in client.get("/login").text
    apply(client, justification="é" * 250)
    assert client.get(QUEUE).status_code == 401
    assert client.get("/api/workspace").status_code == 401
    login(client, "Alex.G", 401)
    with auth.connection() as db:
        row = db.execute("SELECT * FROM access_requests").fetchone()
        assert not db.execute("SELECT 1 FROM users WHERE username='alex.g'").fetchone()
        assert row["password_hash"] == auth.password_hash(PASSWORD, row["salt"])
        assert row["status"] == "pending" and row["account"] is None
    auth.initialize()
    path = QUEUE + "/" + row["id"]
    assert client.post(path + "/approve").status_code == 401
    login(client, "reader")
    assert client.get(QUEUE).status_code == 403
    assert client.get(QUEUE + "/count").status_code == 403
    assert client.post(path + "/approve").status_code == 403
    login(client, "admin")
    assert client.get(QUEUE + "/count").json() == {"pending": 1}
    item, = queue(client)
    assert set(item) == {"id", "full_name", "username", "email", "justification", "submitted", "status"}
    assert item["username"] == "alex.g" and item["email"] == "alex@example.org"
    assert item["full_name"] == APPLICATION["full_name"] and item["justification"] == "é" * 250
    assert client.post(path + "/approve", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.post(path + "/approve").json() == {"status": "approved"}
    assert client.post(path + "/approve").status_code == 409
    assert client.post(path + "/decline").status_code == 409
    with auth.connection() as db:
        assert tuple(db.execute("SELECT salt,password_hash FROM access_requests").fetchone()) == (None, None)
    with TestClient(app.app, base_url="https://testserver", headers=HEADERS) as reader:
        login(reader, "alex.g")
        assert reader.get("/api/workspace?catalog=false").json()["user"] == {"username": "alex.g", "role": "normal"}
        assert reader.get("/api/imports").status_code == 403
        assert reader.get(QUEUE).status_code == 403
        assert client.post(path + "/pause").json()["status"] == "paused"
        assert reader.get("/api/workspace").status_code == 401
        login(reader, "alex.g", 401)
        assert client.post(path + "/resume").json()["status"] == "approved"
        assert reader.get("/api/research").status_code == 401
        login(reader, "alex.g")
        assert reader.get("/api/research").status_code == 200
    assert client.get(QUEUE + "/count").json() == {"pending": 0}


def test_reject_invalid_and_cross_site_applications(client):
    for invalid in [{"username": "bad name"}, {"username": "a"*129}, {"email": "missing-at"},
                    {"email": "Someone <a@example.org>"}, {"justification": "x"*251},
                    {"full_name": " \t "}, {"full_name": "Name\x00"}, {"password": "x"*14},
                    {"password": "x"*257}, {"password": " " * 18}, {"justification": "   "},
                    {"username": None}, {"role": "elevated"}, {"status": "approved"}, {"email": []}]:
        result = client.post("/api/auth/register", json=APPLICATION | invalid)
        assert result.status_code == 400 and PASSWORD not in result.text
    for field in APPLICATION:
        assert client.post("/api/auth/register", json={k:v for k,v in APPLICATION.items() if k != field}).status_code == 400
    assert client.post("/api/auth/register", content=b"x"*8193).status_code == 413
    assert client.post("/api/auth/register", json=APPLICATION, headers={"X-Study-Request": ""}).status_code == 403
    assert client.post("/api/auth/register", json=APPLICATION, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.post("/api/auth/register", json=APPLICATION, headers={
        "CF-Connecting-IP": "192.0.2.1", "X-Forwarded-Proto": "http"}).status_code == 403
    with auth.connection() as db:
        assert not db.execute("SELECT 1 FROM access_requests").fetchall()


def test_duplicates_never_replace_pending_or_existing_credentials(client):
    apply(client)
    apply(client, username="ALEX.G", email="someone@example.org", password="a different test password")
    apply(client, email="alex@example.org", username="Someone")
    apply(client, username="ADMIN", email="other@example.org")
    login(client, "admin")
    item, = queue(client)
    assert item["username"] == "alex.g" and item["email"] == "alex@example.org"
    path = QUEUE + "/" + item["id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: client.post(path + "/approve").status_code, range(2)))
    assert sorted(outcomes) == [200, 409]
    client.cookies.clear()
    apply(client, password="a different test password")
    login(client, "alex.g", 401, "a different test password")
    login(client, "alex.g")


def test_decline_and_designated_reviewer(client):
    apply(client)
    with auth.connection() as db:
        db.execute("UPDATE users SET role='elevated' WHERE username='reader'")
    login(client, "reader")
    assert client.get(QUEUE).status_code == 403
    assert client.get(QUEUE + "/count").json() == {"pending": None}
    login(client, "admin")
    item, = queue(client)
    assert client.post(QUEUE + "/" + item["id"] + "/decline").status_code == 200
    assert not queue(client)
    client.cookies.clear()
    login(client, "alex.g", 401)
    apply(client)
    login(client, "admin")
    assert queue(client)[0]["id"] != item["id"]


def test_submission_limit_separate_from_sign_in(client, monkeypatch):
    monkeypatch.setattr(access_requests, "SUBMISSION_LIMITS", (1, 5))
    apply(client)
    result = client.post("/api/auth/register", json=APPLICATION)
    assert result.status_code == 429 and int(result.headers["retry-after"]) > 0
    login(client, "admin")
