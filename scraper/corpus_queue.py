"""Queue prepared corpus passages for graph extraction and Qdrant indexing."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import errno
import fcntl
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from uuid import UUID

from scraper import library_store
from scraper.passage_progress import read_count, save_count
from scraper.pipeline_control import PAUSED_EXIT, PAUSED_FILE, job_paused
from scripts.cluster_hosts import WORKERS
from scripts.worker_pools import _process_id

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUEUE = ROOT / "data/retrieval/intake"
STAGES = ("graph", "embeddings")
PIPELINE_LOCKS = {
    "graph": ROOT / "data/knowledge-graph/historical-conference-reports/run.lock",
    "embeddings": ROOT / "data/retrieval/qdrant-index.lock",
}
GRAPH_EXPORTS = ROOT / "data/knowledge-graph/intake"


def validate_corpus(corpus: dict) -> None:
    documents = {}
    for row in corpus["documents"]:
        document_id = row["id"]
        if document_id in documents or not all(row.get(key) for key in ("id", "title", "url", "collection", "kind")):
            raise ValueError("Each document needs a unique ID, title, URL, collection and kind")
        documents[document_id] = row
    seen = set()
    for row in corpus["chunks"]:
        chunk_id = row["id"]
        document = documents[row["document_id"]]
        if str(UUID(chunk_id)) != chunk_id or chunk_id in seen:
            raise ValueError("Each passage needs a unique UUID shared by both stages")
        if not row["text"].strip() or not row["reference"] or not row["url"]:
            raise ValueError(f"Passage {chunk_id} needs text and a citation")
        if any(row[key] != document[key] for key in ("collection", "kind")):
            raise ValueError(f"Passage {chunk_id} does not match its document")
        seen.add(chunk_id)
    if not seen:
        raise ValueError("The corpus has no passages")


def validate_library_corpus(corpus: dict, identifier: str, revision: str) -> None:
    """Bind each private stage to the registry entry and the original snapshot."""
    validate_corpus(corpus)
    document, = corpus["documents"]
    source = f"/api/library/{identifier}/source"
    if (document["collection"] != "personal" or document["id"] != identifier
            or document.get("source_revision") != revision or document["url"] != source
            or any(chunk["url"].partition("#")[0] != source for chunk in corpus["chunks"])):
        raise ValueError("Prepared library passages do not match the registered source")


def library_graph(directory: Path) -> Path:
    return directory / "graph" / "knowledge-graph-corpus.json"


def enqueue(queue: Path, corpus: dict) -> tuple[Path, bool]:
    """Publish a complete, immutable corpus snapshot under its content hash."""
    validate_corpus(corpus)
    if any(doc["collection"] == "personal" for doc in corpus["documents"]):
        raise ValueError("Personal documents cannot enter the central publication queue.")
    content = json.dumps(corpus, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    jobs = queue / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    job = jobs / sha256(content).hexdigest()
    with tempfile.TemporaryDirectory(dir=queue) as temporary:
        staged = Path(temporary) / "job"
        staged.mkdir()
        (staged / "corpus.json").write_bytes(content)
        for stage in STAGES:
            save_count(marker(staged, stage, "progress"), 0)
        try:
            staged.rename(job)
        except OSError as exc:
            if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY) or not (job / "corpus.json").is_file():
                raise
            return job, False
    return job, True


def jobs_in_order(queue: Path) -> list[Path]:
    return sorted((path.parent for path in (queue / "jobs").glob("*/corpus.json")),
                  key=lambda job: (job / "corpus.json").stat().st_mtime_ns)


def marker(job: Path, stage: str, state: str) -> Path:
    return job / f"{stage}.{state}"


def graph_export(job_id: str) -> Path:
    return GRAPH_EXPORTS / job_id / "knowledge-graph-corpus.json"


def graph_export_version(path: Path) -> str:
    info = path.stat()
    return f"{info.st_ino}:{info.st_mtime_ns}:{info.st_size}"


@lru_cache(maxsize=32)
def graph_export_state(path: Path, _version: str) -> str:
    graph = json.loads(path.read_text(encoding="utf-8"))
    processed, total = graph["chunks_processed"], graph["chunks_total"]
    deferred = graph.get("failed_chunks", [])
    if (type(processed) is not int or type(total) is not int or not isinstance(deferred, list)
            or not 0 < processed <= total or len(graph["chunks"]) != processed
            or processed + len(deferred) != total):
        raise ValueError("Graph export does not account for every passage with usable saved work")
    return "partial" if deferred else "done"


def stage_status(job: Path, stage: str) -> str:
    if marker(job, stage, "done").is_file():
        return "done"
    if stage == "graph" and marker(job, stage, "partial").is_file():
        return "partial"
    if marker(job, stage, "failed").is_file():
        # Older runners labelled saved exports with deferred passages as failed.
        if stage == "graph":
            export = graph_export(job.name)
            try:
                if graph_export_state(export, graph_export_version(export)) == "partial":
                    return "partial"
            except (OSError, ValueError, KeyError, TypeError):
                pass
        return "failed"
    paused = job_paused(job)
    try:
        pid, identity = marker(job, stage, "running").read_text().split()
        if _process_id(int(pid)) == identity:
            return "pausing" if paused else "running"
    except (FileNotFoundError, ValueError):
        pass
    return "paused" if paused else "pending"


def requeue_stage(job: Path, stage: str) -> bool:
    if stage_status(job, stage) not in {"partial", "failed"}:
        return False
    marker(job, stage, "partial").unlink(missing_ok=True)
    marker(job, stage, "failed").unlink(missing_ok=True)
    return True


def stage_progress(job: Path, stage: str, total: int, state: str) -> int | None:
    if state == "done":
        return total
    completed = read_count(marker(job, stage, "progress"))
    return completed if completed is not None and 0 <= completed <= total else None


def stage_command(job: Path, stage: str, *, revision: str | None = None, queue: Path = DEFAULT_QUEUE) -> list[str]:
    options = ["--corpus", str(job / "corpus.json"), "--progress-file", str(marker(job, stage, "progress")),
               "--intake-job", str(job)]
    command = [sys.executable, "-u", "-m"]
    if revision is not None:
        options = ["--corpus", str(job / "prepared.json"), "--library-revision", revision,
                   "--progress-file", str(marker(job, stage, "progress")), "--pause-file", str(queue / PAUSED_FILE),
                   "--pause-file", str(job / PAUSED_FILE)]
    if stage == "graph":
        endpoints = [f"http://{address}:11434" for _, address in WORKERS[:4]]
        output = library_graph(job).parent if revision is not None else GRAPH_EXPORTS / job.name
        return command + ["scraper.knowledge_graph", *options, "--model", "gemma4:26b",
                          "--output-dir", str(output),
                          *(value for url in endpoints for value in ("--ollama-url", url))]
    return command + ["scraper.index_qdrant", *options, "--cluster-workers"]


def _next_job(queue: Path, stage: str, library_db: Path | None):
    # Private jobs use the same scheduler, lock and indexer. Keep their files,
    # diagnostics and checkpoints outside the central catalog.
    central = next((job for job in jobs_in_order(queue) if stage_status(job, stage) == "pending"), None)
    if library_db is None or (queue / PAUSED_FILE).exists():
        return central, None
    try:
        candidates = [(directory / "prepared.json", record["sha256"])
                      for directory, record in library_store.records(library_db)
                      if not record["detached"] and record["state"] == "prepared"
                      and (stage != "graph" or stage_status(directory, "embeddings") == "done")
                      and stage_status(directory, stage) == "pending"]
    except (sqlite3.OperationalError, OSError, ValueError):
        print("Library registry unavailable. Retrying on the next scan.", flush=True)
        return central, None
    if central:
        candidates.append((central / "corpus.json", None))
    if not candidates:
        return None, None
    def published(item):
        try:
            return item[0].stat().st_mtime_ns
        except FileNotFoundError:
            return 0

    path, revision = min(candidates, key=published)
    return path.parent, revision


def run_next(queue: Path, stage: str, *, library_db: Path | None = None) -> bool:
    if _next_job(queue, stage, library_db)[0] is None:
        return False
    lock_path = PIPELINE_LOCKS[stage]
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as lock, ExitStack() as leases:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        job, revision = _next_job(queue, stage, library_db)
        if job is None:
            return False
        fds = (lock.fileno(),)
        if revision is not None:
            fd = leases.enter_context(library_store.lease(job))
            if fd is None or not library_store.attached(library_db, job, revision):
                return False
            fds += (fd,)
        label = "private document" if revision is not None else job.name[:12]
        print(f"{stage}: starting {label}", flush=True)
        with (job / f"{stage}.log").open("a") as log:
            command = stage_command(job, stage, revision=revision, queue=queue)
            with subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                  cwd=ROOT, stdin=subprocess.DEVNULL, pass_fds=fds) as process:
                running = marker(job, stage, "running")
                running.write_text(f"{process.pid} {_process_id(process.pid)}\n")
                exit_code = process.wait()
                if exit_code == PAUSED_EXIT:
                    running.unlink(missing_ok=True)
                    print(f"{stage}: {label} paused", flush=True)
                    return True
                state = "done" if exit_code == 0 else "failed"
            if stage == "graph" and state == "done":
                try:
                    export = library_graph(job) if revision is not None else graph_export(job.name)
                    state = graph_export_state(export, graph_export_version(export))
                    if state == "partial":
                        log.write("\nRetry the incomplete private graph from My library.\n" if revision is not None
                                  else "\nSaved graph is ready to publish from Imports. Retry to fill the gaps.\n")
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    log.write(f"\n{exc}. Retry this job to fill the gaps.\n")
                    state = "failed"
            marker(job, stage, state).touch()
            running.unlink(missing_ok=True)
        print(f"{stage}: {label} {state}", flush=True)
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    commands = parser.add_subparsers(dest="action", required=True)
    add = commands.add_parser("enqueue", help="Queue a prepared corpus JSON for both pipelines")
    add.add_argument("corpus", type=Path)
    commands.add_parser("status", help="Show each corpus batch and both stage states")
    run = commands.add_parser("run", help="Use the existing workers when their pipeline is free")
    run.add_argument("stage", choices=STAGES)
    run.add_argument("--library-db", type=Path, help="Include prepared personal documents in this stage")
    run.add_argument("--watch", action="store_true", help="Wait for the shared pipeline lock and future batches")
    retry = commands.add_parser("retry", help="Requeue a failed or partial stage and retain its checkpoints")
    retry.add_argument("stage", choices=STAGES)
    retry.add_argument("job", help="Job ID or unique prefix from status")
    args = parser.parse_args()
    args.queue = args.queue.resolve()
    try:
        if args.action == "enqueue":
            job, added = enqueue(args.queue, json.loads(args.corpus.read_text(encoding="utf-8")))
            print(f"{'Queued' if added else 'Already queued'} {job.name[:12]} for graph and embeddings")
        elif args.action == "status":
            for job in jobs_in_order(args.queue):
                corpus = json.loads((job / "corpus.json").read_text(encoding="utf-8"))
                title = corpus["documents"][0]["title"]
                if len(corpus["documents"]) > 1:
                    title += f" and {len(corpus['documents']) - 1} more"
                total = len(corpus["chunks"])
                stages = []
                for stage in STAGES:
                    state = stage_status(job, stage)
                    count = stage_progress(job, stage, total, state)
                    fraction = f" ({count:,}/{total:,})" if count is not None else ""
                    stages.append(f"{stage} {state}{fraction}")
                print(f"{job.name[:12]}  " + "  ".join(stages) + f"  {title}")
        elif args.action == "retry":
            matches = [job for job in jobs_in_order(args.queue) if job.name.startswith(args.job)]
            if len(matches) != 1 or not requeue_stage(matches[0], args.stage):
                raise ValueError("Choose the unique ID of a job with a failed or partial stage")
        else:
            print(f"Watching {args.stage} queue at {args.queue}" if args.watch else f"Checking {args.stage} queue",
                  flush=True)
            library_db = args.library_db
            if library_db is None and args.queue == DEFAULT_QUEUE:
                library_db = library_store.database_path()
            while run_next(args.queue, args.stage, library_db=library_db) or args.watch:
                if args.watch:
                    time.sleep(5)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
