"""Edition records, citation locators and Chicago Notes and Bibliography presentation."""
from datetime import date
import re
import unicodedata
from urllib.parse import urlsplit

from scraper.study_ui import audit
from scraper.study_ui.provenance.policy import CANON

STYLE = "Chicago Notes and Bibliography"


def url(value):
    try:
        parts = urlsplit(value or "")
        if (parts.scheme in ("https", "http") and parts.hostname and not parts.username
                and not re.search(r"[\s<>\\]", value) and not parts.path.startswith("/api/")):
            return value
    except ValueError:
        pass
    return ""


def identifier(title, identity):
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return (re.sub("[^a-zA-Z0-9]", "", ascii_title)[:26] or "Work") + audit.version(identity)[:12]


def interval(first, last):
    return str(first) + ("–" + str(last) if last is not None and last != first else "")


def join(*values):
    return ", ".join(str(x) for x in values if x)


def describe(p, acquired, reviewed=None):
    # Older graph snapshots can contain explicit nulls for absent document fields.
    s = {key: value for key, value in p["source"].items() if value is not None}
    collection = p["collection"]
    reviewed = reviewed or {}
    title = s.get("title") or p.get("title") or "Untitled source"
    if collection in ("personal", "imported"):
        title = p.get("title") or "Saved manuscript"
    speaker = s.get("speaker") or (reviewed.get("byline") if collection not in CANON else None) or ""
    author = speaker or s.get("author") or ""
    kind = ("scripture" if collection in CANON else "address" if s.get("talk_id") or s.get("discourse")
            else "manuscript" if collection in ("personal", "imported") else "book")
    if collection == "journal-of-discourses":
        kind = "address"
        if s.get("discourse") and s.get("reference"):
            title = re.sub(r", (?:p{1,2}\.|page) [0-9–-]+$", "", s["reference"])
    edition = str(s.get("edition") or (reviewed.get("edition") if kind == "book" else "") or "")
    delivered = s.get("delivery_date") or (reviewed.get("date") if kind != "scripture" else None) or s.get("conference")
    published = s.get("publication_date") or reviewed.get("publication") or s.get("date")
    when = str(delivered or published or "").replace("/", "-")
    location = s.get("reference", "")
    if location.startswith(title):
        location = location[len(title):].lstrip(", ")
    details = [location] if location else []
    if s.get("volume") and not re.search(r"vol(?:ume|\.)?\s*\d", title, re.I):
        details.append(f'vol. {s["volume"]}')
    if s.get("page_start") is not None and not re.search(r"\b(?:pp?\.|page)\s*\d", location, re.I):
        page = interval(s["page_start"], s.get("page_end"))
        details.append(("pp. " if "–" in page else "p. ") + page)
    if s.get("verse_start") is not None and not location:
        details.append((str(s["chapter"]) + ":" if s.get("chapter") else "") +
                       interval(s["verse_start"], s.get("verse_end")))
    if s.get("paragraph") is not None:
        details.append("para. " + str(s["paragraph"]))
    if s.get("time_start") is not None:
        details.append(interval(s["time_start"], s.get("time_end")) + " s")
    if s.get("passage_order") and (not details or kind == "address" and s.get("page_start") is None):
        details.append(f'passage {s["passage_order"]}')
    if s.get("part") and (not details or kind == "address" and not s.get("passage_order") and s.get("page_start") is None):
        details.append(f'part {s["part"]}')
    if not details and s.get("start") is not None:
        details.append("characters " + interval(s["start"], s.get("end")))
    locator = join(*details)
    link = "" if kind == "manuscript" or not p["available"] else url(reviewed.get("locator") or s.get("url") or p.get("url"))
    accessed = str(s.get("accessed") or (s.get("acquisition") or {}).get("acquired_at") or acquired or "")[:10]
    publisher = s.get("publisher", "")
    identity = [collection, s.get("talk_id") or s.get("document_id") or title, title, author,
                edition, publisher, published, s.get("volume"), s.get("discourse")]
    key = identifier(title, identity)
    work = dict(key=key, title=title, author=author, speaker=speaker, edition=edition, publisher=publisher,
                place=s.get("publication_place", ""), compiler=s.get("compiler") or reviewed.get("compiler", ""),
                kind=kind, date=when, delivery=delivered, publication=published, volume=s.get("volume"),
                url=link, accessed=accessed if link else "")
    gaps = []
    if not s.get("title"):
        gaps.append("work title")
    if kind == "scripture" and not s.get("verse_start") and not re.search(r"\d+:\d+", s.get("reference") or title):
        gaps.append("scripture reference")
    if kind != "scripture":
        if not author:
            gaps.append("author or speaker")
        if not when:
            gaps.append("date")
        if kind == "book":
            if not publisher:
                gaps.append("publisher")
            if not edition:
                gaps.append("edition")
    if not locator:
        gaps.append("locator")
    if link and not accessed:
        gaps.append("access date")
    return work, dict(key=key, locator=locator or title, url=link, accessed=accessed if link else "",
                      missing=gaps, available=p["available"], delivery=delivered, publication=published)


