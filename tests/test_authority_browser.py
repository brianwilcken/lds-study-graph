"""Exercise the actual source trail and saved assessments against a temporary database."""
import os
import pytest

from scraper.study_ui import research, retrieval
from test_study_auth import PASSWORD, workspace
from test_delve_graph import excerpt


@pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium test")
def test_source_trail(workspace):
    from playwright.sync_api import sync_playwright

    session = research.begin("reader", "What did they teach?",
                             {"model": "gemma4:12b", "collections": ["book-of-mormon"],
                              "expand": False, "graph_collections": [], "effort": "low"})
    p = retrieval._passage("first", excerpt("first", "Teach patiently."), "search")
    session.checkpoint(result={"passages": [p], "graph": {"nodes": [], "edges": []}}, status="complete")
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))
        page = browser.new_page(viewport={"width": 390, "height": 800})
        page.set_default_timeout(5500)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(workspace + "/login")
        page.fill("#username", "reader")
        page.fill("#password", PASSWORD)
        page.click("#sign-in-form button")
        page.click('button:has-text("Explore on my own")')
        page.goto(workspace + "/#history/" + session.session_id)
        page.click("#authority-panel > details > summary")
        page.click(".hp-controls .primary")
        page.click(".hp-trace > summary")
        page.click(".hp-reference")
        assert page.locator(".hp-reference").first.get_attribute("title") == p["title"]
        assert "Teach patiently" in page.inner_text(".hp-entry[open] blockquote")
        page.locator(".hp-controls select").first.select_option("historical")
        page.fill(".hp-controls input", "1843")
        page.click(".hp-controls .primary")
        page.wait_for_selector(".hp-entry > summary:has-text('Excluded')")
        page.click(".hp-roster > summary")
        page.fill(".hp-roster input", "John Taylor")
        page.wait_for_selector(".hp-roster summary:has-text('John Taylor')")
        page.reload()
        page.click("#authority-panel > details > summary")
        page.click(".hp-history summary:has-text('2')")
        page.click(".hp-history button:has-text('Inspect sources')")
        page.wait_for_selector(".hp-entry summary:has-text('canonical wording')")
        assert not errors
        browser.close()
