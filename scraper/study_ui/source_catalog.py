"""Find source collections with complete graph and passage coverage."""

from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
from threading import Lock
from time import monotonic

import requests

from scraper.corpus_queue import DEFAULT_QUEUE, ROOT, STAGES, jobs_in_order, stage_status
from scraper.import_store import import_root, records
from scraper.index_qdrant import _conference_passages
from scraper.study_ui.graph import PassageGraph

_CONFERENCE = "general-conference"
_CATALOG_LOCK = Lock()


@lru_cache(maxsize=64)
def _corpus_ids(path: Path, _modified: int) -> dict[str, set[str]]:
    passages = json.loads(path.read_text(encoding="utf-8"))["chunks"]
    grouped = defaultdict(set)
    for passage in passages:
        grouped[passage["collection"]].add(passage["id"])
    return dict(grouped)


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


def _inventory(supported: frozenset[str]) -> tuple[dict[str, set[str]], set[str]]:
    expected = defaultdict(set)
    blocked = set()
    legacy = ROOT / "data/retrieval/corpus.json"
    if legacy.is_file():
        for source, ids in _corpus_ids(legacy, legacy.stat().st_mtime_ns).items():
            expected[source].update(ids)

    published = {record.get("corpus_job") for _, record in records(import_root()) if record.get("neo4j") == "done"}
    for job in jobs_in_order(DEFAULT_QUEUE):
        path = job / "corpus.json"
        groups = _corpus_ids(path, path.stat().st_mtime_ns)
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

    return {source: ids for source, ids in expected.items() if source in supported - blocked and ids}, talks


def _indexed(session: requests.Session, index: str, source: str, ids: set[str]) -> bool:
    response = session.post(f"{index}/points/count", timeout=(2, 4), json={
        "exact": True,
        "filter": {"must": [{"has_id": sorted(ids)}, {"key": "collection", "match": {"value": source}}]},
    })
    response.raise_for_status()
    return response.json()["result"]["count"] == len(ids)


@lru_cache(maxsize=4)
def _ready(supported: frozenset[str], index: str, _window: int) -> frozenset[str]:
    expected, talks = _inventory(supported)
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
        return _ready(supported, index, int(monotonic() // 15))
