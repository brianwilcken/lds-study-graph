"""Prepare scripture and book passages for retrieval and import into Neo4j."""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from hashlib import sha256
import json
import re
import textwrap
import uuid
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from bs4 import BeautifulSoup
from lxml import html

from scraper.export_neo4j import write_corpus_nodes
from scraper.section_recovery import recover_sections
from scraper.sections import Structure, heading_kind, revision, text_blocks


_VOLUMES = (
    "old-testament", "new-testament", "book-of-mormon",
    "doctrine-and-covenants", "pearl-of-great-price",
)
_SCRIPTURES = "https://www.churchofjesuschrist.org/study/scriptures"
_SCRIPTURE_REVISION = "3bda76e40add4582165340ea6b1198dc6ad26ae1"
_SCRIPTURE_SOURCE = f"https://github.com/bcbooks/scriptures-json/blob/{_SCRIPTURE_REVISION}"
_TALMAGE_SOURCE = "https://www.gutenberg.org/ebooks/22542"
_TALMAGE_TEXT = "https://mirror.csclub.uwaterloo.ca/gutenberg/2/2/5/4/22542/22542-h/22542-h.htm"
_DISCOURSES_WIKI = "https://en.wikisource.org/wiki/Journal_of_Discourses"
_DISCOURSES_EPUB = "https://cdn.bencrowder.net/downloads/JournalOfDiscoursesVol{volume}.epub"
_TEACHINGS_SCAN = "https://archive.org/details/teachingsofproph00smit"
_TEACHINGS_OCR = "https://archive.org/download/teachingsofproph00smit/teachingsofproph00smit_djvu.xml"
_CHURCH_STUDY = "https://www.churchofjesuschrist.org/study"
_PUBLISHER_HTML = (
    ("scripture-study-helps/bible-dictionary.zip", "bible-dictionary", "study-help", "/scriptures/bd"),
    ("scripture-study-helps/guide-to-the-scriptures.zip", "guide-to-the-scriptures", "study-help", "/scriptures/gs"),
    ("scripture-study-helps/joseph-smith-translation.zip", "joseph-smith-translation", "study-help", "/scriptures/jst"),
    ("scripture-study-helps/topical-guide.zip", "topical-guide", "study-help", "/scriptures/tg"),
    ("saints/saints-volume-1.zip", "saints", "book", "/history/saints-v1"),
    ("saints/saints-volume-2.zip", "saints", "book", "/history/saints-v2"),
    ("saints/saints-volume-3.zip", "saints", "book", "/history/saints-v3"),
    ("ministry/preach-my-gospel.zip", "preach-my-gospel", "manual", "/manual/preach-my-gospel-a-guide-to-missionary-service"),
    ("come-follow-me/2024-book-of-mormon.zip", "come-follow-me", "manual", "/manual/come-follow-me-for-home-and-church-book-of-mormon-2024"),
    ("come-follow-me/2025-doctrine-and-covenants.zip", "come-follow-me", "manual", "/manual/come-follow-me-for-home-and-church-doctrine-and-covenants-2025"),
    ("come-follow-me/2026-old-testament.zip", "come-follow-me", "manual", "/manual/come-follow-me-for-home-and-church-old-testament-2026"),
    ("teachings-of-presidents/joseph-smith.zip", "teachings-of-presidents", "manual", "/manual/teachings-joseph-smith"),
)
_HTML_BLOCKS = {
    "blockquote", "br", "dd", "div", "dt", "figcaption", "h1", "h2", "h3", "h4", "h5",
    "h6", "li", "p", "section", "td", "th",
}
_CHUNK_CHARS = 1400


def _id(value: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, value))


def _document(title: str, collection: str, kind: str, url: str, source_url: str) -> dict:
    return {
        "id": _id(url), "title": title, "collection": collection,
        "kind": kind, "url": url, "source_url": source_url, "language": "en",
    }


