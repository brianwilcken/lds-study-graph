"""Locate a saved search match, mention or relationship in its exact indexed passage."""

from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

import requests
from fastapi import HTTPException

from scraper.study_ui import auth, document_access, retrieval


def _unavailable():
    return HTTPException(404, "The original passage is unavailable. The saved quotation is unchanged.")


def _read(path, query):
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(retrieval._index_url() + path, timeout=(3, 10), allow_redirects=False,
                                    json={**query, "with_payload": True, "with_vector": False})
            response.raise_for_status()
            return response.json()["result"]
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(503, "The passage index is unavailable. Try again later.") from exc


def _point(identifier):
    rows = _read("/points", {"ids": [identifier]})
    if len(rows) != 1 or rows[0].get("id") != identifier or not rows[0].get("payload"):
        raise _unavailable()
    return rows[0]["payload"]


def _context_piece(row, inner, direction):
    """Keep the selected text intact and trim only verified overlaps from its neighbors."""
    text = row.get("text")
    if not text:
        return None
    left, right = (row, inner) if direction < 0 else (inner, row)
    reference = row.get("reference")
    if row["collection"] == "general-conference":
        text = _conference_context(left, right, direction)
    elif (row.get("kind") == "scripture" and left.get("verse_end") is not None
          and left["verse_end"] == right.get("verse_start") and left.get("chapter") == right.get("chapter")):
        # The scripture importer repeats the last verse when it fits in the next group.
        previous, _, shared = left["text"].rpartition("\n")
        first, _, following = right["text"].partition("\n")
        if shared == first and shared.startswith(f'{left["verse_end"]} '):
            text = previous if direction < 0 else following
            if text and reference and ":" in reference:
                begin, end = text.split(" ", 1)[0], text.rsplit("\n", 1)[-1].split(" ", 1)[0]
                verses = begin if begin == end else f"{begin}–{end}"
                reference = reference.rsplit(":", 1)[0] + ":" + verses
    if text:
        return {"chunk_id": row["chunk_id"], "passage_order": row["passage_order"], "reference": reference, "text": text}


def _conference_context(left, right, direction):
    for part in (left, right):
        if (type(part.get("start")) is not int or type(part.get("end")) is not int
                or part["end"] - part["start"] != len(part["text"])):
            return None
    if not (left["start"] < right["start"] and left["end"] < right["end"]):
        return None
    overlap = left["end"] - right["start"]
    text = left["text"] if direction < 0 else right["text"]
    if overlap <= 0:
        return text
    if left["text"][-overlap:] != right["text"][:overlap]:
        return None
    return text[:-overlap] if direction < 0 else text[overlap:]


def _neighbors(anchor, window, *, include_payload=False):
    order = anchor.get("passage_order")
    owner = "talk_id" if anchor["collection"] == "general-conference" else "document_id"
    if not window or anchor.get("section_archived") or not anchor.get(owner) or type(order) is not int:
        return [], []
    scope = {key: anchor[key] for key in ("collection", owner, "source_revision")}
    section = anchor.get("section_id")
    must = [{"key": k, "match": {"value": v}} for k, v in scope.items()]
    must.append({"key": "section_id", "match": {"value": section}} if section
                else {"is_empty": {"key": "section_id"}})
    must.append({"key": "passage_order", "range": {"gte": max(1, order - window), "lte": order + window}})
    result = _read("/points/scroll", {
        "filter": {"must": must, "must_not": [{"key": "section_archived", "match": {"value": True}}]},
        "limit": window * 2 + 1,
    })
    # Scroll returns point ID order. Never jump a missing, ambiguous or out-of-scope
    # position, even if a more distant passage matches the same section filter.
    if result.get("next_page_offset") is not None:
        return [], []
    positions = {}
    for point in result["points"]:
        row = point["payload"]
        if (row.get("section_archived") or row.get("section_id") != section
                or any(row.get(k) != v for k, v in scope.items())):
            continue
        pos = row.get("passage_order")
        if type(pos) is int:
            positions[pos] = None if pos in positions else row
    if not positions.get(order) or positions[order].get("chunk_id") != anchor["chunk_id"]:
        return [], []

    def side(direction):
        rows = []
        inner = anchor
        for distance in range(1, window + 1):
            row = positions.get(order + direction * distance)
            if not row or not (piece := _context_piece(row, inner, direction)):
                break
            if include_payload:
                piece["_payload"] = row
            rows.append(piece)
            inner = row
        return rows

    return side(-1)[::-1], side(1)


