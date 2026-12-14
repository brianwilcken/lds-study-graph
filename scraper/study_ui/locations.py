"""Locate a saved search match, mention or relationship in its exact indexed passage."""

from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

import requests
from fastapi import HTTPException

from scraper.study_ui import auth, document_access, retrieval


def _unavailable():
    return HTTPException(404, "The original passage is unavailable. The saved quotation is unchanged.")


def _point(identifier):
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(retrieval._index_url() + "/points", timeout=(3, 10), allow_redirects=False,
                                    json={"ids": [identifier], "with_payload": True, "with_vector": False})
            response.raise_for_status()
            rows = response.json()["result"]
            if len(rows) != 1 or rows[0]["id"] != identifier:
                raise _unavailable()
            return rows[0]["payload"]
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(503, "The passage index is unavailable. Try again later.") from exc


def _authorize(user, collection, source):
    if collection == "personal":
        with auth.connection() as db:
            rows = document_access.readable(db, user["username"], source["document_id"])
        grant = source.get("acquisition", {}).get("grant_id")
        if not rows or rows[0]["sha256"] != source.get("source_revision") or rows[0]["grant_id"] != grant:
            raise _unavailable()
    elif collection not in retrieval.COLLECTIONS or (collection == "imported" and user["role"] != "elevated"):
        raise _unavailable()


def resolve(result, user, passage_id, edge_id=None):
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
        else:
            # Entity mentions store offsets directly on the edge.
            source = source | {"start": span.get("start"), "end": span.get("end"),
                               "text_sha256": sha256(quote.encode()).hexdigest()}
    chunk = source.get("chunk_id")
    if not chunk or not quote or sha256(quote.encode()).hexdigest() != source.get("text_sha256"):
        raise _unavailable()
    _authorize(user, collection, source)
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
    return {"passage_id": identifier, "source": retrieval._source(payload), "text": payload["text"],
            "start": start, "end": end, "archived": bool(payload.get("section_archived"))}
