"""Passage-driven Delve retrieval. Each route ranks its own eligible candidates."""

import asyncio
from dataclasses import dataclass
import logging
from time import monotonic

from fastapi import HTTPException
import requests

from scraper.import_store import import_root, source_titles
from scraper.study_ui import audit, auth, branches, document_access, locations, retrieval, source_catalog

_LOG = logging.getLogger(__name__)


def _match(**fields):
    return [{"key": key, "match": {"value": value}} for key, value in fields.items()]


def _identity(collection, source):
    owner = "talk_id" if collection == "general-conference" else "document_id"
    return collection, source.get(owner), source.get("source_revision"), source["chunk_id"]


@dataclass
class Scope:
    collections: list[str]
    documents: dict
    access: document_access.Access
    omitted: int
    graph_collections: list[str]
    graph_documents: dict


def authorized_scope(snapshot, start, user, *, graph=False):
    # A graph span may come from outside the original search selection.
    # Allow its own local lookup without adding graph sources to the corpus.
    settings = snapshot["settings"]
    owner = user["username"]
    if start.get("kind") == "commentary":
        if not graph:
            raise HTTPException(422, "Use Run Delve to investigate a highlighted claim.")
    elif start.get("kind") in ("entity", "relationship"):
        if not graph:
            raise HTTPException(422, "Use Run Delve for a graph starting point.")
        branches.check_graph_access(snapshot["result"], user, start)
    else:
        locations.selection(snapshot["result"], user, start["passage_id"], start["edge_id"])
    selected = settings.get("documents", {})
    expand = graph and settings.get("expand")
    graph_docs = settings.get("graph_documents", {}) if expand else {}
    cross = settings.get("follow_other_sources")
    if not cross:
        graph_docs = {k: v for k, v in graph_docs.items() if k in selected}
    requested = graph_docs | selected
    allowed = {}
    if requested:
        with auth.connection() as db:
            for row in document_access.readable(db, owner):
                doc = requested.get(row["id"])
                if (doc and doc["revision"] == row["sha256"]
                        and doc.get("grant", {}).get("grant_id") == row["grant_id"]):
                    allowed[row["id"]] = doc
    documents = {key: allowed[key] for key in selected if key in allowed}
    graph_docs = {key: allowed[key] for key in graph_docs if key in allowed}
    if start.get("collection") == "personal":
        identifier = start["source"]["document_id"]
        doc = (selected.get(identifier) or settings.get("graph_documents", {}).get(identifier))
        if not doc or doc["revision"] != start["source"]["source_revision"]:
            raise locations._unavailable()
        allowed[identifier] = doc
    access = document_access.Access.from_settings(owner, {"documents": allowed})

    def permitted(key):
        if retrieval.is_import(key):
            return user["role"] == "elevated"
        return key in retrieval.COLLECTIONS

    collections = [key for key in settings["collections"] if permitted(key)]
    omitted = len(selected) - len(documents) + len(settings["collections"]) - len(collections)
    graph_collections = [key for key in settings.get("graph_collections", []) if expand
                         and permitted(key) and (cross or key in collections)]
    return Scope(collections, documents, access, omitted, graph_collections, graph_docs)


def _corpus(scope, ready):
    requested = retrieval.expand_imports(scope.collections, ready)
    collections = [key for key in requested if key in ready]
    filters = retrieval.central_filters(collections)
    # Keep IDs paired with their authorized revisions, even before ranking.
    for identifier, doc in scope.documents.items():
        filters.append({"must": _match(collection="personal", document_id=identifier,
                                       source_revision=doc["revision"])})
    if not filters:
        raise retrieval.RetrievalUnavailable("No selected sources remain available.")

    def accepts(row):
        if row["collection"] != "personal":
            return source_catalog.source_key(row["collection"], row.get("document_id")) in collections
        doc = scope.documents.get(row.get("document_id"))
        return doc and row["source_revision"] == doc["revision"]

    return {"should": filters}, accepts, {"collections": collections, "documents": list(scope.documents),
                                          "omitted": scope.omitted + len(requested) - len(collections)}


