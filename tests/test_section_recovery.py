"""D012 recovery is an ingestion step shared by both consumers of each snapshot."""

from concurrent.futures import Future
from contextlib import contextmanager
from hashlib import sha256
from io import StringIO
import json
from unittest.mock import Mock

import pytest
import requests

from scraper import import_dropbox, import_media, index_qdrant, knowledge_graph, section_recovery as recovery
from scraper.export_neo4j import write_corpus_nodes
from scraper.import_workers import MediaWorker
from scraper.study_ui import retrieval
from scripts import worker_pools


WORKER = MediaWorker("Test", "192.0.2.1", "html")
SPEECH = "Minutes.\nREMARKS BY ELDER A\nFriends, we meet today.\nADDRESS BY SISTER B\nWelcome back."


def controller(path):
    return import_dropbox.Controller(path, path / "queue", [WORKER], borrow=False)


def source(path, text=SPEECH, mode="text", personal=True):
    (path / "original").write_text(text)
    return {"name": "Volume.txt", "id": path.name, "original": "original", "conversion": mode, "kind": mode,
            "sha256": sha256(text.encode()).hexdigest(), "personal": personal}


def boundary(p, **fields):
    return dict(page=p["page"], paragraph=p["paragraph"], offset=p["offset"], opening=p["text"],
                evidence="speaker", kind="speech", confidence="high", inferred_heading="A message of hope") | fields


def model(monkeypatch, propose):
    def post(url, *, json, allow_redirects, timeout):
        assert url == "http://192.0.2.1:11434/api/chat" and allow_redirects is False
        assert json["model"] == "gemma4:26b" and json["think"] is False and timeout[1] <= 90
        assert json["messages"][0]["role"] == "system"
        return answer(json["messages"][1]["content"])

    def answer(content):
        proposals = propose(json.loads(content))
        response = Mock()
        response.json.return_value = {"done": True, "message": {"content": json.dumps({"boundaries": proposals})}}
        return response

    request = Mock(side_effect=post)
    monkeypatch.setattr(requests.Session, "post", request)
    return request


def publish(path, record, worker=None):
    pipeline = controller(path)
    future = Future()
    future.set_result(pipeline._prepare(path, record.copy(), worker))
    pipeline._poll_preparation(path, record, import_dropbox.Running(future, "prepare", worker), Mock())
    if record["personal"]:
        assert record["state"] == "prepared"
        return path / "prepared.json"
    assert record["state"] == "queued"
    return pipeline.queue / "jobs" / record["corpus_job"] / "corpus.json"


@pytest.mark.parametrize("personal", [True, False])
def test_scanned_speech_preserves_text_locators_and_reuses_analysis(tmp_path, monkeypatch, personal):
    record = source(tmp_path, "scan", "vision", personal)
    (tmp_path / "pages.json").write_text(json.dumps({"native": {}, "vision": [1, 2]}))
    pages = {"1": {"text": SPEECH}, "2": {"text": "A closing thought.\nChapter 3\nA known chapter."}}
    monkeypatch.setattr(import_media, "_ocr_pages", lambda *args: pages)
    monkeypatch.setattr(import_dropbox, "release_graph_model", Mock())
    vision = MediaWorker(WORKER.host, WORKER.address, "vision")
    busy = False

    @contextmanager
    def endpoint(worker):
        nonlocal busy
        busy = True
        yield "docling"
        busy = False

    def propose(ps):
        assert not busy
        assert [p["text"] for p in ps] == SPEECH.splitlines() + ["A closing thought."]
        assert [(p["page"], p["paragraph"]) for p in ps] == [(1, i) for i in range(1, 6)] + [(2, 6)]
        assert ps[1]["offset"] == len("Minutes. ")
        return [boundary(ps[1]), boundary(ps[3])]

    monkeypatch.setattr(import_dropbox, "open_endpoint", endpoint)
    request = model(monkeypatch, propose)
    path = publish(tmp_path, record, vision)
    snapshot = json.loads(path.read_text())
    rows = snapshot["chunks"]
    intro, first, second, more, known = rows
    assert [r["passage_order"] for r in rows] == [1, 2, 3, 4, 5]
    assert " ".join(r["text"] for r in rows[:3]) == " ".join(SPEECH.split())
    assert not any(k.startswith("_") for row in rows for k in row)
    assert intro["section_id"] is None
    assert first["section_id"] != second["section_id"] == more["section_id"]
    assert first["section_occurrence"] == 1 and second["section_occurrence"] == 2
    assert first["line_start"] == 2 and first["line_end"] == 3
    assert more["boundary_page"] == 1 and more["page_start"] == 2 and more["url"].endswith("#page=2")
    assert more["boundary_evidence"] == "model:speaker" and more["boundary_paragraph"] == 4
    assert first["section_label"] is None and not first["heading_path"]
    assert first["original_title"] == "Volume" and first["reference"] == "Volume, PDF page 1"
    assert known["section_label"] == "Chapter 3" and "inferred_heading" not in known

    revision = record["sha256"] if personal else None
    points = list(index_qdrant._corpus_passages(path, revision))
    graph = knowledge_graph._load_corpus_chunks(path, revision)
    snippet = retrieval._source(points[1][1])
    assert snippet["inferred_heading"] == graph[1].passage["inferred_heading"] == "A message of hope"
    assert snippet["section_id"] == first["section_id"]
    cypher = StringIO()
    write_corpus_nodes(cypher, snapshot["documents"], rows, private=personal)
    assert "inferred_heading" in cypher.getvalue() and first["section_id"] in cypher.getvalue()
    # New controller, same persisted revision. Neither read path nor a fresh preparation calls Gemma again.
    assert controller(tmp_path)._prepare(tmp_path, record, vision)[0] == snapshot
    request.assert_called_once()
    new_record = source(tmp_path, "changed scan", "vision", personal)
    changed = controller(tmp_path)._prepare(tmp_path, new_record, vision)[0]
    assert request.call_count == 2 and changed["chunks"][1]["section_id"] != first["section_id"]


