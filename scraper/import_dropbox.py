"""Watch the drop folder and carry each import through the study graph pipeline."""

from __future__ import annotations

import argparse
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
import fcntl
import json
import logging
from pathlib import Path
import signal
import sqlite3
import subprocess
from threading import Event
import time

from scraper import library_store
from scraper.corpus_queue import (
    DEFAULT_QUEUE, STAGES, enqueue, graph_export, graph_export_version, library_graph, requeue_stage,
    stage_status, validate_corpus,
)
from scraper.export_neo4j import export_neo4j
from scraper.html_review import review_html
from scraper.import_media import inspect_original, prepare
from scraper.import_store import (
    PUBLISH_REQUEST, ROOT, archive, fingerprint, import_root, inbox_paths, records, register_prepared_jobs,
    save_json, stage_details, unpublished_partial,
)
from scraper.import_workers import MediaWorker, WorkerUnavailable, open_endpoint, release_graph_model, workers_for
from scraper.pipeline_control import PAUSED_FILE, job_paused
from scraper.section_recovery import recover_sections
from scripts import worker_pools
from scripts.cluster_hosts import COORDINATOR, SPEECH_HOSTS, VISION_HOSTS

POLL = 3
PUBLICATION_ERRORS = (OSError, KeyError, TypeError, ValueError, sqlite3.Error, subprocess.SubprocessError)
MEDIA_PREFERENCES = {"speech": SPEECH_HOSTS[0], "vision": VISION_HOSTS[0], "html": COORDINATOR[0]}
WAITING_MEDIA = {f"waiting_{kind}" for kind in MEDIA_PREFERENCES}


def update(directory: Path, record: dict, **fields) -> None:
    record.update(fields, updated=time.time())
    save_json(directory / "state.json", record)


def upload_graph(job: str, directory: Path, *, graph_version: str | None = None,
                 library_db: Path | None = None, library_revision: str | None = None) -> None:
    source = library_graph(directory) if library_revision is not None else graph_export(job)
    cypher = directory / "neo4j-import.cypher"
    command = ["docker", "compose", "exec", "-T", "neo4j", "sh", "-c",
               'export NEO4J_PASSWORD="$(cut -d/ -f2- "$NEO4J_AUTH_FILE")"; '
               'exec cypher-shell --fail-fast -a bolt://127.0.0.1:7687 -u neo4j -d neo4j']
    with (directory / "neo4j.log").open("a", encoding="utf-8") as log:
        try:
            if graph_version and graph_export_version(source) != graph_version:
                raise ValueError("The saved graph changed. Publish the current graph from Imports.")
            if library_revision is not None:
                export_neo4j(source, cypher, library_revision=library_revision)
                if library_db is None or not library_store.attached(library_db, directory, library_revision):
                    raise ValueError("The private source is no longer attached")
            else:
                export_neo4j(source, cypher)
            if graph_version and graph_export_version(source) != graph_version:
                raise ValueError("The saved graph changed. Publish the current graph from Imports.")
            with ExitStack() as locks, cypher.open("rb") as script:
                fds = ()
                if library_revision is not None:
                    # Hold identity creation and linking together with respect
                    # to the orphan cleanup pass, even if the controller exits.
                    fds = tuple(locks.enter_context(library_store.lease(path))
                                for path in (directory, directory.parent))
                    if None in fds or not library_store.attached(library_db, directory, library_revision):
                        raise ValueError("The private source is no longer attached")
                subprocess.run(command, stdin=script, stdout=log, stderr=subprocess.STDOUT, cwd=ROOT,
                               timeout=900, check=True, pass_fds=fds)
        except PUBLICATION_ERRORS as exc:
            log.write(f"{type(exc).__name__}: {exc}\n")
            raise


def _borrowed_row(record: dict):
    if lease := record.get("borrowed"):
        return next((row for row in worker_pools.snapshot()
                     if row["run"] == lease["run"] and row["slot"] == lease["slot"]), None)
    return None


def _restore(directory: Path, record: dict) -> bool:
    row = _borrowed_row(record)
    if row is not None and row["removed"] and not worker_pools.toggle(row):
        return False
    if record.pop("borrowed", None):
        update(directory, record)
    return True


@dataclass
class Running:
    future: Future
    kind: str
    worker: MediaWorker | None = None
    graph_version: str | None = None
    lease: ExitStack | None = None


