"""Reconcile section metadata in Qdrant and Neo4j. Read-only unless --apply is supplied."""

from collections import Counter, defaultdict
from contextlib import ExitStack
import argparse
import fcntl
from itertools import groupby, islice
import json
from pathlib import Path
import sqlite3

from scraper import corpus_queue, import_store, index_qdrant, library_store, mcconkie_corpus, section_plan
from scraper.build_corpus import corpus_groups
from scraper.sections import SECTION_FIELDS
from scraper.study_ui.graph import PassageGraph
from scraper.study_ui.retrieval import _index_url
from scripts.cluster_hosts import EMBEDDING_PRIMARY, EMBEDDING_FALLBACK, embedding_endpoints

_DATA = corpus_queue.ROOT / "data"
_READ = """
UNWIND $ids AS id
MATCH (d:CorpusDocument)-[:HAS_CHUNK]->(c:CorpusChunk {id:id})
OPTIONAL MATCH (c)-[part:SPLIT_INTO]->(p:CorpusChunk)
RETURN c.id AS id, d.id AS owner, d.collection AS collection, d.source_revision AS revision,
       properties(c) AS payload, collect(p{.*, start:part.start, end:part.end}) AS children
"""
_UPDATE = """
UNWIND $rows AS row
MATCH (d:CorpusDocument {id:row.owner,collection:row.collection})-[:HAS_CHUNK]->
      (c:CorpusChunk {id:row.id,document_id:row.owner,collection:row.collection})
WHERE c.text = row.text AND (d.source_revision IS NULL OR d.source_revision = row.metadata.source_revision)
SET d.source_revision = row.metadata.source_revision, d.original_title = row.metadata.original_title,
    c += row.metadata
FOREACH (piece IN row.children |
    MERGE (p:CorpusChunk {id:piece.id, document_id:row.owner, collection:row.collection,
                          source_revision:row.metadata.source_revision, text:piece.text})
    SET p += piece.fields
    MERGE (d)-[:HAS_CHUNK]->(p)
    MERGE (c)-[part:SPLIT_INTO]->(p)
    SET part.start = piece.start, part.end = piece.end)
RETURN count(c) AS updated
"""
_TALKS = """
UNWIND $rows AS row
MATCH (t:ConferenceTalk {id:row.id})
WHERE t.source_revision IS NULL OR t.source_revision = row.id
SET t += row.metadata
RETURN count(t) AS updated
"""


def _matches(payload, fields):
    return all(payload.get(k) == v for k, v in fields.items())


def _verify(payload, target, text):
    expected = target.payload
    if (any(payload.get(k) != expected.get(k) for k in ("collection", "talk_id", "document_id"))
            or payload["text"] != text or payload.get("source_revision") not in (None, target.metadata["source_revision"])):
        raise ValueError(f"Source mismatch at {target.point}. No substitution across editions.")


def _pieces(target):
    for child in target.children:
        fields = {key: value for key, value in target.payload.items()
                  if key not in ("chunk_id", "title", "text", "content_hash")}
        fields.update(child["metadata"])
        yield {k: child[k] for k in ("id", "text", "start", "end")} | {"fields": fields}