def _authorize(user, collection, source):
    if collection == "personal":
        with auth.connection() as db:
            rows = document_access.readable(db, user["username"], source["document_id"])
        grant = source.get("acquisition", {}).get("grant_id")
        if not rows or rows[0]["sha256"] != source.get("source_revision") or rows[0]["grant_id"] != grant:
            raise _unavailable()
    elif collection not in retrieval.COLLECTIONS or (collection == "imported" and user["role"] != "elevated"):
        raise _unavailable()


def selection(result, user, passage_id, edge_id=None):
    """Resolve a saved span without retrieving any new source text."""
    passage = next((p for p in result["passages"] if p["id"] == passage_id), None)
    if not passage or passage.get("source_deleted") or passage.get("access_revoked"):
        raise _unavailable()
    source, quote = passage["source"], passage["quote"]
    collection = passage["collection"]
    if edge_id is not None:
        span = next((s for e in result["graph"]["edges"] if e["id"] == edge_id
                     for s in e.get("spans", []) if s["passage_id"] == passage_id), None)
        if not span or not span.get("text"):
            raise _unavailable()
        quote = span["text"]
        if "source" in span:
            source = span["source"]
            # A conference relationship can be extracted from the overlapping
            # next chunk. Its absolute offsets also locate it in the cited hit.
            cited = passage["source"]
            if (collection == "general-conference" and cited.get("talk_id")
                    and cited["talk_id"] == source.get("talk_id") and cited.get("chunk_id") != source.get("chunk_id")):
                source = source | {"chunk_id": cited["chunk_id"], "passage_order": cited.get("passage_order")}
        else:
            # Entity mentions store offsets directly on the edge.
            source = source | {"start": span.get("start"), "end": span.get("end"),
                               "text_sha256": sha256(quote.encode()).hexdigest()}
    if not source.get("chunk_id") or not quote or sha256(quote.encode()).hexdigest() != source.get("text_sha256"):
        raise _unavailable()
    _authorize(user, collection, source)
    return passage, source, quote


def resolve(result, user, passage_id, edge_id=None, *, window=0, include_payload=False):
    passage, source, quote = selection(result, user, passage_id, edge_id)
    collection, chunk = passage["collection"], source["chunk_id"]
    talk = collection == "general-conference"
    identifier = str(uuid5(NAMESPACE_URL, f"general-conference:{chunk}")) if talk else chunk
    payload = _point(identifier)
    _authorize(user, collection, source)
    if (payload.get("collection") != collection or payload.get("chunk_id") != chunk
            or not payload.get("source_revision") or not payload.get("text")
            or any(source.get(k) is not None and payload.get(k) != source[k]
                   for k in ("document_id", "talk_id", "source_revision", "section_id", "passage_order"))):
        raise _unavailable()
    # Conference offsets refer to the unabridged talk. Corpus offsets
    # are already relative to the cited passage. Never guess by substring.
    base = payload.get("start") if talk else 0
    if type(base) is not int:
        raise _unavailable()
    start = source.get("start", base)
    end = source.get("end", base + len(payload["text"]))
    if type(start) is not int or type(end) is not int:
        raise _unavailable()
    start, end = start - base, end - base
    if not 0 <= start < end <= len(payload["text"]) or payload["text"][start:end] != quote:
        raise _unavailable()
    before, after = _neighbors(payload, window, include_payload=include_payload)
    if window:
        _authorize(user, collection, source)
    return {"passage_id": identifier, "source": retrieval._source(payload), "text": payload["text"],
            "before": before, "after": after,
            "start": start, "end": end, "archived": bool(payload.get("section_archived"))}
