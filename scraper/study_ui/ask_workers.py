"""Reserve a cluster worker for interactive inference while background work drains."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from time import monotonic

import requests

from scripts.cluster_hosts import LLM_ENDPOINTS, LLM_HOSTS, cluster_host, is_embedding_only
from scripts.worker_pools import ASK_POOL, POLL_SECONDS, worker_pool


class AskWorkerUnavailable(RuntimeError):
    pass


def worker_name(url: str) -> str:
    return cluster_host(url) or "the configured worker"


def is_llm_worker(url: str) -> bool:
    return cluster_host(url) in LLM_HOSTS


def commentary_context(url: str, model: str, baseline: int) -> int:
    """Return the configured maximum context for commentary on this worker."""
    if is_llm_worker(url) and model in {"gemma4:e4b", "gemma4:12b", "gemma4:26b"}:
        return 32768
    return baseline


def _installed_models(url: str) -> set[str]:
    with requests.Session() as session:
        session.trust_env = False
        try:
            response = session.get(f"{url}/api/tags", timeout=(2, 4), allow_redirects=False)
            response.raise_for_status()
            return {item["name"] for item in response.json()["models"]}
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return set()


def commentary_models(preferred: str, model: str, fallback: str | None) -> dict[str, str]:
    # A stale preferred URL must not promote an embedding worker just because
    # it still has Gemma installed. Standalone deployments can supply their own URL.
    endpoints = tuple(dict.fromkeys(url for url in (preferred, *LLM_ENDPOINTS)
                                   if url and not is_embedding_only(url)))
    if not endpoints:
        return {}
    with ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        installed = dict(zip(endpoints, pool.map(_installed_models, endpoints)))
    models = {url: model for url in endpoints if model in installed[url]}
    if fallback:
        models.update((url, fallback) for url in endpoints if url not in models and fallback in installed[url])
    return models


@contextmanager
def reserve(endpoints, *, task: str, deadline: float, report=None, cancelled: Event | None = None):
    if not endpoints:
        raise AskWorkerUnavailable("No eligible Ask worker is online.")
    stop = cancelled if cancelled is not None else Event()
    previous = ""
    with worker_pool(ASK_POOL, endpoints) as controls:
        while not stop.is_set():
            reservation = controls.reserve_for_ask(task)
            if reservation:
                url, busy, assigned = reservation
                if not busy:
                    if report:
                        report(f"{task}…")
                    yield url, assigned
                    return
                status = "Waiting for the current task to finish…"
            else:
                status = "Waiting for available capacity…"
            if report and status != previous:
                report(status)
                previous = status
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            stop.wait(min(POLL_SECONDS, remaining))
    raise AskWorkerUnavailable("No inference worker became free in time.")
