"""Index conference talks and prepared corpus passages in local Qdrant."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import textwrap
import time
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from itertools import chain, islice
from pathlib import Path
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from scraper.export_neo4j import load_talk_authors
from scraper.knowledge_graph import _load_chunks
from scraper.passage_progress import save_count
from scraper.pipeline_control import JobPaused, PAUSED_EXIT, PauseFiles, pause_requested
from scraper.source_history import metadata
from scraper.sections import SECTION_FIELDS
from scraper.study_ui import ask_workers
from scripts.cluster_hosts import EMBEDDING_FALLBACK, EMBEDDING_PRIMARY, embedding_endpoints, worker_label
from scripts.worker_pools import POLL_SECONDS, worker_pool


DENSE_MODEL = "bge-m3:latest"
SPARSE_MODEL = "prithivida/Splade_PP_en_v1"
DENSE_SIZE = 1024
SPARSE_WINDOW_CHARS = 480
SPARSE_REQUEST_SIZE = 16
_MODEL_METADATA = {
    "dense_model": DENSE_MODEL,
    "sparse_model": SPARSE_MODEL,
    "sparse_window_chars": SPARSE_WINDOW_CHARS,
}
_TIMEOUT = (5, 180)
_WORKER_RECHECK = 15
_FALLBACK_DRAIN_WAIT = 60
_WORKER_ERRORS = (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError, RuntimeError)


def _conference_passages(path: Path) -> Iterator[tuple[str, dict]]:
    authors = load_talk_authors([path])
    chunks = _load_chunks([path], 4800, 400, None)
    chunks.sort(key=lambda chunk: chunk.talk["conference"], reverse=True)
    for chunk in chunks:
        talk = chunk.talk
        point_id = str(uuid5(NAMESPACE_URL, f"general-conference:{chunk.id}"))
        yield point_id, {
            "kind": "conference_talk", "collection": "general-conference", "chunk_id": chunk.id,
            "talk_id": talk["id"], "text": chunk.text, "title": talk["title"],
            "author": talk["author"] or authors.get(talk["url"], ""), "url": talk["url"],
            "conference": talk["conference"], "session": talk["session"],
            "start": chunk.start, "end": chunk.start + len(chunk.text), "passage_order": chunk.passage_order,
            **{key: talk[key] for key in SECTION_FIELDS},
        }


def _corpus_passages(path: Path, library_revision: str | None = None) -> Iterator[tuple[str, dict]]:
    with path.open(encoding="utf-8") as file:
        corpus = json.load(file)
    if library_revision is not None:
        from scraper.corpus_queue import validate_library_corpus

        validate_library_corpus(corpus, path.parent.name, library_revision)
    elif any(doc["collection"] == "personal" for doc in corpus["documents"]):
        raise ValueError("Index personal documents through the library scheduler")
    documents = {doc["id"]: doc for doc in corpus["documents"]}
    for chunk in corpus["chunks"]:
        chunk_id = chunk["id"]
        payload = {key: value for key, value in chunk.items() if key != "id" and value is not None}
        payload["chunk_id"] = chunk_id
        document = documents[chunk["document_id"]]
        payload["title"] = document["title"]
        if library_revision is not None:
            payload["source_revision"] = library_revision
        payload.update(metadata(document))
        for key in ("publisher", "publication_date", "publication_place", "accessed", "delivery_date"):
            if document.get(key):
                payload[key] = document[key]
        yield chunk_id, payload


def _ensure_collection(session: requests.Session, url: str, model_metadata: dict) -> None:
    response = session.get(url, timeout=_TIMEOUT)
    if response.status_code == 404:
        created = session.put(url, json={
            "vectors": {"dense": {"size": DENSE_SIZE, "distance": "Cosine"}},
            "sparse_vectors": {"sparse": {}}, "metadata": model_metadata,
        }, timeout=_TIMEOUT)
        if created.status_code != 409:
            created.raise_for_status()
        response = session.get(url, timeout=_TIMEOUT)
    response.raise_for_status()
    _validate_collection_config(response.json()["result"]["config"], url, model_metadata)


def _validate_collection_config(config: dict, url: str, model_metadata: dict) -> None:
    params = config["params"]
    dense = (params.get("vectors") or {}).get("dense", {})
    sparse = (params.get("sparse_vectors") or {}).get("sparse")
    metadata = config.get("metadata") or {}
    if (dense.get("size") != DENSE_SIZE or dense.get("distance") != "Cosine"
            or sparse is None or sparse.get("modifier") not in (None, "none")
            or any(metadata.get(key) != value for key, value in model_metadata.items())):
        raise ValueError(f"Collection {url} has a different embedding configuration. Choose another collection name.")


def _ollama_request(
    session: requests.Session, url: str, via_windows: bool, payload: dict | None = None,
    *, timeout: tuple[int, int] = _TIMEOUT,
) -> dict:
    if via_windows:
        command = ["curl.exe", "--noproxy", "*", "-fsS", "--max-time", "180"]
        if payload is not None:
            command.extend(["-H", "Content-Type: application/json", "--data-binary", "@-"])
        result = subprocess.run(
            [*command, url], input=json.dumps(payload).encode() if payload is not None else b"",
            capture_output=True, timeout=190,
        )
        if result.returncode:
            raise RuntimeError(f"Windows Ollama request failed: {result.stderr.decode(errors='replace').strip()}")
        return json.loads(result.stdout)
    response = session.request("GET" if payload is None else "POST", url, json=payload, timeout=timeout)
    response.raise_for_status()
    return response.json()


def _dense_vectors(
    session: requests.Session, url: str, texts: list[str], via_windows: bool,
    *, timeout: tuple[int, int] = _TIMEOUT,
) -> list[list[float]]:
    payload = {"model": DENSE_MODEL, "input": texts, "truncate": False}
    vectors = _ollama_request(session, f"{url}/api/embed", via_windows, payload, timeout=timeout)["embeddings"]
    if len(vectors) != len(texts) or any(
        len(vector) != DENSE_SIZE or not all(map(math.isfinite, vector)) for vector in vectors
    ):
        raise ValueError("Ollama returned invalid dense vectors for this batch")
    return vectors


def _sparse_vectors(
    session: requests.Session, url: str, texts: list[str], *, input_type: str = "passage",
    timeout: tuple[int, int] = _TIMEOUT,
) -> list[dict]:
    # Use every part of a long chunk despite the sparse encoder's token limit.
    windows = [textwrap.wrap(text, width=SPARSE_WINDOW_CHARS, break_on_hyphens=False) for text in texts]
    flattened = list(chain.from_iterable(windows))
    rows = []
    for start in range(0, len(flattened), SPARSE_REQUEST_SIZE):
        batch = flattened[start:start + SPARSE_REQUEST_SIZE]
        try:
            response = session.post(f"{url}/v1/sparse-embeddings",
                                    json={"input": batch, "input_type": input_type}, timeout=timeout)
            response.raise_for_status()
        except requests.RequestException as exc:
            detail = f" {exc.response.text[:500]}" if exc.response is not None else ""
            raise RuntimeError(
                f"FastEmbed sparse request for windows {start + 1}–{start + len(batch)} failed: {exc}.{detail}"
            ) from exc
        data = response.json()
        vectors = data["data"]
        if data["model"] != SPARSE_MODEL or len(vectors) != len(batch):
            raise ValueError("FastEmbed returned the wrong sparse model or number of vectors")
        if any(row["index"] != index for index, row in enumerate(vectors)):
            raise ValueError("FastEmbed returned invalid sparse vector positions")
        rows.extend(vectors)
    vectors = []
    offset = 0
    for window in windows:
        weights = {}
        for row in rows[offset:offset + len(window)]:
            if len(row["indices"]) != len(row["values"]):
                raise ValueError("FastEmbed returned mismatched sparse indices and values")
            for term, value in zip(row["indices"], row["values"]):
                if type(term) is not int or term < 0 or not math.isfinite(value):
                    raise ValueError("FastEmbed returned an invalid sparse index or value")
                weights[term] = max(value, weights.get(term, value))
        offset += len(window)
        indices = sorted(weights)
        vectors.append({"indices": indices, "values": [weights[term] for term in indices]})
    return vectors


def _session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    adapter = HTTPAdapter(max_retries=Retry(
        total=4, backoff_factor=2, allowed_methods={"GET", "POST", "PUT"},
        status_forcelist=(429, 502, 503, 504),
    ))
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


def payload_digest(payload: dict) -> str:
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()


def _pending_batches(session, points_url, passages, batch_size):
    while batch := dict(islice(passages, batch_size)):
        for payload in batch.values():
            payload["content_hash"] = payload_digest(payload)
        response = session.post(points_url, json={
            "ids": list(batch), "with_payload": ["content_hash", "section_archived"],
        }, timeout=_TIMEOUT)
        response.raise_for_status()
        saved = {point["id"]: point.get("payload") or {} for point in response.json()["result"]}
        pending = {point_id: payload for point_id, payload in batch.items()
                   if saved.get(point_id, {}).get("content_hash") != payload["content_hash"]}
        for point_id in pending:
            if saved.get(point_id, {}).get("section_archived"):
                raise ValueError(f"Cannot overwrite archived citation {point_id}. Use a separate passage ID.")
        yield pending, len(batch) - len(pending)


def _scan_existing_points(session, points_url, passages, pause_files=()):
    """Count matching points up front so a resumed job starts at its saved count."""
    pending_points = {}
    reused = 0
    for pending, found in _pending_batches(session, points_url, passages, 512):
        if pause_requested(pause_files):
            raise JobPaused
        pending_points.update(pending)
        reused += found
    return pending_points, reused


def _embedding_batches(pending_points, batch_size):
    pending = iter(pending_points.items())
    while batch := dict(islice(pending, batch_size)):
        yield batch, 0


def _embed_batch(worker, pending, via_windows, *, cluster=False):
    ollama_url, fastembed_url = worker
    texts = [payload["text"] for payload in pending.values()]
    if any(not text.strip() for text in texts):
        raise ValueError("The input contains a chunk with no text")
    with (requests.Session() if cluster else _session()) as session:
        session.trust_env = False
        timeout = (4, 45) if cluster else _TIMEOUT
        dense = _dense_vectors(session, ollama_url, texts, via_windows, timeout=timeout)
        sparse = _sparse_vectors(session, fastembed_url, texts, timeout=timeout)
    return [{"id": point_id, "payload": payload, "vector": {"dense": d, "sparse": s}}
            for (point_id, payload), d, s in zip(pending.items(), dense, sparse, strict=True)]


def _dense_digest(session, url, via_windows=False, *, timeout=_TIMEOUT):
    models = _ollama_request(session, f"{url}/api/tags", via_windows, timeout=timeout)["models"]
    digest = next((model["digest"] for model in models if model["name"] == DENSE_MODEL), None)
    if not digest:
        raise ValueError(f"Ollama at {url} does not list {DENSE_MODEL}")
    return digest


def _worker_ready(worker, digest):
    dense, sparse = worker
    with requests.Session() as session:
        session.trust_env = False
        try:
            if _dense_digest(session, dense, timeout=(2, 3)) != digest:
                return False
            response = session.get(f"{sparse}/health", timeout=(2, 3))
            response.raise_for_status()
            return response.json()["models"]["sparse"] == SPARSE_MODEL
        except _WORKER_ERRORS:
            return False


def _cluster_digest(session, collection_url, workers):
    response = session.get(collection_url, timeout=_TIMEOUT)
    if response.status_code != 404:
        response.raise_for_status()
        digest = response.json()["result"]["config"]["metadata"].get("dense_model_digest")
        if not digest:
            raise ValueError("The Qdrant collection is missing its BGE-M3 model digest")
        return digest
    with requests.Session() as probe:
        probe.trust_env = False
        for dense, _ in workers:
            try:
                return _dense_digest(probe, dense, timeout=(2, 3))
            except _WORKER_ERRORS:
                continue
    raise RuntimeError("A compatible BGE-M3 worker is required to create the Qdrant collection")


def _fallback_batch(workers, pending, digest):
    with ThreadPoolExecutor(max_workers=len(workers)) as pool:
        eligible = [worker for worker, ready in zip(
            workers, pool.map(lambda worker: _worker_ready(worker, digest), workers), strict=True
        ) if ready]
    for worker in eligible:
        try:
            with ask_workers.reserve((worker[0],), task="Qdrant fallback embeddings",
                                     deadline=time.monotonic() + _FALLBACK_DRAIN_WAIT):
                return worker, _embed_batch(worker, pending, False, cluster=True)
        except _WORKER_ERRORS as exc:
            print(f"{worker_label(worker[0])} could not embed the fallback batch. {exc}", flush=True)
    raise RuntimeError("No compatible fallback embedding worker is available")


def _index_batches(session, points_url, batches, workers, via_windows, collection, *,
                   initial_reused=0, report: Callable[[int], None] | None = None,
                   pause_files: tuple[Path, ...] | PauseFiles = (), fallback_workers=(), digest=None):
    written = 0
    skipped = initial_reused
    retry_batches = deque()

    def next_batch():
        nonlocal skipped
        if retry_batches:
            return retry_batches.popleft()
        for pending, reused in batches:
            skipped += reused
            if pending:
                return pending
        return None

    cluster = bool(fallback_workers)
    with worker_pool(f"Qdrant embeddings / {collection}", workers) as controls, \
            ThreadPoolExecutor(max_workers=len(workers) + int(cluster)) as pool:
        active = {}
        available = deque(() if cluster else workers)
        retry_at = dict.fromkeys(workers, 0) if cluster else {}
        probes = {}
        pending = None
        fallback_at = 0
        while True:
            paused = pause_requested(pause_files)
            if paused and not active:
                raise JobPaused
            if pending is None and not paused:
                pending = next_batch()
            if pending is None and not active:
                break
            if not paused and pending is not None:
                for worker, deadline in list(retry_at.items()):
                    if time.monotonic() >= deadline:
                        del retry_at[worker]
                        probes[pool.submit(_worker_ready, worker, digest)] = worker
            for _ in range(len(available)):
                if paused or pause_requested(pause_files):
                    break
                if pending is None:
                    pending = next_batch()
                if pending is None:
                    break
                worker = available.popleft()
                if not controls.start(worker, f"batch of {len(pending)} passages"):
                    available.append(worker)
                    continue
                options = {"cluster": True} if cluster else {}
                active[pool.submit(_embed_batch, worker, pending, via_windows, **options)] = (worker, pending)
                pending = None
            if (cluster and pending and not (available or active or probes)
                    and time.monotonic() >= fallback_at and not pause_requested(pause_files)):
                active[pool.submit(_fallback_batch, fallback_workers, pending, digest)] = (None, pending)
                pending = None
            if not (active or probes):
                time.sleep(POLL_SECONDS)
                continue
            completed, _ = wait(active.keys() | probes.keys(), timeout=POLL_SECONDS, return_when=FIRST_COMPLETED)
            for future in completed:
                if future in probes:
                    worker = probes.pop(future)
                    if future.result():
                        controls.finish(worker)
                        available.append(worker)
                    else:
                        controls.finish(worker, offline=True)
                        retry_at[worker] = time.monotonic() + _WORKER_RECHECK
                    continue
                worker, batch = active.pop(future)
                try:
                    points = future.result()
                    endpoint, points = points if worker is None else (worker, points)
                except _WORKER_ERRORS as exc:
                    if not cluster and not (active or available):
                        raise
                    if worker is None:
                        fallback_at = time.monotonic() + _WORKER_RECHECK
                        label = "Embedding fallback"
                    else:
                        if cluster:
                            controls.finish(worker, offline=True)
                            retry_at[worker] = time.monotonic() + _WORKER_RECHECK
                        else:
                            controls.retire(worker)
                        label = worker_label(worker[0])
                    print(f"{label} could not embed the batch. Requeued {len(batch)} passages. {exc}", flush=True)
                    retry_batches.append(batch)
                    continue
                response = session.put(points_url, params={"wait": "true"}, json={"points": points}, timeout=_TIMEOUT)
                response.raise_for_status()
                if response.json()["result"]["status"] != "completed":
                    raise RuntimeError("Qdrant did not confirm the upsert")
                written += len(points)
                if report is not None:
                    report(written + skipped)
                if worker is not None:
                    controls.finish(worker)
                    available.append(worker)
                worker_note = f" via {worker_label(endpoint[0])}" if cluster or len(workers) > 1 else ""
                print(f"{collection}: indexed {written:,}, reused {skipped:,}{worker_note}", flush=True)
    return written, skipped


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--talks", type=Path, help="Raw conference talks JSON")
    parser.add_argument("--corpus", type=Path, help="Prepared scripture and book corpus JSON")
    parser.add_argument("--qdrant-url", default=os.getenv("LDS_STUDY_QDRANT_URL", "http://127.0.0.1:6333"))
    parser.add_argument("--collection", default=os.getenv("LDS_STUDY_QDRANT_COLLECTION", "lds_passages"))
    parser.add_argument("--library-revision", help=argparse.SUPPRESS)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-via-windows", action="store_true", help="Use Windows curl.exe from WSL to reach Ollama")
    parser.add_argument("--fastembed-url", default="http://127.0.0.1:8001")
    parser.add_argument("--worker", action="append", nargs=2, metavar=("OLLAMA_URL", "FASTEMBED_URL"),
                        help="Repeat to distribute embedding batches across endpoint pairs")
    parser.add_argument("--cluster-workers", action="store_true",
                        help="Use the primary embedding services, then the configured fallback pool")
    parser.add_argument("--batch-size", default=16, type=int)
    parser.add_argument("--limit-per-source", type=int, help="Index only the first N chunks of each supplied input")
    parser.add_argument("--progress-file", type=Path, help="Write the number of indexed passages to this file")
    parser.add_argument("--pause-file", type=Path, action="append", default=[])
    parser.add_argument("--intake-job", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    sources = []
    if args.talks is not None:
        sources.append(_conference_passages(args.talks))
    if args.corpus is not None:
        sources.append(_corpus_passages(args.corpus, args.library_revision))
    if not sources:
        parser.error("provide --talks, --corpus, or both")
    if args.batch_size < 1 or (args.limit_per_source is not None and args.limit_per_source < 1):
        parser.error("batch size and chunk limit must be positive")
    if args.worker and args.ollama_via_windows:
        parser.error("--worker requires direct access to its Ollama endpoints")
    if args.cluster_workers and (args.worker or args.ollama_via_windows):
        parser.error("--cluster-workers uses its configured direct endpoints")

    passages = chain.from_iterable(islice(source, args.limit_per_source) for source in sources)
    collection_url = f"{args.qdrant_url.rstrip('/')}/collections/{quote(args.collection, safe='')}"
    workers = list(dict.fromkeys((dense.rstrip("/"), sparse.rstrip("/"))
                                for dense, sparse in (args.worker or [(args.ollama_url, args.fastembed_url)])))
    fallback_workers = ()
    if args.cluster_workers:
        workers = embedding_endpoints(EMBEDDING_PRIMARY)
        fallback_workers = embedding_endpoints(EMBEDDING_FALLBACK)
    points_url = f"{collection_url}/points"
    pause_files = PauseFiles(tuple(args.pause_file), args.intake_job)
    try:
        if pause_requested(pause_files):
            raise JobPaused
        with _session() as session:
            if args.cluster_workers:
                digest = _cluster_digest(session, collection_url, (*workers, *fallback_workers))
            else:
                digests = {_dense_digest(session, url, args.ollama_via_windows) for url, _ in workers}
                if len(digests) != 1:
                    raise ValueError("Embedding workers have different BGE-M3 model digests")
                digest = digests.pop()
            _ensure_collection(session, collection_url, {**_MODEL_METADATA, "dense_model_digest": digest})
            reused = 0
            report = None
            if args.progress_file is not None:
                def report(completed: int) -> None:
                    save_count(args.progress_file, completed)

                pending, reused = _scan_existing_points(session, points_url, passages, pause_files)
                report(reused)
                batches = _embedding_batches(pending, args.batch_size)
            else:
                batches = _pending_batches(session, points_url, passages, args.batch_size)
            written, skipped = _index_batches(session, points_url, batches, workers,
                                              args.ollama_via_windows, args.collection,
                                              initial_reused=reused, report=report, pause_files=pause_files,
                                              fallback_workers=fallback_workers, digest=digest)
    except JobPaused:
        parser.exit(PAUSED_EXIT, "Paused with confirmed Qdrant upserts saved.\n")
    except requests.HTTPError as exc:
        parser.exit(1, f"{parser.prog}: {exc}. {exc.response.text[:500]}\n")
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Finished {args.collection}: indexed {written:,}, reused {skipped:,}.")


if __name__ == "__main__":
    main()
