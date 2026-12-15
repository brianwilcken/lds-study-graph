"""Exercise public-facing controls against an isolated local account."""
import os
from zipfile import ZipFile

import pytest

from scraper.study_ui import research, retrieval
from test_study_auth import PASSWORD, workspace
from test_delve_graph import excerpt, entity, relation


@pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium test")
@pytest.mark.parametrize("width", [390, 1260])
def test_preview_download_and_history(workspace, width):
    from playwright.sync_api import sync_playwright

    original = research.begin("reader", "How did they teach?",
                              {"model": "gemma4:12b", "collections": ["book-of-mormon"],
                               "expand": False, "graph_collections": [], "effort": "low"})
    first = retrieval._passage("first", excerpt("first", "Teach patiently."), "search")
    second = retrieval._passage("second", excerpt("second", "WITHHELD."), "search")
    graph = retrieval.EvidenceGraph({"passages": [first, second]}, ["book-of-mormon"])
    graph.connect(relation("one", entity("a", "Taylor"), entity("b", "Jacob"), None), {"first": first})
    original.checkpoint(result=graph.snapshot(), status="complete")
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))
        page = browser.new_page(viewport={"width": width, "height": 810})
        page.set_default_timeout(5500)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(workspace + "/login")
        page.fill("#username", "reader")
        page.fill("#password", PASSWORD)
        page.click("#sign-in-form button")
        page.click('button:has-text("Explore on my own")')
        page.goto(workspace + "/#history/" + original.session_id)
        page.click("#publication-panel > details > summary")
        page.click(".pub-add")
        page.click(".pub-excerpts > summary")
        page.locator(".pub-excerpt input").last.uncheck()
        page.click(".pub-add-figure")
        page.click('.pub-figure button:has-text("Remove figure")')
        assert not page.is_checked(".pub-sections [data-part=figures]")
        page.click(".pub-add-figure")
        page.check(".pub-figure > label input")
        page.click(".pub-show")
        page.wait_for_selector(".pub-paper img")
        assert page.locator(".pub-paper .pub-ref").first.get_attribute("title") == first["title"]
        assert "WITHHELD" not in page.inner_text(".pub-paper")
        assert page.locator(".pub-paper img").evaluate("n=>n.naturalWidth") == 2400
        assert page.locator(".publication").evaluate("n=>n.scrollWidth <= n.clientWidth+1")
        with page.expect_download() as saving:
            page.click(".pub-downloads [data-format=docx]")
        with ZipFile(saving.value.path()) as doc:
            assert b"WITHHELD" not in doc.read("word/document.xml")
        page.wait_for_selector(".pub-history summary")
        page.uncheck(".pub-sections [data-part=quotes]")
        assert not page.locator(".pub-downloads").count()
        page.reload()
        page.click("#publication-panel > details > summary")
        page.click(".pub-history > details > summary")
        page.click(".pub-history button")
        page.click(".pub-record > details > summary")
        page.locator(".pub-record details details > summary").first.click()
        assert "Teach patiently." in page.locator(".pub-record details details blockquote").first.inner_text()
        assert not errors
        browser.close()
