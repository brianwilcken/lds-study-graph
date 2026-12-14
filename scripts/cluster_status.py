"""Show live status for the inference workers and the Jupiter coordinator."""

from __future__ import annotations

import argparse
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    # The Windows desktop shortcut invokes this file directly.
    sys.path.insert(0, str(ROOT))

from scripts import worker_pools
from scripts.cluster_hosts import COORDINATOR, SPEECH_HOSTS, VISION_HOSTS, WORKERS, on_coordinator, ssh_command


SESSION_PROBE = Path(__file__).with_name("cluster-status-windows.ps1")
_LOADER = b64encode("& ([scriptblock]::Create([Console]::In.ReadToEnd()))".encode("utf-16le")).decode()


def http_probe(url: str, *, read_json: bool = False) -> tuple[str, dict]:
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=2.5) as response:
            return "Ready", json.load(response) if read_json else {}
    except HTTPError as error:
        return f"HTTP {error.code}", {}
    except (OSError, URLError, ValueError):
        return "No response", {}


def worker_probe(address: str, location: str, *, read_json: bool = False) -> tuple[str, dict]:
    url = f"http://{address}:{location}"
    state, data = http_probe(url, read_json=read_json)
    if state != "No response" or address != COORDINATOR[1]:
        return state, data
    # Windows can reach its own LAN-bound services when WSL NAT cannot.
    try:
        result = subprocess.run(
            ["curl.exe", "--noproxy", "*", "--silent", "--max-time", "3", "--write-out", r"\n%{http_code}", url],
            capture_output=True, text=True, check=True, timeout=5,
        )
        _, code = result.stdout.rsplit("\n", 1)
        if code == "200":
            # The indexer and Ask both run inside WSL.
            return "Windows only", {}
        return f"HTTP {code}", {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return state, data


def ssh_sessions(address: str, probe: str) -> tuple[str, str]:
    try:
        result = subprocess.run(
            ssh_command(address, f"powershell.exe -NoProfile -NonInteractive -EncodedCommand {_LOADER}"),
            input=probe, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "No response", "Unknown"
    if result.returncode == 255:
        return "Unavailable", "Unknown"
    try:
        sessions = json.loads(result.stdout)["sessions"]
        return "Online", ", ".join(sessions) or "No sign-in"
    except (ValueError, KeyError, TypeError):
        return "Online", "Unknown"


def ollama_status(address: str) -> str:
    state, data = worker_probe(address, "11434/api/ps", read_json=True)
    if state == "Ready":
        return ", ".join(model["name"] for model in data.get("models", [])) or "Ready (empty)"
    return state


def sparse_status(address: str) -> str:
    state, data = worker_probe(address, "8001/health", read_json=True)
    if state == "Ready":
        providers = {"DmlExecutionProvider": "DirectML", "CUDAExecutionProvider": "CUDA", "CPUExecutionProvider": "CPU"}
        return providers.get(data.get("sparse_provider"), "Ready")
    return state


def local_job(log: Path, module: str, progress: str | None = None) -> str:
    active = False
    try:
        pid = int(log.with_suffix(".pid").read_text())
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        active = b"-m" in cmd and module.encode() in cmd and Path(f"/proc/{pid}/cwd").resolve() == ROOT
    except (OSError, ValueError):
        pass
    state = "Running" if active else "Idle"
    if progress is None:
        return state
    try:
        with log.open("rb") as file:
            file.seek(max(0, log.stat().st_size - 8192))
            matches = re.findall(progress, file.read().decode(errors="replace"), re.MULTILINE)
        if matches:
            return f"{state} · {matches[-1]}"
    except OSError:
        pass
    return state


def media_status(name: str, ssh: str, assignment: str | None, vision: str) -> str:
    if vision == "Ready":
        return "OCR ready"
    if vision != "No response":
        return f"OCR {vision}"
    roles = [label for label, hosts in (("OCR", VISION_HOSTS), ("speech", SPEECH_HOSTS)) if name in hosts]
    if not roles:
        return "—"
    if ssh != "Online":
        return "Unavailable"
    if assignment in ("vision", "speech"):
        # An assignment includes startup time. A loopback tunnel has no LAN health URL.
        return "OCR assigned" if assignment == "vision" else "Speech assigned"
    return "/".join(roles) + " on demand"


def snapshot() -> None:
    probe = SESSION_PROBE.read_text(encoding="utf-8")
    assignments = {row["worker"]: row["task"] for row in worker_pools.snapshot()
                   if row["title"] == worker_pools.MEDIA_POOL and row["task"]}
    with ThreadPoolExecutor(max_workers=4 * len(WORKERS) + 3) as pool:
        results = [
            (name, address, pool.submit(ssh_sessions, address, probe),
             pool.submit(ollama_status, address), pool.submit(sparse_status, address),
             pool.submit(worker_probe, address, "8002/health") if name in VISION_HOSTS else None)
            for name, address in WORKERS
        ]
        qdrant = pool.submit(http_probe, "http://127.0.0.1:6333/readyz")
        neo4j = pool.submit(http_probe, "http://127.0.0.1:7474/")
        web = pool.submit(http_probe, "http://127.0.0.1:8080/login")
        rows = [("Worker", "LAN address", "SSH", "Ollama / loaded models", "SPLADE++", "Media assignment", "Windows sessions")]
        for name, address, ssh, ollama, sparse, vision in results:
            status, sessions = ssh.result()
            media = media_status(name, status, assignments.get(f"{name} ({address})"),
                                 vision.result()[0] if vision else "No response")
            rows.append((name, address, status, ollama.result(), sparse.result(), media, sessions))
        print(f"\nCluster Status  {datetime.now().astimezone():%Y-%m-%d %H:%M:%S %Z}\n")
        widths = [max(len(cell) for cell in column) for column in zip(*rows, strict=True)]
        for row in rows:
            print("  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip())
        print(f"\n{COORDINATOR[0]} coordinator    Web {web.result()[0]}  |  Qdrant {qdrant.result()[0]}  |  Neo4j HTTP {neo4j.result()[0]}")
    intake = ROOT / "data/retrieval/intake"
    inbox = local_job(ROOT / "data/retrieval/imports/watch.log", "scraper.import_dropbox")
    graph_queue = local_job(intake / "graph-watch.log", "scraper.corpus_queue")
    embedding_queue = local_job(intake / "embeddings-watch.log", "scraper.corpus_queue")
    paused = " · Queues paused" if (intake / "paused").is_file() else ""
    print(f"Imports{paused}    Inbox {inbox}  |  Graph {graph_queue}  |  Embeddings {embedding_queue}")
    graph_log = ROOT / "data/knowledge-graph/historical-conference-reports/run.log"
    index_log = ROOT / "data/retrieval/qdrant-index.log"
    graph = local_job(graph_log, "scraper.knowledge_graph",
                      r"^(Processed [\d,]+/[\d,]+ chunks|Checkpointed chunk [\d,]+/[\d,]+)")
    indexing = local_job(index_log, "scraper.index_qdrant", r"^(?:Finished )?lds_passages: (indexed [\d,]+, reused [\d,]+)")
    print(f"Historical extraction {graph}")
    print(f"Qdrant indexing       {indexing}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Print one snapshot and exit")
    args = parser.parse_args()
    if not on_coordinator():
        print(f"Open Cluster Status on {COORDINATOR[0]} to view the coordinator and its workers.")
        return 1
    try:
        while True:
            snapshot()
            if args.once or input("\nEnter to refresh or Q to close. ").strip().casefold() == "q":
                return 0
    except (EOFError, KeyboardInterrupt):
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
