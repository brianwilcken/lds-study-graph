"""Queue prepared corpus passages for graph extraction and Qdrant indexing."""

from __future__ import annotations

import argparse
import errno
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from uuid import UUID

from scraper.passage_progress import read_count, save_count
from scraper.pipeline_control import PAUSED_EXIT, PAUSED_FILE, pause_requested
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


def enqueue(queue: Path, corpus: dict) -> tuple[Path, bool]:
    """Publish a complete, immutable corpus snapshot under its content hash."""
    validate_corpus(corpus)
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


def pause_files(job: Path) -> tuple[Path, Path]:
    return job / PAUSED_FILE, job.parent.parent / PAUSED_FILE


def stage_status(job: Path, stage: str) -> str:
    for state in ("done", "failed"):
        if marker(job, stage, state).is_file():
            return state
    paused = pause_requested(pause_files(job))
    try:
        pid, identity = marker(job, stage, "running").read_text().split()
        if _process_id(int(pid)) == identity:
            return "pausing" if paused else "running"
    except (FileNotFoundError, ValueError):
        pass
    return "paused" if paused else "pending"


def stage_progress(job: Path, stage: str, total: int, state: str) -> int | None:
    if state == "done":
        return total
    completed = read_count(marker(job, stage, "progress"))
    return completed if completed is not None and 0 <= completed <= total else None


def stage_command(job: Path, stage: str) -> list[str]:
    options = ["--corpus", str(job / "corpus.json"), "--progress-file", str(marker(job, stage, "progress"))]
    for path in pause_files(job):
        options.extend(("--pause-file", str(path)))
    command = [sys.executable, "-u", "-m"]
    if stage == "graph":
        endpoints = [f"http://{address}:11434" for _, address in WORKERS[:4]]
        return command + ["scraper.knowledge_graph", *options, "--model", "gemma4:26b",
                          "--output-dir", str(GRAPH_EXPORTS / job.name),
                          *(value for url in endpoints for value in ("--ollama-url", url))]
    endpoints = [address for _, address in WORKERS[4:]]
    return command + ["scraper.index_qdrant", *options,
                      *(value for ip in endpoints for value in
                        ("--worker", f"http://{ip}:11434", f"http://{ip}:8001"))]


def run_next(queue: Path, stage: str) -> bool:
    if not any(stage_status(job, stage) == "pending" for job in jobs_in_order(queue)):
        return False
    lock_path = PIPELINE_LOCKS[stage]
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        job = next((job for job in jobs_in_order(queue) if stage_status(job, stage) == "pending"), None)
        if job is None:
            return False
        print(f"{stage}: starting {job.name[:12]}", flush=True)
        with (job / f"{stage}.log").open("a") as log:
            with subprocess.Popen(stage_command(job, stage), stdout=log, stderr=subprocess.STDOUT,
                                  cwd=ROOT, stdin=subprocess.DEVNULL, pass_fds=(lock.fileno(),)) as process:
                running = marker(job, stage, "running")
                running.write_text(f"{process.pid} {_process_id(process.pid)}\n")
                exit_code = process.wait()
                if exit_code == PAUSED_EXIT:
                    running.unlink(missing_ok=True)
                    print(f"{stage}: {job.name[:12]} paused", flush=True)
                    return True
                state = "done" if exit_code == 0 else "failed"
            if stage == "graph" and state == "done":
                try:
                    graph = json.loads((GRAPH_EXPORTS / job.name / "knowledge-graph-corpus.json").read_text(encoding="utf-8"))
                    if graph.get("failed_chunks") or graph["chunks_processed"] != graph["chunks_total"]:
                        raise ValueError("Graph export has deferred passages")
                except (OSError, ValueError, KeyError) as exc:
                    log.write(f"\n{exc}. Retry this job to fill the gaps.\n")
                    state = "failed"
            marker(job, stage, state).touch()
            running.unlink(missing_ok=True)
        print(f"{stage}: {job.name[:12]} {state}", flush=True)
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
    run.add_argument("--watch", action="store_true", help="Wait for the shared pipeline lock and future batches")
    retry = commands.add_parser("retry", help="Requeue a failed stage and retain its checkpoints")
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
            if len(matches) != 1 or stage_status(matches[0], args.stage) != "failed":
                raise ValueError("Choose the unique ID of a job with a failed stage")
            marker(matches[0], args.stage, "failed").unlink()
        else:
            print(f"Watching {args.stage} queue at {args.queue}" if args.watch else f"Checking {args.stage} queue",
                  flush=True)
            while run_next(args.queue, args.stage) or args.watch:
                if args.watch:
                    time.sleep(5)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