class Stores:
    def __init__(self, session, index, *, all_workers=False):
        self.all_workers = all_workers
        self.session = session
        self.graph = PassageGraph(session)
        self.index = index
        self.points = index + "/points"

    def points_by_id(self, ids):
        result = {}
        while group := list(islice(ids, 512)):
            response = self.session.post(self.points, json={"ids": group, "with_payload": True,
                                                           "with_vector": False}, timeout=(3, 60))
            response.raise_for_status()
            result.update((r["id"], r["payload"]) for r in response.json()["result"])
        return result

    def publish_graph(self, rows, conference):
        response = self.session.post(self.graph.url, auth=self.graph.auth, timeout=(3, 90),
                                     allow_redirects=False, json={"statement": _TALKS if conference else _UPDATE,
                                                                 "parameters": {"rows": rows}})
        response.raise_for_status()
        result = response.json()
        if result.get("errors"):
            raise RuntimeError(result["errors"][0]["message"])
        if result["data"]["values"] != [[len(rows)]]:
            raise RuntimeError("Graph changed during publication. Recheck the batch.")

    def publish_fields(self, changes):
        operations = [{"set_payload": {"points": [key], "payload": fields}} for key, fields in changes.items()]
        result = self.session.post(self.points + "/batch", params={"wait": "true"},
                                   json={"operations": operations}, timeout=(5, 180))
        result.raise_for_status()
        receipts = result.json()["result"]
        if len(receipts) != len(changes) or any(r["status"] != "completed" for r in receipts):
            raise RuntimeError("Incomplete Qdrant payload update. Repeat the batch.")

    def embed(self, additions):
        response = self.session.get(self.index, timeout=(3, 10))
        response.raise_for_status()
        config = response.json()["result"]["config"]
        index_qdrant._validate_collection_config(config, self.index, index_qdrant._MODEL_METADATA)
        digest = config["metadata"]["dense_model_digest"]
        if not digest:
            raise ValueError("Missing dense model digest")
        hosts = (*EMBEDDING_PRIMARY, *EMBEDDING_FALLBACK) if self.all_workers else EMBEDDING_PRIMARY
        primary = [w for w in embedding_endpoints(hosts) if index_qdrant._worker_ready(w, digest)]
        if self.all_workers and not primary:
            raise RuntimeError("No compatible embedding workers are ready")
        index_qdrant._index_batches(
            self.session, self.points, index_qdrant._embedding_batches(additions, 16),
            primary, False, "section backfill",
            fallback_workers=() if self.all_workers else embedding_endpoints(EMBEDDING_FALLBACK),
            digest=digest,
        )

    def reconcile(self, batch, *, apply, details=False):
        conference = batch[0].talk_passages is not None
        points = self.points_by_id(key for t in batch for key in [t.point, *(c["id"] for c in t.children)])
        ids = list({t.owner if conference else t.point for t in batch})
        query = ("UNWIND $ids AS id MATCH (t:ConferenceTalk {id:id}) RETURN id, properties(t) AS payload"
                 if conference else _READ)
        nodes = {r["id"]: r for r in self.graph._read(query, ids=ids)}
        additions, changes, graph = {}, {}, {}
        counts = Counter()
        for t in batch:
            key = t.owner if conference else t.point
            passage_only = t.graph_deferred and not conference and not t.children and key not in nodes
            if (key not in nodes and not passage_only) or t.point not in points:
                counts["missing"] += 1
                if details:
                    print("missing", t.point)
                continue
            node = nodes.get(key)
            current = points[t.point]
            _verify(current, t, t.payload["text"])
            if current.get("chunk_id") != t.payload["chunk_id"]:
                raise ValueError(f"Chunk mismatch at {t.point}")
            if current.get("section_archived") and not t.children:
                raise ValueError(f"Missing original split plan for {t.point}")
            # The conference indexer rebuilds its payload from raw talks.
            # Keep its resume hash current. Immutable corpus snapshots retain
            # the original producer hash so replaying them remains a no-op.
            metadata = t.metadata
            if conference:
                metadata = metadata | {"content_hash": index_qdrant.payload_digest(t.payload)}
            if not _matches(current, metadata):
                changes[t.point] = metadata
            if passage_only:
                counts["passage_only"] += 1
            elif conference:
                fields = {k: v for k, v in t.metadata.items() if k in SECTION_FIELDS}
                fields["passage_ids"] = t.talk_passages
                if not _matches(node["payload"], fields):
                    graph[key] = dict(id=key, metadata=fields)
            else:
                _verify(node["payload"], t, t.payload["text"])
                if (node["owner"] != t.owner or node["collection"] != t.payload["collection"]
                        or node["revision"] not in (None, t.metadata["source_revision"])):
                    raise ValueError(f"Graph source mismatch at {t.point}")
                prior = {p["id"]: p for p in node["children"]}
                pieces = list(_pieces(t))
                if prior.keys() - {p["id"] for p in pieces}:
                    raise ValueError(f"Conflicting split at {t.point}")
                needs_graph = node["revision"] is None or not _matches(node["payload"], t.metadata)
                for piece in pieces:
                    pid, text = piece["id"], piece["text"]
                    if pid in prior:
                        _verify(prior[pid], t, text)
                    bounds = {"start": piece["start"], "end": piece["end"]}
                    if not _matches(prior.get(pid, {}), piece["fields"] | bounds):
                        needs_graph = True
                    if pid in points:
                        _verify(points[pid], t, text)
                        if points[pid].get("chunk_id") != pid:
                            raise ValueError(f"Replacement chunk mismatch at {pid}")
                        if not _matches(points[pid], piece["fields"] | {"section_archived": False}):
                            changes[pid] = piece["fields"] | {"section_archived": False}
                    else:
                        payload = current | piece["fields"] | {"chunk_id": pid, "text": text, "section_archived": False}
                        payload.pop("content_hash", None)
                        payload["content_hash"] = index_qdrant.payload_digest(payload)
                        # Keep new vectors hidden until their graph targets exist.
                        additions[pid] = payload | {"section_archived": True}
                        changes[pid] = {"section_archived": False}
                if needs_graph:
                    graph[key] = dict(id=key, owner=t.owner, text=t.payload["text"], collection=t.payload["collection"],
                                      metadata=t.metadata, children=pieces)
            if t.point in changes or key in graph or any(c["id"] in changes for c in t.children):
                counts["affected"] += 1
                counts["split"] += bool(t.children)
                if details:
                    print("change", t.point, *[c["id"] for c in t.children])
            else:
                counts["unchanged"] += 1
        counts.update(graph=len(graph), payloads=len(changes), vectors=len(additions))
        if apply:
            # The two stores are the checkpoints. A restart reads back completed
            # steps and can finish after any partial write without embedding again.
            if additions:
                self.embed(additions)
            if graph:
                self.publish_graph(list(graph.values()), conference)
            if changes:
                self.publish_fields(changes)
        return counts


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def partial_sources(selected):
    """Attach revision and order to legacy passages without splitting or re-extracting."""
    for _, record in import_store.records(import_store.import_root()):
        job = record.get("corpus_job")
        if not job or record.get("neo4j") != "partial":
            continue
        directory = corpus_queue.DEFAULT_QUEUE / "jobs" / job
        if (corpus_queue.stage_status(directory, "graph") != "partial"
                or corpus_queue.stage_status(directory, "embeddings") != "done"):
            continue
        corpus = _load(directory / "corpus.json")
        if selected and not any(d["collection"] in selected for d in corpus["documents"]):
            continue
        corpus_queue.validate_corpus(corpus)
        if any(d["collection"] == "personal" for d in corpus["documents"]):
            raise ValueError("Private sources must be read from the live library registry")
        export = corpus_queue.graph_export(job)
        if record.get("neo4j_graph_version") != corpus_queue.graph_export_version(export):
            raise ValueError(f"Published graph changed for {job[:12]}")
        deferred = {row["chunk_id"] for row in _load(export)["failed_chunks"]}
        # Use immutable passage boundaries. Unknown section boundaries stay
        # unknown and Delve limits local context to verified neighbors.
        targets = list(section_plan.targets(corpus, record={"sha256": record.get("sha256")}, collections=selected))
        for target in targets:
            target.graph_deferred = target.point in deferred
        yield targets