@pytest.mark.parametrize("error", ["offset", "page", "paragraph", "opening", "order", "duplicate",
                                   "rewrite", "confidence", "ordinary", "unavailable"])
def test_untrusted_or_unavailable_model_keeps_unknown_text_searchable(tmp_path, monkeypatch, error):
    def propose(ps):
        a, b = boundary(ps[1]), boundary(ps[3])
        if error == "unavailable":
            raise requests.Timeout()
        return {"offset": [a | {"offset": a["offset"] + 1}], "page": [a | {"page": 99}],
                "paragraph": [a | {"paragraph": 77}], "opening": [a | {"opening": "Invented opening"}],
                "order": [b, a], "duplicate": [a, a], "rewrite": [a | {"text": "replacement"}],
                "confidence": [a | {"confidence": "medium"}],
                "ordinary": [boundary(ps[2], evidence="title")]}[error]

    request = model(monkeypatch, propose)
    record = source(tmp_path, SPEECH + "\nChapter 9\nKnown text.")
    path = publish(tmp_path, record)
    before = json.loads(path.read_text())
    unknown, known = before["chunks"]
    assert unknown["text"] == " ".join(SPEECH.split())
    assert unknown["section_id"] is None and unknown["boundary_evidence"] == "unknown"
    assert known["section_label"] == "Chapter 9"
    assert len(list(index_qdrant._corpus_passages(path, record["sha256"]))) == 2
    assert len(knowledge_graph._load_corpus_chunks(path, record["sha256"])) == 2
    assert controller(tmp_path)._prepare(tmp_path, record, None)[0] == before
    request.assert_called_once()
    assert not worker_pools.snapshot()


def test_later_failure_stops_inferred_section_inside_same_chunk(tmp_path, monkeypatch):
    monkeypatch.setattr(recovery, "_BATCH", 3)
    request = model(monkeypatch, lambda ps: [boundary(ps[1])] if ps[0]["paragraph"] == 1
                    else [boundary(ps[0], offset=-1)])
    intro, first, last = json.loads(publish(tmp_path, source(tmp_path)).read_text())["chunks"]
    assert intro["section_id"] is last["section_id"] is None
    assert first["section_id"] and last["text"] == "ADDRESS BY SISTER B Welcome back."
    assert request.call_count == 2


def test_known_sections_and_busy_workers_do_not_trigger_requests(tmp_path, monkeypatch):
    request = model(monkeypatch, lambda ps: [])
    publish(tmp_path, source(tmp_path, "Chapter 1\nThis has a real heading."))
    assert not (tmp_path / "section-analysis").exists()
    with worker_pools.worker_pool("Graph extraction", [WORKER.slot]) as pool:
        assert pool.start(WORKER.slot, "busy")
        row, = json.loads(publish(tmp_path, source(tmp_path)).read_text())["chunks"]
        assert row["section_type"] == "unknown"
    request.assert_not_called()