def _passage(
    document: dict, reference: str, url: str, text: str, *,
    part: int = 1, chapter: int | None = None,
    verse_start: int | None = None, verse_end: int | None = None, identity: str | None = None,
) -> dict:
    return {
        "id": _id(f'{document["id"]}:{identity or reference}:{part}'),
        "document_id": document["id"], "collection": document["collection"],
        "kind": document["kind"], "reference": reference,
        "url": url, "text": text, "part": part, "chapter": chapter,
        "verse_start": verse_start, "verse_end": verse_end,
    }


def _prose_passages(document: dict, reference: str, url: str, text: str, *,
                    chapter=None, identity=None, chunk_chars: int = _CHUNK_CHARS, structure: Structure | None = None):
    for part, excerpt in enumerate(textwrap.wrap(" ".join(text.split()), chunk_chars), 1):
        row = _passage(document, reference, url, excerpt, part=part, chapter=chapter, identity=identity)
        yield structure.stamp(row) if structure else row


def structured_prose(structure: Structure, reference: str, url: str, text: str, *,
                     identity=None, markdown=False, headings=None, chunk_chars=_CHUNK_CHARS):
    """Split on explicit boundaries first, retaining line locators within the input or page."""
    for first, heading, lines in text_blocks(text, markdown=markdown, headings=headings):
        if heading:
            # A scan may repeat its numbered divider at the top of the
            # following page. A repeat within the page still starts a section.
            repeated = (first == 1 and heading[2] == "numbered-heading"
                        and structure.fields["boundary_evidence"] == heading[2]
                        and structure.fields["section_label"] == heading[0])
            if not repeated:
                structure.start(*heading)
        key = f"{identity or reference}:line-{first}" if heading else identity
        yield from _wrapped_lines(structure, reference, url, lines, first, key, chunk_chars)


def _wrapped_lines(structure, reference, url, lines, first, identity, chunk_chars=_CHUNK_CHARS):
    offsets, numbers, content = [], [], []
    offset = 0
    for number, raw in enumerate(lines, first):
        line = " ".join(raw.split())
        if line:
            offsets.append(offset)
            numbers.append(number)
            content.append(line)
            offset += len(line) + 1
    if not content:
        return
    body = " ".join(content)
    end = 0
    for row in _prose_passages(structure.document, reference, url, body, identity=identity,
                               chunk_chars=chunk_chars, structure=structure):
        begin = body.index(row["text"], end)
        end = begin + len(row["text"])
        row.update(line_start=numbers[bisect_right(offsets, begin) - 1],
                   line_end=numbers[bisect_right(offsets, end - 1) - 1])
        if row["section_type"] == "unknown":
            # Record only real starts, never a continuation at the wrap limit.
            row["_paragraphs"] = [
                (offsets[i] - begin, numbers[i], content[i][:min(320, end - offsets[i])])
                for i in range(bisect_left(offsets, begin), bisect_left(offsets, end))
            ]
        yield row


def _verse_groups(verses: list[dict]):
    group = []
    length = 0
    for verse in verses:
        number = verse["verse"]
        line = f'{number} {verse["text"]}'
        if group and length + len(line) + 1 > _CHUNK_CHARS:
            yield group
            # Retain the preceding verse when it fits alongside the next one.
            if len(group) > 1 and len(group[-1][1]) + len(line) + 1 <= _CHUNK_CHARS:
                group = group[-1:]
                length = len(group[0][1])
            else:
                group = []
                length = 0
        length += len(line) + bool(group)
        group.append((number, line))
    if group:
        yield group


