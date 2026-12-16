"""Select saved wording, preserving source offsets and the distinction between evidence and commentary."""
import json
import os
from hashlib import sha256

import pytest

from scraper.study_ui import locations, research, retrieval
from test_delve_graph import BOOK, HEADERS, excerpt, login, study
from test_peer import peer, pick, send
from test_synthesis import calls, choices, run
from test_study_auth import PASSWORD, workspace


def saved_claim():
    run = research.begin("reader", "How did the teachers teach?", {
        "model": "gemma4:12b", "collections": [BOOK], "graph_collections": [BOOK],
        "expand": True, "effort": "low",
    })
    passages = [retrieval._passage(key, excerpt(key, text) | {"title": title}, "search")
                for key, title, text in [("first", "Teaching I", "Teach with patience."),
                                         ("second", "Teaching II", "Teach with faith.")]]
    run.checkpoint(result={"passages": passages, "graph": {"nodes": [], "edges": []}, "graph_expanded": True},
                   answer={"model": "gemma4:12b", "evidence_ids": ["first", "second"],
                           "explanation": [{"text": "📖 They taught together.", "citations": ["second", "first"]}]},
                   status="complete")
    return run


CLAIM = {"kind": "commentary", "text": "They taught together", "start": 2, "index": 0}
SPAN = {"kind": "passage", "text": "patience", "start": 11, "passage_id": "first"}


def test_search_claim_and_assess_all_citation_leads(study):
    run = saved_claim()
    study.base, study.root = "/api/research/" + run.session_id, run.revision_id
    study.post("/branches", {"parent_revision_id": study.root, "highlight": CLAIM | {"text": "Fake"}}, 409)
    study.post("/notebook/pin", {"revision_id": study.root, "highlight": CLAIM}, 422)
    child = study.create(highlight=CLAIM)
    assert study.action(child, "run")["status"] == "complete"
    saved = study.branch(child)
    assert saved["start"]["citations"] == [{"passage_id": "second", "title": "Teaching II"},
                                          {"passage_id": "first", "title": "Teaching I"}]
    assert retrieval.encode_query.call_args.args[1] == CLAIM["text"]
    assert saved["search"]["seed_id"] is None
    assert study.prompts[0]["investigation"] == {"kind": "commentary", "claim": CLAIM["text"]}
    assert {"first", "second"} <= set(saved["search"]["included"])
    assert all(p["quote"] != CLAIM["text"] for p in saved["result"]["passages"])
    assert saved["question"] == "How did the teachers teach?"
    study.score = 1
    other = study.create(highlight=CLAIM, follow_up="How do we know?")
    study.action(other, "run")
    assert not study.branch(other)["search"]["included"]


def test_source_span_and_pin_use_verified_offsets(study, calls):
    parent = {"parent_revision_id": study.root}
    study.post("/branches", parent | {"highlight": SPAN | {"start": 0}}, 409)
    study.post("/branches", parent | {"highlight": SPAN, "passage_id": "second"}, 422)
    saved = study.branch(study.create(highlight=SPAN))
    start = saved["start"]
    assert start["quote"] == "patience"
    src = start["source"]
    assert (src["start"], src["end"]) == (11, 19)
    assert src["text_sha256"] == sha256(b"patience").hexdigest()
    hit = locations.resolve(saved["result"], {"username": "reader", "role": "normal"}, start["passage_id"])
    assert hit["text"][hit["start"]:hit["end"]] == "patience"
    assert len(study.get("/evidence")["result"]["passages"]) == 2
    study.post("/notebook/pin", {"revision_id": study.root, "highlight": SPAN})
    pin = study.get("/notebook")["pins"][0]
    assert pin["passage"]["quote"] == "patience"
    narrowed = study.branch(study.create(highlight={"kind": "pin", "pin_id": pin["pin_id"],
                                                   "start": 1, "text": "ati"}))
    assert narrowed["start"]["source"]["start"] == 12
    study.action(saved, "run")
    assert retrieval.encode_query.call_args.args[1] == "patience"
    assert calls[-1]["excerpts"][0]["text"] == "patience"
    assert study.branch(saved)["search"]["seed_id"] == start["passage_id"]


@pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium test")
def test_selection_menu(workspace):
    from playwright.sync_api import expect, sync_playwright
    run = saved_claim()
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))
        page = browser.new_page()
        page.set_default_timeout(4500)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(workspace + "/login")
        page.fill("#username", "reader")
        page.fill("#password", PASSWORD)
        page.click("#sign-in-form button")
        page.click('button:has-text("Explore on my own")')
        page.goto(workspace + "/#history/" + run.session_id)

        def select(selector, text):
            node = page.locator(selector).first
            node.scroll_into_view_if_needed()
            node.evaluate("""(el, text) => {
              const i = el.firstChild.data.indexOf(text);
              const range = new Range();
              range.setStart(el.firstChild, i);
              range.setEnd(el.firstChild, i + text.length);
              window.getSelection().removeAllRanges();
              window.getSelection().addRange(range);
            }""", text)
            expect(page.locator("#selection-actions")).to_be_visible()

        select("#saved-paragraphs p", CLAIM["text"])
        pin = page.locator('[data-action="pin"]')
        expect(pin).to_be_hidden()
        page.click('#selection-actions [data-action="delve"]')
        expect(page.locator("#delve-leads li")).to_have_text(["Teaching II", "Teaching I"])
        expect(page.locator("#delve-quote")).to_have_text(CLAIM["text"])
        page.click("#delve-save")
        page.wait_for_url("**/branches/*")
        expect(page.get_by_role("heading", name="Highlighted claim")).to_be_visible()
        page.go_back()
        expect(page.locator("#saved-answer-heading")).to_have_text("Saved commentary")
        select("#saved-passage-first blockquote", "patience")
        pin.click()
        expect(page.locator("#selection-message")).to_contain_text("pinned")
        select("#saved-paragraphs p", CLAIM["text"])
        page.click('#selection-actions [data-action="note"]')
        page.fill("#highlight-note textarea", "Verify the dates.")
        page.click("#highlight-note button[type=submit]")
        expect(page.locator("#selection-message")).to_contain_text("Private note saved")
        select("#saved-passage-first blockquote", "patience")
        page.click('#selection-actions [data-action="ask"]')
        expect(page.locator("#question")).to_have_value("patience")
        expect(page.locator("#ask-origin")).to_be_visible()
        page.fill("#question", "What is patience?")
        page.once("dialog", lambda dialog: dialog.dismiss())
        page.click("#new-ask")
        expect(page.locator("#question")).to_have_value("What is patience?")
        expect(page.locator("#ask-origin")).to_be_visible()
        with page.expect_request("**/api/search/stream") as submitted:
            page.click("#ask-button")
        payload = submitted.value.post_data_json
        assert payload["origin"]["highlight"] == SPAN
        assert payload["collections"] == [BOOK]
        assert payload["question"] == "What is patience?"
        page.wait_for_selector("#ask-button:enabled")
        page.set_viewport_size({"width": 355, "height": 730})
        live = page.request.get(workspace + "/api/research/" + run.session_id + "/evidence").json()
        updates = [{"type": "retrieval", "session_id": run.session_id,
                    "result": live["result"] | {"question": live["question"], "explanation": []}},
                   {"type": "commentary", "explanation": live["commentary"]["paragraphs"]}]
        page.route("**/api/search/stream", lambda route: route.fulfill(body="\n".join(map(json.dumps, updates))))
        page.fill("#question", live["question"])
        page.click("#ask-button")
        select("#explanation p", CLAIM["text"])
        page.keyboard.press("Tab")
        expect(page.locator('#selection-actions [data-action="ask"]')).to_be_focused()
        page.keyboard.press("Escape")
        expect(page.locator("#selection-actions")).to_be_hidden()
        select("#passage-first blockquote", "patience")
        rect = page.locator("#selection-actions").bounding_box()
        assert rect["x"] >= 0 and rect["x"] + rect["width"] <= 355
        page.click('#selection-actions [data-action="delve"]')
        expect(page.locator("#delve-quote")).to_have_text("patience")
        expect(page.locator("#delve-leads")).to_be_hidden()
        page.keyboard.press("Escape")
        select("#passage-first blockquote", "patience")
        page.click('#selection-actions [data-action="ask"]')
        expect(page.locator("#ask-origin")).to_be_visible()
        page.once("dialog", lambda dialog: dialog.accept())
        page.click("#new-ask")
        expect(page.locator("#question")).to_have_value("")
        expect(page.locator("#ask-origin")).to_be_hidden()
        expect(page.locator("#source-filters input[value='book-of-mormon']")).to_be_checked()
        assert not errors
        browser.close()


