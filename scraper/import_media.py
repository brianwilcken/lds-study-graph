"""Convert archived uploads into passages with page or time citations."""

from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import wave

from bs4 import BeautifulSoup, NavigableString, Tag

from scraper.build_corpus import _CHUNK_CHARS, _HTML_BLOCKS, _document, _prose_passages, _wrapped_lines, structured_prose
from scraper.conference_vision_queue import RECIPE
from scraper.import_store import MAX_TITLE, save_json
from scraper.sections import Structure, heading_kind, layout_headings
from scraper.transcribe_conference_reports import make_converter
from scraper.transcribe_speeches import converter_for

COLLECTION = "imported"
_HTML_HEADINGS = frozenset(f"h{level}" for level in range(1, 7))
_HTML_TEXT_BLOCKS = _HTML_BLOCKS | {"article", "hr", "ol", "pre", "table", "ul"}


def _read_text(path: Path, encoding: str | None = None) -> str:
    with path.open("rb") as file:
        prefix = file.read(2)
    if prefix in (b"\xff\xfe", b"\xfe\xff"):
        encoding = "utf-16"
    elif not encoding or encoding.lower() == "utf-8":
        encoding = "utf-8-sig"
    return path.read_text(encoding=encoding)


def _html_parts(node: Tag):
    if node.name in _HTML_HEADINGS:
        yield int(node.name[1]), " ".join(node.get_text().split())
        return
    block = node.name in _HTML_TEXT_BLOCKS
    if block:
        yield False, "\n"
    for child in node.children:
        if isinstance(child, Tag):
            yield from _html_parts(child)
        elif type(child) is NavigableString:
            yield False, re.sub(r"\s+", " ", str(child))
    if block:
        yield False, "\n"


def _html_passages(path: Path, document: dict, *, encoding: str | None = None):
    soup = BeautifulSoup(path.read_bytes(), "lxml", from_encoding=encoding)
    if soup.title:
        title = " ".join(soup.title.get_text().split())
        if title and all(ord(char) >= 32 for char in title):
            document["original_title"] = title
            if document["collection"] == "personal" and document["source_url"] != document["url"]:
                document["title"] = title[:MAX_TITLE].strip()
    structure = Structure(document, document["source_revision"])
    canonical = soup.select_one('head link[rel~="canonical"][href]')
    if canonical and document["collection"] != "personal" and document["source_url"] == document["url"]:
        url = canonical["href"].strip()
        try:
            parsed = urlsplit(url)
        except ValueError:
            parsed = None
        if parsed and parsed.scheme in {"https", "http"} and parsed.hostname and "@" not in parsed.netloc:
            document["source_url"] = url
    # In an HTML fragment with no explicit body, lxml can place main
    # inside head after a title. Preserve that content before removing head.
    if soup.head and not soup.body:
        for region in soup.head.find_all(["main", "article"], recursive=False):
            soup.head.insert_before(region.extract())
    for tag in soup.select('head, script, style, template, noscript, iframe, object, embed, svg, canvas, '
                           'nav, aside, footer, form, button, [role="navigation"], [role="banner"], '
                           '[role="contentinfo"], [hidden], [aria-hidden="true"]'):
        if tag.parent is not None:
            tag.decompose()
    articles = soup.find_all("article", limit=2)
    body = soup.select_one('main, [role="main"]') or (articles[0] if len(articles) == 1 else soup.body) or soup

    def section(number: int, heading: str, parts: list[str]):
        body_text = "".join(parts).strip()
        if body_text:
            title = document["title"]
            reference = f"{title}, section {heading}" if heading else title
            if not heading:
                yield from _wrapped_lines(structure, reference, document["url"], body_text.splitlines(),
                                          1, f"html-section-{number}")
                return
            text = f"{heading} {body_text}"
            yield from _prose_passages(document, reference, document["url"], text,
                                       identity=f"html-section-{number}", structure=structure)

    number, heading, parts = 1, "", []
    for level, value in _html_parts(body):
        if level and value:
            yield from section(number, heading, parts)
            structure.start(value, heading_kind(value), f"html:h{level}", level)
            number, heading, parts = number + 1, value, []
        elif not level:
            parts.append(value)
    yield from section(number, heading, parts)


