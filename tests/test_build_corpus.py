from zipfile import ZipFile

from scraper.build_corpus import _publisher_html_corpus


def test_publisher_html_uses_section_uris_even_with_repeated_headings(tmp_path):
    path = tmp_path / "guide.zip"
    source = """<html><head><title>Study Guide</title></head><body>
        <div data-uri="/manual/example/contents"><nav>Contents</nav></div>
        <div data-uri="/manual/example/chapter-1"><header><h1>Introduction</h1></header>
            <div class="body-block"><p>First paragraph.<sup class="marker">1</sup></p>
                <p>Second paragraph.</p></div>
            <footer class="notes">Footnote text</footer>
        </div>
        <div newuri="/manual/example/chapter-2"><header><h1>Introduction</h1></header>
            <div class="body-block"><p>Another chapter.</p></div>
        </div>
        <section id="/manual/example/appendix">
            <div class="body-block"><header><h2>Appendix</h2></header>
                <nav class="index"><p>See also: Faith.</p></nav></div>
        </section>
    </body></html>"""
    with ZipFile(path, "w") as archive:
        archive.writestr("guide.html", source)
        archive.writestr("__MACOSX/._guide.html", "")

    document, passages = _publisher_html_corpus(path, "example", "manual", "/manual/example")

    assert document["title"] == "Study Guide"
    assert len({p["id"] for p in passages}) == len(passages) == 3
    assert [p["url"].split("/manual/example/")[1] for p in passages] == [
        "chapter-1?lang=eng", "chapter-2?lang=eng", "appendix?lang=eng",
    ]
    assert passages[0]["reference"] == passages[1]["reference"] == "Study Guide, Introduction"
    assert passages[0]["text"] == "First paragraph. Second paragraph."
    assert passages[2]["text"] == "Appendix See also: Faith."
    assert [p["section_occurrence"] for p in passages] == [1, 2, 1]
    assert passages[0]["section_id"] != passages[1]["section_id"]


def test_publisher_subheadings_split_within_chapter(tmp_path):
    path = tmp_path / "guide.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("guide.html", """<html><head><title>Guide</title></head><body>
            <div data-uri="/guide/a"><header><h1>Chapter 1</h1></header>
            <div class="body-block"><p>Before</p><section><header><h2>Faith</h2></header>
            <p>First.</p></section><h2>Faith</h2><p>Second.</p></div></div></body></html>""")
    _, rows = _publisher_html_corpus(path, "test", "manual", "/guide")
    assert [r["text"] for r in rows] == ["Before", "Faith First.", "Faith Second."]
    assert rows[-1]["heading_path"] == ["Chapter 1", "Faith"]
    assert rows[-1]["heading_occurrences"] == [1, 2]
    assert len({r["section_id"] for r in rows}) == 3
