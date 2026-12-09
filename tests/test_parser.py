"""Tests for the scraper package. Run with: pytest"""

from scraper.parser import extract_author_from_body, parse_session_listing, parse_talk_page
from scraper.scraper import ConferenceScraper

SAMPLE_SESSION_HTML = """
<html><body>
<a href="/study/general-conference/2026/04/11oaks?lang=eng">Introduction Dallin H. Oaks</a>
<a href="/study/general-conference/2026/04/12christofferson?lang=eng">Solemn Assembly D. Todd Christofferson</a>
<a href="/study/general-conference/speakers?lang=eng">Speakers</a>
<a href="/study/general-conference/topics/faith?lang=eng">Faith</a>
</body></html>
"""

SAMPLE_TALK_HTML = """
<html><head>
<title>Introduction</title>
<meta name="description" content="President Oaks explains the solemn assembly.">
</head><body>
<main>
<p>Contents</p>
<p>April 2026 general conference</p>
<p class="subtitle-LKtQp">D. Todd Christofferson</p>
<article>
<header><div class="byline"><p class="author-name">By President Dallin&nbsp;H. Oaks</p></div></header>
<p>The conference we convene today is different because it begins with what we call a solemn assembly.</p>
<p>My dear brothers and sisters, welcome to general conference.</p>
</article>
</main>
</body></html>
"""


def test_parse_session_listing_finds_talks():
    results = parse_session_listing(SAMPLE_SESSION_HTML)
    assert ("2026/04", "11oaks") in results
    assert ("2026/04", "12christofferson") in results
    # speaker/topic links should be excluded
    assert all(slug not in ("speakers", "topics") for _, slug in results)


def test_parse_talk_page_extracts_fields():
    parsed = parse_talk_page(SAMPLE_TALK_HTML)
    assert parsed["title"] == "Introduction"
    assert parsed["author"] == "Dallin H. Oaks"
    assert "solemn assembly" in parsed["description"]
    assert "solemn assembly" in parsed["body"]


def test_scraper_preserves_author_from_short_byline(monkeypatch):
    scraper = ConferenceScraper()
    page = SAMPLE_TALK_HTML.replace("By President Dallin&nbsp;H. Oaks", "By Elder Edward Dube")
    monkeypatch.setattr(scraper.client, "get", lambda url: page)
    assert scraper.scrape_talk("2026/10", "45dube").author == "Edward Dube"


def test_legacy_byline_recovery_allows_presenters_and_nicknames():
    assert extract_author_from_body("Presented by President D. Todd Christofferson\n\nA talk.") == "D. Todd Christofferson"
    assert extract_author_from_body("By Elder Chi Hong (Sam) Wong\n\nOf the Seventy") == "Chi Hong (Sam) Wong"
    assert extract_author_from_body("An introduction.\n\nBy studying the scriptures we grow.") is None
