"""Hybrid passage retrieval and one-hop graph expansion for the study UI."""

import logging
import os
from urllib.parse import quote, urlsplit

import requests

from scraper.index_qdrant import (
    DENSE_MODEL,
    _MODEL_METADATA,
    _dense_vectors,
    _sparse_vectors,
    _validate_collection_config,
)
from scraper.study_ui.graph import PassageGraph


COLLECTIONS = {
    "general-conference": "General Conference",
    "old-testament": "Old Testament",
    "new-testament": "New Testament",
    "book-of-mormon": "Book of Mormon",
    "doctrine-and-covenants": "Doctrine and Covenants",
    "pearl-of-great-price": "Pearl of Great Price",
    "jesus-the-christ": "Jesus the Christ",
    "journal-of-discourses": "Journal of Discourses",
    "teachings-of-the-prophet-joseph-smith": "Teachings of the Prophet Joseph Smith",
}
_NEPTUNE = "http://192.168.68.59"
_JUPITER_OLLAMA = "http://192.168.68.70:11434"
_DIRECT_LIMIT = 8
_EXPANSION_LIMIT = 6
_TIMEOUT = (3, 10)
_SERVICE_ERRORS = (OSError, KeyError, TypeError, ValueError, RuntimeError)
_LOG = logging.getLogger(__name__)


class RetrievalUnavailable(RuntimeError):
    """Search could not reach or use one of its required services."""


def _query_dense(session: requests.Session, question: str, digest: str) -> list[float]:
    endpoints = (
        os.getenv("LDS_STUDY_OLLAMA_URL", f"{_NEPTUNE}:11434"),
        os.getenv("LDS_STUDY_OLLAMA_FALLBACK_URL", _JUPITER_OLLAMA),
    )
    for url in dict.fromkeys(url.rstrip("/") for url in endpoints if url):
        try:
            response = session.get(f"{url}/api/tags", timeout=_TIMEOUT)
            response.raise_for_status()
            if not any(
                model["name"] == DENSE_MODEL and model["digest"] == digest
                for model in response.json()["models"]
            ):
                raise ValueError(f"{DENSE_MODEL} does not match the Qdrant model digest")
            dense, = _dense_vectors(session, url, [question], False, timeout=(3, 25))
            return dense
        except _SERVICE_ERRORS as exc:
            _LOG.warning("Dense embeddings unavailable at %s: %s", url, exc)
    raise RetrievalUnavailable("BGE-M3 embeddings are unavailable. Check Ollama and try again.")