def display_date(value):
    if not value:
        return ""
    try:
        parsed = date.fromisoformat(value + ("-01" if len(value) == 7 else ""))
        return parsed.strftime("%B %Y" if len(value) == 7 else "%B %-d, %Y")
    except ValueError:
        return value


def names(work):
    author = work["author"]
    if not author or "," in author or " and " in author or " " not in author or any(
            x in author for x in ("Presidency", "Church", "Quorum", "Council")):
        return author, author
    first, last = author.rsplit(" ", 1)
    return last + ", " + first, last


def edition_info(w, *, note=False):
    publisher = (w["place"] + ": " if w["place"] else "") + w["publisher"]
    published = str(w["publication"] or "").replace("/", "-")
    delivered = str(w["delivery"] or "").replace("/", "-")
    details = join(publisher, display_date(published))
    if w["kind"] == "book" and note and details:
        details = "(" + details + ")"
    prefix = join(display_date(delivered) if delivered != published else "", w["edition"],
                  "compiled by " + w["compiler"] if w["compiler"] else "")
    if prefix and details.startswith("("):
        return prefix + " " + details
    return join(prefix, details)


def title(work, short=False):
    name = work["title"]
    if short and len(name.split()) > 6:
        name = " ".join(name.split()[:6]).rstrip(",.:")
    return f'“{name}”' if work["kind"] == "address" else name


def link_text(row):
    return join("accessed " + display_date(row["accessed"]) if row["accessed"] else "", row["url"])


def note(work, citation, first):
    place = citation["locator"] if citation["locator"] != work["title"] else ""
    if not first:
        return join(names(work)[1], title(work, True), place).rstrip(".") + "."
    info = edition_info(work, note=True)
    heading = join(work["author"], title(work))
    if info.startswith("("):
        heading += " " + info
        info = ""
    return join(heading, info, place, link_text(citation)).replace("”,", ",”").rstrip(".") + "."


def bibliography(work):
    return ". ".join(str(x).rstrip(".") for x in
                     (names(work)[0], title(work), edition_info(work), link_text(work)) if x) + "."


def ordered(works):
    def order(work):
        name = names(work)[0] or work["title"]
        normalized = unicodedata.normalize("NFKD", name.casefold())
        return "".join(c for c in normalized if not unicodedata.combining(c)), work["title"], work["date"], work["key"]
    return sorted(works, key=order)


def bibtex(works):
    escapes = {c: "\\" + c for c in "&%$#_{}"}
    escapes.update({"\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"})

    def encode(value):
        return "".join(escapes.get(c, c) for c in " ".join(str(value).split()))

    entries = []
    for work in works:
        kind = "book" if work["kind"] == "book" and work["publisher"] and work["author"] and work["date"] else "misc"
        fields = dict(title=work["title"], author=work["author"], publisher=work["publisher"],
                      address=work["place"], edition=work["edition"], volume=work["volume"],
                      year=str(work["publication"] or work["date"])[:4] if str(work["publication"] or work["date"])[:4].isdigit() else "",
                      url=work["url"], urldate=work["accessed"],
                      note=join("Compiled by " + work["compiler"] if work["compiler"] else "",
                                work["date"] if len(work["date"]) > 4 else ""))
        lines = [f"  {key} = {{{encode(value)}}}" for key, value in fields.items() if value]
        entries.append("@" + kind + "{" + work["key"] + ",\n" + ",\n".join(lines) + "\n}\n")
    return "\n".join(entries).encode()
