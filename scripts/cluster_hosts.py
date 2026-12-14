"""Cluster roster, coordinator, and SSH connection settings."""

from pathlib import Path
from socket import gethostname
from urllib.parse import urlsplit


COORDINATOR = ("Jupiter", "192.168.68.70")
WORKERS = (
    COORDINATOR,
    ("Saturn", "192.168.68.68"),
    ("Venus", "192.168.68.57"),
    ("Pluto", "192.168.68.58"),
    ("Neptune", "192.168.68.59"),
    ("Callisto", "192.168.68.74"),
)
SHUTDOWN_WORKERS = tuple(worker for worker in WORKERS if worker != COORDINATOR)
VISION_HOSTS = (COORDINATOR[0], "Saturn", "Venus")
SPEECH_HOSTS = (COORDINATOR[0], "Venus", "Saturn")
SSH_DIR = Path.home() / ".ssh"
IDENTITY = SSH_DIR / "lds_cluster"
HOST_KEYS = SSH_DIR / "lds_cluster_known_hosts"
_NAMES_BY_ADDRESS = {address: name for name, address in WORKERS}
_ADDRESSES_BY_NAME = dict(WORKERS)
EMBEDDING_PRIMARY = ("Neptune", "Callisto")
EMBEDDING_FALLBACK = ("Saturn", "Jupiter", "Venus", "Pluto")


def on_coordinator() -> bool:
    return gethostname().partition(".")[0].casefold() == COORDINATOR[0].casefold()


def embedding_endpoints(hosts):
    return tuple((f"http://{_ADDRESSES_BY_NAME[host]}:11434", f"http://{_ADDRESSES_BY_NAME[host]}:8001")
                 for host in hosts)


def worker_label(url: str) -> str:
    """Retain the endpoint alongside the name of a known cluster worker."""
    name = _NAMES_BY_ADDRESS.get(urlsplit(url).hostname)
    return f"{name} ({url})" if name else url


def ssh_command(address: str, command: str) -> list[str]:
    return [
        "ssh", "-F", "/dev/null", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
        "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={HOST_KEYS}",
        "-o", "GlobalKnownHostsFile=/dev/null", "-o", "HostKeyAlgorithms=ssh-ed25519",
        "-o", "IdentitiesOnly=yes", "-i", str(IDENTITY), f"bmwin@{address}", command,
    ]
