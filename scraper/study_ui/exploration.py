"""Per-search LangGraph traversal. Only the Ask host leases are shared."""

import asyncio
from copy import copy
from dataclasses import dataclass
import logging
from time import monotonic
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
import requests

from scraper.study_ui import ask_workers, audit, commentary, document_access, ranking, retrieval

_LOG = logging.getLogger(__name__)
Effort = Literal["low", "medium", "high"]
BUDGETS = {"low": (1, None), "medium": (3, 45), "high": (5, 120)}
_BATCH_SIZE = 6
_MAX_BATCHES = 4
_BRANCHES = 6
_COMMON = set("have what that they this from will would how does could should with which their "
              "than other such into even some these when why according might about there exist "
              "any him his its one been between like them out being without her she also not are our can".split())


@dataclass
class Candidate:
    row: dict
    path: list
    neighbor: str
    evidence: dict[int, dict]

    def prompt(self, number, compact):
        return {
            "candidate_id": number, "path": self.path,
            "relationship": _relationship(self.row),
            "evidence": [
                {"id": key, "source": item["collection"], "text": item["quote"][:200 if compact else 500],
                 **({} if compact else {"title": item["title"][:100]})}
                for key, item in self.evidence.items()
            ],
        }


def _relationship(row):
    return [row["source"]["name"][:100], row["predicate"][:80], row["target"]["name"][:100]]


class _State(TypedDict):
    hop: int
    frontier: dict[str, list]
    candidates: dict[int, Candidate]
    scores: list
    batches: list


