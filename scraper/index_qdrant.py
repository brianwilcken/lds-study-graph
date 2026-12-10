"""Index conference talks and prepared corpus passages in local Qdrant."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import textwrap
from collections.abc import Iterator
from itertools import chain, islice
from pathlib import Path
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from scraper.export_neo4j import load_talk_authors
from scraper.knowledge_graph import _load_chunks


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
            "start": chunk.start, "end": chunk.start + len(chunk.text),
        }


def _corpus_passages(path: Path) -> Iterator[tuple[str, dict]]:
    with path.open(encoding="utf-8") as file:
        corpus = json.load(file)
    documents = {doc["id"]: doc for doc in corpus["documents"]}
    for chunk in corpus["chunks"]:
        chunk_id = chunk["id"]
        payload = {key: value for key, value in chunk.items() if key != "id" and value is not None}
        payload["chunk_id"] = chunk_id
        payload["title"] = documents[chunk["document_id"]]["title"]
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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--talks", type=Path, help="Raw conference talks JSON")
    parser.add_argument("--corpus", type=Path, help="Prepared scripture and book corpus JSON")
    parser.add_argument("--qdrant-url", default="http://127.0.0.1:6333")
    parser.add_argument("--collection", default="lds_passages")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-via-windows", action="store_true", help="Use Windows curl.exe from WSL to reach Ollama")
    parser.add_argument("--fastembed-url", default="http://127.0.0.1:8001")
    parser.add_argument("--batch-size", default=16, type=int)
    parser.add_argument("--limit-per-source", type=int, help="Index only the first N chunks of each supplied input")
    args = parser.parse_args(argv)

    sources = []
    if args.talks is not None:
        sources.append(_conference_passages(args.talks))
    if args.corpus is not None:
        sources.append(_corpus_passages(args.corpus))
    if not sources:
        parser.error("provide --talks, --corpus, or both")
    if args.batch_size < 1 or (args.limit_per_source is not None and args.limit_per_source < 1):
        parser.error("batch size and chunk limit must be positive")

    passages = chain.from_iterable(islice(source, args.limit_per_source) for source in sources)
    collection_url = f"{args.qdrant_url.rstrip('/')}/collections/{quote(args.collection, safe='')}"
    ollama_url = args.ollama_url.rstrip("/")
    fastembed_url = args.fastembed_url.rstrip("/")
    points_url = f"{collection_url}/points"
    written = skipped = 0
    try:
        with requests.Session() as session:
            session.trust_env = False
            adapter = HTTPAdapter(max_retries=Retry(
                total=4, backoff_factor=2, allowed_methods={"GET", "POST", "PUT"},
                status_forcelist=(429, 502, 503, 504),
            ))
            session.mount("http://", adapter)
            session.mount("https://", adapter)
            tags = _ollama_request(session, f"{ollama_url}/api/tags", args.ollama_via_windows)["models"]
            digest = next((model["digest"] for model in tags if model["name"] == DENSE_MODEL), None)
            if not digest:
                raise ValueError(f"Ollama at {ollama_url} does not list {DENSE_MODEL}")
            _ensure_collection(session, collection_url, {**_MODEL_METADATA, "dense_model_digest": digest})
            while batch := dict(islice(passages, args.batch_size)):
                for payload in batch.values():
                    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    payload["content_hash"] = hashlib.sha256(serialized.encode()).hexdigest()
                response = session.post(points_url, json={"ids": list(batch), "with_payload": ["content_hash"]},
                                        timeout=_TIMEOUT)
                response.raise_for_status()
                saved = {point["id"]: (point.get("payload") or {}).get("content_hash")
                         for point in response.json()["result"]}
                pending = {point_id: payload for point_id, payload in batch.items()
                           if saved.get(point_id) != payload["content_hash"]}
                skipped += len(batch) - len(pending)
                if not pending:
                    continue
                texts = [payload["text"] for payload in pending.values()]
                if any(not text.strip() for text in texts):
                    raise ValueError("The input contains a chunk with no text")
                dense = _dense_vectors(session, ollama_url, texts, args.ollama_via_windows)
                sparse = _sparse_vectors(session, fastembed_url, texts)
                points = [{"id": point_id, "payload": payload, "vector": {"dense": d, "sparse": s}}
                          for (point_id, payload), d, s in zip(pending.items(), dense, sparse)]
                response = session.put(points_url, params={"wait": "true"}, json={"points": points}, timeout=_TIMEOUT)
                response.raise_for_status()
                if response.json()["result"]["status"] != "completed":
                    raise RuntimeError("Qdrant did not confirm the upsert")
                written += len(points)
                print(f"{args.collection}: indexed {written:,}, reused {skipped:,}", flush=True)
    except requests.HTTPError as exc:
        parser.exit(1, f"{parser.prog}: {exc}. {exc.response.text[:500]}\n")
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Finished {args.collection}: indexed {written:,}, reused {skipped:,}.")


if __name__ == "__main__":
    main()