def inspect_original(path: Path, kind: str, directory: Path, *, encoding: str | None = None) -> str:
    if kind == "pdf":
        from pypdfium2 import PdfDocument
        from pypdfium2.raw import FPDF_PAGEOBJ_IMAGE

        pages = {}
        needs_vision = []
        outlines = {}
        with closing(PdfDocument(path)) as pdf:
            for bookmark in pdf.get_toc():
                destination = bookmark.get_dest()
                if destination and (index := destination.get_index()) is not None and index >= 0:
                    label = " ".join(bookmark.get_title().split())
                    outlines.setdefault(str(index + 1), {})[label] = (bookmark.level + 1, "pdf:outline")
            for number in range(1, len(pdf) + 1):
                with closing(pdf[number - 1]) as page, closing(page.get_textpage()) as textpage:
                    text = textpage.get_text_bounded().strip()
                    words = re.findall(r"[^\W\d_]+", text)
                    image = bool(next(page.get_objects(filter=[FPDF_PAGEOBJ_IMAGE]), None))
                    if not words or (image and len(words) < 12):
                        needs_vision.append(number)
                    pages[str(number)] = text
        if not pages:
            raise ValueError("PDF has no pages")
        save_json(directory / "pages.json", {"native": pages, "vision": needs_vision, "outlines": outlines})
        return "vision" if needs_vision else "pdf"
    if kind == "text":
        _read_text(path, encoding)
        return "text"
    if kind == "html":
        return "html"
    if kind == "audio":
        return "speech"
    raise ValueError("File type is unsupported. The original is in the unsupported archive.")


def _ocr_pages(path: Path, directory: Path, pages: list[int], endpoint: str, report) -> dict:
    from docling.datamodel.base_models import ConversionStatus
    from docling_core.types.doc import DocItemLabel

    converter = make_converter(RECIPE["preset"], "cpu", 2, revision=RECIPE["revision"],
                               vllm_url=endpoint, vllm_concurrency=1)
    labels = set(DocItemLabel) - {DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER}
    output = {}
    for index, page_number in enumerate(pages, 1):
        checkpoint = directory / "vision" / f"{page_number:06}.json"
        if not checkpoint.is_file():
            result = converter.convert(path, page_range=(page_number, page_number), raises_on_error=False)
            if result.status != ConversionStatus.SUCCESS or page_number not in result.document.pages:
                detail = " ".join(item.error_message for item in result.errors)
                raise RuntimeError(f"Vision failed for page {page_number}. {detail}")
            save_json(checkpoint, {"text": result.document.export_to_text(page_no=page_number, labels=labels),
                                   "headings": layout_headings(result.document, page_number)})
        output[str(page_number)] = json.loads(checkpoint.read_text(encoding="utf-8"))
        report(f"{index}/{len(pages)} vision pages")
    return output


def _ffmpeg() -> str:
    if executable := os.getenv("LDS_IMPORT_FFMPEG"):
        return executable
    from imageio_ffmpeg import get_ffmpeg_exe
    return get_ffmpeg_exe()


def _speech_segments(path: Path, directory: Path, endpoint: str, report):
    from docling.datamodel.base_models import ConversionStatus

    converter = converter_for(endpoint, timeout=1800)
    with TemporaryDirectory(dir=directory) as staging:
        # Keep even long uncompressed recordings within the server's multipart limits.
        subprocess.run([_ffmpeg(), "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0",
                        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                        "-f", "segment", "-segment_time", "480", str(Path(staging) / "%06d.wav")],
                       check=True, stdin=subprocess.DEVNULL, capture_output=True)
        clips = sorted(Path(staging).glob("*.wav"))
        origin = 0.0
        for index, clip in enumerate(clips, 1):
            checkpoint = directory / "speech" / f"{clip.stem}.json"
            with wave.open(str(clip), "rb") as pcm:
                duration = pcm.getnframes() / pcm.getframerate()
            if not checkpoint.is_file():
                result = converter.convert(clip, raises_on_error=False)
                if result.status not in (ConversionStatus.SUCCESS, ConversionStatus.PARTIAL_SUCCESS):
                    detail = " ".join(item.error_message for item in result.errors)
                    raise RuntimeError(f"Speech failed for audio segment {index}. {detail}")
                save_json(checkpoint, {"texts": result.document.export_to_dict()["texts"]})
            for item in json.loads(checkpoint.read_text(encoding="utf-8"))["texts"]:
                span = next((source for source in item.get("source") or () if source["kind"] == "track"), None)
                if span:
                    start = min(duration, max(0, span["start_time"]))
                    end = min(duration, max(0, span["end_time"]))
                    if end > start:
                        yield item["text"], start + origin, end + origin
            origin += duration
            report(f"{index}/{len(clips)} audio segments")