def sources(args):
    selected = args.collection
    if args.partial_only:
        yield from partial_sources(selected)
        return
    if args.talks:
        yield section_plan.talks(args.talks)
        return
    if args.corpus:
        corpus = _load(args.corpus)
        corpus_queue.validate_corpus(corpus)
        if any(d["collection"] == "personal" for d in corpus["documents"]):
            raise ValueError("Private sources must be read from the live library registry")
        fresh = section_plan.grouped(_load(args.structured)) if args.structured else None
        if args.structured and fresh.keys() != section_plan.grouped(corpus).keys():
            raise ValueError("Structured input must cover exactly the original document IDs")
        yield section_plan.targets(corpus, structured=fresh, collections=selected, explicit=bool(args.structured))
        return
    if (not selected or "general-conference" in selected) and (_DATA / "all-talks.json").is_file():
        yield section_plan.talks(_DATA / "all-talks.json")
    root = _DATA / "retrieval"
    legacy = _load(root / "corpus.json") if (root / "corpus.json").is_file() else None
    if legacy and (not selected or any(d["collection"] in selected for d in legacy["documents"])):
        fresh = {d["id"]: (d, rows) for d, rows in corpus_groups(root / "sources")}
        yield section_plan.targets(legacy, structured=fresh, collections=selected)
    prepared = None
    for directory, record in import_store.records(import_store.import_root()):
        job = record.get("corpus_job")
        if not job:
            continue
        path = corpus_queue.DEFAULT_QUEUE / "jobs" / job
        corpus = _load(path / "corpus.json")
        if selected and not any(d["collection"] in selected for d in corpus["documents"]):
            continue
        if record.get("neo4j") != "done" or any(corpus_queue.stage_status(path, s) != "done" for s in corpus_queue.STAGES):
            print(f"Deferred unfinished job {job[:12]} ({len(corpus['chunks'])} passages)")
            continue
        scans = None
        if any(d.get("scan_sha1") for d in corpus["documents"]):
            scans = section_plan.scan_headings(root / "vision-transcriptions")
        replay = None
        if (mcconkie_corpus.DEFAULT_MANIFEST.is_file() and
                any(d["collection"] in ("byu-speeches-mcconkie", "mormon-doctrine-1966") for d in corpus["documents"])):
            if prepared is None:
                corpora, _ = mcconkie_corpus.prepared_corpora(mcconkie_corpus.DEFAULT_MANIFEST)
                prepared = {key: group for data in corpora for key, group in section_plan.grouped(data).items()}
            replay = prepared
        yield section_plan.targets(corpus, directory=directory, record=record, collections=selected,
                                   scans=scans, structured=replay)
    if not selected or "personal" in selected:
        database = library_store.database_path()
        for directory, record in library_store.records(database):
            if record["detached"] or record.get("neo4j") != "done":
                continue
            with library_store.lease(directory) as lease:
                if lease is None or not library_store.attached(database, directory, record["sha256"]):
                    continue
                corpus = _load(directory / "prepared.json")
                corpus_queue.validate_library_corpus(corpus, directory.name, record["sha256"])
                yield section_plan.targets(corpus, directory=directory, record=record)


