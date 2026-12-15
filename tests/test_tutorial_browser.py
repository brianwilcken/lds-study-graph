"""Run with PONDER_BROWSER_TESTS=1 after installing Playwright and Chromium."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from scraper.study_ui import auth, research, tutorials
from test_study_auth import PASSWORD, workspace

pytestmark = pytest.mark.skipif(os.getenv("PONDER_BROWSER_TESTS") != "1", reason="Opt-in Chromium tests")
record = json.loads((Path(tutorials.__file__).parent / "static/alma.json").read_text())


@pytest.fixture
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("PONDER_CHROMIUM"))
        yield browser
        browser.close()


def login(page, base, user):
    page.goto(base + "/login")
    page.fill("#username", user)
    page.fill("#password", PASSWORD)
    page.click("#sign-in-form button")
    page.wait_for_selector("#tutorial-help:enabled")


def ready(page, i):
    page.wait_for_function("""i => document.querySelector('#tour').classList.contains('ready')
        && document.querySelector('#tour-count').textContent.startsWith('Step ' + i + ' of ')""", arg=i, timeout=11000)


@pytest.mark.parametrize("width,user", [(1250, "reader"), (355, "editor")])
def test_every_lesson(browser, workspace, width, user):
    page = browser.new_page(viewport={"width":width, "height":780}, reduced_motion="reduce")
    page.set_default_timeout(4000)
    errors, calls = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda m: print(m.type, m.text[:230]) if m.type in ("warning","error") else None)
    login(page, workspace, user)
    page.click('button:has-text("Explore on my own")')
    page.fill("#question", "My private draft")
    page.uncheck("#source-filters input[value='book-of-mormon']")
    page.on("request", lambda req: calls.append(urlsplit(req.url).path))
    for lesson in tutorials.LESSONS:
        page.click("#tutorial-help")
        page.click('[data-lesson="'+lesson['id']+'"] button')
        for i, step in enumerate(lesson["steps"], 1):
            ready(page, i)
            assert page.locator("#tour-title").inner_text() == step["title"]
            f = page.frame_locator("#tour iframe")
            box = f.locator(".demo-target").bounding_box()
            if os.getenv("TOUR_SCREENSHOTS"):
                page.screenshot(path=f"/tmp/tour-{width}-{lesson['id']}-{i}.png")
            assert box and box["height"] > 1 and box["width"] > 1
            assert not errors, errors
            assert_visible(page, step)
            assert_notebook_scene(f, step["state"])
            if step.get("action"):
                action = f.locator(".demo-action")
                if step["state"] == "select":
                    action.select_option(record["faith"])
                else:
                    action.click()
            else:
                page.click("#tour-next")
        page.wait_for_selector("#tour",state="hidden")
        assert page.input_value("#question") == "My private draft"
        assert not page.is_checked("#source-filters input[value='book-of-mormon']")
    assert not [x for x in calls if x != "/api/tutorials" and not x.startswith("/assets/")]
    with auth.connection() as db:
        assert not db.execute("select count(*) from research_sessions").fetchone()[0]


def assert_notebook_scene(frame, state):
    target = frame.locator(".demo-target")
    if state == "note-revise":
        assert frame.locator(".supply-note:checked").input_value() == "draft-01"
    elif state == "note-receipt":
        assert "draft-01" in target.inner_text() and not frame.locator(".supply-note:checked").count()
    elif state == "pin-apply":
        assert not frame.locator(f'.review-row[data-pid="{record["match"]}"] input').is_checked()
    elif state == "pin-pruned":
        assert target.locator("p").count() == 2 and target.inner_text().count("Pruned") == 1
    elif state == "pin-empty":
        assert not target.locator(".review-quote").count()
    elif state == "synth-check":
        assert target.locator("[data-evidence]").count() == 4
        assert "2 paths" in target.locator('[data-evidence="1"] summary').inner_text()
        assert "Omitted for this run · Alma 32:29–34" in target.inner_text()
    elif state == "synth-quote":
        assert target.locator("blockquote").text_content() == record["passages"][record["seed"]]["quote"]
    elif state == "synth-pins":
        assert "considered" in target.inner_text() and "omitted" in target.inner_text()
    elif state == "preserve-prepare":
        assert target.locator(".book-choice input:checked").count() == 1
        assert target.locator("[data-pin] input:checked").count() == 2
    elif state == "preserve-pair":
        versions = target.locator("article")
        assert versions.count() == 2
        assert "Alma 32:15–21" not in versions.first.inner_text()
        assert "Alma 32:15–21" in versions.last.inner_text()
    elif state == "preserve-retained":
        assert "Deleted branch " + record["first"]["branch_id"] in target.inner_text()
        assert record["second"]["branch_id"][:8] in target.inner_text()
    elif state == "preserve-archive":
        assert "faith is not to have a perfect knowledge" in target.locator("blockquote").text_content()


def assert_visible(page, step):
    w, h = page.viewport_size.values()
    bubble = page.locator("#tour-bubble").bounding_box()
    frame = page.frame_locator("#tour iframe")
    obj = frame.locator(".demo-action" if "action" in step else ".demo-target").bounding_box()
    assert obj["x"] > -1 and obj["y"] > -1, (step["id"],obj)
    assert obj["x"] + obj["width"] <= w+1 and obj["y"] + obj["height"] <= h+1, obj
    horizontal = obj["x"] >= bubble["x"]+bubble["width"] or obj["x"]+obj["width"] <= bubble["x"]
    vertical = obj["y"]+obj["height"] <= bubble["y"] or obj["y"] >= bubble["y"]+bubble["height"]
    assert horizontal or vertical, (step["id"], obj, bubble)
    for control in ("back","next","pause","exit"):
        rect = page.locator("#tour-"+control).bounding_box()
        assert rect["x"] >= 0 and rect["x"]+rect["width"] <= w+1
        assert rect["y"] >= 0 and rect["y"]+rect["height"] <= h+1


def test_keyboard_reset_resume_and_other_device(browser, workspace):
    page = browser.new_page(viewport={"width":1250,"height":800}, reduced_motion="reduce")
    page.set_default_timeout(4000)
    login(page, workspace, "reader")
    page.wait_for_selector("#tutorial-menu[open]")
    page.keyboard.press("Enter")
    ready(page, 1)
    page.click("#tour-pause")
    page.fill("#question","Unsent on first device")
    other = browser.new_page(viewport={"width":320,"height":640})
    other.set_default_timeout(4000)
    login(other, workspace, "reader")
    other.click("#tutorial-help")
    other.click('[data-lesson="intro"] button:has-text("Resume")')
    for i,step in enumerate(tutorials.LESSONS[0]["steps"],1):
        ready(other, i)
        if i in (6,9):
            for w,h in [(760,360),(320,640)]:
                other.set_viewport_size({"width":w,"height":h})
                other.wait_for_timeout(150)
                assert_visible(other,step)
        assert other.evaluate("document.activeElement.id") == "tour-instructions"
        assert_visible(other,step)
        for _ in range(4):
            other.keyboard.press("Tab")
            if other.evaluate("document.activeElement.id") == "tour-next":
                break
        assert other.evaluate("document.activeElement.id") == "tour-next"
        other.keyboard.press("Enter")
    other.wait_for_selector("#tour",state="hidden")
    assert not other.input_value("#question")
    page.click("#tutorial-help")
    page.click('[data-lesson="intro"] button:has-text("Replay")')
    ready(page,1)
    page.keyboard.press("Escape")
    assert page.input_value("#question") == "Unsent on first device"
    assert page.evaluate("document.activeElement.id") == "question"
    page.click("#tutorial-help")
    page.click('[data-lesson="passage"] button')
    ready(page,1)
    page.click("#tour-next")
    ready(page,2)
    page.click("#tour-pause")
    page.reload()
    page.click("#tutorial-help")
    page.click('[data-lesson="passage"] button:has-text("Resume")')
    ready(page,2)
    page.click("#tour-back")
    ready(page,1)
    page.click("#tour-next")
    ready(page,2)
    page.click("#tour-pause")
    page.click("#sign-out")
    login(page, workspace, "editor")
    page.click('button:has-text("Explore on my own")')
    page.click("#tutorial-help")
    assert page.get_by_text("Resume",exact=True).count() == 0


def test_missing_step_delayed_frame_and_failed_target(browser, workspace):
    page = browser.new_page()
    page.set_default_timeout(4000)
    login(page, workspace, "reader")
    page.click('button:has-text("Explore on my own")')
    with auth.connection() as db:
        db.execute("UPDATE tutorials SET progress=? WHERE username='reader'",
                   (json.dumps({"intro":{"step":"removed","version":1,"status":"paused"}}),))
    page.click("#history-nav")
    page.click("#tutorial-help")
    assert "lesson changed" in page.inner_text("[data-lesson=intro]")
    held = []
    page.route("**/assets/alma.json*",lambda route:held.append(route))
    page.click('[data-lesson="intro"] button:has-text("Restart")')
    page.wait_for_timeout(180)
    assert held
    page.click("#tour-exit")
    held.pop().continue_()
    page.wait_for_timeout(150)
    assert page.url.endswith("#history") and not page.is_visible("#tour")
    page.unroute("**/assets/alma.json*")
    page.click("#tutorial-help")
    page.click('[data-lesson="intro"] button')
    ready(page,1)
    page.evaluate("""() => {
      const w=document.querySelector('#tour iframe').contentWindow;
      w.demoElements = () => ({target:null});
    }""")
    page.click("#tour-next")
    page.wait_for_selector("#tour-next:has-text('Retry')", timeout=11000)
    assert page.inner_text("#tour-pause") == "Skip step"
    page.click("#tour-next")
    ready(page,2)
    page.evaluate("""() => {
      const w=document.querySelector('#tour iframe').contentWindow;
      w.renderDemonstration = () => {throw Error("missing view")};
    }""")
    page.click("#tour-next")
    page.wait_for_selector("#tour-next:has-text('Retry')")
    page.click("#tour-pause")
    ready(page,4)
    page.click("#tour-exit")
    assert page.url.endswith("#history")


def test_restore_saved_investigation_and_restart_lessons(browser, workspace):
    root = record["root"]
    run = research.begin("editor", "PRIVATE ORIGINAL", root["settings"], role="elevated")
    run.checkpoint(result={"passages": [record["passages"][pid] for pid in root["ids"]],
                           "graph": root["graph"], "graph_expanded": True}, status="complete")
    page = browser.new_page(viewport={"width":1120, "height":740}, device_scale_factor=2)
    page.set_default_timeout(5000)
    login(page, workspace, "editor")
    page.click('button:has-text("Explore on my own")')
    saved = "#history/" + run.session_id
    for i, lesson in enumerate(tutorials.LESSONS[1:]):
        view = (saved, "#history", "#ask")[i % 3]
        page.goto(workspace + "/" + view)
        if view == saved:
            page.wait_for_selector("#revision-panel")
            page.select_option("#saved-selection", record["relationship"])
            page.evaluate("document.querySelector('#saved-selection').focus({preventScroll:true})")
            page.evaluate("window.scrollTo(0,270)")
        page.wait_for_load_state("networkidle")
        state = "() => [location.href, scrollY, document.activeElement.id, document.querySelector('#saved-selection').value]"
        original = page.evaluate(state)
        if view == saved:
            assert original[1:] == [270, "saved-selection", record["relationship"]]
        calls = []
        def capture(req):
            calls.append(urlsplit(req.url).path)
        page.on("request", capture)
        for label, start in [("Start",1), ("Resume",2), ("Restart",1)]:
            page.evaluate("document.querySelector('#tutorial-help').click()")
            page.click(f'[data-lesson="{lesson["id"]}"] button:has-text("{label}")')
            ready(page, start)
            assert "PRIVATE ORIGINAL" not in page.frame_locator("#tour iframe").locator("body").inner_text()
            if label == "Start":
                page.click("#tour-next")
                ready(page,2)
            page.click("#tour-exit" if label == "Restart" else "#tour-pause")
            assert page.evaluate(state) == original
        page.remove_listener("request", capture)
        assert not [x for x in calls if x != "/api/tutorials" and not x.startswith("/assets/")]
    with auth.connection() as db:
        assert db.execute("SELECT count(*) FROM research_sessions").fetchone()[0] == 1


def test_notebook_practice_leaves_private_draft_and_pins_untouched(browser, workspace):
    root = record["root"]
    run = research.begin("reader", "Private question", root["settings"])
    run.checkpoint(result={"passages": [record["passages"][pid] for pid in root["ids"]],
                           "graph": root["graph"], "graph_expanded": True}, status="complete")
    page = browser.new_page(viewport={"width": 375, "height": 760})
    page.set_default_timeout(5000)
    login(page, workspace, "reader")
    page.click('button:has-text("Explore on my own")')
    page.goto(workspace + "/#history/" + run.session_id)
    tools = page.locator("#saved-passage-" + record["seed"] + " .book-tools")
    tools.get_by_text("Pin passage", exact=True).click()
    tools.get_by_text("Unpin", exact=True).wait_for()
    tools.get_by_text("Add note", exact=True).click()
    page.fill(".note-editor textarea", "PRIVATE NOTE DRAFT")
    calls = []
    page.on("request", lambda req: calls.append(urlsplit(req.url).path))
    page.click("#tutorial-help")
    page.get_by_role("button", name="Jump to notes, pins, and synthesis").click()
    assert page.evaluate("document.activeElement.className") == "lesson-section"
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    ready(page, 1)
    frame = page.frame_locator("#tour iframe")
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    ready(page, 2)
    assert "PRIVATE" not in frame.locator("body").inner_text()
    assert "in that thing" in frame.locator(".note-editor textarea").input_value()
    page.click("#tour-next")
    ready(page, 3)
    page.click("#tour-back")
    ready(page, 2)
    assert "in that thing" in frame.locator(".note-editor textarea").input_value()
    page.keyboard.press("Escape")
    page.wait_for_selector("#tour", state="hidden")
    assert page.input_value(".note-editor textarea") == "PRIVATE NOTE DRAFT"
    assert not [path for path in calls if not path.startswith("/assets/") and path != "/api/tutorials"]
    with auth.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM research_pins").fetchone()[0] == 1
        assert not db.execute("SELECT COUNT(*) FROM research_notes").fetchone()[0]
        assert not db.execute("SELECT COUNT(*) FROM research_syntheses").fetchone()[0]


def test_notebook_show_me_and_rotation(browser, workspace):
    from playwright.sync_api import expect

    page = browser.new_page(viewport={"width": 320, "height": 640}, reduced_motion="reduce")
    page.set_default_timeout(5000)
    login(page, workspace, "reader")
    page.click('button:has-text("Explore on my own")')
    for lesson in tutorials.LESSONS:
        if lesson["id"] not in {"note", "pin", "synth", "preserve", "share", "merge", "proposal", "provenance", "historical", "guidance", "publication", "illustrate", "export"}:
            continue
        page.click("#tutorial-help")
        page.click(f'[data-lesson="{lesson["id"]}"] button')
        for i, step in enumerate(lesson["steps"], 1):
            ready(page, i)
            instructions = page.locator("#tour-instructions")
            expect(instructions).to_be_focused()
            expect(instructions).to_have_accessible_name(f'Step {i} of {len(lesson["steps"])} {step["title"]}')
            expect(instructions).to_have_accessible_description(step["text"])
            assert_notebook_scene(page.frame_locator("#tour iframe"), step["state"])
            assert_visible(page, step)
            if step.get("action"):
                assert page.inner_text("#tour-next") == "Show me"
                for width, height in [(760, 360), (320, 640)]:
                    page.set_viewport_size({"width": width, "height": height})
                    page.wait_for_timeout(150)
                    assert_visible(page, step)
            page.click("#tour-next")
        page.wait_for_selector("#tour", state="hidden")
