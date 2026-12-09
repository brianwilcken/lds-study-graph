"""Prepare scripture and book passages for retrieval and import into Neo4j."""

from __future__ import annotations

import argparse
import json
import re
import textwrap
import uuid
from pathlib import Path

from bs4 import BeautifulSoup

from scraper.export_neo4j import write_batches


_VOLUMES = (
    "old-testament", "new-testament", "book-of-mormon",
    "doctrine-and-covenants", "pearl-of-great-price",
)
_SCRIPTURES = "https://www.churchofjesuschrist.org/study/scriptures"
_SCRIPTURE_REVISION = "3bda76e40add4582165340ea6b1198dc6ad26ae1"
_SCRIPTURE_SOURCE = f"https://github.com/bcbooks/scriptures-json/blob/{_SCRIPTURE_REVISION}"
_TALMAGE_SOURCE = "https://www.gutenberg.org/ebooks/22542"
_TALMAGE_TEXT = "https://mirror.csclub.uwaterloo.ca/gutenberg/2/2/5/4/22542/22542-h/22542-h.htm"
_CHUNK_CHARS = 1400
_CORPUS_SCHEMA = """\
CREATE CONSTRAINT corpus_document_id IF NOT EXISTS
FOR (document:CorpusDocument) REQUIRE document.id IS UNIQUE;

CREATE CONSTRAINT corpus_chunk_id IF NOT EXISTS
FOR (chunk:CorpusChunk) REQUIRE chunk.id IS UNIQUE;

"""
_DOCUMENTS = """\
MERGE (document:CorpusDocument {id: row.id})
SET document += row"""
_CHUNKS = """\
MATCH (document:CorpusDocument {id: row.document_id})
MERGE (chunk:CorpusChunk {id: row.id})
SET chunk += row
MERGE (document)-[:HAS_CHUNK]->(chunk)"""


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
    verse_start: int | None = None, verse_end: int | None = None,
) -> dict:
    return {
        "id": _id(f'{document["id"]}:{reference}:{part}'),
        "document_id": document["id"], "collection": document["collection"],
        "kind": document["kind"], "reference": reference,
        "url": url, "text": text, "part": part, "chapter": chapter,
        "verse_start": verse_start, "verse_end": verse_end,
    }


def _prose_passages(document: dict, reference: str, url: str, text: str, *, chapter=None):
    for part, excerpt in enumerate(textwrap.wrap(" ".join(text.split()), _CHUNK_CHARS), 1):
        yield _passage(document, reference, url, excerpt, part=part, chapter=chapter)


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
        with (sources / filename).open(encoding="utf-8") as file:
            data = json.load(file)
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
            yield document, [
                chunk for reference, text, slug in extras
                for chunk in _prose_passages(document, reference, f"{volume_url}/{slug}?lang=eng", text)
            ]

        for book in data.get("books", [data]):
            book_url = f'{volume_url}/{book["lds_slug"]}' if book is not data else volume_url
            title = book.get("book") or data["title"]
            document = _document(title, volume, "scripture", book_url, source_url)
            chunks = []
            if heading := book.get("heading"):
                chunks.extend(_prose_passages(document, f"{title} heading", book_url, heading))
            for chapter in book.get("chapters") or book["sections"]:
                number = chapter.get("chapter") or chapter["section"]
                reference = chapter["reference"]
                url = f"{book_url}/{number}?lang=eng"
                if heading := chapter.get("heading"):
                    chunks.extend(_prose_passages(document, f"{reference} heading", url, heading, chapter=number))
                for group in _verse_groups(chapter["verses"]):
                    first, last = group[0][0], group[-1][0]
                    verse_range = str(first) if first == last else f"{first}–{last}"
                    chunks.append(_passage(
                        document, f"{reference}:{verse_range}", f"{url}#p{first}",
                        "\n".join(line for _, line in group),
                        chapter=number, verse_start=first, verse_end=last,
                    ))
                if supplement := chapter.get("signature") or chapter.get("note"):
                    chunks.extend(_prose_passages(document, f"{reference} note", url, supplement, chapter=number))
            if note := book.get("note"):
                chunks.extend(_prose_passages(document, f"{title} note", book_url, note))
            for facsimile in book.get("facsimiles", []):
                text = "\n".join([*facsimile["explanations"], facsimile.get("note", "")])
                url = f'{volume_url}/{facsimile["lds_slug"]}?lang=eng'
                chunks.extend(_prose_passages(document, facsimile["title"], url, text))
            yield document, chunks

    for number in (1, 2):
        path = sources / f"official-declaration-{number}.txt"
        if path.is_file():
            title = f"Official Declaration {number}"
            url = f"{_SCRIPTURES}/dc-testament/od/{number}?lang=eng"
            document = _document(title, "doctrine-and-covenants", "scripture", url, url)
            yield document, list(_prose_passages(document, title, url, path.read_text(encoding="utf-8-sig")))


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
        chunks.extend(_prose_passages(document, reference, url, "\n\n".join(blocks), chapter=number))
    if chapter_numbers != list(range(1, 43)):
        raise ValueError("Expected all 42 chapters of Jesus the Christ in Gutenberg order")
    return document, chunks


def build_corpus(sources: Path, output_dir: Path) -> tuple[int, int]:
    groups = [*_scripture_corpus(sources), _talmage_corpus(sources / "jesus-the-christ.html")]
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
        file.write(_CORPUS_SCHEMA)
        write_batches(file, _DOCUMENTS, documents, batch_size=200)
        write_batches(file, _CHUNKS, chunks, batch_size=100)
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
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Prepared {documents:,} documents and {chunks:,} retrieval chunks in {args.output_dir}")


if __name__ == "__main__":
    main()