def _scripture_corpus(sources: Path):
    for volume in _VOLUMES:
        filename = f"{volume}.json"
        raw = (sources / filename).read_bytes()
        source_revision = sha256(raw).hexdigest()
        data = json.loads(raw)
        volume_url = f'{_SCRIPTURES}/{data["lds_slug"]}'
        source_url = f"{_SCRIPTURE_SOURCE}/{filename}"

        extras = []
        if page := data.get("title_page"):
            extras.append(("Title page", title_page_text(page), "introduction"))
        for testimony in data.get("testimonies", []):
            text = "\n".join([testimony["text"], *testimony["witnesses"]])
            slug = "three" if len(testimony["witnesses"]) == 3 else "eight"
            extras.append((
                testimony["title"], text,
                f"testimony-of-{slug}-witnesses",
            ))
        if extras:
            document = _document(data["title"], volume, "scripture", volume_url, source_url)
            structure = Structure(document, source_revision)
            chunks = []
            for reference, text, slug in extras:
                structure.start(reference, "section", "scripture:" + slug)
                chunks.extend(_prose_passages(document, reference, f"{volume_url}/{slug}?lang=eng", text,
                                              structure=structure))
            yield document, chunks

        for book in data.get("books", [data]):
            book_url = f'{volume_url}/{book["lds_slug"]}' if book is not data else volume_url
            title = book.get("book") or data["title"]
            document = _document(title, volume, "scripture", book_url, source_url)
            structure = Structure(document, source_revision)
            chunks = []
            if heading := book.get("heading"):
                structure.start(f"{title} heading", "section", "scripture:book-heading")
                chunks.extend(_prose_passages(document, f"{title} heading", book_url, heading, structure=structure))
            for chapter in book.get("chapters") or book["sections"]:
                number = chapter.get("chapter") or chapter["section"]
                reference = chapter["reference"]
                kind = "chapter" if "chapter" in chapter else "section"
                structure.start(reference, kind, "scripture:" + kind)
                url = f"{book_url}/{number}?lang=eng"
                if heading := chapter.get("heading"):
                    chunks.extend(_prose_passages(document, f"{reference} heading", url, heading,
                                                  chapter=number, structure=structure))
                for group in _verse_groups(chapter["verses"]):
                    first, last = group[0][0], group[-1][0]
                    verse_range = str(first) if first == last else f"{first}–{last}"
                    chunks.append(structure.stamp(_passage(
                        document, f"{reference}:{verse_range}", f"{url}#p{first}",
                        "\n".join(line for _, line in group),
                        chapter=number, verse_start=first, verse_end=last,
                    )))
                if supplement := chapter.get("signature") or chapter.get("note"):
                    chunks.extend(_prose_passages(document, f"{reference} note", url, supplement,
                                                  chapter=number, structure=structure))
            if note := book.get("note"):
                structure.start(f"{title} note", "section", "scripture:book-note")
                chunks.extend(_prose_passages(document, f"{title} note", book_url, note, structure=structure))
            for facsimile in book.get("facsimiles", []):
                text = "\n".join([*facsimile["explanations"], facsimile.get("note", "")])
                url = f'{volume_url}/{facsimile["lds_slug"]}?lang=eng'
                structure.start(facsimile["title"], "section", "scripture:facsimile")
                chunks.extend(_prose_passages(document, facsimile["title"], url, text, structure=structure))
            yield document, chunks

    for number in (1, 2):
        path = sources / f"official-declaration-{number}.txt"
        if path.is_file():
            title = f"Official Declaration {number}"
            url = f"{_SCRIPTURES}/dc-testament/od/{number}?lang=eng"
            document = _document(title, "doctrine-and-covenants", "scripture", url, url)
            structure = Structure(document, revision(path))
            structure.start(title, "section", "scripture:declaration")
            yield document, list(_prose_passages(document, title, url, path.read_text(encoding="utf-8-sig"),
                                                structure=structure))


def title_page_text(page: dict) -> str:
    lines = []
    for key in ("title", "subtitle", "text", "translated_by"):
        value = page.get(key)
        if isinstance(value, list):
            lines.extend(value)
        elif value:
            lines.append(value)
    return "\n".join(lines)


