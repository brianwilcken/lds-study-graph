"""Prepare and queue the available McConkie book and BYU speech passages."""

from __future__ import annotations

import argparse
from bisect import bisect_right
from contextlib import closing
from hashlib import file_digest
import json
from pathlib import Path
import re

from scraper.build_corpus import _CHUNK_CHARS, _document, _prose_passages
from scraper.corpus_queue import DEFAULT_QUEUE, enqueue
from scraper.sections import Structure, revision

DEFAULT_MANIFEST = Path("data/retrieval/sources/bruce-r-mcconkie/manifest.json")


def _verified_path(root: Path, asset: dict) -> Path:
    path = root / asset["file"]
    with path.open("rb") as file:
        if file_digest(file, "sha256").hexdigest() != asset["sha256"]:
            raise ValueError(f"File checksum changed: {path}")
    return path


def _book_entries(pdf: Path):
    from pypdfium2 import PdfDocument

    heading = ""
    body = []
    with closing(PdfDocument(pdf)) as document:
        for number in range(1, len(document) + 1):
            with closing(document[number - 1]) as page, closing(page.get_textpage()) as text:
                lines = [line.strip() for line in text.get_text_bounded().splitlines() if line.strip()]
            if lines and lines[0].isdecimal():
                lines = lines[1:]
            if lines and lines[-1].isdecimal():
                lines = lines[:-1]
            index = 0
            while index < len(lines):
                line = lines[index]
                # In this PDF the entry title is repeated in parentheses on the next line.
                is_heading = index + 1 < len(lines) and lines[index + 1].startswith("(") and \
                    lines[index + 1].endswith(")") and lines[index + 1][1:-1].strip().casefold() == line.casefold()
                if is_heading:
                    if heading and body:
                        yield heading, body
                    heading = line if heading or line == "Aaron" else ""
                    body = []
                    index += 2
                    continue
                if heading and not re.fullmatch(r"\([A-Z]\s*\)", line):
                    body.append((number, " ".join(line.split())))
                index += 1
    if heading and body:
        yield heading, body


def book_corpus(root: Path, book: dict) -> dict:
    pdf = _verified_path(root, book)
    doc = _document("Mormon Doctrine (1966)", "mormon-doctrine-1966", "commentary",
                    book["catalog_url"], book["url"])
    doc.update(author=book["author"], edition=book["edition"], date=str(book["year"]))
    structure = Structure(doc, book["sha256"])
    chapters = list(_book_entries(pdf))
    if not chapters or chapters[0][0] != "Aaron" or chapters[-1][0] != "Zoramites":
        raise ValueError("The PDF did not yield the expected first and last entries")

    passages = []
    for entry_number, (heading, body) in enumerate(chapters, 1):
        # Map the normalized text back to the original PDF page for each passage.
        starts = []
        offset = 0
        for _, line in body:
            starts.append(offset)
            offset += len(line) + 1
        text = " ".join(line for _, line in body)
        reference = f"Mormon Doctrine (1966), {heading}"
        previous_end = 0
        structure.start(heading, "entry", "pdf:repeated-entry-title")
        for chunk in _prose_passages(doc, reference, book["url"], text, identity=f"entry-{entry_number}",
                                      structure=structure):
            begin = text.index(chunk["text"], previous_end)
            previous_end = begin + len(chunk["text"])
            first = body[bisect_right(starts, begin) - 1][0]
            last = body[bisect_right(starts, previous_end - 1) - 1][0]
            chunk.update(url=f"{book['url']}#page={first}", page_start=first, page_end=last)
            passages.append(chunk)
    return {"documents": [doc], "chunks": passages}


def _speech_document(speech: dict, source_url: str) -> dict:
    doc = _document(speech["title"], "byu-speeches-mcconkie", "speech", speech["url"], source_url)
    doc.update(author=speech["author"], date=speech["date"])
    return doc


def byu_corpus(root: Path, speeches: list[dict]) -> dict:
    docs = []
    chunks = []
    for speech in speeches:
        if "transcript" not in speech:
            continue
        text = _verified_path(root, speech["transcript"]).read_text(encoding="utf-8")
        doc = _speech_document(speech, speech["url"])
        docs.append(doc)
        structure = Structure(doc, speech["transcript"]["sha256"])
        structure.start(doc["title"], "speech", "speech:transcript")
        for chunk in _prose_passages(doc, doc["title"], doc["url"], text, structure=structure):
            chunk["speaker"] = doc["author"]
            chunks.append(chunk)
    return {"documents": docs, "chunks": chunks}


def _timed_groups(texts: list[dict]):
    group = []
    length = 0
    for item in texts:
        text = " ".join(item["text"].split())
        if not text:
            continue
        span = next(source for source in item["source"] if source["kind"] == "track")
        if group and length + 1 + len(text) > _CHUNK_CHARS:
            yield group
            group = []
            length = 0
        group.append((text, span["start_time"], span["end_time"]))
        length += len(text) + bool(length)
    if group:
        yield group


def speech_corpus(artifacts: Path) -> dict:
    source = json.loads((artifacts / "source.json").read_text(encoding="utf-8"))
    transcription = json.loads((artifacts / "document.json").read_text(encoding="utf-8"))
    doc = _speech_document(source, source["audio"]["url"])
    structure = Structure(doc, source["audio"].get("sha256") or revision(artifacts / "document.json"))
    structure.start(doc["title"], "speech", "speech:recording")
    passages = []
    for number, group in enumerate(_timed_groups(transcription["texts"]), 1):
        start, end = min(item[1] for item in group), max(item[2] for item in group)
        minute, second = divmod(int(start), 60)
        reference = f"{doc['title']} at {minute}:{second:02}"
        for chunk in _prose_passages(doc, reference, doc["url"], " ".join(item[0] for item in group),
                                      identity=f"timed-group-{number}", structure=structure):
            chunk.update(speaker=doc["author"], time_start=start, time_end=end,
                         audio_url=f"{doc['source_url']}#t={start:.3f},{end:.3f}")
            passages.append(chunk)
    return {"documents": [doc], "chunks": passages}


def prepared_corpora(manifest: Path):
    root = manifest.parent
    contents = json.loads(manifest.read_text(encoding="utf-8"))
    speeches = contents["byu_speeches"]["speeches"]
    corpora = [byu_corpus(root, speeches)]
    available = 0
    for speech in speeches:
        if "audio" not in speech:
            continue
        artifacts = root / "byu-speeches" / "asr" / Path(speech["audio"]["file"]).stem
        if not (artifacts / "source.json").is_file():
            continue
        provenance = json.loads((artifacts / "source.json").read_text(encoding="utf-8"))
        if provenance["url"] != speech["url"] or provenance["audio"] != speech["audio"]:
            raise ValueError(f"Transcription provenance does not match the source manifest: {artifacts}")
        corpora.append(speech_corpus(artifacts))
        available += 1
    corpora.append(book_corpus(root, contents["book"]))
    return corpora, sum("audio" in speech for speech in speeches) - available


def sync(manifest: Path, queue: Path) -> None:
    corpora, remaining = prepared_corpora(manifest)
    for corpus in corpora:
        job, added = enqueue(queue, corpus)
        print(f"{'Queued' if added else 'Already queued'} {job.name[:12]}  "
              f"{len(corpus['documents'])} documents  {len(corpus['chunks']):,} passages")
    print(f"{remaining} recordings awaiting full transcripts.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    args = parser.parse_args()
    try:
        sync(args.manifest, args.queue)
    except (OSError, KeyError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
