"""Browser checks for Ask and Delve, including interrupted progress updates."""
import asyncio
import json
import os
from pathlib import Path
from threading import Event

import pytest

from scraper.study_ui import commentary, delve_run, research, retrieval, tutorials
from test_study_auth import PASSWORD, workspace


@pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium test")
def test_new_ask_keeps_running_answer_in_history(workspace, monkeypatch):
    from playwright.sync_api import expect, sync_playwright

    finish_first = Event()

    def lookup(question, collections, expand):
        passage = {"id": "one", "title": "Alma", "quote": question, "origin": "search"}
        graph = {"nodes": [{"id": "alma", "label": "Alma", "kind": "entity"}], "edges": []}
        return {"question": question, "graph_expanded": expand, "graph": graph,
                "passages": [passage], "explanation": []}, []

    def answer(result, model, **kwargs):
        if result["question"] == "First question":
            assert finish_first.wait(20)
        return {"model": model, "explanation": [{"text": result["question"], "citations": ["one"]}]}

    monkeypatch.setattr(retrieval, "lookup", lookup)
    monkeypatch.setattr(commentary, "answer", answer)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))
        page = browser.new_page(viewport={"width": 355, "height": 780})
        page.set_default_timeout(6000)
        errors, loads = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(workspace + "/login")
            page.fill("#username", "reader")
            page.fill("#password", PASSWORD)
            page.click("#sign-in-form button")
            page.click('button:has-text("Explore on my own")')
            page.on("load", lambda: loads.append(page.url))
            field = page.locator("#question")
            fresh = page.get_by_role("button", name="New Ask", exact=True)
            page.select_option("#ask-effort", "medium")
            page.locator("#follow-other-sources").check(force=True)
            model = page.input_value("#ask-model")
            field.fill("First question")
            page.click("#ask-button")
            expect(page.locator("#ask-label")).to_have_text("Writing…")
            fresh.click()
            expect(field).to_be_focused()
            expect(field).to_have_value("")
            expect(page.locator("#explanation-card")).to_be_hidden()
            expect(page.locator("#passages")).to_be_empty()
            expect(page.locator("#ask-graph")).to_be_empty()
            expect(page.locator("#ask-graph-empty")).to_be_visible()
            expect(page.locator("#ask-effort")).to_have_value("medium")
            expect(page.locator("#ask-model")).to_have_value(model)
            expect(page.locator("#follow-other-sources")).to_be_checked()
            field.fill("Second question")
            page.click("#ask-button")
            expect(page.locator("#explanation")).to_contain_text("Second question")
            page.click("#history-nav")
            statuses = page.locator("#history-list .history-status")
            expect(statuses).to_have_text(["Complete", "In progress"])
            finish_first.set()
            expect(statuses).to_have_text(["Complete", "Complete"])
            page.click('[data-view="ask"]')
            page.click("#explanation a.citation")
            assert page.url.endswith("#passage-one")
            expect(page.locator("#explanation")).not_to_contain_text("First question")
            fresh.click()
            expect(field).to_be_focused()
            assert page.url.endswith("#ask")
            page.click("#history-nav")
            expect(statuses).to_have_text(["Complete", "Complete"])
            fresh.click()
            expect(field).to_be_focused()
            assert not loads and not errors
        finally:
            finish_first.set()
            browser.close()


@pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium test")
def test_streamed_citation_titles_follow_the_passage_ids(workspace):
    from playwright.sync_api import expect, sync_playwright

    passages = [{"id": key, "title": title, "quote": "An excerpt.", "origin": "search"}
                for key, title in [("one", "Alma 32:34"), ("two", '“Faith” & <Hope>')]]
    result = {"passages": passages, "graph": {"nodes": [], "edges": []}, "explanation": []}
    paragraph = {"text": "Compare these passages.", "citations": ["two", "one"]}
    updates = [{"type": "retrieval", "result": result},
               {"type": "commentary_paragraph", "paragraph": paragraph},
               {"type": "commentary", "explanation": [paragraph, {"text": "Again.", "citations": ["one"]}]}]
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))
        page = browser.new_page()
        page.set_default_timeout(6000)
        page.route("**/api/search/stream", lambda route: route.fulfill(body="\n".join(map(json.dumps, updates))))
        page.goto(workspace + "/login")
        page.fill("#username", "reader")
        page.fill("#password", PASSWORD)
        page.click("#sign-in-form button")
        page.click('button:has-text("Explore on my own")')
        page.fill("#question", "Compare faith and hope.")
        page.click("#ask-button")
        links = page.locator("#explanation a.citation")
        expect(links).to_have_text(["2", "1", "1"])
        for link, passage in zip(links.all(), [passages[1], passages[0], passages[0]]):
            link.hover()
            expect(link).to_have_attribute("title", passage["title"])
            expect(link).to_have_accessible_description(passage["title"])
        links.first.click()
        assert page.url.endswith("#passage-two")
        browser.close()


@pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium test")
def test_delve_reconnects_to_single_run(workspace, monkeypatch):
    from playwright.sync_api import sync_playwright

    recording = json.loads((Path(tutorials.__file__).parent / "static/alma.json").read_text())
    root, example = recording["root"], recording["first"]
    run = research.begin("reader", root["question"], root["settings"])
    run.checkpoint(result={"passages": [recording["passages"][pid] for pid in root["ids"]],
                           "graph": root["graph"], "graph_expanded": True}, status="complete")
    finish = Event()
    starts, accepted, polls, errors = [], [], [], []

    async def slow_run(snapshot, entry, user, scope, control, checkpoint):
        starts.append(entry["revision_id"])
        control.report("Reviewing evidence")
        while not finish.is_set() and not control.stop.is_set():
            await asyncio.sleep(.05)
        return example["search"] | {
            "revision_id": entry["revision_id"], "status": "complete", "graph": example["graph"],
            "commentary": example["commentary"],
            "passages": [recording["passages"][pid] for pid in example["ids"] if pid not in root["ids"]],
        }

    def lose_ack(route):
        response = route.fetch(timeout=3000)
        accepted.append(response.status)
        route.fulfill(status=524, content_type="text/html", body="Timeout")

    def progress(route):
        polls.append(1)
        if len(polls) == 1:
            route.abort()
        else:
            route.continue_()

    monkeypatch.setattr(delve_run, "investigate", slow_run)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))
        page = browser.new_page()
        page.set_default_timeout(7000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/branches/*/run?background=true", lose_ack)
        page.route("**/branches/*/progress", progress)
        try:
            page.goto(workspace + "/login")
            page.fill("#username", "reader")
            page.fill("#password", PASSWORD)
            page.click("#sign-in-form button")
            page.click('button:has-text("Explore on my own")')
            page.goto(workspace + "/#history/" + run.session_id)
            page.click("#saved-passage-" + recording["seed"] + " .delve-button")
            page.click("#delve-run")
            page.wait_for_selector("#branch-start :text('Reviewing evidence')")
            assert accepted == [202] and len(polls) >= 2
            assert page.is_disabled("#delve-start")
            page.reload()
            page.wait_for_selector("#branch-start :text('Reviewing evidence')")
            finish.set()
            page.wait_for_selector("#saved-meta:has-text('Complete')")
            assert len(starts) == 1
            assert page.inner_text("#saved-answer-heading") == "Delve commentary"
            assert example["commentary"]["paragraphs"][0]["text"][:32] in page.inner_text("#saved-answer")
            citation = page.locator("#saved-paragraphs .citation").first
            assert citation.get_attribute("title") == recording["passages"][recording["seed"]]["title"]
            citation.click()
            page.click("#branch-start .citation-return")
            assert citation.evaluate("el => el === document.activeElement")
            assert "could not complete" not in page.inner_text("body")
            assert not errors, errors
        finally:
            finish.set()
            browser.close()


@pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium test")
def test_partial_graph_label_and_saved_coverage(workspace, monkeypatch):
    from playwright.sync_api import sync_playwright
    from scraper.study_ui import retrieval, source_catalog

    key = "historical-conference-reports"
    gaps = {key: {"covered": 21224, "total": 21232}}
    ready = source_catalog.ReadyCollections([key, "book-of-mormon"], gaps)
    monkeypatch.setattr(retrieval, "ready_collections", lambda: ready)
    run = research.begin("reader", "Study the reports", {
        "model": "gemma4:26b", "collections": [key], "graph_collections": [key],
        "expand": True, "effort": "low", "partial_graphs": gaps,
    })
    run.finish("no_results")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))
        page = browser.new_page(locale="en-US", viewport={"width": 1250, "height": 780})
        page.set_default_timeout(8000)
        try:
            page.goto(workspace + "/login")
            page.fill("#username", "reader")
            page.fill("#password", PASSWORD)
            page.click("#sign-in-form button")
            page.click('button:has-text("Explore on my own")')
            source = page.locator("label.source-option", has_text="Historical Conference Reports")
            assert "Partial graph · 21,224 of 21,232 passages" in source.inner_text()
            assert "8 passages lack graph data" in source.get_attribute("title")
            assert page.locator(".source-coverage").count() == 1
            source.click()
            assert not source.locator("input").is_checked()
            source.click()
            assert source.locator("input").is_checked()
            ready = source_catalog.ReadyCollections([key], {})
            page.goto(workspace + "/#history")
            page.locator(".history-row summary").first.click()
            assert "Historical Conference Reports · 21,224 of 21,232 passages" in page.inner_text(".history-row")
        finally:
            browser.close()