def _talmage_corpus(path: Path):
    soup = BeautifulSoup(path.read_bytes(), "lxml")
    for pagination in soup.select(".pagenum"):
        pagination.decompose()
    document = _document("Jesus the Christ", "jesus-the-christ", "book", _TALMAGE_SOURCE, _TALMAGE_TEXT)
    chunks = []
    structure = Structure(document, revision(path))
    chapter_numbers = []
    for heading in soup.find_all("h2"):
        label = heading.get_text(" ", strip=True)
        match = re.fullmatch(r"CHAPTER (\d+)\.?", label)
        if not match and label not in ("PREFACE.", "PREFACE TO THE SIXTH EDITION.", "INDEX"):
            continue
        number = int(match.group(1)) if match else None
        if number is not None:
            chapter_numbers.append(number)
        reference = f"Jesus the Christ, chapter {number}" if number is not None else f"Jesus the Christ, {label.rstrip('.').title()}"
        anchor = heading.find("a", attrs={"id": True}) or heading.find("a", attrs={"name": True})
        anchor_id = anchor.get("id", anchor.get("name")) if anchor else None
        url = f"{_TALMAGE_TEXT}#{anchor_id}" if anchor_id else _TALMAGE_TEXT
        blocks = []
        for sibling in heading.find_next_siblings():
            if sibling.name == "h2" or (sibling.get("id") or "").startswith("pg-"):
                break
            blocks.append(sibling.get_text(" ", strip=True))
        structure.start(label, "chapter" if number is not None else "section", "html:h2")
        chunks.extend(_prose_passages(document, reference, url, "\n\n".join(blocks), chapter=number,
                                      structure=structure))
    if chapter_numbers != list(range(1, 43)):
        raise ValueError("Expected all 42 chapters of Jesus the Christ in Gutenberg order")
    return document, chunks


def _heading_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.casefold()).strip().removesuffix(" etc")


def _discourse_index(path: Path, volume_url: str) -> list[tuple[str, str, dict]]:
    soup = BeautifulSoup(path.read_bytes(), "html.parser")
    volume_path = urlsplit(volume_url).path + "/"
    entries = []
    for item in soup.select(".mw-parser-output li"):
        link = item.find("a", href=True)
        if not link:
            continue
        url = urljoin(volume_url, link["href"])
        address = urlsplit(url)
        if address.hostname != "en.wikisource.org" or not unquote(address.path).startswith(volume_path):
            continue
        label = item.get_text(" ", strip=True)
        metadata = {"url": url}
        if pages := re.search(r"\((\d+)(?:\s*[-–]\s*(\d+))?\)\s*$", label):
            metadata.update(page_start=int(pages[1]), page_end=int(pages[2] or pages[1]))
        entries.append((_heading_key(link.get_text(" ", strip=True)), _heading_key(label), metadata))
    if not entries:
        raise ValueError(f"No discourse links found in {path}")
    return entries


def _discourse_metadata(index: list[tuple[str, str, dict]], title: str, speaker: str) -> dict:
    key = _heading_key(title)
    matches = [entry for entry in index if entry[0] == key]
    if not matches:
        matches = [entry for entry in index if entry[0].startswith(key + " ") or key.startswith(entry[0] + " ")]
    if speaker:
        matches = [entry for entry in matches if _heading_key(speaker) in entry[1]]
    return matches[0][2] if len(matches) == 1 else {}


def _discourse_volumes(directory: Path):
    for volume in range(1, 27):
        volume_url = f"{_DISCOURSES_WIKI}/Volume_{volume}"
        title = f"Journal of Discourses, Volume {volume}"
        document = _document(title, "journal-of-discourses", "book", volume_url,
                             _DISCOURSES_EPUB.format(volume=volume))
        document["volume"] = volume
        index = _discourse_index(directory / f"volume-{volume:02}-index.html", volume_url)
        chunks = []
        epub = directory / f"volume-{volume:02}.epub"
        structure = Structure(document, revision(epub))
        with ZipFile(epub) as archive:
            container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
            package_path = PurePosixPath(container.find(".//{*}rootfile").attrib["full-path"])
            package = ElementTree.fromstring(archive.read(package_path.as_posix()))
            files = {item.attrib["id"]: item.attrib["href"]
                     for item in package.findall(".//{*}manifest/{*}item")}
            reading_order = [files[item.attrib["idref"]] for item in package.findall(".//{*}spine/{*}itemref")]
            entries = [PurePosixPath(unquote(href)) for href in reading_order
                       if PurePosixPath(href).name not in {"title.html", "copyright.html", "toc.html"}]
            for number, href in enumerate(entries, 1):
                soup = BeautifulSoup(archive.read((package_path.parent / href).as_posix()), "html.parser")
                heading = soup.h1.get_text(" ", strip=True)
                speaker = soup.h2.get_text(" ", strip=True) if soup.h2 else ""
                text = "\n\n".join(block.get_text(" ", strip=True) for block in soup.select("div.intro, p"))
                if not text.strip():
                    raise ValueError(f"Empty discourse in volume {volume}: {href}")
                citation = _discourse_metadata(index, heading, speaker)
                url = citation.get("url", volume_url)
                reference = f"{title}, {number}. {heading}"
                structure.start(heading, "speech", "epub:spine-h1")
                for chunk in _prose_passages(document, reference, url, text, structure=structure):
                    chunk.update(citation, volume=volume, discourse=number, speaker=speaker)
                    chunks.append(chunk)
        if not chunks:
            raise ValueError(f"Journal of Discourses volume {volume} has no text")
        yield document, chunks