def _timed_passages(document: dict, segments):
    structure = Structure(document, document["source_revision"])
    group = []
    length = 0

    def create(number: int, group: list):
        start, end = group[0][1], max(item[2] for item in group)
        minutes, seconds = divmod(int(start), 60)
        reference = f"{document['title']} at {minutes}:{seconds:02}"
        url = f"{document['url']}#t={start:.3f},{end:.3f}"
        for chunk in _wrapped_lines(structure, reference, url, [item[0] for item in group], 1, f"time-{number}"):
            chunk.pop("line_start")
            chunk.pop("line_end")
            chunk.update(time_start=start, time_end=end, audio_url=url,
                         _times=[item[1:] for item in group])
            yield chunk

    number = 1
    for text, start, end in segments:
        text = " ".join(text.split())
        if not text:
            continue
        if group and length + 1 + len(text) > _CHUNK_CHARS:
            yield from create(number, group)
            number += 1
            group = []
            length = 0
        group.append((text, start, end))
        length += len(text) + bool(length)
    if group:
        yield from create(number, group)


def prepare(record: dict, root: Path, directory: Path, endpoint: str | None, report) -> dict:
    path = root / record["original"]
    title = Path(record["name"]).stem
    mode = record["conversion"]
    personal = record.get("personal", False)
    source = f"http://localhost:8080/api/imports/{record['id']}/source"
    if personal:
        source = f"/api/library/{record['id']}/source"
    document = _document(title, "personal" if personal else COLLECTION,
                         "speech" if mode == "speech" else "document", source,
                         record.get("source_url") or source)
    document["source_revision"] = record["sha256"]
    if personal:
        document["id"] = record["id"]
    if mode == "text":
        text = _read_text(path, record.get("encoding"))
        markdown = Path(record["name"]).suffix.casefold() in {".md", ".markdown"}
        passages = list(structured_prose(Structure(document, record["sha256"]), title, source, text,
                                         markdown=markdown))
    elif mode == "html":
        passages = list(_html_passages(path, document, encoding=record.get("encoding")))
        if not passages:
            raise ValueError("The HTML file contains no readable content. Save a copy with the page text included.")
    elif mode in {"pdf", "vision"}:
        analysis = json.loads((directory / "pages.json").read_text(encoding="utf-8"))
        pages = analysis["native"]
        if mode == "vision":
            pages.update(_ocr_pages(path, directory, analysis["vision"], endpoint, report))
        structure = Structure(document, record["sha256"])
        passages = []
        for number in sorted(pages, key=int):
            page = pages[number]
            text = page["text"] if isinstance(page, dict) else page
            headings = page.get("headings", {}) if isinstance(page, dict) else {}
            headings.update(analysis.get("outlines", {}).get(number, {}))
            url = f"{source}#page={number}"
            reference = f"{title}, PDF page {number}"
            for chunk in structured_prose(structure, reference, url, text, identity=f"pdf-page-{number}",
                                           headings=headings):
                chunk.update(page_start=int(number), page_end=int(number))
                passages.append(chunk)
    else:
        passages = list(_timed_passages(document, _speech_segments(path, directory, endpoint, report)))
    if not passages:
        raise ValueError("The file contains no usable text")
    if source_url := record.get("source_url"):
        for passage in passages:
            passage["source_url"] = source_url
    return {"documents": [document], "chunks": passages}