def _retrieve(session: requests.Session, question: str, collections: list[str]) -> list[dict]:
    fastembed = os.getenv("LDS_STUDY_FASTEMBED_URL", f"{_NEPTUNE}:8001").rstrip("/")
    qdrant = os.getenv("LDS_STUDY_QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
    name = quote(os.getenv("LDS_STUDY_QDRANT_COLLECTION", "lds_passages"), safe="")
    index = f"{qdrant}/collections/{name}"

    try:
        response = session.get(index, timeout=_TIMEOUT)
        response.raise_for_status()
        config = response.json()["result"]["config"]
        _validate_collection_config(config, index, _MODEL_METADATA)
        digest = config["metadata"]["dense_model_digest"]
        if not digest:
            raise ValueError("The passage index has no dense model digest.")
    except _SERVICE_ERRORS as exc:
        raise RetrievalUnavailable(
            "Passage search is unavailable. Check Qdrant and its embedding configuration."
        ) from exc

    dense = _query_dense(session, question, digest)
    try:
        sparse, = _sparse_vectors(session, fastembed, [question], input_type="query", timeout=_TIMEOUT)
    except _SERVICE_ERRORS as exc:
        raise RetrievalUnavailable("SPLADE++ embeddings are unavailable. Check FastEmbed and try again.") from exc

    source_filter = {"must": [{"key": "collection", "match": {"any": collections}}]}
    query = {
        "query": dense, "using": "dense", "filter": source_filter,
        "with_payload": True, "limit": _DIRECT_LIMIT,
    }
    if sparse["indices"]:
        query["prefetch"] = [
            {"using": name, "query": vector, "filter": source_filter, "limit": 40}
            for name, vector in (("dense", dense), ("sparse", sparse))
        ]
        query["query"] = {"fusion": "rrf"}
        del query["using"]
    try:
        response = session.post(f"{index}/points/query", json=query, timeout=_TIMEOUT)
        response.raise_for_status()
        return response.json()["result"]["points"]
    except _SERVICE_ERRORS as exc:
        raise RetrievalUnavailable("Passage search is unavailable. Check Qdrant and try again.") from exc


def _passage(passage_id: str, payload: dict, origin: str) -> dict:
    collection = payload["collection"]
    title = payload.get("title") or COLLECTIONS.get(collection, collection)
    details = [payload.get("author"), payload.get("speaker"), payload.get("conference")]
    if reference := payload.get("reference"):
        if title != reference:
            details.append(title)
        title = reference
    url = payload.get("url") or ""
    parsed = urlsplit(url)
    return {
        "id": passage_id, "collection": collection, "title": title, "origin": origin,
        "detail": " · ".join(filter(None, details)), "quote": payload["text"],
        "url": url if parsed.scheme in {"http", "https"} and parsed.netloc else "",
        "kind": {"scripture": "scripture", "conference_talk": "talk"}.get(payload["kind"], "book"),
    }


def _expand(
    session: requests.Session, points: list[dict], passages: dict[str, dict], collections: list[str],
) -> dict:
    hits = [{
        "id": str(point["id"]),
        **{key: point["payload"].get(key) for key in ("chunk_id", "talk_id", "start", "end")},
    } for point in points]
    db = PassageGraph(session)
    seeds = db.seeds(hits)
    nodes, edges = {}, []

    def entity_node(entity: dict) -> str:
        node_id = f'entity-{entity["id"]}'
        nodes[node_id] = {
            "id": node_id, "label": entity["name"], "kind": "entity", "type": entity["type"],
        }
        return node_id

    def passage_node(passage_id: str) -> str:
        passage = passages[passage_id]
        node_id = f"passage-{passage_id}"
        nodes[node_id] = {
            "id": node_id, "label": passage["title"], "kind": passage["kind"], "passage_id": passage_id,
        }
        return node_id

    seed_ids = set()
    for seed in seeds:
        passage_id = seed["passage_id"]
        for entity in seed["entities"]:
            seed_ids.add(entity["id"])
            source, target = passage_node(passage_id), entity_node(entity)
            edges.append({
                "id": f"mention-{source}-{target}", "source": source, "target": target,
                "label": "mentions", "evidence": [passage_id],
            })

    expanded = {}
    if seed_ids:
        for row in db.neighbors(hits, sorted(seed_ids), collections):
            evidence = [row["direct_id"]] if row["direct_id"] else []
            if extra := row["extra"]:
                passage_id = f'evidence-{extra["id"]}'
                if passage_id not in expanded and len(expanded) < _EXPANSION_LIMIT:
                    expanded[passage_id] = _passage(passage_id, extra, "graph")
                if passage_id in expanded:
                    evidence.append(passage_id)
            if evidence:
                edges.append({
                    "id": f'relationship-{row["relationship_id"]}',
                    "source": entity_node(row["source"]), "target": entity_node(row["target"]),
                    "label": row["predicate"].replace("_", " "), "evidence": evidence,
                })
    passages.update(expanded)
    return {"nodes": list(nodes.values()), "edges": edges}


def search(question: str, collections: list[str], expand: bool) -> dict:
    result = {
        "question": question, "passages": [], "explanation": [],
        "graph": {"nodes": [], "edges": []}, "graph_notice": "", "graph_expanded": expand,
    }
    if not collections:
        return result
    with requests.Session() as session:
        session.trust_env = False
        points = _retrieve(session, question.strip(), collections)
        passages = {
            str(point["id"]): _passage(str(point["id"]), point["payload"], "search") for point in points
        }
        if expand and points:
            try:
                result["graph"] = _expand(session, points, passages, collections)
            except _SERVICE_ERRORS:
                _LOG.warning("Neo4j graph expansion failed", exc_info=True)
                result["graph_notice"] = "Graph connections are unavailable. Showing passage search results."
        result["passages"] = list(passages.values())
    return result