def _teachings_corpus(directory: Path):
    document = _document("Teachings of the Prophet Joseph Smith", "teachings-of-the-prophet-joseph-smith",
                         "book", _TEACHINGS_SCAN, _TEACHINGS_OCR)
    document.update(edition="1940 second edition", compiler="Joseph Fielding Smith")
    scan = ElementTree.parse(directory / "scandata.xml")
    labels = {int(page.attrib["leafNum"]): page.findtext("pageNumber") for page in scan.findall(".//page")}
    pages = {}
    for page in ElementTree.parse(directory / "ocr.xml").findall(".//OBJECT"):
        leaf = int(page.attrib["usemap"].rsplit("_", 1)[1].removesuffix(".djvu"))
        label = labels.get(leaf)
        if leaf == 7 and label is None:
            label = "3"  # The scan does not label the first page of the introduction.
        if not label or not label.isdecimal() or not (3 <= int(label) <= 395):
            continue
        number = int(label)
        if number in pages:
            raise ValueError(f"Duplicate Teachings page {number}")
        lines = [" ".join(word.text or "" for word in line.findall("WORD")) for line in page.findall(".//LINE")]
        if lines and re.fullmatch(r"(?:\d+\s+)?TEACHINGS OF THE PROPHET JOSEPH SMITH(?:\s+\S+)?", lines[0]):
            lines.pop(0)
        pages[number] = "\n".join(lines)
    expected = set(range(3, 396))
    if set(pages) != expected:
        raise ValueError(f"Teachings scan is missing pages {sorted(expected - pages.keys())}")

    chunks = []
    structure = Structure(document, revision(directory / "ocr.xml"))
    for number, text in sorted(pages.items()):
        if number == 6:  # The digitization notice occupies a blank in the printed edition.
            continue
        reference = f"Teachings of the Prophet Joseph Smith, p. {number}"
        url = _TEACHINGS_SCAN + ("/page/n6/mode/1up" if number == 3 else f"/page/{number}/mode/1up")
        for chunk in structured_prose(structure, reference, url, text):
            chunk.update(page_start=number, page_end=number)
            chunks.append(chunk)
    return document, chunks


def _publisher_blocks(bodies, titles):
    """Keep nested headings inside the publisher's top-level URI boundary."""
    def parts(element):
        if element.tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and element not in titles:
            label = " ".join(element.text_content().split())
            if label:
                yield (label, heading_kind(label), "html:" + element.tag, int(element.tag[1]) + 1)
                yield " " + label + " "
            return
        if element.text:
            yield element.text
        for child in element:
            if isinstance(child.tag, str):
                yield from parts(child)
            if child.tail:
                yield child.tail

    heading, text = None, []
    for body in bodies:
        for marker in body.xpath(".//sup[@class='marker']"):
            marker.drop_tree()
        for element in body.iterdescendants():
            if element.tag in _HTML_BLOCKS:
                element.tail = " " + (element.tail or "")
        for part in parts(body):
            if isinstance(part, tuple):
                yield heading, "".join(text)
                heading, text = part, []
            else:
                text.append(part)
        text.append(" ")
    yield heading, "".join(text)


