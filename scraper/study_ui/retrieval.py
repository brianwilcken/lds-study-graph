"""Hybrid passage retrieval and one-hop graph expansion for the study UI."""

from contextlib import nullcontext
from hashlib import sha256
import logging
import os
from time import monotonic
from urllib.parse import quote, urlsplit

import requests

from scraper.import_store import import_root, source_titles
from scraper.index_qdrant import (
    DENSE_MODEL,
    _MODEL_METADATA,
    _dense_vectors,
    _sparse_vectors,
    _validate_collection_config,
)
from scraper.source_history import metadata as source_metadata
from scraper.sections import PASSAGE_FIELDS
from scraper.study_ui.graph import PassageGraph
from scraper.study_ui import ask_workers, audit, document_access, source_catalog
from scripts.cluster_hosts import EMBEDDING_FALLBACK, EMBEDDING_PRIMARY, embedding_endpoints


COLLECTIONS = {
    "general-conference": "General Conference",
    "historical-conference-reports": "Historical Conference Reports",
    "old-testament": "Old Testament",
    "new-testament": "New Testament",
    "book-of-mormon": "Book of Mormon",
    "doctrine-and-covenants": "Doctrine and Covenants",
    "pearl-of-great-price": "Pearl of Great Price",
    "bible-dictionary": "Bible Dictionary",
    "guide-to-the-scriptures": "Guide to the Scriptures",
    "joseph-smith-translation": "Joseph Smith Translation Appendix",
    "topical-guide": "Topical Guide",
    "jesus-the-christ": "Jesus the Christ",
    "journal-of-discourses": "Journal of Discourses",
    "teachings-of-the-prophet-joseph-smith": "Teachings of the Prophet Joseph Smith",
    "teachings-of-presidents": "Teachings of Presidents of the Church",
    "saints": "Saints",
    "preach-my-gospel": "Preach My Gospel",
    "come-follow-me": "Come, Follow Me",
    "imported": "Imported files",
    "byu-speeches-mcconkie": "Bruce R. McConkie’s BYU speeches",
    "mormon-doctrine-1966": "Mormon Doctrine (1966)",
}
_EMBEDDING_ENDPOINTS = embedding_endpoints((*EMBEDDING_PRIMARY, *EMBEDDING_FALLBACK))
_DIRECT_LIMIT = 8
_REFERENCE_LIMIT = 24
_EXPANSION_LIMIT = 6
_SERVICE_ERRORS = (OSError, KeyError, TypeError, ValueError, RuntimeError)
_LOG = logging.getLogger(__name__)


class RetrievalUnavailable(RuntimeError):
    """Search could not reach or use one of its required services."""


def _timeout(deadline, seconds=10):
    if deadline is None:
        return (3, seconds)
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    return min(3, remaining), min(seconds, remaining)


def _encoder_lease(url, task, wait, deadline, cancelled):
    if not ask_workers.is_llm_worker(url):
        return nullcontext()
    limit = monotonic() + wait
    return ask_workers.reserve((url,), task=task, cancelled=cancelled,
                               deadline=min(limit, deadline) if deadline else limit)


def _query_dense(session: requests.Session, question: str, digest: str, *, deadline=None, cancelled=None) -> list[float]:
    dense, _ = zip(*_EMBEDDING_ENDPOINTS)
    primary = os.getenv("LDS_STUDY_OLLAMA_URL", dense[0])
    fallback = os.getenv("LDS_STUDY_OLLAMA_FALLBACK_URL")
    endpoints = (primary, *dense[1:]) if fallback is None else (primary, fallback)
    for url in dict.fromkeys(url.rstrip("/") for url in endpoints if url):
        if cancelled is not None and cancelled.is_set():
            raise RetrievalUnavailable("Search cancelled.")
        timeout = _timeout(deadline)
        try:
            response = session.get(f"{url}/api/tags", timeout=timeout)
            response.raise_for_status()
            if not any(
                model["name"] == DENSE_MODEL and model["digest"] == digest
                for model in response.json()["models"]
            ):
                raise ValueError(f"{DENSE_MODEL} does not match the Qdrant model digest")
            with _encoder_lease(url, "Encoding a search", 30, deadline, cancelled):
                document_access.check()
                dense, = _dense_vectors(session, url, [question], False, timeout=_timeout(deadline, 25))
            return dense
        except _SERVICE_ERRORS as exc:
            _LOG.warning("Dense embeddings unavailable at %s: %s", url, exc)
    raise RetrievalUnavailable("BGE-M3 embeddings are unavailable. Check Ollama and try again.")


