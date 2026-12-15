"""The lesson catalog, portable progress and public recording are an offline contract."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from scraper.study_ui import app, auth, tutorials
from scripts.cluster_hosts import WORKERS

HEADERS = {"X-Study-Request": "1"}
PATH = "/api/tutorials"
OPEN = {"action": "open"}


def login(client, name):
    assert client.post("/api/auth/login", json={"username": name, "password": "test password"}).status_code == 204


def test_tutorial_progress_survives_restart_and_is_per_account(research_db):
    with auth.connection() as db:
        db.execute("UPDATE users SET password_hash=?", (auth.password_hash("test password", b""),))
    with TestClient(app.app, base_url="https://testserver", headers=HEADERS) as client:
        assert client.post(PATH, json=OPEN).status_code == 401
        assert client.get("/assets/alma.json").status_code == 401
        login(client, "reader")
        assert client.post(PATH, json=OPEN, headers={"Sec-Fetch-Site":"cross-site"}).status_code == 403
        assert client.post(PATH, json=OPEN).json()["invite"]
        assert not client.post(PATH, json=OPEN).json()["invite"]
        assert client.post(PATH, json={"action":"dismiss"}).is_success
        for lesson in tutorials.LESSONS:
            update = dict(action="paused", lesson=lesson["id"], version=lesson["version"], step=lesson["steps"][1]["id"])
            assert client.post(PATH, json=update).is_success
        for invalid in ({"step":"gone"}, {"version":0}, {"lesson":"other"}, {"action":"unknown"},
                        {"username":"admin"}, {"draft":"private"}):
            assert client.post(PATH, json=update | invalid).status_code in (409, 422)
        assert client.post(PATH, json=update | {"action":"completed"}).is_success
        assert client.post("/api/auth/logout").is_success
        login(client, "admin")
        second = client.post(PATH, json=OPEN).json()
        assert second["invite"] and not second["progress"]
        assert client.post(PATH, json={"action":"dismiss"}).is_success
    with TestClient(app.app, base_url="https://testserver", headers=HEADERS) as client:
        login(client, "reader")
        saved = client.post(PATH, json=OPEN).json()
        assert not saved["invite"]
        assert set(saved["progress"]) == {lesson["id"] for lesson in tutorials.LESSONS}
        assert saved["progress"]["intro"] == {"status":"paused", "step":"question", "version":1}
        assert saved["progress"][tutorials.LESSONS[-1]["id"]]["status"] == "completed"
        login(client, "admin")
        assert not client.post(PATH, json=OPEN).json()["invite"]
    with auth.connection() as db:
        assert db.execute("SELECT invitation FROM tutorials WHERE username='admin'").fetchone()[0] == "dismissed"
        db.execute("DELETE FROM users WHERE username='reader'")
        assert not db.execute("SELECT 1 FROM tutorials WHERE username='reader'").fetchone()


def test_existing_users_are_not_prompted_on_upgrade(research_db):
    with auth.connection() as db:
        db.execute("DROP TABLE tutorials")
    auth.initialize()
    with auth.connection() as db:
        assert db.execute("SELECT count(*) FROM tutorials WHERE invitation='existing'").fetchone()[0] == 2


def test_recorded_investigation_references_and_catalog():
    assert len(tutorials.LESSONS[0]["steps"]) == 14
    assert [n for n, step in enumerate(tutorials.LESSONS[0]["steps"], 1) if step.get("action")] == [6, 9]
    ids = {item["id"] for item in tutorials.LESSONS}
    assert len(ids) == len(tutorials.LESSONS)
    assert {"intro", "graph", "relationship", "tree", "passage", "review", "library",
            "note", "pin", "synth", "preserve", "share", "merge", "proposal", "provenance", "historical", "guidance", "publication", "illustrate", "export"} <= ids
    for lesson in tutorials.LESSONS:
        assert lesson["goal"] and lesson["minutes"] and lesson["version"] >= 1
        assert len({s["id"] for s in lesson["steps"]}) == len(lesson["steps"])
        assert any(s.get("action") for s in lesson["steps"])
        for step in lesson["steps"]:
            assert step["view"] in {"ask", "history", "library"} and step["target"] and step["state"]
    raw = (Path(tutorials.__file__).parent / "static/alma.json").read_text()
    assert not any(v.lower() in raw.lower() for pair in WORKERS for v in pair)
    for key in ("username","password","owner","worker","session_id","grant_id","acquisition","personal","token"):
        assert json.dumps(key) not in raw
    data = json.loads(raw)
    assert all(p["collection"] == "book-of-mormon" for p in data["passages"].values())
    assert data["context"]["before"] and data["context"]["after"]
    seed = data["seed"]
    context = data["context"]
    assert context["passage_id"] == seed
    assert context["text"][context["start"]:context["end"]] == data["passages"][seed]["quote"]
    assert "perfect in that thing" in data["passages"][seed]["quote"]
    assert any(seed in p["citations"] for p in data["root"]["commentary"]["paragraphs"])
    for name in ("root","first","second","before","after"):
        item = data[name]
        pids = set(item.get("ids",item.get("included",[])))
        assert pids <= data["passages"].keys()
        for p in item["commentary"]["paragraphs"]:
            assert p["citations"] and set(p["citations"]) <= set(item["commentary"]["evidence_ids"]) <= pids
    for graph in [data[k]["graph"] for k in ("root", "first", "second")] + [data["combined"]]:
        nodes = {n["id"] for n in graph["nodes"]}
        edges = {e["id"]:e for e in graph["edges"]}
        passages = {p["id"] for p in graph["passages"]} if "passages" in graph else data["passages"].keys()
        for edge in edges.values():
            assert {edge["source"],edge["target"]} <= nodes and set(edge["evidence"]) <= passages
            for span in edge.get("spans",[]):
                assert span["passage_id"] in edge["evidence"] and span["text"]
            for path in edge.get("paths",[]):
                assert path and set(path) <= edges.keys()
    relationship = next(e for e in data["root"]["graph"]["edges"] if e["id"] == data["relationship"])
    assert relationship["target"] == data["faith"] and data["support"] in relationship["evidence"]
    shared = next(p for p in data["combined"]["passages"] if p["id"] == data["shared"])
    for key in ("first","second"):
        branch = data[key]
        assert any(b["branch_id"] == branch["branch_id"] for b in data["tree"]["branches"])
        assert any(c["branch_id"] == branch["branch_id"] and c["item_id"] in branch["ids"] and c["routes"]
                   for c in shared["contributors"])
    assert {data["excluded"]} == set(data["after"]["included"]) - set(data["before"]["included"])
    assert data["first"]["search"]["decisions"][data["excluded"]]["decision"] == "below_threshold"
    assert len(data["bin"]["recycle_bin"]) == 2