def _local(snapshot, branch, user, ready):
    start = branch["start"]
    source, collection = start["source"], start["collection"]
    if collection != "personal" and source_catalog.source_key(collection, source.get("document_id")) not in ready:
        raise retrieval.RetrievalUnavailable("The starting collection is unavailable.")
    owner = "talk_id" if collection == "general-conference" else "document_id"
    chunks = None
    if not source.get("section_id") or not source.get("source_revision"):
        # D014 validates overlaps and stops at gaps, known boundaries and
        # ambiguous positions. A numeric range alone would jump those gaps.
        hit = locations.resolve(snapshot["result"], user, start["passage_id"], start["edge_id"],
                                window=branch["context_window"])
        source = hit["source"]
        if hit["archived"]:
            raise locations._unavailable()
        if not source.get("section_id"):
            chunks = [piece["chunk_id"] for piece in hit["before"] + hit["after"]]
    fields = {"collection": collection, owner: source[owner], "source_revision": source["source_revision"]}
    if chunks is None:
        fields["section_id"] = source["section_id"]
    must = _match(**fields)
    if chunks is not None:
        must += [{"is_empty": {"key": "section_id"}}, {"key": "chunk_id", "match": {"any": chunks}}]

    def accepts(row):
        return (all(row.get(k) == v for k, v in fields.items())
                and (chunks is None or (not row.get("section_id") and row["chunk_id"] in chunks)))

    return {"must": must}, accepts, fields | {"window_chunks": chunks}


def _encode(start, deadline, cancelled):
    with requests.Session() as session:
        session.trust_env = False
        document_access.check()
        return retrieval.encode_query(session, start["quote"], deadline=deadline, cancelled=cancelled)


def _search(route, snapshot, branch, user, scope, ready, vectors, deadline):
    document_access.check()
    start = branch["start"]
    if route == "local":
        filters, accepts, details = _local(snapshot, branch, user, ready)
    else:
        filters, accepts, details = _corpus(scope, ready)
    if details.get("window_chunks") == []:
        return details, []
    filters["must_not"] = _match(section_archived=True)
    seed = {}
    if "collection" in start:
        seed["collection"] = start["collection"]
        for key in ("document_id", "talk_id", "source_revision", "chunk_id"):
            if start["source"].get(key) is not None:
                seed[key] = start["source"][key]
        filters["must_not"].append({"must": _match(**seed)})
    limit = branch["retrieval"]["effective"]["semantic_depth"]
    dense, sparse, _ = vectors
    query = retrieval.passage_query(dense, sparse, filters, limit)
    with requests.Session() as session:
        session.trust_env = False
        points = retrieval.query_points(session, query, deadline=deadline)
    document_access.check()
    hits = []
    for rank, point in enumerate(points[:limit], 1):
        row = point["payload"]
        if (row.get("section_archived") or not row.get("source_revision") or not accepts(row)
                or (seed and all(row.get(k) == v for k, v in seed.items()))):
            continue
        hits.append((row, {"route": route, "rank": rank, "score": point.get("score"),
                           "point_id": str(point["id"])}))
    return details, hits


async def _route(name, deadline, *args):
    step = {"route": name, "started_at": audit.now(), "outcome": "complete"}
    hits = []
    try:
        async with asyncio.timeout(deadline - monotonic()):
            step["scope"], hits = await asyncio.to_thread(_search, name, *args, deadline)
    except (TimeoutError, requests.Timeout):
        step["outcome"] = "timeout"
    except (HTTPException, *retrieval._SERVICE_ERRORS) as exc:
        _LOG.warning("Delve %s search unavailable", name, exc_info=True)
        step["outcome"] = "timeout" if isinstance(exc.__cause__, requests.Timeout) else "unavailable"
    step.update(ended_at=audit.now(), count=len(hits))
    return step, hits


def _merge(snapshot, results):
    # Reuse inherited full passages (and their citation numbers). A graph
    # quotation can be narrower than the chunk containing it.
    existing = {(_identity(p["collection"], p["source"]), p["quote"]): p["id"]
                for p in snapshot["result"]["passages"] if p.get("source", {}).get("chunk_id")}
    titles = {key: doc["title"] for group in ("documents", "graph_documents")
              for key, doc in snapshot["settings"].get(group, {}).items()}
    if any(row["collection"] == "imported" for _, hits in results for row, _ in hits):
        titles.update(source_titles(import_root()))
    matches, passages = {}, []
    for _, hits in results:
        for row, route in hits:
            key = _identity(row["collection"], row)
            if key not in matches:
                pid = existing.get((key, row["text"]))
                if pid is None:
                    pid = "delve-" + audit.version(key)
                    passages.append(retrieval._passage(pid, row, "semantic", titles))
                matches[key] = {"passage_id": pid, "routes": []}
            routes = matches[key]["routes"]
            if not any(r["route"] == route["route"] and r.get("via") == route.get("via") for r in routes):
                routes.append(route)
    return list(matches.values()), passages


