"""Show live status for the inference workers and the Ceres controller."""

from __future__ import annotations

import argparse
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

from cluster_hosts import WORKERS, ssh_command


ROOT = Path(__file__).resolve().parents[1]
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
    state, data = http_probe(f"http://{address}:11434/api/ps", read_json=True)
    if state == "Ready":
        return ", ".join(model["name"] for model in data.get("models", [])) or "Ready (empty)"
    return state


def sparse_status(address: str) -> str:
    state, data = http_probe(f"http://{address}:8001/health", read_json=True)
    if state == "Ready":
        providers = {"DmlExecutionProvider": "DirectML", "CUDAExecutionProvider": "CUDA", "CPUExecutionProvider": "CPU"}
        return providers.get(data.get("sparse_provider"), "Ready")
    return state


def local_job(log: Path, module: str, progress: str) -> str:
    active = False
    try:
        pid = int(log.with_suffix(".pid").read_text())
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        active = b"-m" in cmd and module.encode() in cmd and Path(f"/proc/{pid}/cwd").resolve() == ROOT
    except (OSError, ValueError):
        pass
    state = "Running" if active else "Idle"
    try:
        with log.open("rb") as file:
            file.seek(max(0, log.stat().st_size - 8192))
            matches = re.findall(progress, file.read().decode(errors="replace"), re.MULTILINE)
        if matches:
            return f"{state} · {matches[-1]}"
    except OSError:
        pass
    return state


def snapshot() -> None:
    probe = SESSION_PROBE.read_text(encoding="utf-8")
    with ThreadPoolExecutor(max_workers=4 * len(WORKERS) + 2) as pool:
        results = [
            (name, address, pool.submit(ssh_sessions, address, probe),
             pool.submit(ollama_status, address), pool.submit(sparse_status, address),
             pool.submit(http_probe, f"http://{address}:8002/health"))
            for name, address in WORKERS
        ]
        qdrant = pool.submit(http_probe, "http://127.0.0.1:6333/readyz")
        neo4j = pool.submit(http_probe, "http://127.0.0.1:7474/")
        rows = [("Worker", "LAN address", "SSH", "Ollama / loaded models", "SPLADE++", "vLLM", "Windows sessions")]
        for name, address, ssh, ollama, sparse, vision in results:
            status, sessions = ssh.result()
            rows.append((name, address, status, ollama.result(), sparse.result(), vision.result()[0], sessions))
        print(f"\nCluster Status  {datetime.now().astimezone():%Y-%m-%d %H:%M:%S %Z}\n")
        widths = [max(len(cell) for cell in column) for column in zip(*rows, strict=True)]
        for row in rows:
            print("  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip())
        print(f"\nCeres controller      Qdrant {qdrant.result()[0]}  |  Neo4j HTTP {neo4j.result()[0]}")
    graph_log = ROOT / "data/knowledge-graph/historical-conference-reports/run.log"
    index_log = ROOT / "data/retrieval/qdrant-index.log"
    graph = local_job(graph_log, "scraper.knowledge_graph",
                      r"^(Processed [\d,]+/[\d,]+ chunks|Checkpointed chunk [\d,]+/[\d,]+)")
    indexing = local_job(index_log, "scraper.index_qdrant", r"^(?:Finished )?lds_passages: (indexed [\d,]+, reused [\d,]+)")
    print(f"Historical extraction {graph}")
    print(f"Qdrant indexing       {indexing}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Print one snapshot and exit")
    args = parser.parse_args()
    try:
        while True:
            snapshot()
            if args.once or input("\nEnter to refresh or Q to close. ").strip().casefold() == "q":
                return
    except (EOFError, KeyboardInterrupt):
        return


if __name__ == "__main__":
    main()
