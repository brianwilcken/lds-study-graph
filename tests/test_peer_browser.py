"""Two independent browser sessions, isolated database, no live invitations."""
import os

import pytest

from scraper.study_ui import research, retrieval
from test_study_auth import PASSWORD, workspace
from test_delve_graph import excerpt


@pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium test")
def test_invitation_fork_and_review(workspace):
    from playwright.sync_api import sync_playwright

    original = research.begin("reader", "How did they teach?",
                              {"model": "gemma4:12b", "collections": ["book-of-mormon"],
                               "expand": False, "graph_collections": [], "effort": "low"})
    p = retrieval._passage("first", excerpt("first", "Teach patiently."), "search")
    second = retrieval._passage("second", excerpt("second", "Speak clearly."), "search")
    original.checkpoint(result={"passages": [p, second], "graph": {"nodes": [], "edges": []}}, status="complete")
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))

        def signed_in(name, width):
            page = browser.new_page(viewport={"width": width, "height": 800})
            page.set_default_timeout(5200)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(workspace + "/login")
            page.fill("#username", name)
            page.fill("#password", PASSWORD)
            page.click("#sign-in-form button")
            page.click('button:has-text("Explore on my own")')
            return page

        owner = signed_in("reader", 1260)
        reader = signed_in("editor", 390)
        owner.goto(workspace + "/#history/" + original.session_id)
        owner.click('button:has-text("Invite a reader")')
        owner.fill(".peer-form input[type=text]", "editor")
        owner.click('button:has-text("Choose excerpts")')
        owner.wait_for_selector(".peer-choice blockquote")
        owner.click(".peer-show")
        owner.click(".peer-send")
        owner.wait_for_selector("#peer-page .peer-item")
        reader.goto(workspace + "/#history")
        reader.click("#peer-inbox a")
        shared_url = reader.url
        reader.click('#peer-page button:has-text("Fork this version")')
        reader.click('#research-tree a[href*="/branches/"]')
        reader.wait_for_selector("#saved-passage-first")
        reader.wait_for_selector("#revision-panel summary")
        branch_url = reader.url
        reader.click('#saved-passage-second button:has-text("Pin passage")')
        reader.wait_for_selector('#saved-passage-second button:has-text("Unpin")')
        reader.click('button:has-text("Propose selected work")')
        reader.check(".peer-choice input")
        reader.click(".peer-show")
        reader.click(".peer-send")
        reader.wait_for_selector("#peer-page .peer-thread", state="attached")
        owner.goto(workspace + "/#history")
        owner.click("#peer-inbox a")
        owner.click("#peer-page .peer-item > details > summary")
        owner.click(".peer-thread summary")
        owner.click('button:has-text("New comment")')
        owner.fill(".peer-thread textarea", "Consider the wording")
        owner.check(".peer-thread input")
        owner.click('button:has-text("Post comment")')
        owner.wait_for_selector(".peer-thread-body")
        reader.reload()
        reader.click('button:has-text("Reply")')
        reader.fill(".peer-thread textarea", "Agreed.")
        reader.click('button:has-text("Send reply")')
        reader.wait_for_selector(".peer-thread-body p:nth-of-type(2)")
        reader.click('button:has-text("Prepare revision")')
        reader.check(".peer-choice input")
        reader.click(".peer-show")
        reader.click(".peer-send")
        reader.wait_for_selector('button:has-text("Compare submissions")')
        owner.goto(workspace + "/#history")
        owner.click("#peer-inbox a")
        owner.click('button:has-text("Compare submissions")')
        owner.wait_for_selector(".peer-pair .peer-item")
        owner.click('button:has-text("Compare with my research")')
        owner.select_option(".peer-change select", "take")
        owner.click(".peer-apply")
        owner.wait_for_selector('#peer-page strong:has-text("Accepted")')
        owner.click('#peer-page a:has-text("Open my research")')
        owner.click('button:has-text("Update selection")')
        owner.click('button:has-text("Choose excerpts")')
        owner.uncheck('.peer-choice input[value="second"]')
        owner.click(".peer-show")
        owner.click(".peer-send")
        owner.wait_for_selector("#peer-page .peer-item")
        reader.goto(branch_url)
        reader.click('button:has-text("Compare shared update")')
        reader.wait_for_selector(".peer-change .manual-status")
        assert "Pinned evidence missing" in reader.inner_text(".peer-change")
        assert reader.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        reader.select_option(".peer-change select", "take")
        reader.click(".peer-apply")
        reader.click('summary:has-text("Decision history")')
        reader.click("#peer-panel details[open] > details > summary")
        reader.click('#peer-panel button:has-text("Before")')
        reader.wait_for_selector('#peer-panel .peer-item summary:has-text("[2]")')
        owner.click('#peer-page a:has-text("Return to my research")')
        owner.once("dialog", lambda dialog: dialog.accept())
        owner.click('button:has-text("Withdraw invitation")')
        owner.wait_for_selector('.peer-invite:has-text("withdrawn")')
        reader.goto(shared_url)
        reader.wait_for_selector("#peer-page .notice-error")
        assert not errors
        browser.close()
