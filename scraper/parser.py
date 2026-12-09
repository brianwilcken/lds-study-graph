"""HTML parsing helpers for the Church's General Conference pages.

URL structure (verified December 2026):
- Conference index:  /study/general-conference            (links to decades + recent)
- Decade page:       /study/general-conference/20202024  (links to sessions)
- Session listing:    /study/general-conference/2026/04   (links to talks, grouped
                     by session via section headings)
- Talk page:          /study/general-conference/2026/04/11oaks

Talk pages are React-rendered, but the server includes useful content:
- <title> and <meta name="description"> hold the talk title/summary
- The talk body appears inside the main content area.
"""

import re
from collections import defaultdict
from os.path import commonprefix

from bs4 import BeautifulSoup

TALK_HREF_RE = re.compile(
    r"/study/general-conference/(\d{4}/\d{2})/([^/?#]+)"
)
_NAVIGATION = re.compile(r"(?mi)^[^\n]{1,60}\bsession[ \t]*$")
_BYLINE = re.compile(r"^(?:(?:presented|read|delivered|given|spoken)\s+)?by\s+", re.IGNORECASE)
_HONORIFIC = re.compile(r"^(?:President|Elder|Sister|Bishop|Brother)\s+")
_NAME_PARTICLES = {"da", "de", "del", "der", "di", "do", "dos", "du", "la", "van", "von"}


def parse_session_listing(html: str) -> list[tuple[str, str]]:
    """Return a list of (conference, slug) pairs found on a session listing page."""
    soup = BeautifulSoup(html, "lxml")
    results = []
    seen = set()
    for a in soup.find_all("a", href=True):
        m = TALK_HREF_RE.search(a["href"])
        if not m:
            continue
        conference, slug = m.group(1), m.group(2)
        # Skip speaker/topic index pages that share the general-conference prefix.
        if slug in ("speakers", "topics"):
            continue
        # Skip section-heading anchors (e.g. "saturday-morning-session") that
        # appear on the listing page but aren't talk pages.
        if re.fullmatch(r"[a-z-]+-session", slug):
            continue
        key = (conference, slug)
        if key not in seen:
            seen.add(key)
            results.append(key)
    return results


def parse_decade_page(html: str) -> list[str]:
    """Return conference codes like '2020/04' linked from a decade page."""
    soup = BeautifulSoup(html, "lxml")
    results = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].split("?")[0]
        m = re.search(r"/study/general-conference/(\d{4})/(\d{2})$", href)
        if m:
            code = f"{m.group(1)}/{m.group(2)}"
            if code not in seen:
                seen.add(code)
                results.append(code)
    return results


def parse_talk_page(html: str) -> dict:
    """Extract title, author, description, and body text from a talk page.

    Returns a dict with keys: title, author, description, body.
    """
    soup = BeautifulSoup(html, "lxml")
    result = {"title": "", "author": "", "description": "", "body": ""}

    # Title from <title> or og:title meta.
    title_tag = soup.find("title")
    if title_tag:
        result["title"] = title_tag.get_text(strip=True)
    if not result["title"]:
        og = soup.find("meta", property="og:title")
        if og and og.get("content"):
            result["title"] = og["content"]

    # Description from meta description.
    desc = soup.find("meta", attrs={"name": "description"})
    if desc and desc.get("content"):
        result["description"] = desc["content"]

    # Body: paragraphs inside the main content area.
    main = soup.find("main") or soup
    if byline := main.select_one("article header .author-name"):
        result["author"] = _clean_author(byline.get_text(" ", strip=True))
    paragraphs = main.find_all("p")
    body_parts = []
    for p in paragraphs:
        text = p.get_text(" ", strip=True)
        # Filter out nav/UI noise (very short strings, known UI labels).
        if len(text) > 20 and text not in ("Contents", "April 2026 general conference"):
            body_parts.append(text)
    result["body"] = "\n\n".join(body_parts)

    return result


def _clean_author(text: str) -> str:
    line = " ".join(text.split())
    return _HONORIFIC.sub("", _BYLINE.sub("", line)).rstrip(":").strip()


def extract_author_from_body(body: str) -> str | None:
    """Read a standalone byline near the start of a talk after shared navigation."""
    for index, part in enumerate(body.strip().split("\n\n", 2)[:2]):
        line = " ".join(part.split())
        if not (_BYLINE.match(line) or (index == 0 and _HONORIFIC.match(line))):
            continue
        name = _clean_author(line)
        words = [word.strip("()") for word in name.split()]
        if (2 <= len(words) <= 8
                and all(word and (word[0].isupper() or word in _NAME_PARTICLES) for word in words)
                and all(char.isalpha() or char in " ()-’'.,‑" for char in name)):
            return name
    return None


def conference_navigation_ends(talks: list[dict]) -> dict[str, int]:
    """Return the end offsets of menus shared by talks in the same conference."""
    bodies_by_conference = defaultdict(set)
    for talk in talks:
        if talk.get("conference") and talk.get("body"):
            bodies_by_conference[talk["conference"]].add(talk["body"])
    navigation_ends = {}
    for code, bodies in bodies_by_conference.items():
        if len(bodies) < 2:
            continue
        prefix = commonprefix(list(bodies))
        if prefix.count("\n\n") >= 4 and _NAVIGATION.search(prefix[:250]):
            navigation_ends[code] = prefix.rfind("\n\n") + 2
    return navigation_ends
