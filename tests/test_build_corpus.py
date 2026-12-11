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