class Exploration:
    def __init__(self, result, hits, collections, effort: Effort, model, stop, report, *, checkpoint=None,
                 documents=None):
        self.effort = effort
        self.depth, self.seconds = BUDGETS[effort]
        self.deadline = monotonic() + self.seconds if self.seconds else None
        self.question = result["question"]
        self.hits = hits
        self.collections = collections
        self.model = model
        self.stop = stop
        self.report = report
        self.checkpoint = checkpoint
        self.graph = retrieval.EvidenceGraph(result, collections, documents)
        self.visited = set()
        self.expanded = set()
        self.spans = {}
        self.hosts = []
        self.reason = ""
        self.partial_hop = False
        self.terms = sorted(set(commentary._WORDS.findall(self.question.casefold()))
                            - commentary._STOP_WORDS - _COMMON)[:32]

    def finished(self):
        if self.stop.is_set():
            return "stopped"
        if self.deadline and monotonic() >= self.deadline:
            return "deadline"
        return self.reason

    async def read(self, fn, *args):
        """A slow database or discovery call must not hold up stop or freeze."""
        if self.finished():
            return None
        task = asyncio.create_task(asyncio.to_thread(fn, *args))
        stopped = asyncio.create_task(self.stop.wait())
        try:
            remaining = max(0, self.deadline - monotonic()) if self.deadline else None
            done, _ = await asyncio.wait([task, stopped], timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
            if task in done and not self.finished():
                return task.result()
            return None
        finally:
            task.cancel()
            stopped.cancel()
            await asyncio.gather(task, stopped, return_exceptions=True)

    def fetch(self, frontier):
        if not frontier:
            self.graph.load_titles()
        with requests.Session() as session:
            session.trust_env = False
            db = retrieval.PassageGraph(session, documents=self.graph.documents)
            seeds = [] if frontier else db.seeds(self.hits, self.collections)
            seed_ids = sorted(frontier or {e["id"] for row in seeds for e in row["entities"]})
            rows = db.candidates(self.hits, seed_ids, self.collections, self.terms,
                                 sorted(self.visited)) if seed_ids else []
            return seeds, rows

    def candidates(self, rows, frontier):
        candidates = {}
        number = 0
        skipped = []
        for row in rows:
            source, target = row["source"]["id"], row["target"]["id"]
            if source not in frontier:
                source, target = target, source
            if source not in frontier:
                continue
            duplicate = row["relationship_id"] in self.visited
            if duplicate or len(candidates) >= _MAX_BATCHES * _BATCH_SIZE:
                refs = [e["excerpt"]["id"] for e in row["excerpts"]
                        if self.graph.permits(e["excerpt"])]
                if refs:
                    spans = (support["excerpt"] for support in row["excerpts"]
                             if self.graph.permits(support["excerpt"]) and not support.get("direct_id"))
                    unranked = [self.graph.passage("evidence-" + span["id"], span) for span in spans
                                  if span.get("source_revision") and span.get("text")]
                    skipped.append({"edge_id": f'relationship-{row["relationship_id"]}', "source_ids": refs,
                                    "decision": "duplicate" if duplicate else "candidate_limit",
                                    **audit.unranked(row, unranked)})
                continue
            evidence = {}
            for support in row["excerpts"]:
                extra = support["excerpt"]
                if not self.graph.permits(extra) or not extra["text"].strip():
                    continue
                if direct := support["direct_id"]:
                    if direct not in self.graph.passages:
                        continue
                    # Score the actual span, link back to the full Qdrant passage.
                    item = self.graph.passages[direct] | {"quote": extra["text"], "source": retrieval._source(extra)}
                else:
                    span = (extra["collection"], extra.get("talk_id") or extra.get("chunk_id"),
                            extra.get("start"), extra.get("end"), extra["text"])
                    key = self.spans.setdefault(span, f'evidence-{extra["id"]}')
                    item = self.graph.passage(key, extra)
                number += 1
                evidence[number] = item
            if evidence:
                self.visited.add(row["relationship_id"])
                candidates[len(candidates) + 1] = Candidate(row, frontier[source], target, evidence)
        if skipped:
            audit.report("skipped", items=skipped)
        return candidates

    def progress(self, hop, total=0, done=0, workers=(), found=0):
        self.report({"type": "exploration_progress", "hop": hop, "max_hops": self.depth,
                     "completed_batches": done, "total_batches": total, "active_workers": len(workers),
                     "evidence_found": len(self.graph.passages) - len(self.graph.result["passages"]) + found})

    def start_hop(self, hop, frontier):
        settings = {"effort": self.effort, "collections": self.collections, "hop_limit": self.depth,
                    "time_limit_seconds": self.seconds}
        if self.graph.documents:
            settings["document_ids"] = list(self.graph.documents)
        if self.depth == 1:
            settings.update(passage_limit=retrieval._EXPANSION_LIMIT, ranking=False)
        else:
            settings.update(ranking=True, candidate_limit=_BATCH_SIZE * _MAX_BATCHES, batch_size=_BATCH_SIZE,
                            branch_limit=_BRANCHES, minimum_score=ranking.MIN_SCORE)
        audit.report("hop_start", hop=hop, settings=settings,
                     seed_ids=[f"entity-{i}" for i in frontier] or [hit["id"] for hit in self.hits])
        self.progress(hop)

    async def prepare(self, state: _State):
        frontier = state["frontier"]
        hop = state["hop"] + 1
        self.start_hop(hop, frontier)
        data = await self.read(self.fetch, frontier)
        candidates = {}
        if data:
            seeds, rows = data
            if seeds:
                frontier = self.graph.start(seeds)
            self.expanded.update(frontier)
            candidates = self.candidates(rows, frontier)
        return {"hop": hop, "candidates": candidates, "batches": self.batches(candidates)}

    def batches(self, candidates):
        compact = self.model == "gemma4:26b"
        count, length = (3, 60) if compact else (8, 100)
        recent = list(self.graph.passages.values())[-count:]
        known = [p["quote"][:length] for p in recent]
        prompts = [item.prompt(key, compact) for key, item in candidates.items()]
        batches = [{"question": self.question, "known": known, "candidates": prompts[i:i + _BATCH_SIZE]}
                   for i in range(0, len(prompts), _BATCH_SIZE)]

        def reference(key):
            item = candidates[key]
            row = item.row
            via = row["target"]["id"] if item.neighbor == row["source"]["id"] else row["source"]["id"]
            return {"number": key, "relationship": _relationship(row), "edge_id": f'relationship-{row["relationship_id"]}',
                    "endpoints": [row["source"], row["target"]], "via": f"entity-{via}", "paths": self.graph.paths.get(via, []),
                    "evidence": [audit.reference(p) | {"number": n} for n, p in item.evidence.items()]}

        audit.report("plan", known_ids=[p["id"] for p in recent],
                     settings=ranking.options(self.model) | {"max_picks": ranking.MAX_PICKS,
                                                             "context_chars": length},
                     batches=[{"input_version": audit.version(batch),
                               "candidates": [reference(c["candidate_id"]) for c in batch["candidates"]]}
                              for batch in batches])
        return batches

    async def score(self, state: _State):
        candidates = state["candidates"]
        if not candidates or self.finished():
            return {"scores": []}
        if state["hop"] == 1:
            models = await self.read(ask_workers.commentary_models, commentary.preferred_worker(), self.model, None)
            self.hosts = list(models or {})[:4]
        batches = state["batches"]
        completed = 0

        def progress(done, workers, scores):
            nonlocal completed
            if self.checkpoint and done > completed:
                # Project the same winners Stop would retain. Later batches can
                # displace them, so leave the live graph and frontier untouched.
                graph = copy(self.graph)
                graph.passages = graph.passages.copy()
                graph.nodes = graph.nodes.copy()
                graph.edges = graph.edges.copy()
                graph.paths = graph.paths.copy()
                self.apply_scores(graph, candidates, scores)
                self.checkpoint(graph.snapshot() | {"progress": {
                    "hop": state["hop"], "completed_batches": done, "total_batches": len(batches),
                }})
            completed = done
            found = {key for _, _, evidence in self.strongest(candidates, scores) for key in evidence}
            self.progress(state["hop"], len(batches), done, workers, len(found - self.graph.passages.keys()))

        # Leave room for later hops, but allow a cold model longer to start.
        remaining_hops = self.depth - state["hop"] + 1
        now = monotonic()
        share = (self.deadline - now) / remaining_hops
        # A cold 26B prompt can take most of Medium's 45 seconds.
        first_share = 2.85 if self.model == "gemma4:26b" else 2
        limit = min(self.deadline, now + share * (first_share if state["hop"] == 1 else 1.25))
        audit.report("budget", seconds=round(max(0, limit - now), 3))
        scores = await ranking.score(batches, self.hosts, self.model, limit, self.stop, progress)
        if not self.hosts:
            self.reason = "unavailable"
        elif completed < len(batches) and monotonic() >= limit:
            # A hop can run out of its share while later hops still have
            # time to follow the evidence that did arrive.
            self.partial_hop = True
            if not scores:
                self.reason = "deadline"
        return {"scores": scores}

    def strongest(self, candidates, scores):
        best = {}
        for score, key, ids in scores:
            previous, kept = best.get(key, (0, set()))
            best[key] = max(previous, score), kept.union(ids)

        # Prefer independent sources on ties. Keep ranking deterministic when
        # parallel batches arrive out of order.
        seen = {p["collection"] for p in self.graph.passages.values()}

        def priority(key):
            score, ids = best[key]
            fresh = any(candidates[key].evidence[i]["collection"] not in seen for i in ids)
            return score, fresh, -key

        for _ in range(min(len(best), _BRANCHES)):
            key = max(best, key=priority)
            score, ids = best.pop(key)
            item = candidates[key]
            evidence = {}
            for i in sorted(ids):
                passage = item.evidence[i]
                seen.add(passage["collection"])
                evidence[passage["id"]] = passage
            yield item, score, evidence

    def apply_scores(self, graph, candidates, scores):
        frontier = {}
        for item, score, evidence in self.strongest(candidates, scores):
            new = evidence.keys() - graph.passages.keys()
            for passage_id, passage in evidence.items():
                graph.passages.setdefault(passage_id, passage)
            source = item.row["source"]["id"]
            via = item.row["target"]["id"] if item.neighbor == source else source
            paths = graph.connect(item.row, evidence, via)
            if (new or score >= 4) and item.neighbor not in self.expanded:
                frontier.setdefault(item.neighbor, [*item.path, _relationship(item.row)])
                graph.paths.setdefault(item.neighbor, paths)
        return frontier

    async def merge(self, state: _State):
        frontier = self.apply_scores(self.graph, state["candidates"], state["scores"])
        self.report({"type": "hop", "hop": state["hop"], "result": self.graph.snapshot()})
        audit.report("hop_end", outcome=self.finished() or "complete")
        return {"frontier": frontier}

    def route(self, state: _State):
        return "prepare" if state["frontier"] and state["hop"] < self.depth and not self.finished() else END

    async def run(self):
        result = self.graph.result
        try:
            if self.depth == 1:
                self.start_hop(1, {})
                skipped = []
                expanded = await self.read(retrieval.expand_low, result, self.hits, self.collections, skipped,
                                           self.graph.documents)
                if expanded:
                    if skipped:
                        audit.report("skipped", items=skipped)
                    result = expanded
                    self.report({"type": "hop", "hop": 1, "result": result})
                audit.report("hop_end", outcome=self.finished() or "complete")
            else:
                workflow = StateGraph(_State)
                workflow.add_node("prepare", self.prepare)
                workflow.add_node("score", self.score)
                workflow.add_node("merge", self.merge)
                workflow.add_edge(START, "prepare")
                workflow.add_edge("prepare", "score")
                workflow.add_edge("score", "merge")
                workflow.add_conditional_edges("merge", self.route)
                await workflow.compile().ainvoke({"hop": 0, "frontier": {}})
                result = self.graph.snapshot()
        except document_access.AccessChanged:
            raise
        except Exception:
            _LOG.warning("Graph exploration failed", exc_info=True)
            self.reason = "error"
            audit.report("hop_end", outcome="error")
            result = self.graph.snapshot()
        reason = self.finished() or ("deadline" if self.partial_hop else "complete")
        notice = {
            "unavailable": f"Connection ranking with {self.model} is currently unavailable.",
            "error": "Graph exploration was interrupted. Showing the passages found so far.",
            "deadline": "Exploration reached its time limit.",
            "stopped": "Exploration stopped.",
        }.get(reason, "")
        notice = " ".join(filter(None, [result.get("graph_notice"), notice]))
        return result | {"graph_notice": notice, "exploration_reason": reason}