class Controller:
    def __init__(self, root: Path, queue: Path, workers: list[MediaWorker], *, borrow: bool,
                 library_db: Path | None = None):
        self.root = root
        self.queue = queue
        self.workers = workers
        self.borrow = borrow
        self.library_db = library_db
        self.files = {}
        self.active: dict[str, Running] = {}
        self.cooldown = {}

    def records(self):
        yield from records(self.root)
        if self.library_db is not None:
            try:
                yield from library_store.records(self.library_db)
            except sqlite3.OperationalError:
                print("Library registry unavailable. Retrying on the next scan.", flush=True)

    def scan(self) -> None:
        present = {}
        for path in inbox_paths(self.root):
            if info := fingerprint(path):
                try:
                    if self.files.get(path) == info:
                        archive(self.root, path, info)
                    else:
                        present[path] = info
                except (OSError, ValueError, sqlite3.Error) as exc:
                    print(f"Could not archive {path.name}: {exc}", flush=True)
        self.files = present

    def _prepare(self, directory: Path, record: dict, worker: MediaWorker | None) -> tuple[dict, dict | None]:
        def report(message: str) -> None:
            update(directory, record, progress=message)

        review = None
        if worker is None or record["conversion"] == "html":
            corpus = prepare(record, self.root, directory, None, report)
            if record["conversion"] == "html":
                if worker is None:
                    raise ValueError("HTML review requires a reserved worker.")
                corpus, review = review_html(corpus, directory, f"{worker.slot}:11434", report)
        else:
            if not worker.endpoint:
                # HTML review can leave Gemma resident even on an idle worker.
                report("Preparing the worker for Docling")
                try:
                    release_graph_model(worker)
                except WorkerUnavailable:
                    # A dedicated media worker can run Docling without Ollama.
                    if record.get("borrowed"):
                        raise
            report("Connecting to Docling")
            with open_endpoint(worker) as endpoint:
                corpus = prepare(record, self.root, directory, endpoint, report)

        # Close the Docling service before loading Gemma on the same reserved host.
        slots = [w.slot for w in self.workers if w.kind == "html"]
        reserved = f"{worker.slot}:11434" if worker and not worker.endpoint and worker.slot in slots else None
        corpus["chunks"] = recover_sections(corpus["chunks"], directory, slots=slots, reserved=reserved, report=report)
        return corpus, review

    def _poll_preparation(self, directory: Path, record: dict, running: Running, controls) -> None:
        worker = running.worker
        try:
            corpus, review = running.future.result()
            fields = {"html_review": review} if review is not None else {}
            if record.get("personal"):
                # Both watchers consume this snapshot inside the document's own directory.
                validate_corpus(corpus)
                save_json(directory / "prepared.json", corpus)
                fields["state"] = "prepared"
                if record["kind"] == "html" and record.get("source_url"):
                    title = corpus["documents"][0]["title"]
                    if title != Path(record["name"]).stem:
                        fields["page_title"] = title
            else:
                job, _ = enqueue(self.queue, corpus)
                fields.update(state="queued", corpus_job=job.name)
            update(directory, record, passages=len(corpus["chunks"]), progress="", error="", **fields)
        except WorkerUnavailable as exc:
            self.cooldown[(worker.host, worker.kind)] = time.monotonic() + 60
            update(directory, record, state=f"waiting_{worker.kind}", progress="", error=str(exc))
        except (OSError, ValueError, RuntimeError, KeyError, ImportError, subprocess.SubprocessError) as exc:
            detail = str(exc)
            if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
                detail = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
            update(directory, record, state="failed", progress="", error=detail[:550])
        finally:
            if worker:
                controls.finish(worker.slot)
            _restore(directory, record)

    def _select_media_worker(self, directory: Path, record: dict, controls, borrowers: dict[str, str]):
        eligible = [worker for worker in self.workers if worker.kind == record["conversion"]
                    and self.cooldown.get((worker.host, worker.kind), 0) <= time.monotonic()
                    and borrowers.get(worker.host) in (None, record["id"])
                    and not any(item.worker and item.worker.host == worker.host for item in self.active.values())]
        eligible.sort(key=lambda worker: worker.host != MEDIA_PREFERENCES[record["conversion"]])
        if lease := record.get("borrowed"):
            if not any(worker.host == lease["host"] and worker.kind == record["conversion"] for worker in self.workers):
                _restore(directory, record)
                return None
            eligible = [worker for worker in eligible if worker.host == lease["host"]]
        for worker in eligible:
            if controls.start(worker.slot, record["conversion"], exclusive=True):
                return worker
        if not (self.borrow and not borrowers and eligible) or record.get("borrowed"):
            return None
        rows = worker_pools.snapshot()
        # Drain one eligible graph worker and return it after the file is prepared.
        for worker in eligible:
            assigned = [row for row in rows if worker_pools._label(worker.slot) == row["worker"]
                        and row["title"] != worker_pools.MEDIA_POOL and (not row["removed"] or row["task"])]
            if len(assigned) != 1 or assigned[0]["removed"] or not assigned[0]["title"].startswith("Graph extraction"):
                continue
            row = assigned[0]
            update(directory, record, borrowed={"run": row["run"], "slot": row["slot"], "host": worker.host},
                   worker=worker.host, progress="Waiting for the worker to finish its current chunk")
            if not worker_pools.toggle(row):
                record.pop("borrowed", None)
                update(directory, record, progress="")
            break
        return None

    def _start_neo4j(self, executor, directory: Path, record: dict, graph_version: str | None = None) -> None:
        update(directory, record, neo4j="running", error="")
        if record.get("personal"):
            future = executor.submit(upload_graph, record["id"], directory, library_db=self.library_db,
                                     library_revision=record["sha256"])
        else:
            future = executor.submit(upload_graph, record["corpus_job"], directory, graph_version=graph_version)
        self.active[record["id"]] = Running(future, "neo4j", graph_version=graph_version)

    def _manual_publication(self, executor, directory: Path, record: dict) -> bool:
        request = directory / PUBLISH_REQUEST
        try:
            version = json.loads(request.read_text(encoding="utf-8"))["graph_version"]
        except FileNotFoundError:
            return False
        except (ValueError, KeyError, TypeError):
            update(directory, record, error="The saved publication request is invalid. Request publication again.")
            request.unlink(missing_ok=True)
            return False
        if any(job.kind == "neo4j" for job in self.active.values()):
            return True
        job = self.queue / "jobs" / record["corpus_job"]
        if not version or version != unpublished_partial(job, record):
            if version != record.get("neo4j_graph_version"):
                update(directory, record, error="The saved graph changed. Publish the current graph from Imports.")
            request.unlink(missing_ok=True)
            return False
        self._start_neo4j(executor, directory, record, graph_version=version)
        return True

    def _leased_records(self, ordered):
        # The web process may detach a document between scan and dispatch.
        # Retain its lease through future completion and worker restoration.
        for directory, record in ordered:
            if not record.get("personal"):
                yield directory, record
                continue
            identifier = record["id"]
            running = self.active.get(identifier)
            previous = running.lease if running else None
            with previous or ExitStack() as stack:
                if not previous:
                    fd = stack.enter_context(library_store.lease(directory))
                    if fd is None:
                        continue
                    if not record["detached"] and not library_store.attached(self.library_db, directory, record["sha256"]):
                        continue
                yield directory, record
                if active := self.active.get(identifier):
                    active.lease = stack.pop_all()

    def tick(self, executor, controls) -> None:
        self.scan()
        register_prepared_jobs(self.root, self.queue)
        ordered = sorted(self.records(), key=lambda entry: entry[1]["created"])
        borrowers = {record["borrowed"]["host"]: record["id"] for _, record in ordered if record.get("borrowed")}
        for directory, record in self._leased_records(ordered):
            identifier = record["id"]
            if running := self.active.get(identifier):
                if not running.future.done():
                    continue
                del self.active[identifier]
                if record.get("detached"):
                    if running.worker:
                        controls.finish(running.worker.slot)
                    _restore(directory, record)
                elif running.kind == "prepare":
                    self._poll_preparation(directory, record, running, controls)
                else:
                    try:
                        running.future.result()
                        update(directory, record, neo4j="partial" if running.graph_version else "done",
                               neo4j_graph_version=running.graph_version, error="")
                    except PUBLICATION_ERRORS as exc:
                        detail = f" {exc}" if isinstance(exc, (ValueError, KeyError, TypeError)) else ""
                        update(directory, record, neo4j="failed", error=f"Neo4j import failed.{detail} See neo4j.log.")
                    if running.graph_version:
                        (directory / PUBLISH_REQUEST).unlink(missing_ok=True)
                continue

            if record.get("detached"):
                _restore(directory, record)
                continue
            if not record.get("personal") and self._manual_publication(executor, directory, record):
                continue

            if (directory / "retry").is_file():
                state = record["state"]
                if state == "failed":
                    update(directory, record, state="received", error="", progress="")
                if record.get("neo4j") == "failed":
                    update(directory, record, neo4j="pending", error="")
                if job_id := record.get("corpus_job"):
                    job = self.queue / "jobs" / job_id
                    for stage in STAGES:
                        requeue_stage(job, stage)
                (directory / "retry").unlink(missing_ok=True)

            if record["state"] == "preparing":
                if not _restore(directory, record):
                    continue
                update(directory, record, state="received", progress="")
            if record["state"] in WAITING_MEDIA and (host := record.get("worker")):
                if not any(worker.host == host and worker.kind == record["conversion"] for worker in self.workers):
                    if not _restore(directory, record):
                        continue
                    update(directory, record, worker=None, progress="")
            job_id = record.get("corpus_job")
            paused = job_paused(self.queue / "jobs" / job_id) if job_id else (self.queue / PAUSED_FILE).is_file()
            if paused:
                _restore(directory, record)
                if record.get("neo4j") == "running":
                    # No publication future belongs to this controller, so the stored state is stale.
                    update(directory, record, neo4j="pending")
                continue
            if record.get("borrowed") and record["state"] not in WAITING_MEDIA:
                _restore(directory, record)
            if record["state"] == "received":
                original = self.root / record["original"]
                if not original.is_file():
                    if record.get("personal"):
                        update(directory, record, state="failed", error="Missing original")
                    continue
                try:
                    route = inspect_original(original, record["kind"], directory, encoding=record.get("encoding"))
                except (OSError, ValueError, RuntimeError, ImportError, LookupError) as exc:
                    update(directory, record, state="failed", error=str(exc)[:550])
                    continue
                update(directory, record, conversion=route,
                       state=f"waiting_{route}" if route in MEDIA_PREFERENCES else "ready")

            if record["state"] == "ready" or record["state"] in WAITING_MEDIA:
                worker = None
                if record["state"] == "ready":
                    if any(job.kind == "prepare" and job.worker is None for job in self.active.values()):
                        continue
                else:
                    worker = self._select_media_worker(directory, record, controls, borrowers)
                    if lease := record.get("borrowed"):
                        borrowers[lease["host"]] = record["id"]
                    if worker is None:
                        continue
                update(directory, record, state="preparing", worker=worker.host if worker else COORDINATOR[0],
                       progress="", error="")
                self.active[identifier] = Running(executor.submit(self._prepare, directory, record.copy(), worker),
                                                  "prepare", worker)
            elif record["state"] == "prepared" and record.get("personal"):
                if (record.get("neo4j") in (None, "pending", "running")
                        and all(stage_status(directory, stage) == "done" for stage in STAGES)
                        and not any(job.kind == "neo4j" for job in self.active.values())):
                    self._start_neo4j(executor, directory, record)
            elif record["state"] == "queued" and not record.get("personal"):
                stages = stage_details(self.root, record, self.queue)
                if record.get("neo4j") in (None, "pending", "running", "partial") and stages["graph"] == "done" \
                        and not any(job.kind == "neo4j" for job in self.active.values()):
                    self._start_neo4j(executor, directory, record)
                elif all(state == "done" for state in stages.values()):
                    update(directory, record, state="complete", progress="")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=import_root())
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    parser.add_argument("--library-db", type=Path, default=library_store.database_path(),
                        help="Workspace account database containing personal imports")
    parser.add_argument("--vision-worker", action="append", default=[], metavar="NAME=URL")
    parser.add_argument("--speech-worker", action="append", default=[], metavar="NAME=URL")
    parser.add_argument("--idle-only", action="store_true", help="Leave assigned graph workers in their current pools")
    args = parser.parse_args()
    # Docling warnings can quote speech segments. Keep per-document diagnostics
    # in the import record and out of the shared controller log.
    for name in ("docling", "docling_core"):
        logger = logging.getLogger(name)
        logger.addHandler(logging.NullHandler())
        logger.propagate = False
    root = args.root.resolve()
    (root / "inbox").mkdir(parents=True, exist_ok=True)
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        workers = workers_for("vision", args.vision_worker) + workers_for("speech", args.speech_worker) + workers_for("html", [])
        controller = Controller(root, args.queue.resolve(), workers, borrow=not args.idle_only,
                                library_db=args.library_db)
        slots = list(dict.fromkeys(worker.slot for worker in workers))
        with (root / "controller.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with worker_pools.worker_pool(worker_pools.MEDIA_POOL, slots) as controls, \
                    ThreadPoolExecutor(max_workers=len(slots) + 2) as executor:
                print(f"Watching {root / 'inbox'}", flush=True)
                while not stop.is_set():
                    controller.tick(executor, controls)
                    stop.wait(POLL)
                for directory, record in controller.records():
                    if running := controller.active.get(record["id"]):
                        if running.kind == "prepare":
                            controller._poll_preparation(directory, record, running, controls)
                            continue
                    _restore(directory, record)
    except KeyboardInterrupt:
        return
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
