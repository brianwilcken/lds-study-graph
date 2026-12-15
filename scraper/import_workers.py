"""Run a prepared Docling service on a reserved cluster worker."""

from __future__ import annotations

from base64 import b64encode
from contextlib import contextmanager
from dataclasses import dataclass
from ipaddress import ip_address
import json
import os
from shlex import quote
import socket
import subprocess
import time

import requests

from scripts.cluster_hosts import LLM_HOSTS, SPEECH_HOSTS, VISION_HOSTS, WORKERS, is_embedding_only, ssh_command


class WorkerUnavailable(RuntimeError):
    """The worker could not accept a file."""


@dataclass(frozen=True)
class MediaWorker:
    host: str
    address: str
    kind: str
    endpoint: str | None = None

    @property
    def slot(self) -> str:
        return f"http://{self.address}"

    @property
    def container(self) -> str:
        if self.kind == "vision":
            return "vllm-vllm-1"
        return "vllm-speech-cuda-1"

    def command(self, script: str) -> list[str]:
        user = "root" if self.host in {"Venus", "Pluto"} else "bmwin"
        bash = b64encode(script.encode()).decode()
        powershell = f"wsl.exe -d Ubuntu --user {user} -- bash -c 'printf %s {bash} | base64 -d | bash'; exit $LASTEXITCODE"
        encoded = b64encode(powershell.encode("utf-16le")).decode()
        return ssh_command(self.address, f"powershell.exe -NoProfile -NonInteractive -EncodedCommand {encoded}")


def workers_for(kind: str, endpoints: list[str]) -> list[MediaWorker]:
    addresses = dict(WORKERS)
    roster = {host: addresses[host] for host in (SPEECH_HOSTS if kind == "speech" else LLM_HOSTS)}
    if not endpoints:
        names = VISION_HOSTS if kind == "vision" else tuple(roster)
        return [MediaWorker(host, roster[host], kind) for host in names]
    workers = []
    for argument in endpoints:
        host, separator, endpoint = argument.partition("=")
        host = next((name for name in roster if name.casefold() == host.casefold()), host)
        if host not in roster or not separator or not endpoint.startswith(("http://", "https://")):
            raise ValueError(f"Use NAME=URL for {kind} with one of these workers: {', '.join(roster)}")
        if is_embedding_only(endpoint):
            raise ValueError("This worker is reserved for embeddings.")
        workers.append(MediaWorker(host, roster[host], kind, endpoint.rstrip("/").removesuffix("/v1")))
    return workers


def _ready(worker: MediaWorker, endpoint: str) -> bool:
    key = os.getenv("VLLM_API_KEY" if worker.kind == "vision" else "SPEECH_API_KEY")
    with requests.Session() as session:
        session.trust_env = False
        try:
            response = session.get(f"{endpoint}/v1/models", timeout=(2, 5),
                                   headers={"Authorization": f"Bearer {key}"} if key else {},
                                   allow_redirects=False)
            return response.ok and bool(response.json()["data"])
        except (requests.RequestException, KeyError, ValueError):
            return False


def release_graph_model(worker: MediaWorker) -> None:
    """Free the borrowed worker's graph model after its current chunk is saved."""
    endpoint = f"http://{worker.address}:11434"
    with requests.Session() as session:
        session.trust_env = False
        try:
            response = session.get(f"{endpoint}/api/ps", timeout=(3, 8))
            response.raise_for_status()
            names = {model.get("name") for model in response.json()["models"]}
            for model in names & {"gemma4:26b", "gemma4:31b"}:
                response = session.post(f"{endpoint}/api/generate", timeout=(3, 30),
                                        json={"model": model, "keep_alive": 0, "stream": False})
                response.raise_for_status()
        except (OSError, ValueError, KeyError) as exc:
            raise WorkerUnavailable(f"Could not release the graph model on {worker.host}") from exc


@contextmanager
def open_endpoint(worker: MediaWorker):
    if worker.endpoint:
        if not _ready(worker, worker.endpoint):
            raise WorkerUnavailable("Configured Docling service is unavailable")
        yield worker.endpoint
        return

    name = quote(worker.container)
    try:
        command = worker.command(f"docker inspect --type container -f '{{{{.State.Running}}}} {{{{json .HostConfig.PortBindings}}}}' {name}")
        result = subprocess.run(command, capture_output=True, text=True, timeout=20, check=True)
        status, bindings = result.stdout.strip().split(maxsplit=1)
        running = status == "true"
        if not json.loads(bindings)["8000/tcp"]:
            raise ValueError("The container has no published API port")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise WorkerUnavailable(f"Prepared {worker.kind} container is unavailable on {worker.host}") from exc

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        local_port = sock.getsockname()[1]
    command = worker.command((f"docker start {name} >&2 && " if not running else "") + f"exec docker wait {name}")
    command[-2:-2] = ["-o", "ServerAliveInterval=15"]
    holder = None
    tunnel = None
    try:
        holder = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 240
        while holder.poll() is None and time.monotonic() < deadline:
            try:
                ports = subprocess.run(worker.command(f"docker port {name} 8000/tcp"), capture_output=True,
                                       text=True, timeout=15, check=True)
                host_ip, port = ports.stdout.splitlines()[0].rsplit(":", 1)
                address = ip_address(host_ip.strip("[]"))
                if address.is_unspecified:
                    host_ip = "127.0.0.1" if address.version == 4 else "[::1]"
                port_number = int(port)
                lan = None if address.is_loopback else f"http://{worker.address}:{port_number}"
                break
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                time.sleep(2)
        else:
            raise WorkerUnavailable(f"{worker.kind} container on {worker.host} did not publish a port")
        ssh_target = ssh_command(worker.address, "")
        forward = ssh_target[:-2] + ["-N", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15",
                                    "-L", f"127.0.0.1:{local_port}:{host_ip}:{port_number}", ssh_target[-2]]
        tunnel = subprocess.Popen(forward, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        local = f"http://127.0.0.1:{local_port}"
        while holder.poll() is None and (lan or tunnel.poll() is None) and time.monotonic() < deadline:
            if lan and _ready(worker, lan):
                endpoint = lan
                break
            if tunnel.poll() is None and _ready(worker, local):
                endpoint = local
                break
            time.sleep(2)
        else:
            raise WorkerUnavailable(f"{worker.kind} container on {worker.host} did not become ready")
        yield endpoint
    finally:
        if holder is not None:
            try:
                if not running:
                    subprocess.run(worker.command(f"docker stop --time 30 {name}"), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45, check=True)
            finally:
                for process in (tunnel, holder):
                    if process is not None and process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