def test_real_starts_survive_wrapping_and_cache_is_revalidated(tmp_path, monkeypatch):
    first = "continuation " * 240
    record = source(tmp_path, first + "\n\nREMARKS BY ELDER A\nWe meet again.")
    request = model(monkeypatch, lambda ps: [boundary(ps[1])])
    path = publish(tmp_path, record)
    rows = json.loads(path.read_text())["chunks"]
    assert len(json.loads(request.call_args.kwargs["json"]["messages"][1]["content"])) == 3
    assert all(row["section_id"] is None for row in rows[:-1])
    assert rows[-1]["line_start"] == 3 and rows[-1]["boundary_paragraph"] == 2
    assert rows[-2]["line_end"] == 1 and " ".join(row["text"] for row in rows[:-1]) == first.strip()
    cache, = (tmp_path / "section-analysis").glob("*.json")
    data = json.loads(cache.read_text())
    data["analysis"]["boundaries"][0]["offset"] = 123456
    cache.write_text(json.dumps(data))
    result = controller(tmp_path)._prepare(tmp_path, record, None)[0]
    assert all(row["section_id"] is None for row in result["chunks"])
    request.assert_called_once()


def test_timed_splits_use_actual_segment_locators(tmp_path, monkeypatch):
    model(monkeypatch, lambda ps: [boundary(ps[1]), boundary(ps[3])])
    monkeypatch.setattr(import_media, "_speech_segments", lambda *_: [
        (line, i * 20, i * 20 + 18) for i, line in enumerate(SPEECH.splitlines())])
    record = source(tmp_path, "recording", "speech")
    intro, first, second = json.loads(publish(tmp_path, record).read_text())["chunks"]
    assert [(p["time_start"], p["time_end"]) for p in (intro, first, second)] == [(0, 18), (20, 58), (60, 98)]
    assert second["audio_url"] == second["url"] and second["url"].endswith("#t=60.000,98.000")
    assert second["reference"] == "Volume at 1:00"


def test_rejected_first_person_proposals_do_not_separate_speaker_from_speech(tmp_path, monkeypatch):
    # OCR can leave a speaker name between paragraphs where both speakers use "I".
    text = "I desire to thank you.\nELDER MARRINER W. MERRILL.\nI wish to say a few words."
    model(monkeypatch, lambda ps: [boundary(p) for p in ps])
    intro, speech = json.loads(publish(tmp_path, source(tmp_path, text)).read_text())["chunks"]
    assert intro["section_id"] is None and intro["text"] == "I desire to thank you."
    assert speech["section_type"] == "speech"
    assert speech["text"] == "ELDER MARRINER W. MERRILL. I wish to say a few words."
    assert speech["boundary_paragraph"] == 2 and speech["line_end"] == 3


def test_html_recovery_skips_known_headings(tmp_path, monkeypatch):
    text = "<p>REMARKS BY ELDER A</p><p>Words of faith.</p><h2>Known</h2><p>Text.</p>"
    request = model(monkeypatch, lambda ps: [boundary(ps[0])])
    monkeypatch.setattr(import_dropbox, "review_html", lambda corpus, *_: (corpus, {}))
    record = source(tmp_path, text, "html")
    speech, known = json.loads(publish(tmp_path, record, WORKER).read_text())["chunks"]
    assert speech["section_type"] == "speech" and known["section_label"] == "Known"
    ps = json.loads(request.call_args.kwargs["json"]["messages"][1]["content"])
    assert [p["text"] for p in ps] == ["REMARKS BY ELDER A", "Words of faith."]


def test_signature_does_not_start_a_section(tmp_path, monkeypatch):
    text = "INTRODUCTION\nWe commend this book to you.\nJOSEPH FIELDING SMITH,\nChurch Historian."
    model(monkeypatch, lambda ps: [boundary(ps[i], evidence="title", kind="section") for i in (0, 2)])
    intro, = json.loads(publish(tmp_path, source(tmp_path, text)).read_text())["chunks"]
    assert intro["section_type"] == "section" and intro["boundary_paragraph"] == 1
    assert intro["text"] == " ".join(text.split())
