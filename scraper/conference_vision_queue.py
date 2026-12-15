"""Queue page ranges from the historical conference scans for GPU transcription."""

from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import hmac
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import sys
from threading import Event, Thread
import time
from uuid import uuid4

from scraper.transcribe_conference_reports import REPORTS, _write_text, make_converter
from scripts.cluster_hosts import is_embedding_only
from scripts.worker_pools import worker_pool


DEFAULT_DB = REPORTS / "vision-queue.sqlite3"
LEASE_SECONDS = 300
MAX_FAILURES = 3
RECIPE = {
    "preset": "granite_docling_v2_2b",
    "revision": "1188de9c73d1944d15bbd03ea8691fffe9d1ac09",
    "docling": "2.158.0",
    "transformers": "5.27.0",
}


def connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def scan_hash(path: Path) -> str:
    with path.open("rb") as scan:
        return hashlib.file_digest(scan, "sha1").hexdigest()


def initialize(path: Path, manifest: Path, reports: list[str] | None,
               pages: list[int] | None, range_size: int) -> tuple[int, int]:
    from pypdfium2 import PdfDocument

    scans = json.loads(manifest.read_text(encoding="utf-8"))
    selected = set(reports or scans)
    if not selected or selected.difference(scans):
        raise ValueError("Select one or more reports from the scan manifest")
    jobs = []
    for identifier in sorted(selected, key=lambda key: (scans[key]["conference"], key)):
        scan = scans[identifier]
        pdf = manifest.parent / scan["pdf"]
        if (not re.fullmatch(r"[A-Za-z0-9_-]+", identifier) or scan["status"] != "saved"
                or scan_hash(pdf) != scan["sha1"]):
            raise ValueError(f"Scan is missing or differs from its manifest entry for {identifier}")
        with PdfDocument(pdf) as document:
            count = len(document)
        start, stop = pages or (1, count)
        if not 1 <= start <= stop <= count:
            raise ValueError(f"Invalid PDF page range for {identifier} ({count} pages)")
        for first in range(start, stop + 1, range_size):
            jobs.append({
                "report": identifier, "conference": scan["conference"], "sha1": scan["sha1"],
                "scan_url": scan["archive_pdf_url"], "catalog_url": scan["catalog_url"],
                "first": first, "last": min(first + range_size - 1, stop),
            })
    plan = json.dumps({"recipe": RECIPE, "jobs": jobs}, sort_keys=True)
    fingerprint = hashlib.sha256(plan.encode()).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=True)
    with closing(connect(path)) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS plan (fingerprint TEXT NOT NULL, recipe TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY, spec TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
            lease TEXT, worker TEXT, expires REAL, failures INTEGER NOT NULL DEFAULT 0,
            error TEXT, result TEXT
        )""")
        current = db.execute("SELECT fingerprint FROM plan").fetchone()
        if current is None:
            db.execute("INSERT INTO plan VALUES (?, ?)", (fingerprint, json.dumps(RECIPE)))
            db.executemany("INSERT INTO jobs (spec) VALUES (?)", ((json.dumps(job),) for job in jobs))
        elif current["fingerprint"] != fingerprint:
            raise ValueError("This database has a different queue plan. Use a separate --db path.")
    return len(jobs), sum(job["last"] - job["first"] + 1 for job in jobs)


def queue_recipe(db: sqlite3.Connection) -> dict:
    return json.loads(db.execute("SELECT recipe FROM plan").fetchone()["recipe"])


def claim(path: Path, worker: str) -> dict:
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        job = db.execute(
            """SELECT id, spec FROM jobs WHERE state = 'queued'
               OR (state = 'running' AND expires <= ?) ORDER BY failures, id LIMIT 1""", (now,),
        ).fetchone()
        if job is None:
            running = db.execute("SELECT 1 FROM jobs WHERE state = 'running' LIMIT 1").fetchone()
            return {"job": None, "finished": running is None}
        lease = uuid4().hex
        db.execute("UPDATE jobs SET state='running', lease=?, worker=?, expires=? WHERE id=?",
                   (lease, worker, now + LEASE_SECONDS, job["id"]))
        return {"job": {"id": job["id"], "lease": lease, **json.loads(job["spec"])}}


def renew(path: Path, job_id: int, lease: str) -> bool:
    with closing(connect(path)) as db, db:
        return bool(db.execute(
            "UPDATE jobs SET expires=? WHERE id=? AND lease=? AND state='running'",
            (time.time() + LEASE_SECONDS, job_id, lease),
        ).rowcount)


def finish(path: Path, job_id: int, lease: str, result: dict | None, error: str | None) -> bool:
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM jobs WHERE id=? AND lease=?", (job_id, lease)).fetchone()
        if row is None:
            return False
        if row["state"] != "running":
            return True  # A retry after the original response was lost.
        if result is not None:
            job = json.loads(row["spec"])
            expected = {str(page) for page in range(job["first"], job["last"] + 1)}
            document = result.get("document")
            if (not isinstance(result.get("markdown"), str) or not isinstance(document, dict)
                    or not isinstance(document.get("pages"), dict) or set(document["pages"]) != expected):
                raise ValueError("Transcription must include the expected PDF page numbers")
            db.execute("UPDATE jobs SET state='done', result=?, error=NULL, expires=NULL WHERE id=?",
                       (json.dumps(result, ensure_ascii=False), job_id))
        else:
            count = row["failures"] + 1
            db.execute("UPDATE jobs SET state=?, failures=?, error=?, expires=NULL WHERE id=?",
                       ("failed" if count >= MAX_FAILURES else "queued", count, error, job_id))
        return True


def make_app(database: Path, token: str):
    from fastapi import Depends, FastAPI, Header, HTTPException

    def authorize(authorization: str = Header(default="")):
        if not hmac.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
            raise HTTPException(status_code=401, detail="Invalid queue token")

    app = FastAPI(dependencies=[Depends(authorize)], docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/config")
    def config():
        with closing(connect(database)) as db:
            return queue_recipe(db)

    @app.post("/claim")
    def take_job(body: dict):
        worker = body.get("worker")
        if not isinstance(worker, str) or not 1 <= len(worker) <= 100:
            raise HTTPException(status_code=422, detail="A worker name is required")
        return claim(database, worker)

    @app.post("/jobs/{job_id}/renew")
    def heartbeat(job_id: int, body: dict):
        lease = body.get("lease")
        return {"accepted": isinstance(lease, str) and renew(database, job_id, lease)}

    @app.post("/jobs/{job_id}/finish")
    def save_result(job_id: int, body: dict):
        lease, result, error = body.get("lease"), body.get("result"), body.get("error")
        if (not isinstance(lease, str) or
                not (isinstance(result, dict) and error is None or
                     isinstance(error, str) and result is None)):
            raise HTTPException(status_code=422, detail="A lease and either a result or an error are required")
        try:
            return {"accepted": finish(database, job_id, lease, result, error)}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return app


def worker(args, token: str, controls) -> None:
    import requests
    from docling.datamodel.base_models import ConversionStatus

    headers = {"Authorization": "Bearer " + token}

    def request(method: str, endpoint: str, data: dict | None = None):
        with requests.Session() as session:
            session.trust_env = False
            response = session.request(method, args.url.rstrip("/") + endpoint,
                                       headers=headers, json=data, timeout=20)
            response.raise_for_status()
            return response.json()

    def retry(method: str, endpoint: str, data: dict | None = None):
        while True:
            try:
                return request(method, endpoint, data)
            except (requests.ConnectionError, requests.Timeout) as exc:
                print(f"Queue unavailable for {endpoint}: {exc}. Retrying in 10 seconds.", flush=True)
                time.sleep(10)

    recipe = retry("GET", "/config")
    if recipe != RECIPE or any(version(dep) != recipe[dep] for dep in ("docling", "transformers")):
        raise ValueError(f"Install the worker versions required by the queue: {recipe}")
    converter = make_converter(
        recipe["preset"], "cpu" if args.vllm_url else "cuda", args.threads, revision=recipe["revision"],
        vllm_url=args.vllm_url, vllm_concurrency=args.vllm_concurrency,
    )
    inference = {"backend": "vllm", "concurrency": args.vllm_concurrency} if args.vllm_url else {
        "backend": "transformers", "torch": version("torch"),
    }
    scans = json.loads(args.manifest.read_text(encoding="utf-8"))
    verified = set()
    consecutive_failures = 0
    while True:
        controls.wait_for_slot(args.vllm_url or args.name, "page range")
        assignment = retry("POST", "/claim", {"worker": args.name})
        if assignment.get("finished"):
            print("No unfinished ranges remain in this queue.", flush=True)
            return
        job = assignment["job"]
        if job is None:
            controls.finish(args.vllm_url or args.name)
            time.sleep(10)
            continue
        identifier = job["report"]
        entry = scans.get(identifier)
        if not entry or entry["sha1"] != job["sha1"]:
            raise ValueError(f"Worker manifest does not match the queued scan for {identifier}")
        pdf = args.manifest.parent / entry["pdf"]
        if identifier not in verified:
            if scan_hash(pdf) != job["sha1"]:
                raise ValueError(f"Worker scan checksum does not match for {identifier}")
            verified.add(identifier)
        endpoint = f"/jobs/{job['id']}"
        lease = {"lease": job["lease"]}
        stopped = Event()

        def keep_lease() -> None:
            while not stopped.wait(LEASE_SECONDS / 4):
                try:
                    if not request("POST", endpoint + "/renew", lease)["accepted"]:
                        return
                except requests.RequestException as exc:
                    print(f"Could not renew {identifier}: {exc}", file=sys.stderr, flush=True)

        heartbeat = Thread(target=keep_lease, daemon=True)
        heartbeat.start()
        try:
            started = time.monotonic()
            print(f"{args.name} reading {identifier}, PDF pages {job['first']}–{job['last']}", flush=True)
            try:
                conversion = converter.convert(pdf, raises_on_error=False, page_range=(job["first"], job["last"]))
                if conversion.status != ConversionStatus.SUCCESS:
                    raise RuntimeError("; ".join(item.error_message for item in conversion.errors)
                                       or conversion.status.value)
                document = conversion.document.export_to_dict()
                document["pages"] = {str(key): value for key, value in document["pages"].items()}
                if set(document["pages"]) != {str(page) for page in range(job["first"], job["last"] + 1)}:
                    raise RuntimeError("Docling returned an incomplete PDF page range")
                outcome = {"result": {
                    "document": document, "markdown": conversion.document.export_to_markdown() + "\n",
                    "seconds": round(time.monotonic() - started, 2), **inference,
                }}
            except (RuntimeError, OSError, ValueError) as exc:
                print(f"{identifier} pages {job['first']}–{job['last']} failed: {exc}", file=sys.stderr, flush=True)
                if "out of memory" in str(exc).casefold():
                    raise RuntimeError("GPU memory exhausted. Another worker can reclaim this range.") from exc
                outcome = {"error": str(exc)[:1600]}
            reply = retry("POST", endpoint + "/finish", {**lease, **outcome})
            state = "Checkpointed" if reply["accepted"] and "result" in outcome else (
                "Recorded failure for" if reply["accepted"] else "Lease reassigned for"
            )
            print(f"{state} {identifier} pages {job['first']}–{job['last']}", flush=True)
            consecutive_failures = consecutive_failures + 1 if "error" in outcome else 0
            if consecutive_failures >= MAX_FAILURES:
                raise RuntimeError(f"{args.name} stopped after {consecutive_failures} consecutive conversion failures")
        finally:
            stopped.set()
            heartbeat.join()
            controls.finish(args.vllm_url or args.name)


def export(database: Path, output: Path) -> int:
    output.mkdir(parents=True, exist_ok=True)
    with closing(connect(database)) as db:
        recipe = queue_recipe(db)
        count = 0
        for row in db.execute("SELECT spec, result, worker FROM jobs WHERE state='done' ORDER BY id"):
            spec, result = json.loads(row["spec"]), json.loads(row["result"])
            name = f"{spec['report']}-pages-{spec['first']}-{spec['last']}"
            provenance = {
                **spec, **recipe, "worker": row["worker"],
                **{key: result[key] for key in ("seconds", "backend", "concurrency", "torch") if key in result},
            }
            _write_text(output / f"{name}.md", result["markdown"])
            _write_text(output / f"{name}.json", json.dumps(result["document"], ensure_ascii=False) + "\n")
            _write_text(output / f"{name}.provenance.json", json.dumps(provenance, indent=2) + "\n")
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Coordinator SQLite database")
    commands = parser.add_subparsers(dest="mode", required=True)
    init = commands.add_parser("init", help="Create a fixed queue plan from PDF scans")
    init.add_argument("--manifest", type=Path, default=REPORTS / "scan-downloads.json")
    init.add_argument("--report", action="append", help="Repeat to choose specific reports")
    init.add_argument("--pages", type=int, nargs=2, metavar=("FIRST", "LAST"))
    init.add_argument("--range-size", type=int, default=8)
    serve = commands.add_parser("serve", help="Serve the existing queue to workers")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8078)
    run = commands.add_parser("worker", help="Transcribe ranges using local CUDA or a vLLM service")
    run.add_argument("--url", required=True, help="Coordinator base URL")
    run.add_argument("--name", default=socket.gethostname())
    run.add_argument("--manifest", type=Path, default=REPORTS / "scan-downloads.json")
    run.add_argument("--threads", type=int, default=2)
    run.add_argument("--vllm-url", help="vLLM base URL. Uses local CUDA when omitted.")
    run.add_argument("--vllm-concurrency", type=int, default=2, help="Concurrent page requests to vLLM (default: 2)")
    commands.add_parser("status", help="Show saved range counts and terminal failures")
    commands.add_parser("retry-failed", help="Requeue only ranges with terminal failures")
    save = commands.add_parser("export", help="Export the completed Markdown and Docling JSON")
    save.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.mode == "init":
            if args.range_size < 1 or (args.pages and len(args.report or []) != 1):
                raise ValueError("Use a positive --range-size and pair --pages with exactly one --report")
            ranges, pages = initialize(args.db, args.manifest, args.report, args.pages, args.range_size)
            print(f"Queue ready with {pages:,} pages in {ranges:,} ranges at {args.db}")
        elif args.mode in ("serve", "worker"):
            token_file = os.environ.get("CONFERENCE_VISION_TOKEN_FILE")
            token = Path(token_file).read_text(encoding="utf-8").strip() if token_file else ""
            if len(token) < 24 or not token.isascii() or any(c.isspace() for c in token):
                raise ValueError("Set CONFERENCE_VISION_TOKEN_FILE to a file with the shared queue token")
            if args.mode == "worker":
                if min(args.threads, args.vllm_concurrency) < 1:
                    raise ValueError("--threads and --vllm-concurrency must be positive")
                if args.vllm_url and is_embedding_only(args.vllm_url):
                    raise ValueError("This worker is reserved for embeddings.")
                with worker_pool(f"Docling / {args.name}", [args.vllm_url or args.name]) as controls:
                    worker(args, token, controls)
            else:
                import uvicorn

                with closing(connect(args.db)) as db:
                    queue_recipe(db)
                uvicorn.run(make_app(args.db, token), host=args.host, port=args.port)
        elif args.mode == "export":
            print(f"Exported {export(args.db, args.output_dir):,} completed ranges to {args.output_dir}")
        else:
            with closing(connect(args.db)) as db, db:
                if args.mode == "retry-failed":
                    count = db.execute("UPDATE jobs SET state='queued', failures=0, lease=NULL "
                                       "WHERE state='failed'").rowcount
                    print(f"Requeued {count:,} failed ranges.")
                else:
                    for row in db.execute("""SELECT CASE WHEN state='running' AND expires<=?
                        THEN 'queued' ELSE state END AS status, count(*) AS total,
                        sum(json_extract(spec, '$.last') - json_extract(spec, '$.first') + 1) AS pages
                        FROM jobs GROUP BY status""", (time.time(),)):
                        print(f"{row['status']}: {row['total']:,} ranges, {row['pages']:,} pages")
                    for row in db.execute("SELECT spec, error FROM jobs WHERE state='failed' ORDER BY id"):
                        job = json.loads(row["spec"])
                        print(f"{job['report']} pages {job['first']}–{job['last']}: {row['error']}")
    except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