def _query_sparse(session: requests.Session, question: str, *, deadline=None, cancelled=None) -> dict:
    _, sparse = zip(*_EMBEDDING_ENDPOINTS)
    endpoints = (os.getenv("LDS_STUDY_FASTEMBED_URL", sparse[0]), *sparse[1:])
    for url in dict.fromkeys(url.rstrip("/") for url in endpoints if url):
        if cancelled is not None and cancelled.is_set():
            raise RetrievalUnavailable("Search cancelled.")
        _timeout(deadline)
        try:
            with _encoder_lease(url, "Encoding a sparse search query", 15, deadline, cancelled):
                document_access.check()
                vector, = _sparse_vectors(session, url, [question], input_type="query", timeout=_timeout(deadline, 25))
            return vector
        except _SERVICE_ERRORS as exc:
            _LOG.warning("Sparse embeddings unavailable at %s: %s", url, exc)
    raise RetrievalUnavailable("SPLADE++ embeddings are unavailable. Check FastEmbed and try again.")


def _index_url() -> str:
    qdrant = os.getenv("LDS_STUDY_QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
    name = quote(os.getenv("LDS_STUDY_QDRANT_COLLECTION", "lds_passages"), safe="")
    return f"{qdrant}/collections/{name}"


def ready_collections() -> frozenset[str]:
    try:
        return source_catalog.ready_collections(frozenset(COLLECTIONS), _index_url())
    except _SERVICE_ERRORS as exc:
        raise RetrievalUnavailable("Source availability could not be verified. Check Neo4j and Qdrant.") from exc


def is_import(key: str) -> bool:
    return key == "imported" or key.startswith("imported:")


def expand_imports(keys, ready) -> list[str]:
    # Resolve the legacy group selector before saving the scope or querying either store.
    if "imported" not in keys:
        return list(keys)
    imports = sorted(key for key in ready if is_import(key))
    return list(dict.fromkeys(key for selected in keys
                              for key in (imports if selected == "imported" and imports else [selected])))


def ready_scope(keys, ready) -> list[str]:
    return [key for key in expand_imports(keys, ready) if key in ready]


def central_filters(collections: list[str]) -> list[dict]:
    if "personal" in collections or "imported" in collections:
        raise ValueError("A scoped selection is required for passage search")
    central = [key for key in collections if not is_import(key)]
    imported = [key.removeprefix("imported:") for key in collections if is_import(key)]
    filters = []
    if central:
        filters.append({"must": [{"key": "collection", "match": {"any": central}}]})
    if imported:
        filters.append({"must": [{"key": "collection", "match": {"value": "imported"}},
                                 {"key": "document_id", "match": {"any": imported}}]})
    return filters


def _source_filter(collections: list[str], document_ids: list[str]) -> dict:
    filters = central_filters(collections)
    if document_ids:
        filters.append({"must": [{"key": "collection", "match": {"value": "personal"}},
                                 {"key": "document_id", "match": {"any": document_ids}}]})
    if not filters:
        raise ValueError("A scoped selection is required for passage search")
    return filters[0] if len(filters) == 1 else {"should": filters}


def encode_query(session, question, *, deadline=None, cancelled=None):
    """Validate the index and encode once for all scopes of this search."""
    index = _index_url()
    try:
        response = session.get(index, timeout=_timeout(deadline))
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

    audit.report("search_settings", settings={**_MODEL_METADATA, "dense_model_digest": digest})
    dense = _query_dense(session, question, digest, deadline=deadline, cancelled=cancelled)
    sparse = _query_sparse(session, question, deadline=deadline, cancelled=cancelled)
    return dense, sparse, digest


def passage_query(dense, sparse, source_filter, limit):
    """Scope every prefetch as well as the final ranking."""
    query = {
        "query": dense, "using": "dense", "filter": source_filter,
        "with_payload": True, "limit": limit,
    }
    if sparse["indices"]:
        query["prefetch"] = [
            {"using": name, "query": vector, "filter": source_filter, "limit": max(40, limit)}
            for name, vector in (("dense", dense), ("sparse", sparse))
        ]
        query["query"] = {"fusion": "rrf"}
        del query["using"]
    return query


def query_points(session, query, *, deadline=None):
    document_access.check()
    response = session.post(f"{_index_url()}/points/query", json=query, timeout=_timeout(deadline))
    response.raise_for_status()
    return response.json()["result"]["points"]


def reference_points(session, ids, *, deadline=None):
    """Fetch by manifest ID, then verify live identity, scope and publication."""
    if not ids:
        return []
    document_access.check()
    ordered = list(ids)[:_REFERENCE_LIMIT]
    response = session.post(f"{_index_url()}/points", json={"ids": ordered, "with_payload": True},
                            timeout=_timeout(deadline))
    response.raise_for_status()
    document_access.check()
    found = {}
    for point in response.json()["result"]:
        pid, row = str(point["id"]), point["payload"]
        if (pid in ids and ids[pid] == row["collection"] and row.get("chunk_id") == pid
                and row["kind"] == "scripture" and not row.get("section_archived")):
            found[pid] = point | {"explicit_reference": True}
    return [found[pid] for pid in ordered if pid in found]


def _retrieve(session: requests.Session, question: str, collections: list[str],
              document_ids: list[str] | None = None) -> list[dict]:
    source_filter = _source_filter(collections, document_ids or [])
    source_filter["must_not"] = [{"key": "section_archived", "match": {"value": True}}]
    try:
        dense, sparse, _ = encode_query(session, question)
        query = passage_query(dense, sparse, source_filter, _DIRECT_LIMIT)
        audit.report("search_settings", settings={
            "method": "reciprocal rank fusion" if "prefetch" in query else "dense",
            "prefetch_limit": query["prefetch"][0]["limit"] if "prefetch" in query else None,
        })
        return query_points(session, query)
    except _SERVICE_ERRORS as exc:
        if isinstance(exc, RetrievalUnavailable):
            raise
        raise RetrievalUnavailable("Passage search is unavailable. Check Qdrant and try again.") from exc


def _ranked_points(session, question, collections, document_ids):
    notices = []
    try:
        ids = source_catalog.scripture_ids(question, collections)
    except _SERVICE_ERRORS:
        _LOG.warning("Scripture manifest unavailable", exc_info=True)
        ids = {}
        notices.append("Direct scripture lookup was unavailable.")
    exact = []
    if ids:
        try:
            exact = reference_points(session, ids)
        except _SERVICE_ERRORS:
            _LOG.warning("Scripture lookup unavailable", exc_info=True)
        if len(exact) < len(ids):
            notices.append(f"Direct scripture lookup returned {len(exact)} of {len(ids)} requested passages.")
        audit.report("search_settings", settings={"reference_matches": len(exact), "reference_requested": len(ids),
                                                  "passage_limit": max(_DIRECT_LIMIT, len(exact))})
    if len(exact) >= _DIRECT_LIMIT:
        audit.report("search_settings", settings={"method": "scripture reference only"})
        return exact, notices
    try:
        points = _retrieve(session, question, collections, document_ids)
    except RetrievalUnavailable:
        if not exact:
            raise
        audit.report("search_settings", settings={"method": "scripture reference only"})
        notices.append("Similarity search was unavailable. Showing direct scripture matches.")
        return exact, notices
    seen = {str(p["id"]) for p in exact}
    other = [p for p in points if str(p["id"]) not in seen]
    return exact + other[:_DIRECT_LIMIT - len(exact)], notices


def _source(payload: dict) -> dict:
    # Keep original identifiers and locators separately from the formatted display title.
    fields = (
        "id", "document_id", "chunk_id", "talk_id", "title", "author", "speaker", "conference",
        "session", "date", "edition", "reference", "url", "source_url", "volume", "discourse",
        "chapter", "part", "verse_start", "verse_end", "page_start", "page_end", "time_start",
        "publisher", "publication_date", "publication_place", "paragraph", "accessed", "delivery_date",
        "time_end", "audio_url", "start", "end", "content_hash", *PASSAGE_FIELDS,
    )
    return {key: payload[key] for key in fields if payload.get(key) is not None} | source_metadata(payload) | {
        "text_sha256": sha256(payload["text"].encode()).hexdigest(),
    }


def _passage(passage_id: str, payload: dict, origin: str, titles: dict[str, str] | None = None) -> dict:
    collection = payload["collection"]
    original_title = payload.get("title") or COLLECTIONS.get(collection, collection)
    url = payload.get("url") or ""
    parsed = urlsplit(url)
    title = original_title
    if collection == "personal":
        title = titles[payload["document_id"]]
    if collection == "imported" and titles and parsed.path.startswith("/api/imports/") and parsed.path.endswith("/source"):
        title = titles.get(parsed.path.split("/")[3], original_title)
    details = [payload.get("author"), payload.get("speaker"), payload.get("conference")]
    if reference := payload.get("reference"):
        if title != original_title and (reference == original_title
                                       or reference.startswith((f"{original_title}, PDF page ", f"{original_title} at ",
                                                                f"{original_title}, section "))):
            reference = title + reference[len(original_title):]
        if title != reference:
            details.append(title)
        title = reference
    if collection == "personal":
        # Always open the authenticated archived copy, including for URL imports.
        url = f'/api/library/{payload["document_id"]}/source'
        if parsed.fragment:
            url += "#" + parsed.fragment
    elif source_url := payload.get("source_url"):
        url, parsed = source_url, urlsplit(source_url)
    return {
        "id": passage_id, "collection": collection, "title": title, "origin": origin,
        "source": _source(payload),
        "detail": " · ".join(filter(None, details)), "quote": payload["text"],
        "url": url if collection == "personal" or (parsed.scheme in {"http", "https"} and parsed.netloc) else "",
        "kind": {"scripture": "scripture", "conference_talk": "talk"}.get(payload["kind"], "book"),
    }


class EvidenceGraph:
    """Build append-only snapshots so passage numbers stay stable across hops."""

    def __init__(self, result: dict, collections: list[str], documents: dict | None = None):
        self.result = result
        self.collections = collections
        self.documents = documents or {}
        self.private_titles = {key: doc["title"] for key, doc in self.documents.items()}
        self.titles = {}
        self.passages = {row["id"]: row for row in result["passages"]}
        self.nodes = {}
        self.edges = {}
        self.paths = {}

    def load_titles(self):
        if any(map(is_import, self.collections)):
            self.titles = source_titles(import_root())

    def permits(self, excerpt: dict) -> bool:
        if excerpt["collection"] != "personal":
            return source_catalog.source_key(excerpt["collection"], excerpt.get("document_id")) in self.collections
        document = self.documents.get(excerpt.get("document_id"))
        return bool(document and document["revision"] == excerpt.get("source_revision"))

    def passage(self, key: str, excerpt: dict) -> dict:
        titles = self.private_titles if excerpt["collection"] == "personal" else self.titles
        return _passage(key, excerpt, "graph", titles)

    def entity(self, entity: dict) -> str:
        node_id = f'entity-{entity["id"]}'
        self.nodes[node_id] = {
            "id": node_id, "label": entity["name"], "kind": "entity", "type": entity["type"],
        }
        return node_id

    def start(self, seeds: list[dict]) -> dict:
        frontier = {}
        for seed in seeds:
            passage_id = seed["passage_id"]
            passage = self.passages[passage_id]
            for entity in seed["entities"]:
                frontier[entity["id"]] = []
                source = f"passage-{passage_id}"
                self.nodes[source] = {
                    "id": source, "label": passage["title"], "kind": passage["kind"], "passage_id": passage_id,
                }
                target = self.entity(entity)
                key = f"mention-{source}-{target}"
                self.paths.setdefault(entity["id"], []).append([key])
                mention = entity.get("mention")
                self.edges[key] = {
                    "id": key, "source": source, "target": target, "label": "mentions", "evidence": [passage_id],
                    "spans": [mention | {"passage_id": passage_id}] if mention else [],
                }
        return frontier

    def connect(self, row: dict, evidence: dict[str, dict], via: str | None = None) -> list:
        key = f'relationship-{row["relationship_id"]}'
        roots = [via] if via is not None else dict.fromkeys([row["source"]["id"], row["target"]["id"]])
        paths = [[*path, key] for root in roots for path in self.paths.get(root, [])]
        self.edges[key] = {
            "id": key, "source": self.entity(row["source"]), "target": self.entity(row["target"]),
            "label": row["predicate"].replace("_", " "), "predicate": row["predicate"],
            "evidence": list(evidence),
            "paths": paths,
            "spans": [{"passage_id": pid, "text": passage["quote"], "source": passage["source"]}
                      for pid, passage in evidence.items()],
        }
        return paths

    def snapshot(self) -> dict:
        return self.result | {
            "passages": list(self.passages.values()),
            "graph": {"nodes": list(self.nodes.values()), "edges": list(self.edges.values())},
        }


def expand_low(result: dict, hits: list[dict], collections: list[str], skipped=None, documents=None) -> dict:
    graph = EvidenceGraph(result, collections, documents)
    graph.load_titles()
    with requests.Session() as session:
        session.trust_env = False
        db = PassageGraph(session, documents=graph.documents)
        seed_ids = graph.start(db.seeds(hits, collections))
        if seed_ids:
            for row in db.neighbors(hits, sorted(seed_ids), collections):
                evidence = {}
                direct = row["direct_id"]
                if direct in graph.passages:
                    span = row.get("direct_span")
                    if span and not graph.permits(span):
                        continue
                    evidence[direct] = graph.passage(direct, span) if span else graph.passages[direct]
                extra = row["extra"]
                if extra and graph.permits(extra):
                    passage_id = f'evidence-{extra["id"]}'
                    if len(graph.passages) - len(result["passages"]) < _EXPANSION_LIMIT:
                        graph.passages[passage_id] = graph.passage(passage_id, extra)
                    if passage_id in graph.passages:
                        evidence[passage_id] = graph.passages[passage_id]
                    elif skipped is not None:
                        skipped.append({"edge_id": f'relationship-{row["relationship_id"]}',
                                        "decision": "passage_limit", "passage_id": passage_id,
                                        "collection": extra["collection"],
                                        **audit.unranked(row, [graph.passage(passage_id, extra)])})
                if evidence:
                    graph.connect(row, evidence)
    return graph.snapshot()


def lookup(question: str, collections: list[str], expand: bool, *,
           documents: dict[str, dict] | None = None) -> tuple[dict, list[dict]]:
    result = {
        "question": question, "passages": [], "explanation": [],
        "graph": {"nodes": [], "edges": []}, "graph_notice": "", "graph_expanded": expand,
    }
    if not collections and not documents:
        return result, []
    audit.report("search_settings", settings={"passage_limit": _DIRECT_LIMIT})
    titles = source_titles(import_root()) if any(map(is_import, collections)) else {}
    personal_titles = {key: doc["title"] for key, doc in (documents or {}).items()}
    with requests.Session() as session:
        session.trust_env = False
        points, notices = _ranked_points(session, question.strip(), collections, list(personal_titles))
        result["graph_notice"] = " ".join(notices)
    hits = []
    for point in points:
        payload = point["payload"]
        if payload["collection"] == "personal":
            doc = (documents or {}).get(payload.get("document_id"))
            if doc and payload.get("source_revision") == doc["revision"]:
                result["passages"].append(_passage(str(point["id"]), payload, "search", personal_titles))
                if doc.get("graph_ready"):
                    hits.append({"id": str(point["id"]), "chunk_id": payload["chunk_id"],
                                 "document_id": payload["document_id"]})
        elif source_catalog.source_key(payload["collection"], payload.get("document_id")) in collections:
            passage_id = str(point["id"])
            result["passages"].append(_passage(passage_id, payload, "search", titles))
            if point.get("explicit_reference"):
                result["passages"][-1]["explicit_reference"] = True
            hits.append({"id": passage_id, **{k: payload.get(k) for k in ("chunk_id", "talk_id", "start", "end")}})
    return result, hits


def search(question: str, collections: list[str], expand: bool, *, graph_collections=None) -> dict:
    result, hits = lookup(question, collections, expand)
    if expand and hits:
        try:
            return expand_low(result, hits, graph_collections if graph_collections is not None else collections)
        except _SERVICE_ERRORS:
            _LOG.warning("Neo4j graph expansion failed", exc_info=True)
            result["graph_notice"] = "Graph connections are unavailable. Showing passage search results."
    return result
