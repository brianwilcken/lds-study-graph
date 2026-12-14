"""D011 document boundaries, order and source locators at ingestion."""

from hashlib import sha256
from io import StringIO
import json
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scraper import build_corpus, import_media, index_qdrant, knowledge_graph, mcconkie_corpus
from scraper.export_neo4j import write_corpus_nodes
from scraper.sections import Structure, layout_headings
from scraper.study_ui import retrieval


def prepare(path, name, text, *, personal=True, conversion="text"):
    raw = text.encode()
    (path / "original").write_bytes(raw)
    record = {"name": name, "sha256": sha256(raw).hexdigest(), "conversion": conversion,
              "personal": personal, "id": path.name, "original": "original"}
    return import_media.prepare(record, path, path, None, lambda message: None)


@pytest.mark.parametrize("personal", [False, True])
def test_repeated_markdown_headings_split_before_chunking_and_retain_order(tmp_path, personal):
    text = ("Preliminary notes.\n# Chapter 1\n## Faith\n" + "First example. " * 150 +
            "\n## Faith\nSecond example.\n# Chapter 1\n## Faith\nThird example.")
    corpus = prepare(tmp_path, "notes.md", text, personal=personal)
    document, = corpus["documents"]
    chunks = corpus["chunks"]
    assert [c["passage_order"] for c in chunks] == list(range(1, len(chunks) + 1))
    assert chunks[0]["section_id"] is None and chunks[0]["section_type"] == "unknown"
    assert chunks[0]["text"] == "Preliminary notes."
    assert {c["source_revision"] for c in chunks} == {document["source_revision"]} == {sha256(text.encode()).hexdigest()}
    assert len({c["id"] for c in chunks}) == len(chunks)
    first, continued, second, third = [c for c in chunks if c["section_label"] == "Faith"]
    assert first["heading_path"] == ["Chapter 1", "Faith"]
    assert first["heading_occurrences"] == [1, 1] and first["boundary_evidence"] == "markdown:h2"
    assert first["line_start"] == 3 and continued["line_end"] == 4
    assert continued["section_id"] == first["section_id"] and "Second" not in continued["text"]
    assert second["heading_occurrences"] == [1, 2] and third["heading_occurrences"] == [2, 1]
    assert len({c["section_id"] for c in (first, second, third)}) == 3
    assert prepare(tmp_path, "notes.md", text, personal=personal) == corpus
    changed = prepare(tmp_path, "notes.md", text + " Changed.", personal=personal)
    assert changed["chunks"][-1]["section_id"] != third["section_id"]

    path = tmp_path / "prepared.json"
    path.write_text(json.dumps(corpus))
    revision = document["source_revision"] if personal else None
    points = list(index_qdrant._corpus_passages(path, revision))
    loaded = knowledge_graph._load_corpus_chunks(path, revision)
    for (identifier, payload), graph_chunk in zip(points, loaded, strict=True):
        assert identifier == graph_chunk.id
        source = retrieval._source(payload)
        for key in ("source_revision", "passage_order", "section_type", "heading_path", "boundary_evidence"):
            assert source[key] == graph_chunk.passage[key]
    script = StringIO()
    write_corpus_nodes(script, [document], chunks, private=personal)
    assert third["section_id"] in script.getvalue() and "heading_occurrences: [2, 1]" in script.getvalue()


def test_html_path_includes_parents_without_body_and_original_title(tmp_path):
    html = """<title>My original title</title><main>
        <h1>Chapter 1</h1><h2>Faith</h2><p>First passage.</p>
        <h1>Chapter 2</h1><h2>Faith</h2><p>Second passage.</p></main>"""
    ids = set()
    for personal in [False, True]:
        corpus = prepare(tmp_path, "local.html", html, conversion="html", personal=personal)
        a, b = corpus["chunks"]
        assert a["heading_path"] == ["Chapter 1", "Faith"]
        assert b["heading_path"] == ["Chapter 2", "Faith"]
        assert a["original_title"] == b["original_title"] == "My original title"
        assert b["text"] == "Faith Second passage." and b["boundary_evidence"] == "html:h2"
        ids.update([a["section_id"], b["section_id"]])
    assert len(ids) == 4


def test_pdf_outlines_and_ocr_headings_use_text_and_page_order(tmp_path, monkeypatch):
    pages = {"native": {"10": "Continues here.", "2": "A speech\nFirst page.", "1": "Preface.", "11": ""},
             "outlines": {"1": {"Absent bookmark": [1, "pdf:outline"]}, "2": {"A speech": [1, "pdf:outline"]}},
             "vision": [11]}
    (tmp_path / "pages.json").write_text(json.dumps(pages))
    document = SimpleNamespace(iterate_items=lambda page_no: [(SimpleNamespace(label="section_header",
                                                                                text="Next talk", level=1), 1)])
    monkeypatch.setattr(import_media, "_ocr_pages", lambda *args: {
        "11": {"text": "End of speech.\nNext talk\nOther text.", "headings": layout_headings(document, 11)}})
    chunks = prepare(tmp_path, "Volume.pdf", "fake pdf", conversion="vision")["chunks"]
    preface, first, continued, end, new = chunks
    assert [p["page_start"] for p in chunks] == [1, 2, 10, 11, 11]
    assert preface["section_id"] is None
    assert first["boundary_evidence"] == "pdf:outline"
    assert first["section_id"] == continued["section_id"] == end["section_id"] != new["section_id"]
    assert end["text"] == "End of speech." and new["line_start"] == 2
    assert new["url"].endswith("#page=11") and new["boundary_evidence"] == "docling:section_header"