def test_ask_origin_validation_and_saving(study, monkeypatch):
    source = saved_claim()
    origin = {"session_id": source.session_id, "revision_id": source.revision_id, "highlight": CLAIM}
    query = {"origin": origin, "question": "Did they teach together?", "collections": [BOOK], "expand": False}
    monkeypatch.setattr(retrieval, "_retrieve", lambda *_: [{"id": "first", "payload": study.first}])
    response = study.client.post("/api/search", headers=HEADERS, json=query)
    assert response.status_code == 200, response.text
    sid = response.json()["session_id"]
    result = study.client.get("/api/research/" + sid + "/evidence").json()
    assert sid != source.session_id and result["question"] == query["question"]
    assert result["settings"]["origin"]["citations"] == ["second", "first"]
    assert result["settings"]["origin"]["highlight"] == CLAIM
    login(study.client, "admin")
    assert study.client.post("/api/search", headers=HEADERS, json=query).status_code == 404


def test_historical_claim_and_inherited_note(study):
    source = saved_claim()
    study.base, study.root = "/api/research/" + source.session_id, source.revision_id
    change = study.post("/review/evidence", {"revision_id": study.root, "changes": {"second": False}})
    study.post("/branches", {"parent_revision_id": study.root, "highlight": CLAIM}, 409)
    child = study.create(highlight=CLAIM | {"historical": True})
    saved = study.branch(child)
    assert saved["parent_revision_id"] == study.root
    assert "second" in saved["included"]
    assert study.get("/evidence")["revision_id"] == change["revision_id"]
    study.post("/notebook/note", {"target": {"kind": "branch", "branch_id": child["branch_id"],
               "revision_id": child["revision_id"], "highlight": CLAIM}, "text": "Check dates."})
    assert study.get("/notebook")["notes"][0]["target"]["highlight"] == CLAIM


def test_context_selection_from_adjacent_chunk(study, monkeypatch):
    study.first.update(passage_order=1)
    study.second.update(passage_order=2)
    monkeypatch.setattr(locations, "_read", lambda *_: {"points": [{"payload": p} for p in (study.first, study.second)]})
    h = {"kind": "context", "passage_id": "first", "chunk_id": "second", "window": 1, "start": 11, "text": "faith"}
    saved = study.branch(study.create(highlight=h))
    assert saved["start"]["source"]["chunk_id"] == "second"
    assert saved["start"]["quote"] == "faith"
    study.post("/branches", {"parent_revision_id": study.root, "highlight": h | {"window": 0}}, 404)


def test_synthesis_selection_and_shared_fork(study, calls):
    root = {"revision_id": study.root}
    saved = run(study, choices(root))
    h = {"kind": "finding", "synthesis_id": saved["version_id"], "index": 0, "start": 9,
         "text": "historical differences"}
    child = study.branch(study.create(highlight=h))
    assert len(child["start"]["citations"]) == 1
    evidence = h | {"kind": "evidence", "text": "Teach", "start": 0}
    assert study.branch(study.create(highlight=evidence))["start"]["quote"] == "Teach"
    key = "synthesis:" + saved["series_id"]
    sent, _ = send(study, pick(root), {"key": key, "version_id": saved["version_id"]}, recipient="admin")
    login(study.client, "admin")
    fork = peer(study, "/fork?include_items=true", {"version_id": sent["version_id"]})
    study.base = "/api/research/" + fork["session_id"]
    study.root = study.get("/evidence")["revision_id"]
    copy = study.branch(study.create(highlight=h | {"synthesis_id": fork["items"][key][10:]}))
    assert copy["question"] == saved["inputs"]["question"]
    assert copy["settings"]["collections"] == [BOOK]
    assert copy["start"]["quote"] == h["text"]
    study.post("/branches", {"parent_revision_id": study.root, "highlight": h}, 404)
