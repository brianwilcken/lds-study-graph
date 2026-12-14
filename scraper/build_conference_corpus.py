"""Prepare historical conference report passages from the completed Docling queue."""

from __future__ import annotations

import argparse
from calendar import month_name
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from scraper.build_corpus import _document, structured_prose
from scraper.section_recovery import recover_sections
from scraper.sections import Structure, layout_headings
from scraper.conference_vision_queue import DEFAULT_DB, connect, queue_recipe
from scraper.transcribe_conference_reports import REPORTS


COLLECTION = "historical-conference-reports"
DEFAULT_OUTPUT = Path("data/retrieval/historical-conference-reports.json")


def build(database: Path, manifest: Path, output: Path) -> tuple[int, int, int, int]:
    from docling_core.types.doc import DocItemLabel, DoclingDocument
    from pypdfium2 import PdfDocument

    scans = json.loads(manifest.read_text(encoding="utf-8"))
    scans = {identifier: entry for identifier, entry in scans.items() if entry["status"] == "saved"}
    if not scans:
        raise ValueError("The scan manifest contains no saved reports")
    labels = set(DocItemLabel) - {DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER}
    documents = {}
    structures = {}
    by_report = defaultdict(list)
    seen_pages = defaultdict(set)
    text_pages = 0

    with closing(connect(database)) as db:
        recipe = queue_recipe(db)
        rows = db.execute("""SELECT spec, state, result FROM jobs
            ORDER BY json_extract(spec, '$.conference') DESC,
                     json_extract(spec, '$.report'), json_extract(spec, '$.first')""")
        for row in rows:
            spec = json.loads(row["spec"])
            report = spec["report"]
            entry = scans[report]
            if row["state"] != "done" or any((
                spec["sha1"] != entry["sha1"], spec["conference"] != entry["conference"],
                spec["scan_url"] != entry["archive_pdf_url"], spec["catalog_url"] != entry["catalog_url"],
            )):
                raise ValueError(f"Unfinished or mismatched transcription for {report} pages {spec['first']}–{spec['last']}")
            transcription = DoclingDocument.model_validate(json.loads(row["result"])["document"])
            pages = set(range(spec["first"], spec["last"] + 1))
            if set(transcription.pages) != pages or seen_pages[report].intersection(pages):
                raise ValueError(f"Missing or duplicate transcription pages for {report}")
            seen_pages[report].update(pages)

            if report not in documents:
                year, month = spec["conference"].split("/")
                title = f"General Conference Report, {month_name[int(month)]} {year}"
                document = _document(title, COLLECTION, "book", spec["catalog_url"], spec["scan_url"])
                document.update(conference=spec["conference"], scan_sha1=spec["sha1"], transcription=recipe)
                documents[report] = document
                structures[report] = Structure(document, spec["sha1"])
            document = documents[report]
            for page in sorted(pages):
                text = transcription.export_to_text(page_no=page, labels=labels)
                if not text.strip():
                    continue
                text_pages += 1
                reference = f"{document['title']}, PDF page {page}"
                url = f"{spec['scan_url']}#page={page}"
                for passage in structured_prose(structures[report], reference, url, text,
                                                identity=f"pdf-page-{page}", chunk_chars=4800,
                                                headings=layout_headings(transcription, page)):
                    passage.update(conference=spec["conference"], page_start=page, page_end=page)
                    by_report[report].append(passage)

    for report, entry in scans.items():
        with PdfDocument(manifest.parent / entry["pdf"]) as pdf:
            if seen_pages[report] != set(range(1, len(pdf) + 1)):
                raise ValueError(f"The queue does not cover the entire scan for {report}")
    chunks = [row for rows in by_report.values() for row in recover_sections(rows, output.parent)]
    if not chunks or len({item["id"] for item in chunks}) != len(chunks):
        raise ValueError("The historical corpus is empty or contains duplicate passage IDs")

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump({"documents": list(documents.values()), "chunks": chunks}, file, ensure_ascii=False)
        file.write("\n")
    temporary.replace(output)
    return len(documents), sum(map(len, seen_pages.values())), text_pages, len(chunks)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--manifest", type=Path, default=REPORTS / "scan-downloads.json")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    try:
        documents, pages, text_pages, chunks = build(args.db, args.manifest, args.output)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Prepared {documents:,} reports, {pages:,} checked PDF pages, "
          f"{text_pages:,} pages with body text and {chunks:,} passages in {args.output}")


if __name__ == "__main__":
    main()
