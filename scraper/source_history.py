"""Lossless publication fields and review candidates. A date candidate never grants authority."""
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from hashlib import sha256
import json
import re

FIELDS = ("conference", "scan_sha1", "transcription", "transcription_revision", "date_precision", "compiler", "edition")


def metadata(doc):
    fields = {k: doc[k] for k in ("author", "date", *FIELDS) if doc.get(k)}
    if isinstance(fields.get("transcription"), dict):
        # Neo4j properties are scalar. Preserve the full reproducibility record as JSON.
        revision = fields["transcription"].get("revision")
        if revision:
            fields["transcription_revision"] = revision
        fields["transcription"] = json.dumps(fields["transcription"], sort_keys=True, ensure_ascii=False)
    if value := fields.get("date") or fields.get("conference"):
        if re.fullmatch(r"\d{4}([/-]\d{2}){0,2}", str(value)):
            fields.setdefault("date_precision", {4: "year", 7: "month", 10: "day"}[len(str(value))])
    return fields


DATE = re.compile(r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)"
                  r"\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b", re.I)


def candidate(payload):
    """Record the declaration in source coordinates. Never search the sermon body for a date of delivery."""
    conference = payload["collection"] == "general-conference"
    text, base = payload["text"], payload.get("start", 0)
    name = payload.get("author" if conference else "speaker") or ""
    prefix = text[:300]
    match = DATE.search(prefix)
    date = ""
    confidence = "unknown"
    if match and re.search(r"\b(delivered|preached|remarks by|discourse by|address by|reported by)\b",
                           prefix[:match.start()], re.I) and not re.search(r"[!?]|\.\s+[A-Z][a-z]+\s", prefix[:match.start()]):
        try:
            date = datetime.strptime(re.sub(r"(?<=\d)(?:st|nd|rd|th)|,", "", match[0], flags=re.I), "%B %d %Y").date().isoformat()
            confidence = "candidate"
        except ValueError:
            pass
    if not date and conference:
        date = payload["conference"].replace("/", "-")
        confidence = "event month"
    end = match.end() if match and date and len(date) == 10 else len(prefix.split("\n")[0])
    uncertain = len(name.split()) < 2 or bool(re.search(r"\band\b|&|presidency|quorum|;", name, re.I))
    return {"name": name, "method": "conference byline" if conference else "discourse heading",
            "date": date, "date_confidence": confidence, "review": "ambiguous" if uncertain else "unreviewed",
            "locator": payload.get("url"), "chunk_id": payload["chunk_id"],
            "source_revision": payload.get("source_revision"), "start": base, "end": base + end,
            "span": prefix[:end], "span_sha256": sha256(prefix[:end].encode()).hexdigest()}


def citation(source):
    return {k: source[k] for k in ("talk_id", "document_id", "chunk_id", "date", "start", "end", "page_start",
                                   "page_end", *FIELDS) if k in source}


DIRECTORY = Path(__file__).resolve().parents[1] / "data/provenance"


@lru_cache(maxsize=1)
def _read(version):
    return json.loads((DIRECTORY / (version + ".json")).read_text())


def candidates():
    marker = DIRECTORY / "active"
    if not marker.exists():
        return {}
    version = marker.read_text().strip()
    return _read(version) if re.fullmatch("[a-f0-9]{64}", version) else {}