def test_explicit_numbered_markers_and_unknown_spans(tmp_path):
    chunks = prepare(tmp_path, "Notes.txt", "Unknown. " * 180 +
                     "\nChapter 2 describes faith.\nCHAPTER II\nFirst.\nCHAPTER III\nSecond.")["chunks"]
    assert [c["section_label"] for c in chunks] == [None, None, "CHAPTER II", "CHAPTER III"]
    assert [c["passage_order"] for c in chunks] == [1, 2, 3, 4]
    assert chunks[2]["section_type"] == "chapter" and "Second" not in chunks[2]["text"]
    doc = build_corpus._document("Scan", "imported", "document", "scan", "scan")
    structure = Structure(doc, "rev")
    pages = [next(build_corpus.structured_prose(structure, str(i), "scan", text)) for i, text in
             enumerate(["SECTION ONE\n1830", "SECTION ONE\nContinued.", "SECTION TWO\nLater."])]
    assert pages[0]["section_id"] == pages[1]["section_id"] != pages[2]["section_id"]


def test_alma_chapter_boundaries_include_heading_and_note(tmp_path, monkeypatch):
    monkeypatch.setattr(build_corpus, "_VOLUMES", ["book-of-mormon"])
    chapters = [{"chapter": n, "reference": f"Alma {n}", "heading": "Heading", "note": "Note",
                 "verses": [{"verse": v, "text": "Verse text " * 90} for v in (1, 2)]} for n in (32, 33)]
    (tmp_path / "book-of-mormon.json").write_text(json.dumps({
        "title": "Book of Mormon", "lds_slug": "bofm",
        "books": [{"book": "Alma", "lds_slug": "alma", "chapters": chapters}]}))
    (_, chunks), = build_corpus._scripture_corpus(tmp_path)
    assert [p["section_label"] for p in chunks] == ["Alma 32"] * 4 + ["Alma 33"] * 4
    assert len({p["section_id"] for p in chunks[:4]}) == 1
    assert chunks[3]["section_id"] != chunks[4]["section_id"]
    assert chunks[2]["verse_start"] == chunks[2]["verse_end"] == 2
    assert chunks[2]["url"].endswith("/32?lang=eng#p2")


def test_speeches_keep_their_own_boundary_across_timestamps_and_windows(tmp_path):
    (tmp_path / "source.json").write_text(json.dumps({
        "title": "Faith", "author": "A", "url": "https://example.test/1", "date": "1961",
        "audio": {"url": "https://example.test/1.mp3", "sha256": "abc"}}))
    (tmp_path / "document.json").write_text(json.dumps({"texts": [
        {"text": "A word " * 130, "source": [{"kind": "track", "start_time": t, "end_time": t + 10}]}
        for t in [1, 60]]}))
    a, b = mcconkie_corpus.speech_corpus(tmp_path)["chunks"]
    assert a["section_id"] == b["section_id"] and b["section_type"] == "speech"
    assert b["passage_order"] == 2 and b["time_start"] == 60 and b["time_end"] == 70
    path = tmp_path / "talks.json"
    path.write_text(json.dumps([{"title": "Faith", "body": "test " * 1500, "conference": "2025/10",
                                 "url": f"https://example.test/{n}"} for n in (1, 2)]))
    rows = [row for _, row in index_qdrant._conference_passages(path)]
    assert [p["passage_order"] for p in rows] == [1, 2, 1, 2]
    assert rows[0]["section_id"] == rows[1]["section_id"] != rows[2]["section_id"]


def test_each_epub_speech_is_a_boundary_even_with_the_same_title(tmp_path):
    (tmp_path / "volume-01-index.html").write_text("""
        <div class="mw-parser-output"><li><a href="/wiki/Journal_of_Discourses/Volume_1/First">Faith</a>
        First Speaker (1–10)</li><li><a href="/wiki/Journal_of_Discourses/Volume_1/Second">Faith</a>
        Second Speaker (11–15)</li></div>""")
    with ZipFile(tmp_path / "volume-01.epub", "w") as epub:
        epub.writestr("META-INF/container.xml", '<container><rootfile full-path="book.opf"/></container>')
        epub.writestr("book.opf", """<package><manifest><item id="a" href="one.html"/>
            <item id="b" href="two.html"/></manifest><spine><itemref idref="a"/><itemref idref="b"/></spine></package>""")
        epub.writestr("one.html", "<h1>Faith</h1><h2>First Speaker</h2><p>" + "First speech. " * 130 + "</p>")
        epub.writestr("two.html", "<h1>Faith</h1><h2>Second Speaker</h2><p>Another speech.</p>")
    _, (first, more, second) = next(build_corpus._discourse_volumes(tmp_path))
    assert first["section_id"] == more["section_id"] != second["section_id"]
    assert first["section_type"] == second["section_type"] == "speech"
    assert first["page_end"] == 10 and second["page_start"] == 11
    assert second["section_label"] == "Faith" and second["section_occurrence"] == 2


def test_markdown_fences_and_unstructured_audio_do_not_invent_sections(tmp_path, monkeypatch):
    text = "Unstructured\n```\n# Example\nChapter 2\n```\nReal heading\n============\nContent"
    first, last = prepare(tmp_path, "Doc.md", text)["chunks"]
    assert first["section_id"] is None and last["section_label"] == "Real heading"
    monkeypatch.setattr(import_media, "_speech_segments", lambda *args: [("Word " * 200, 0, 57),
                                                                         ("More " * 200, 122, 180)])
    a, b = prepare(tmp_path, "notes.mp3", "test", conversion="speech")["chunks"]
    assert a["section_id"] is b["section_id"] is None
    assert a["time_start"] == 0 and b["time_start"] == 122
    assert a["passage_order"] == 1 and b["passage_order"] == 2
