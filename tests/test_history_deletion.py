"""Permanent, owner-confirmed Ask deletion in an isolated database."""
import os

import pytest

from scraper.study_ui import auth, peer_store, research
from test_delve_graph import BOOK, login, study
from test_evidence_review import edit
from test_peer import compare, fork, peer, pick, send, switch
from test_study_auth import PASSWORD, workspace
from test_synthesis import calls, choices, pin, run


def confirmation(study):
    request = {"revision_id": study.get("")["revision_id"]}
    preview = study.post("/delete-preview", request)
    return request | {"confirmation": preview["confirmation"]}, preview["counts"]


def test_delete_tree_stale_confirmation_and_ownership(study, calls):
    sid = study.base.split("/")[-1]
    data, _ = confirmation(study)
    study.post("/delete", {"revision_id": study.root}, 422)
    assert study.client.post(study.base + "/delete", json=data).status_code == 403
    login(study.client, "admin")
    study.post("/delete-preview", {"revision_id": study.root}, 404)
    study.post("/delete", data, 404)
    login(study.client, "reader")
    root = {"revision_id": study.root}
    child = study.create(passage_id="first")
    study.action(child, "run")
    nested = study.create(child, passage_id="first")
    study.action(nested, "prune")
    study.post("/delete", data, 409)
    pin(study, root)
    run(study, choices(root))
    edit(study, child, "revise", model="gemma4:12b")
    with auth.connection() as db:
        db.execute("INSERT INTO assessments VALUES('a',?,'','rev','now','reg','trace',NULL,'{}')", (sid,))
        db.execute("INSERT INTO publications VALUES('p',?,'now','PDF','sha',X'00')", (sid,))
    note = study.post("/notebook/note", {"target": root | {"kind": "branch"}, "text": "Discard this."})
    data, counts = confirmation(study)
    assert counts["branches"] == counts["recycled"] == counts["pins"] == counts["notes"] == 1
    assert counts["assessments"] == counts["publications"] == counts["syntheses"] == 1
    assert counts["versions"] >= 2
    study.post("/notebook/note", {"previous_id": note["version_id"], "text": "Newer draft."})
    study.post("/delete", data, 409)
    data, _ = confirmation(study)
    assert study.post("/delete", data) == {"deleted": sid}
    study.post("/delete", data, 404)
    for path in ["", "/evidence", "/record", "/branches", "/branches/" + child["branch_id"], "/notebook"]:
        assert study.client.get(study.base + path).status_code == 404
    assert not study.client.get("/api/research").json()["sessions"]
    with auth.connection() as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        for table in ["research_sessions", "research_revisions", "research_runs", "research_evidence",
                      "research_commentary", "research_snapshots", "research_branches", "research_branch_settings",
                      "research_branch_searches", "research_versions", "research_pins", "research_syntheses",
                      "note_versions", "research_notes", "assessments", "publications"]:
            assert not db.execute("SELECT 1 FROM " + table).fetchone(), table


def test_running_and_failed_ask_without_evidence(study):
    existing = study.base
    question = research.begin("reader", study.get("")["question"], {"collections": [BOOK], "effort": "low"})
    study.base = "/api/research/" + question.session_id
    study.post("/delete-preview", {"revision_id": question.revision_id}, 409)
    question.finish("failed")
    data, _ = confirmation(study)
    study.post("/delete", data)
    assert study.client.get(existing + "/evidence").is_success
    assert study.client.get(study.base + "/record").status_code == 404


def test_separate_ask_survives_without_a_dead_origin_link(study):
    root = study.get("/evidence")
    settings = root["settings"] | {"origin": {"session_id": root["session_id"], "title": root["question"]}}
    separate = research.begin("reader", "Separate question", settings)
    separate.checkpoint(result=root["result"], status="complete")
    path = "/api/research/" + separate.session_id + "/evidence"
    assert study.client.get(path).json()["settings"]["origin"]
    study.post("/delete", confirmation(study)[0])
    saved = study.client.get(path).json()
    assert "origin" not in saved["settings"]
    remaining, = study.client.get("/api/research").json()["sessions"]
    assert "origin" not in remaining["settings"]
    for suffix in ("", "/record"):
        assert "origin" not in study.client.get("/api/research/" + separate.session_id + suffix).json()["settings"]
    assert saved["question"] == "Separate question" and saved["result"] == root["result"]


