"""Find source collections with complete graph and passage coverage."""

from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
from threading import Lock
from time import monotonic

import requests

from scraper.corpus_queue import DEFAULT_QUEUE, ROOT, STAGES, jobs_in_order, stage_status
from scraper.import_store import import_root, records, source_titles
from scraper.index_qdrant import _conference_passages
from scraper.study_ui import scripture_refs
from scraper.study_ui.graph import PassageGraph

_CONFERENCE = "general-conference"
_CATALOG_LOCK = Lock()


def source_key(collection: str, document_id: str | None) -> str:
    # Uploaded files share one physical collection, but publish independently.
    return f"imported:{document_id}" if collection == "imported" else collection


@lru_cache(maxsize=512)
def _corpus(path: Path, _modified: int):
    corpus = json.loads(path.read_text(encoding="utf-8"))
    grouped = defaultdict(set)
    for passage in corpus["chunks"]:
        key = source_key(passage["collection"], passage.get("document_id"))
        grouped[key].add(passage["id"])
    titles = {source_key("imported", doc["id"]): doc["title"] for doc in corpus.get("documents", [])
              if doc["collection"] == "imported"}
    return dict(grouped), titles, scripture_refs.index(corpus["chunks"])


def scripture_ids(question, collections):
    if not scripture_refs.COLLECTIONS.intersection(collections) or not any(c.isdigit() for c in question):
        return {}
    paths = [ROOT / "data/retrieval/corpus.json", *(job / "corpus.json" for job in jobs_in_order(DEFAULT_QUEUE))]
    indexes = (_corpus(path, path.stat().st_mtime_ns)[2] for path in paths if path.is_file())
    return scripture_refs.resolve(question, collections, indexes)


def imported_titles(keys) -> dict[str, str]:
    wanted = {key for key in keys if key.startswith("imported:")}
    if not wanted:
        return {}
    root = import_root()
    renamed = source_titles(root)
    names = {r["corpus_job"]: renamed[r["id"]] for _, r in records(root)
             if r.get("corpus_job") and r["id"] in renamed}
    result = {}
    for job in jobs_in_order(DEFAULT_QUEUE):
        path = job / "corpus.json"
        _, titles, _ = _corpus(path, path.stat().st_mtime_ns)
        for key in wanted.intersection(titles):
            result[key] = names.get(job.name, titles[key]) if len(titles) == 1 else titles[key]
    return dict(sorted(result.items(), key=lambda item: (item[1].casefold(), item[0])))


def _published() -> frozenset[str]:
    return frozenset(r["corpus_job"] for _, r in records(import_root())
                     if r.get("corpus_job") and r.get("neo4j") == "done")


@lru_cache(maxsize=1)
def _conference_export(path: Path, _modified: int) -> tuple[int, set[str]]:
    graph = json.loads(path.read_text(encoding="utf-8"))
    if graph.get("failed_chunks") or graph["chunks_processed"] != graph["chunks_total"]:
        return 0, set()
    return graph["chunks_total"], {talk["id"] for talk in graph["talks"]}


@lru_cache(maxsize=1)
def _conference_ids(path: Path, _modified: int) -> tuple[set[str], set[str]]:
    points, talks = set(), set()
    for point_id, passage in _conference_passages(path):
        points.add(point_id)
        talks.add(passage["talk_id"])
    return points, talks


def _inventory(supported: frozenset[str], published: frozenset[str]) -> tuple[dict[str, set[str]], set[str]]:
    expected = defaultdict(set)
    blocked = set()
    legacy = ROOT / "data/retrieval/corpus.json"
    if legacy.is_file():
        for source, ids in _corpus(legacy, legacy.stat().st_mtime_ns)[0].items():
            expected[source].update(ids)

    for job in jobs_in_order(DEFAULT_QUEUE):
        path = job / "corpus.json"
        groups, _, _ = _corpus(path, path.stat().st_mtime_ns)
        if job.name not in published or any(stage_status(job, stage) != "done" for stage in STAGES):
            blocked.update(groups)
            continue
        for source, ids in groups.items():
            expected[source].update(ids)

    expected.pop(_CONFERENCE, None)
    talks = set()
    graph = ROOT / "data/knowledge-graph/knowledge-graph-backfill.json"
    corpus = ROOT / "data/all-talks.json"
    if _CONFERENCE in supported and _CONFERENCE not in blocked and graph.is_file() and corpus.is_file():
        total, extracted_talks = _conference_export(graph, graph.stat().st_mtime_ns)
        if total:
            points, talks = _conference_ids(corpus, corpus.stat().st_mtime_ns)
            if len(points) == total and talks <= extracted_talks:
                expected[_CONFERENCE] = points

    return {source: ids for source, ids in expected.items() if ids and source not in blocked
            and source.partition(":")[0] in supported}, talks


def _indexed(session: requests.Session, index: str, source: str, ids: set[str]) -> bool:
    collection, _, document = source.partition(":")
    must = [{"has_id": sorted(ids)}, {"key": "collection", "match": {"value": collection}}]
    if document:
        must.append({"key": "document_id", "match": {"value": document}})
    response = session.post(f"{index}/points/count", timeout=(2, 4), json={
        "exact": True, "filter": {"must": must},
    })
    response.raise_for_status()
    return response.json()["result"]["count"] == len(ids)


@lru_cache(maxsize=4)
def _ready(supported: frozenset[str], index: str, _window: int, published: frozenset[str]) -> frozenset[str]:
    expected, talks = _inventory(supported, published)
    if not expected:
        return frozenset()
    with requests.Session() as session:
        session.trust_env = False
        db = PassageGraph(session)
        chunks = db.published_chunks(list(expected.keys() - {_CONFERENCE}))
        graph_ready = {source for source, ids in expected.items() if ids <= chunks.get(source, set())}
        if _CONFERENCE in expected and talks <= db.published_talks():
            graph_ready.add(_CONFERENCE)
        return frozenset(source for source in graph_ready if _indexed(session, index, source, expected[source]))


def ready_collections(supported: frozenset[str], index: str) -> frozenset[str]:
    # Reuse one live inventory across the workspace and its search requests.
    with _CATALOG_LOCK:
        return _ready(supported, index, int(monotonic() // 15), _published())