def _publisher_html_corpus(path: Path, collection: str, kind: str, work_path: str):
    with ZipFile(path) as archive:
        members = [name for name in archive.namelist()
                   if name.endswith(".html") and not name.startswith("__MACOSX/")]
        if len(members) != 1:
            raise ValueError(f"Expected one publisher HTML document in {path}")
        raw = archive.read(members[0])
        root = html.fromstring(raw, parser=html.HTMLParser(encoding="utf-8"))
    title = " ".join(root.findtext("head/title", "").split())
    if not title:
        raise ValueError(f"Missing publication title in {path}")
    work_url = f"{_CHURCH_STUDY}{work_path}?lang=eng"
    document = _document(title, collection, kind, work_url, work_url)
    chunks = []
    structure = Structure(document, sha256(raw).hexdigest())
    for section in root.xpath("/html/body/*[div[@class='body-block']]"):
        uri = section.get("data-uri") or section.get("newuri") or section.get("id", "")
        if not uri.startswith(work_path + "/"):
            raise ValueError(f"Unexpected section URI {uri!r} in {path}")
        headings = section.xpath("./header/*[self::h1 or self::h2 or self::h3 or @class='title' or @class='subtitle']")
        if not headings:
            headings = section.xpath("(.//header/*[self::h1 or self::h2 or self::h3 or @class='title'])[1]")
        label = ", ".join(" ".join(heading.text_content().split()) for heading in headings)
        reference = f"{title}, {label}" if label and label != title else title
        url = f"{_CHURCH_STUDY}{uri}?lang=eng"
        structure.start(label or uri, heading_kind(label), "publisher:uri")
        bodies = section.xpath("./div[@class='body-block']")
        for index, (heading, text) in enumerate(_publisher_blocks(bodies, headings)):
            if heading:
                structure.start(*heading)
            key = f"{uri}#heading-{index}" if index else uri
            chunks.extend(_prose_passages(document, reference, url, text, identity=key, structure=structure))
    if not chunks:
        raise ValueError(f"No publisher text found in {path}")
    return document, chunks


def corpus_groups(sources: Path, output_dir: Path | None = None):
    """Replay only deterministic parsing for legacy snapshots when no output directory is supplied."""
    groups = [*_scripture_corpus(sources), _talmage_corpus(sources / "jesus-the-christ.html")]
    if (discourses := sources / "journal-of-discourses").is_dir():
        groups.extend(_discourse_volumes(discourses))
    if (teachings := sources / "teachings-of-the-prophet-joseph-smith").is_dir():
        document, passages = _teachings_corpus(teachings)
        groups.append((document, recover_sections(passages, output_dir) if output_dir else passages))
    for relative, collection, kind, work_path in _PUBLISHER_HTML:
        path = sources / "additional-church" / relative
        if path.is_file():
            groups.append(_publisher_html_corpus(path, collection, kind, work_path))
    return groups


def build_corpus(sources: Path, output_dir: Path) -> tuple[int, int]:
    groups = corpus_groups(sources, output_dir)
    documents = [document for document, _ in groups]
    chunks = [chunk for _, passages in groups for chunk in passages]
    if len({row["id"] for row in documents}) != len(documents) or len({row["id"] for row in chunks}) != len(chunks):
        raise ValueError("Duplicate document or passage IDs in the retrieval corpus")
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "corpus.json"
    cypher_path = output_dir / "neo4j-corpus.cypher"
    with json_path.with_suffix(".json.tmp").open("w", encoding="utf-8") as file:
        json.dump({"documents": documents, "chunks": chunks}, file, ensure_ascii=False)
        file.write("\n")
    with cypher_path.with_suffix(".cypher.tmp").open("w", encoding="utf-8") as file:
        write_corpus_nodes(file, documents, chunks)
    json_path.with_suffix(".json.tmp").replace(json_path)
    cypher_path.with_suffix(".cypher.tmp").replace(cypher_path)
    return len(documents), len(chunks)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=Path("data/retrieval/sources"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/retrieval"))
    args = parser.parse_args(argv)
    try:
        documents, chunks = build_corpus(args.sources, args.output_dir)
    except (OSError, ValueError, KeyError, TypeError, BadZipFile) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Prepared {documents:,} documents and {chunks:,} retrieval chunks in {args.output_dir}")


if __name__ == "__main__":
    main()