def run(args):
    totals = defaultdict(Counter)
    batches = 0
    with ExitStack() as stack:
        if args.apply:
            for path in corpus_queue.PIPELINE_LOCKS.values():
                path.parent.mkdir(parents=True, exist_ok=True)
                lock = stack.enter_context(path.open("a"))
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        session = stack.enter_context(index_qdrant._session())
        stores = Stores(session, _index_url(), all_workers=args.all_workers)
        for source in sources(args):
            for collection, group in groupby(source, lambda t: t.payload["collection"]):
                while batch := list(islice(group, args.batch_size)):
                    counts = stores.reconcile(batch, apply=args.apply, details=args.details)
                    totals[collection].update(counts)
                    if counts["affected"] and args.apply:
                        print(f"{collection} updated {totals[collection]['affected']} passages", flush=True)
                    if counts["affected"]:
                        batches += 1
                        if args.max_batches and batches >= args.max_batches:
                            print("Batch limit reached. Repeat the same command to continue.")
                            return totals
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--corpus", type=Path, help="One published central snapshot")
    inputs.add_argument("--talks", type=Path, help="Raw conference talks")
    inputs.add_argument("--partial-only", action="store_true", help="Update metadata for published partial graphs")
    parser.add_argument("--structured", type=Path, help="Reparsed version of --corpus with identical wording")
    parser.add_argument("--collection", action="append", help="Limit by collection, repeatable")
    parser.add_argument("--all-workers", action="store_true", help="Use all compatible cluster embedding hosts for splits")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview changes without writing (default)")
    mode.add_argument("--apply", action="store_true", help="Write changes")
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--max-batches", type=int, help="Stop after this many changed batches")
    parser.add_argument("--details", action="store_true", help="Print affected original and replacement point IDs")
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 512 or args.max_batches is not None and args.max_batches < 1:
        parser.error("Use batches of 1–512 passages and a positive batch limit")
    if args.talks and args.collection and set(args.collection) != {"general-conference"}:
        parser.error("--talks is only for general-conference")
    if args.structured and not args.corpus:
        parser.error("--structured requires --corpus")
    print("Applying section updates" if args.apply else "Section dry run (no writes)")
    try:
        totals = run(args)
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted. Repeat the command to resume from the published records.\n")
    except (OSError, ValueError, RuntimeError, KeyError, sqlite3.Error) as exc:
        parser.exit(1, f"Section backfill stopped. {exc}\n")
    for name, counts in sorted(totals.items()):
        print(name, " ".join(f"{k}={counts[k]}" for k in
                            ("affected", "unchanged", "missing", "split", "vectors", "payloads", "graph", "passage_only")))
    if any(c["missing"] for c in totals.values()):
        parser.exit(1, "Missing published targets were skipped. Check both indexes.\n")


if __name__ == "__main__":
    main()