def test_delete_original_keeps_fork_and_attribution(study):
    # Exercise the upgrade path from a database that required a live source.
    with auth.connection() as db:
        db.executescript("""
            DROP TABLE peer_forks;
            CREATE TABLE peer_forks(
                session_id TEXT PRIMARY KEY REFERENCES research_sessions,
                invitation TEXT NOT NULL REFERENCES peer_invites,
                initial TEXT NOT NULL REFERENCES peer_packets, latest TEXT NOT NULL REFERENCES peer_packets,
                lineage TEXT NOT NULL);
        """)
    original = study.base
    root = {"revision_id": study.root}
    sent, _ = send(study, pick(root), recipient="admin")
    login(study.client, "admin")
    copied, = fork(study, sent["version_id"])
    copy = study.base
    proposal, _ = send(study, pick(copied), contribute=True)
    with auth.connection() as db:
        peer_store.initialize(db)
        peer_store.initialize(db)
        assert db.execute("SELECT count(*) FROM peer_links").fetchone()[0] == 1
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    switch(study, "reader", original)
    data, counts = confirmation(study)
    assert counts["invitations"] == 1 and counts["shared_versions"] == 2
    study.post("/delete", data)
    switch(study, "admin", copy)
    assert study.branch(copied)["credit"]["authors"] == ["reader"]
    dashboard = peer(study, "?session_id=" + copy.split("/")[-1])
    assert dashboard["fork"]["incoming"] is None
    assert dashboard["fork"]["lineage"][0]["author"] == "reader"
    assert not peer(study)["shares"] and not peer(study)["proposals"]
    peer(study, "/review?version_id=" + proposal["version_id"], status=404)
    peer(study, "/snapshot?version_id=" + sent["version_id"], status=404)
    _, shared = send(study, pick(copied), recipient="reader")
    assert "reader" in shared[0]["authors"]
    study.post("/delete", confirmation(study)[0])
    with auth.connection() as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert not db.execute("SELECT 1 FROM peer_credits").fetchall()


def test_delete_fork_preserves_original_and_accepted_work(study):
    original = study.base
    sent, _ = send(study, pick({"revision_id": study.root}), recipient="admin")
    login(study.client, "admin")
    copied, = fork(study, sent["version_id"])
    copy = study.base
    proposal, items = send(study, pick(copied) | {"passages": ["second"]}, contribute=True)
    switch(study, "reader", original)
    _, plan = compare(study, proposal["version_id"])
    peer(study, "/apply", plan | {"choices": {items[0]["key"]: "take"}})
    switch(study, "admin", copy)
    study.post("/delete", confirmation(study)[0])
    assert peer(study)["shares"]
    switch(study, "reader", original)
    assert study.get("/evidence")["included"] == ["second"]
    assert peer(study, "?session_id=" + original.split("/")[-1])["history"][0]["packet"] is None
    assert not peer(study)["proposals"]


@pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium test")
def test_history_delete_cancel_and_confirm(workspace):
    from playwright.sync_api import expect, sync_playwright
    question = research.begin("reader", "Keep this question?", {"collections": [BOOK], "effort": "low"})
    question.finish("failed")
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))
        page = browser.new_page(viewport={"width": 355, "height": 735})
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(workspace + "/login")
        page.fill("#username", "reader")
        page.fill("#password", PASSWORD)
        page.click("#sign-in-form button")
        page.click('button:has-text("Explore on my own")')
        page.goto(workspace + "/#history")
        remove = page.get_by_role("button", name="Delete question · Keep this question?")
        remove.click()
        expect(page.locator("#delete-question-confirm")).to_be_enabled()
        expect(page.locator("#delete-question-cancel")).to_be_focused()
        page.keyboard.press("Escape")
        expect(remove).to_be_visible()
        remove.click()
        page.click("#delete-question-confirm")
        expect(remove).to_have_count(0)
        page.reload()
        expect(page.locator("#history-message")).to_contain_text("Your first live Ask")
        assert not errors
        browser.close()
