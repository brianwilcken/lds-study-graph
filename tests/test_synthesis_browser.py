"""Operate the notebook through the live workspace against an isolated SQLite database."""
import json
import os

import pytest

from scraper.study_ui import ask_workers, commentary, research, retrieval
from test_study_auth import PASSWORD, workspace
from test_delve_graph import excerpt


@pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium test")
def test_notebook_and_citation_navigation(workspace, monkeypatch):
    from playwright.sync_api import sync_playwright

    original = research.begin("reader", "How did they teach?",
                              {"model": "gemma4:12b", "collections": ["book-of-mormon"],
                               "expand": False, "graph_collections": [], "effort": "low"})
    p = retrieval._passage("first", excerpt("first", "Teach patiently."), "search")
    original.checkpoint(result={"passages": [p], "graph": {"nodes": [], "edges": []}}, status="complete")

    async def receive(url, payload, consume, cancelled, received):
        received()
        consume(json.dumps({"findings": [{"kind": "source statement", "text": "The speaker urged patience.",
                                          "citations": [1]}],
                            "pin_reviews": [{"number": 1, "disposition": "relevant", "reason": "Clear wording."}]}))
        return {"done_reason": "stop"}

    monkeypatch.setattr(ask_workers, "commentary_models", lambda _, model, fallback: {ask_workers.LLM_ENDPOINTS[0]: model})
    monkeypatch.setattr(commentary, "_receive", receive)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))
        page = browser.new_page()
        page.set_default_timeout(6500)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(workspace + "/login")
        page.fill("#username", "reader")
        page.fill("#password", PASSWORD)
        page.click("#sign-in-form button")
        page.click('button:has-text("Explore on my own")')
        page.goto(workspace + "/#history/" + original.session_id)
        page.click('#saved-passage-first button:has-text("Add note")')
        page.fill('#book-notes textarea', "A private idea.")
        page.click('#book-notes button:has-text("Save note")')
        page.click('#book-notes summary')
        page.check('.supply-note')
        page.click('#saved-passage-first button:has-text("Pin passage")')
        page.wait_for_selector('#saved-passage-first button:has-text("Unpin")')
        page.reload()
        page.click('button:has-text("Private notes")')
        page.click('#book-notes summary')
        assert not page.is_checked(".supply-note")
        assert "A private idea." in page.inner_text("#book-notes")
        page.click('button:has-text("Synthesize findings")')
        page.click('button:has-text("Preview evidence")')
        page.click('button:has-text("Generate synthesis")')
        assert page.locator('#book-history .book-finding button').first.get_attribute("title") == p["title"]
        page.click('#book-history .book-finding button')
        page.wait_for_selector('#book-history details[open] blockquote')
        assert "Teach patiently." in page.inner_text("#book-history")
        assert "considered" in page.inner_text("#book-history")
        page.click('button:has-text("Prepare successor")')
        page.click('button:has-text("Preview evidence")')
        page.click('button:has-text("Generate synthesis")')
        page.click('button:has-text("Compare with predecessor")')
        page.wait_for_selector('.book-compare article:nth-child(2) .book-finding')
        page.set_viewport_size({"width": 375, "height": 760})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("#saved-passage-first .delve-button")
        page.click("#delve-save")
        decisions = iter([True, False, True])
        page.on("dialog", lambda d: d.accept() if next(decisions) else d.dismiss())
        page.click("#prune-branch")
        page.click("#recycle-bin summary")
        page.click(".book-delete")
        page.wait_for_selector(".book-delete:enabled")
        assert page.is_visible("#recycle-bin")
        page.click(".book-delete")
        page.wait_for_selector("#recycle-bin", state="detached")
        page.wait_for_selector('button:has-text("Saved syntheses · 2")')
        assert not errors
        browser.close()
