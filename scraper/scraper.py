"""Orchestrates fetching conference listings and talk pages."""

import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from scraper.client import BASE_URL, ConferenceClient
from scraper.models import Talk
from scraper.parser import (
    parse_decade_page,
    parse_session_listing,
    parse_talk_page,
)

INDEX_URL = f"{BASE_URL}/study/general-conference?lang=eng"


class ConferenceScraper:
    """Scrapes General Conference talks from churchofjesuschrist.org."""

    def __init__(self, delay: float = 1.0):
        self.client = ConferenceClient(delay=delay)

    # ---- discovery -------------------------------------------------

    def list_conferences(self) -> list[str]:
        """Return all conference codes (e.g. '2026/04') linked from the index."""
        html = self.client.get(INDEX_URL)
        soup = BeautifulSoup(html, "lxml")
        codes = set()
        for a in soup.find_all("a", href=True):
            href = a["href"].split("?")[0]
            # Decade pages: /study/general-conference/20202024
            m = re.search(r"/study/general-conference/(\d{4})(\d{4})$", href)
            if m:
                start, end = m.group(1), m.group(2)
                # Placeholder; real codes come from decade pages.
                codes.add(f"{start}-{end}")
        # Expand decade pages into individual conference codes.
        conferences = []
        for code in sorted(codes):
            start, end = code.split("-")
            for year in range(int(start), int(end) + 1):
                for month in ("04", "10"):
                    conferences.append(f"{year}/{month}")
        # Also pick up any direct YYYY/MM links on the index page.
        for a in soup.find_all("a", href=True):
            href = a["href"].split("?")[0]
            m = re.search(r"/study/general-conference/(\d{4}/\d{2})$", href)
            if m and m.group(1) not in conferences:
                conferences.append(m.group(1))
        return sorted(set(conferences))

    def list_talks(self, conference: str) -> list[tuple[str, str]]:
        """Return (slug, link_text) pairs for a conference like '2026/04'."""
        url = f"{BASE_URL}/study/general-conference/{conference}?lang=eng"
        html = self.client.get(url)
        soup = BeautifulSoup(html, "lxml")
        seen = {}
        order = []
        for a in soup.find_all("a", href=True):
            href = a["href"].split("?")[0]
            m = re.search(
                rf"/study/general-conference/{re.escape(conference)}/([\w-]+)$",
                href,
            )
            if not m:
                continue
            slug = m.group(1)
            if slug in ("speakers", "topics"):
                continue
            # Skip section-heading anchors that aren't talk pages.
            if re.fullmatch(r"[a-z-]+-session", slug):
                continue
            if slug not in seen:
                seen[slug] = a.get_text(" ", strip=True)
                order.append(slug)
        return [(slug, seen[slug]) for slug in order]

    # ---- scraping ---------------------------------------------------

    def scrape_talk(self, conference: str, slug: str, session: str = "") -> Talk:
        """Fetch and parse a single talk page."""
        url = f"{BASE_URL}/study/general-conference/{conference}/{slug}?lang=eng"
        html = self.client.get(url)
        parsed = parse_talk_page(html)
        return Talk(
            title=parsed["title"],
            author=parsed["author"],
            session=session,
            conference=conference,
            url=url,
            body=parsed["body"],
        )

    def scrape_conference(
        self,
        conference: str,
        progress=None,
    ) -> list[Talk]:
        """Scrape every talk in a conference.

        ``progress`` is an optional callable invoked as progress(i, total, slug).
        """
        listings = self.list_talks(conference)
        talks = []
        for i, (slug, link_text) in enumerate(listings):
            if progress:
                progress(i, len(listings), slug)
            talk = self.scrape_talk(conference, slug)
            talks.append(talk)
        return talks

    def scrape_all(
        self,
        conferences: list[str],
        conference_progress=None,
        talk_progress=None,
    ) -> list[Talk]:
        """Scrape talks across multiple conferences, one at a time.

        ``conference_progress`` is called as (idx, total, conference_code).
        ``talk_progress`` is called as (idx, total, slug) within each conference.
        """
        all_talks = []
        total = len(conferences)
        for cidx, conference in enumerate(conferences):
            if conference_progress:
                conference_progress(cidx, total, conference)
            talks = self.scrape_conference(conference, progress=talk_progress)
            all_talks.extend(talks)
        return all_talks

    # ---- output -----------------------------------------------------

    def save_json(self, talks: list[Talk], path: str | Path) -> None:
        """Write talks to a JSON file."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = [
            {
                "title": t.title,
                "author": t.author,
                "session": t.session,
                "conference": t.conference,
                "url": t.url,
                "body": t.body,
            }
            for t in talks
        ]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
