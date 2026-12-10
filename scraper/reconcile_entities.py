"""Reconcile cross-type entity duplicates while preserving source evidence."""

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable


_PERSON_NAMES = {
    "christ", "father in heaven", "god", "heavenly father", "holy ghost", "holy spirit",
    "jehovah", "jesus", "jesus christ", "satan", "savior", "the adversary", "the father",
    "the holy ghost", "the savior",
}
_ORGANIZATION_NAMES = {
    "first presidency", "presiding bishopric", "quorum of the twelve apostles",
    "relief society", "the church of jesus christ of latter-day saints",
}
_SCRIPTURE_TITLES = {
    "1 nephi", "2 nephi", "3 nephi", "4 nephi", "bible", "book of abraham", "book of mormon",
    "book of mormon: another testament of jesus christ", "d&c", "doctrine and covenants",
    "gospel of john", "gospel of luke", "gospel of mark", "gospel of matthew", "joseph smith—history",
    "new testament", "old testament", "pearl of great price", "the bible", "the book of mormon",
}
_SCRIPTURE_BOOKS = (
    "genesis|exodus|leviticus|numbers|deuteronomy|joshua|judges|ruth|1 samuel|2 samuel|"
    "1 kings|2 kings|1 chronicles|2 chronicles|ezra|nehemiah|esther|job|psalm|psalms|"
    "proverbs|ecclesiastes|song of solomon|isaiah|jeremiah|lamentations|ezekiel|daniel|"
    "hosea|joel|amos|obadiah|jonah|micah|nahum|habakkuk|zephaniah|haggai|zechariah|malachi|"
    "matthew|mark|luke|john|acts|romans|1 corinthians|2 corinthians|galatians|ephesians|"
    "philippians|colossians|1 thessalonians|2 thessalonians|1 timothy|2 timothy|titus|"
    "philemon|hebrews|james|1 peter|2 peter|1 john|2 john|3 john|jude|revelation|"
    "1 nephi|2 nephi|jacob|enos|jarom|omni|words of mormon|mosiah|alma|helaman|3 nephi|"
    "4 nephi|mormon|ether|moroni|doctrine and covenants|d&c|official declaration|"
    "moses|abraham|joseph smith—matthew|joseph smith—history|articles of faith"
).split("|")
_SCRIPTURE_REFERENCE = re.compile(
    rf"(?:{'|'.join(map(re.escape, _SCRIPTURE_BOOKS))}) "
    r"(?:section )?[1-9]\d{0,2}(?::[1-9]\d{0,2})?(?:[ ,–-]+\d{1,3})*"
)


def normalize_name(name: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def entity_id(name: str, entity_type: str) -> str:
    data = json.dumps([entity_type, normalize_name(name)], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _canonical_type(name: str, entity_type: str) -> str:
    if entity_type == "concept":
        if name in _PERSON_NAMES:
            return "person"
        if name in _ORGANIZATION_NAMES:
            return "organization"
    if entity_type == "work" and (name in _SCRIPTURE_TITLES or _SCRIPTURE_REFERENCE.fullmatch(name)):
        return "scripture"
    return entity_type


def _merge_spans(target: dict, spans: list[dict]) -> None:
    for span in spans:
        source_id = span["talk_id"] if "talk_id" in span else span["chunk_id"]
        position = (source_id, span["start"], span["end"])
        existing = target.setdefault(position, span)
        if existing["text"] != span["text"]:
            raise ValueError(f"Conflicting source text at {position}")


def reconcile_entities(
    entities: dict[str, dict], relationships: Iterable[dict],
) -> tuple[dict[str, dict], list[dict], dict]:
    """Rewire confirmed duplicates and report other names shared across types."""
    original_by_name_and_type = {(normalize_name(node["name"]), node["type"]): node for node in entities.values()}
    canonical_entities = {}
    canonical_ids = {}
    redirects = []
    for node in entities.values():
        name = normalize_name(node["name"])
        canonical_type = _canonical_type(name, node["type"])
        target = original_by_name_and_type.get((name, canonical_type))
        target_id = node["id"]
        if canonical_type != node["type"]:
            target_id = target["id"] if target else entity_id(name, canonical_type)
        canonical_ids[node["id"]] = target_id
        canonical = canonical_entities.setdefault(target_id, {
            "id": target_id, "name": target["name"] if target else node["name"],
            "type": canonical_type, "mentions": {},
        })
        _merge_spans(canonical["mentions"], node["mentions"])
        if target_id != node["id"]:
            redirects.append({
                "original_id": node["id"], "original_type": node["type"],
                "canonical_id": target_id, "canonical_type": canonical_type, "name": node["name"],
            })

    canonical_edges = {}
    collapsed_self_edges = 0
    for edge in relationships:
        source, target = canonical_ids[edge["source"]], canonical_ids[edge["target"]]
        if source == target and edge["source"] != edge["target"]:
            collapsed_self_edges += 1
            continue
        predicate = edge["predicate"]
        canonical = canonical_edges.setdefault((source, predicate, target), {
            "source": source, "predicate": predicate, "target": target, "evidence": {},
        })
        _merge_spans(canonical["evidence"], edge["evidence"])

    by_name = defaultdict(list)
    for node in canonical_entities.values():
        by_name[normalize_name(node["name"])].append({
            "id": node["id"], "type": node["type"], "mentions": len(node["mentions"]),
        })
        node["mentions"] = list(node["mentions"].values())
    for edge in canonical_edges.values():
        edge["evidence"] = list(edge["evidence"].values())
    review = {
        "redirects": redirects,
        "unresolved_names": {name: rows for name, rows in sorted(by_name.items()) if len({r["type"] for r in rows}) > 1},
        "removed_self_relationships": collapsed_self_edges,
    }
    return canonical_entities, list(canonical_edges.values()), review