async def _counterarguments(snapshot, branch, user, scope, ready, deadline, cancelled):
    question = branch["question"]
    query = f"Counterarguments, objections and contrary evidence concerning {question}\n{branch['start']['quote']}"
    try:
        async with asyncio.timeout(deadline - monotonic()):
            vectors = await asyncio.to_thread(_encode, {"quote": query}, deadline, cancelled)
        result = await _route("counterarguments", deadline, snapshot, branch, user, scope, ready, vectors)
    except (TimeoutError, requests.Timeout):
        result = ({"route": "counterarguments", "outcome": "timeout", "count": 0}, [])
    except retrieval._SERVICE_ERRORS:
        result = ({"route": "counterarguments", "outcome": "unavailable", "count": 0}, [])
    result[0]["input_version"] = audit.version(query)
    return result


async def references(branch, scope, ready, deadline):
    """Search the current question independently of the starting quotation."""
    step = {"route": "reference", "started_at": audit.now(), "outcome": "complete"}
    hits = []
    try:
        async with asyncio.timeout(deadline - monotonic()):
            ids = await asyncio.to_thread(source_catalog.scripture_ids, branch.get("question", ""),
                                          set(scope.collections).intersection(ready))
            if not ids:
                return []
            step["scope"] = {"requested": len(ids)}
            with requests.Session() as session:
                session.trust_env = False
                points = await asyncio.to_thread(retrieval.reference_points, session, ids, deadline=deadline)
            for rank, point in enumerate(points, 1):
                row = point["payload"]
                if row.get("source_revision"):
                    hits.append((row, {"route": "reference", "rank": rank, "point_id": str(point["id"])}))
            if len(hits) < len(ids):
                step["outcome"] = "partial"
    except (TimeoutError, requests.Timeout):
        step["outcome"] = "timeout"
    except retrieval._SERVICE_ERRORS:
        step["outcome"] = "unavailable"
    step.update(ended_at=audit.now(), count=len(hits))
    return [(step, hits)]


async def search(snapshot, branch, user, scope, *, ready=None, deadline=None, cancelled=None):
    settings = branch["retrieval"]["effective"]
    deadline = deadline or monotonic() + settings["time_limit_seconds"]
    start = branch["start"]
    record = {"revision_id": branch["revision_id"], "started_at": audit.now(),
              "counterarguments": branch.get("counterarguments", False),
              "input_version": audit.version(start), "matches": [], "passages": []}
    direct = []
    with document_access.watch(scope.access):
        try:
            async with asyncio.timeout(deadline - monotonic()):
                if ready is None:
                    ready = (await asyncio.to_thread(retrieval.ready_collections)
                             if scope.collections or start["collection"] != "personal" else set())
                direct = await references(branch, scope, ready, deadline)
                vectors = await asyncio.to_thread(_encode, start, deadline, cancelled)
        except (TimeoutError, requests.Timeout):
            record["error"] = "timeout"
        except retrieval._SERVICE_ERRORS:
            record["error"] = "unavailable"
        if "error" in record:
            record["matches"], record["passages"] = _merge(snapshot, direct)
            return record | {"status": "partial" if record["matches"] else "failed",
                             "ended_at": audit.now(), "operations": [step for step, _ in direct]}
        record["encoding"] = {**retrieval._MODEL_METADATA, "dense_model_digest": vectors[2],
                              "method": "reciprocal rank fusion" if vectors[1]["indices"] else "dense"}
        queries = [_route(name, deadline, snapshot, branch, user, scope, ready, vectors)
                   for name in ("local", "corpus")]
        if branch.get("counterarguments"):
            queries.append(_counterarguments(snapshot, branch, user, scope, ready, deadline, cancelled))
        results = direct + await asyncio.gather(*queries)
    record["operations"] = [step for step, hits in results]
    record["matches"], record["passages"] = _merge(snapshot, results)
    completed = sum(op["outcome"] == "complete" for op in record["operations"])
    record["status"] = "complete" if completed == len(results) else "partial" if completed else "failed"
    record["ended_at"] = audit.now()
    return record
