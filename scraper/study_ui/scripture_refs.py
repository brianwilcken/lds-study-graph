"""Resolve explicit scripture citations against the published chunk manifests."""

from collections import defaultdict
from functools import lru_cache
import re

COLLECTIONS = {"old-testament", "new-testament", "book-of-mormon",
               "doctrine-and-covenants", "pearl-of-great-price"}
_ALIASES = {"doctrine and covenants": "d&c", "d & c": "d&c", "d and c": "d&c",
            "psalm": "psalms", "song of solomon": "solomon's song",
            "zech": "zechariah", "isa": "isaiah", "matt": "matthew", "gen": "genesis"}


def _normalize(text):
    return " ".join(text.casefold().replace("—", "-").replace("–", "-").split())


def index(chunks):
    chapters = defaultdict(list)
    for row in chunks:
        if (row["collection"] in COLLECTIONS and row.get("kind") == "scripture"
                and row.get("verse_start") and row.get("verse_end") and row.get("chapter")):
            book = _normalize(row["reference"].partition(":")[0].rsplit(" ", 1)[0])
            chapters[book, int(row["chapter"])].append(
                (int(row["verse_start"]), int(row["verse_end"]), row["collection"], row["id"]))
    return dict(chapters)


@lru_cache(maxsize=8)
def _pattern(books):
    names = "|".join(map(re.escape, sorted(books | _ALIASES.keys(), key=len, reverse=True)))
    return re.compile(
        rf"(?<!\w)({names})\.? (?:(?:chapter|section|ch\.?|sec\.?) )?(\d{{1,3}})(?!\w)"
        r"(?:(?: *: *|,? verses? )(\d{1,3})(?: *- *(\d{1,3}))?)?")


def resolve(question, collections, indexes):
    chapters = defaultdict(list)
    for manifest in indexes:
        for key, rows in manifest.items():
            chapters[key].extend(rows)
    pattern = _pattern(frozenset(book for book, _ in chapters))
    ids = {}
    for book, chapter, start, end in pattern.findall(_normalize(question)):
        key = _ALIASES.get(book, book), int(chapter)
        low, high = int(start or 1), int(end or start or 999)
        # Neighboring chunks overlap at the verse boundary. Keep only
        # chunks that add some of the requested wording.
        covered = low - 1
        if high < low or not low:
            continue
        rows = sorted(chapters.get(key, ()))
        # When a requested range starts on an overlap, prefer the
        # following chunk if it alone covers the entire range.
        single = next((r for r in rows if r[2] in collections and r[0] <= low <= high <= r[1]), None)
        for first, last, collection, pid in ([single] if single else rows):
            if collection in collections and first <= high and last > covered:
                ids[pid] = collection
                covered = last
                if covered >= high:
                    break
    return ids
