"""Run the design questions against an idle, published local corpus."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import re
from statistics import median
from threading import Event
from time import monotonic

import requests

from scraper.study_ui import ask_workers, commentary, exploration, ranking, retrieval
from scraper.study_ui.graph import PassageGraph
from scripts.worker_pools import snapshot

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "docs" / "retrieval" / "agentic-retrieval.md"
HOSTS = {ask_workers.worker_name(url): url for url in ask_workers.LLM_ENDPOINTS}


def inventory():
    if any(row["task"] and row["title"] != "Ask" for row in snapshot()):
        raise RuntimeError("Run the comparison while background extraction is idle.")
    with requests.Session() as session:
        session.trust_env = False
        index = session.get(retrieval._index_url(), timeout=10).json()["result"]
        graph = PassageGraph(session)
        return {
            "sources": sorted(retrieval.ready_collections() - {"imported"}),
            "points": index["points_count"], "index": index["config"]["metadata"],
            "nodes": graph._read("MATCH (n) RETURN count(n) AS n")[0]["n"],
            "edges": graph._read("MATCH ()-[r]->() RETURN count(r) AS n")[0]["n"],
        }


async def trial(question, sources, effort, model):
    events = []
    started = monotonic()

    def elapsed():
        return round(monotonic() - started, 3)

    def report(event):
        events.append({"seconds": elapsed(), **{k: v for k, v in event.items() if k != "result"}})

    result, hits = retrieval.lookup(question, sources, True)
    first = elapsed()
    run = exploration.Exploration(result, hits, sources, effort, model, asyncio.Event(), report)
    result = await run.run()
    frozen = elapsed()
    try:
        answer = await asyncio.to_thread(commentary.answer, result, model=model, cancelled=Event(),
                                         report=lambda msg: report({"status": msg}))
    except ask_workers.AskWorkerUnavailable as exc:
        answer = {"notice": str(exc), "explanation": []}
    total = elapsed()
    passages = {item["id"]: item for item in result["passages"]}
    cited = {key for p in answer["explanation"] for key in p["citations"]}
    assert cited <= passages.keys()
    return {
        "first_s": first, "exploration_s": round(frozen - first, 3), "final_s": total,
        "added": len(passages) - len(hits),
        "added_cited": sum(passages[key]["origin"] == "graph" for key in cited),
        "reason": result["exploration_reason"], "paragraphs": len(answer["explanation"]),
        "notice": answer["notice"], "result": result | answer, "events": events,
    }


async def compare_workers(question, sources, model):
    """Replay a fixed Medium first hop with warm models and identical inputs."""
    result, hits = retrieval.lookup(question, sources, True)
    stop = asyncio.Event()
    run = exploration.Exploration(result, hits, sources, "medium", model, stop, lambda event: None)
    state = await run.prepare({"hop": 0, "frontier": {}})
    batches = run.batches(state["candidates"])
    if len(batches) < 4:
        raise RuntimeError("Choose a question with four first-hop batches.")
    urls = ask_workers.LLM_ENDPOINTS
    budget = exploration.BUDGETS["medium"][1]

    async def measure(hosts, work, limit):
        completed = 0
        workers = set()

        def progress(done, active, scores):
            nonlocal completed
            completed = done
            workers.update(active)

        start = monotonic()
        await ranking.score(work, list(hosts), model, start + limit, stop, progress)
        return {"seconds": round(monotonic() - start, 3), "completed": completed, "workers": sorted(workers)}

    warm = await asyncio.gather(*(measure([url], [batches[0]], 120) for url in urls))
    if not all(row["completed"] for row in warm):
        raise RuntimeError("A model failed to warm up.")
    counts = list(range(1, len(urls) + 1))
    times = {n: [] for n in counts}
    for shift in range(len(counts)):
        for count in counts[shift:] + counts[:shift]:
            row = await measure(urls[:count], batches, budget)
            times[count].append(row)
            print(count, row, flush=True)
    return {"budget_s": budget, "question": question, "batches": batches, "trials": times,
            "median_s": {n: median(row["seconds"] for row in rows) for n, rows in times.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=commentary.MODEL_OPTIONS, default="gemma4:26b")
    parser.add_argument("--hosts", nargs="+", choices=HOSTS, default=["Pluto"])
    parser.add_argument("--questions", nargs="+", type=int, choices=range(1, 6), default=list(range(1, 6)))
    parser.add_argument("--efforts", nargs="+", choices=exploration.BUDGETS, default=list(exploration.BUDGETS))
    parser.add_argument("--output", type=Path, default=ROOT / "data/agentic-pilot")
    parser.add_argument("--compare-workers", action="store_true",
                        help="Replay four identical first-hop batches on increasing numbers of warm hosts")
    args = parser.parse_args()
    if args.compare_workers and len(set(args.hosts)) < 2:
        parser.error("Supply at least two different --hosts, starting with the baseline host.")
    # Limit this process's model discovery, leaving cluster assignments untouched.
    ask_workers.LLM_ENDPOINTS = tuple(HOSTS[name] for name in dict.fromkeys(args.hosts))
    os.environ["LDS_STUDY_COMMENTARY_URL"] = ask_workers.LLM_ENDPOINTS[0]
    if any(args.model not in ask_workers._installed_models(url) for url in ask_workers.LLM_ENDPOINTS):
        parser.error("Every pilot host must have the selected model online.")
    questions = re.split(r"^### \d+\. .*\n", DESIGN.read_text(encoding="utf-8"), flags=re.M)[1:]
    args.output.mkdir(parents=True, exist_ok=True)
    corpus = inventory()
    for n in args.questions:
        question = " ".join(questions[n-1].split())
        if args.compare_workers:
            row = asyncio.run(compare_workers(question, corpus["sources"], args.model))
            if inventory() != corpus:
                raise RuntimeError("Corpus changed during the comparison.")
            name = f"{args.model.split(':')[1]}-{n}-comparison"
            (args.output / f"{name}.json").write_text(json.dumps({
                "inventory": corpus, "hosts": args.hosts, "model": args.model, **row,
            }, indent=2))
            continue
        for effort in args.efforts:
            name = f"{args.model.split(':')[1]}-{'-'.join(args.hosts)}-{n}-{effort}"
            row = asyncio.run(trial(question, corpus["sources"], effort, args.model))
            if inventory() != corpus:
                raise RuntimeError("Corpus changed during the pilot.")
            print(name, {k: v for k, v in row.items() if k not in ("result", "events")}, flush=True)
            (args.output / f"{name}.json").write_text(json.dumps({
                "inventory": corpus, "hosts": args.hosts, "effort": effort, "model": args.model, **row,
            }, indent=2))


if __name__ == "__main__":
    main()
