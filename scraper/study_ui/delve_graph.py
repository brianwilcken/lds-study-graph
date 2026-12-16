"""Graph starting points. Search only from the frozen claim or model-selected evidence."""

import asyncio
from time import monotonic

import requests
from fastapi import HTTPException

from scraper.study_ui import audit, delve_review, delve_search, document_access, locations, retrieval, source_catalog


def focus(start):
    target = {"kind": start["kind"], "title": start["title"],
              "research_path": [{"question": item["question"][:300], "start": item["title"][:160]}
                                for item in start["research_path"][-8:]]}
    if start["kind"] == "entity":
        return target | {"entity": start["entity"]}
    return target | {key: start[key] for key in ("subject", "predicate", "object")}


class GraphReview(delve_review.Review):
    def initialize(self):
        self.focus = focus(self.start)
        self.enabled = bool(self.graph.collections or self.graph.documents)
        self.claim = self.start["kind"] == "relationship"
        nodes = [self.start["subject"], self.start["object"]] if self.claim else [self.start["entity"]]
        self.roots = {n["id"]: n for n in nodes}
        self.graph.nodes.update(self.roots)
        self.frontier = {key.removeprefix("entity-") for key in self.roots}
        self.graph.paths.update({key: [[]] for key in self.frontier})
        if not self.claim:
            return

        spans = []
        for index, support in enumerate(self.start["supports"]):
            passage = self.known[support["passage_id"]]
            if support["quote"] != passage["quote"]:
                passage = passage | {"id": f'support-{self.branch["revision_id"]}-{index}', "origin": "delve",
                                     "quote": support["quote"], "source": support["source"]}
            pid = self._add(passage, {"route": "support"})
            if pid not in self.required:
                self.required.append(pid)
                spans.append({"passage_id": pid, "text": support["quote"], "source": support["source"]})
        key = self.start["edge_id"]
        self.graph.edges[key] = {"id": key, "source": self.start["subject"]["id"],
                                 "target": self.start["object"]["id"], "label": self.start["label"],
                                 "predicate": self.start["predicate"],
                                 "evidence": self.required.copy(), "spans": spans, "lead": True}
        self.focus["support_count"] = len(self.required)

    def remaining(self):
        return self.limits["candidate_limit"] - self.used

    def active(self):
        return self.remaining() > 0 and bool(self.hosts) and not self.control.reason(self.deadline)

    async def follow(self, hop, frontier, record):
        self.control.report("Following connections", hop=hop)
        graph = await self.control.lookup(asyncio.to_thread(self.fetch, frontier), self.deadline, None)
        if graph is None:
            record["graph_error"] = self.control.reason(self.deadline) or "unavailable"
            self.partial = True
            return []
        return self.discover(hop, frontier, *graph)

    async def search(self, snapshot, user, scope, ready, record, selected):
        """Bound the fan-out and total depth, preserving the input of each route."""
        depth = self.limits["semantic_depth"]
        if self.start["kind"] == "commentary":
            queries = [("claim", "highlight", self.start["quote"], {})]
        elif self.claim:
            queries = [("claim", self.start["edge_id"], self.start["title"], {})]
        else:
            queries = []
        for p in selected:
            queries.append(("corpus", p["id"], p["quote"], p))
        queries = queries[:min(depth, self.remaining())]
        if not queries:
            return
        if self.branch["counterarguments"]:
            _, via, text, passage = queries[0]
            queries.append(("counterarguments", via,
                            f'Counterarguments, objections and contrary evidence concerning {self.branch["question"]}\n{text}',
                            passage))
        self.control.report("Searching selected sources")
        semaphore = asyncio.Semaphore(2)

        async def lookup(route, via, text, passage):
            async with semaphore:
                step = {"route": route, "count": 0, "started_at": audit.now()}
                hits = []
                try:
                    async with asyncio.timeout(self.deadline - monotonic()):
                        vectors = await asyncio.to_thread(delve_search._encode, {"quote": text},
                                                          self.deadline, self.control.cancelled)
                        step, hits = await delve_search._route(route, self.deadline, snapshot,
                                                               self.branch | {"start": passage},
                                                               user, scope, ready, vectors)
                        step["dense_model_digest"] = vectors[2]
                except (TimeoutError, requests.Timeout):
                    step["outcome"] = "timeout"
                except retrieval._SERVICE_ERRORS:
                    step["outcome"] = "unavailable"
                step.update(via=via, input_version=audit.version(text), ended_at=audit.now())
                for _, hit in hits:
                    hit["via"] = via
                return step, hits

        results = await asyncio.gather(*(lookup(*query) for query in queries))
        record["operations"].extend(step for step, _ in results)
        if any(step["outcome"] != "complete" for step, _ in results):
            self.partial = True
        # Interleave by rank across excerpts. Preserve every route to a
        # selected chunk even if a later query finds it at a different rank.
        ordered = list(delve_review._round_robin(*(hits for _, hits in results)))
        keys = set()
        for row, hit in ordered:
            if hit["route"] != "counterarguments" and len(keys) < depth:
                keys.add(delve_search._identity(row["collection"], row))
        hits = [(row, hit) for row, hit in ordered if hit["route"] == "counterarguments"
                or delve_search._identity(row["collection"], row) in keys]
        matches, passages = delve_search._merge(snapshot, [(None, hits)])
        self.semantic({"matches": matches, "passages": passages})

    def map_entities(self, hits):
        with requests.Session() as session:
            session.trust_env = False
            document_access.check()
            db = retrieval.PassageGraph(session, documents=self.graph.documents)
            return db.seeds(hits, self.graph.collections)

    async def map_matches(self, record):
        # Only admitted passages can supply new traversal roots. Never
        # send a semantic hit outside the selected graph scope to Neo4j.
        mapped = [p for p in self.passages.values()
                  if self.decisions[p["id"]]["decision"] == "retained"
                  and any("via" in r for r in self.matches[p["id"]]["routes"])
                  and self.graph.permits({"collection": p["collection"], **p["source"]})]
        if not mapped or self.control.reason(self.deadline):
            return set()
        self.control.report("Mapping new matches to entities")
        self.hits = [self.hit(p) for p in mapped]
        seeds = await self.control.lookup(asyncio.to_thread(self.map_entities, self.hits), self.deadline, None)
        if seeds is None:
            record["graph_error"] = self.control.reason(self.deadline) or "unavailable"
            self.partial = True
            return set()
        self.graph.passages.update({p["id"]: p for p in mapped})
        valid = [row for row in seeds if row["passage_id"] in self.graph.passages]
        record["mapped"] = {row["passage_id"]: [e["id"] for e in row["entities"]] for row in valid}
        return set(self.graph.start(valid)) - self.expanded

    async def explore(self, snapshot, user, scope, ready, record):
        direct = await delve_search.references(self.branch, scope, ready, self.deadline)
        if direct:
            step, _ = direct[0]
            record["operations"].append(step)
            self.partial |= step["outcome"] != "complete"
            matches, passages = delve_search._merge(snapshot, direct)
            self.semantic({"matches": matches, "passages": passages})
        edges = await self.follow(1, self.frontier, record)
        if not self.claim:
            # Reserve capacity for semantic results, but keep looking at
            # graph candidates if the first batch yielded no usable excerpt.
            while self.active() and self._queue(edges):
                await self.assess(1, edges, True)
                if any(self.decisions[pid]["decision"] == "retained" for pid in self.matches):
                    break
        selected = [p for p in self.passages.values() if p["id"] in self.required
                    or self.decisions[p["id"]]["decision"] == "retained"]
        selected.sort(key=lambda p: -self.decisions[p["id"]].get("score", 0))
        if not self.claim and not selected:
            record["notice"] = "No excerpts were selected from this entity. No passage search was run."
            return
        if self.active():
            await self.control.lookup(self.search(snapshot, user, scope, ready, record, selected),
                                      self.deadline, None)
            if len(record["operations"]) == len(direct):
                record["error"] = self.control.reason(self.deadline) or "unavailable"
                self.partial = True
        else:
            record["notice"] = "The review ended before a passage search could run."
        more = self.limits["graph_hops"] > 1
        if self.claim:
            await self.assess(1, edges, more)
        else:
            pending = [pid for pid, match in self.matches.items() if self.decisions[pid]["decision"] == "pending"
                       and any("via" in r for r in match["routes"])]
            await self.assess(1, [], False, only=pending)
        frontier = self.connect()
        frontier.update(await self.map_matches(record))
        for hop in range(2, self.limits["graph_hops"] + 1):
            if not frontier or not self.active():
                break
            edges = await self.follow(hop, frontier, record)
            await self.assess(hop, edges, hop < self.limits["graph_hops"])
            frontier = self.connect()
        if self.active():
            await self.assess(len(self.hops) or 1, [], False)
            self.connect()

    async def context(self, snapshot, user, record):
        context = {}
        if not self.claim:
            return context
        for number, support in enumerate(self.start["supports"], 1):
            location = await self.control.lookup(asyncio.to_thread(
                locations.resolve, snapshot["result"], user, support["passage_id"], support["edge_id"],
                window=self.limits["context_window"]), self.deadline, None)
            if not location:
                self.partial = True
                record["context_available"] = False
                continue
            prefix = location["text"][:location["start"]]
            suffix = location["text"][location["end"]:]
            context[f"excerpt {number} before"] = "\n".join([p["text"] for p in location["before"]] + [prefix])
            context[f"excerpt {number} after"] = "\n".join([suffix] + [p["text"] for p in location["after"]])
        return context

    def export(self, record, reason):
        self.graph.nodes.update(self.roots)
        super().export(record, reason)
        record["focus"] = self.focus
        if not record["included"]:
            record.setdefault("notice", "No qualifying excerpts were found. The graph is an investigative lead.")


class CommentaryReview(GraphReview):
    """Investigate a claim without ever turning the generated wording into evidence."""

    def initialize(self):
        self.focus = {"kind": "commentary", "claim": self.start["quote"]}
        self.claim = False
        self.enabled = bool(self.graph.collections or self.graph.documents)
        self.roots = {}

    async def explore(self, snapshot, user, scope, ready, record):
        # A cited passage competes for inclusion like any other candidate.
        collections = scope.collections + scope.graph_collections
        for rank, lead in enumerate(self.start["citations"], 1):
            pid = lead["passage_id"]
            p = self.known.get(pid)
            if not p:
                continue
            if p["collection"] == "personal":
                doc = (scope.documents | scope.graph_documents).get(p["source"].get("document_id"))
                if not doc or doc["revision"] != p["source"].get("source_revision"):
                    continue
            elif source_catalog.source_key(p["collection"], p["source"].get("document_id")) not in collections:
                if not (p["collection"] == "imported" and "imported" in collections):
                    continue
            try:
                locations.selection(snapshot["result"], user, pid)
            except HTTPException:
                continue
            self._add(p, {"route": "citation", "rank": rank, "via": "highlight"})
        await self.control.lookup(self.search(snapshot, user, scope, ready, record, []), self.deadline, None)
        if not record["operations"]:
            self.partial = True
            record["error"] = self.control.reason(self.deadline) or "unavailable"
        await self.assess(1, [], self.limits["graph_hops"] > 0)
        frontier = await self.map_matches(record)
        for hop in range(1, self.limits["graph_hops"] + 1):
            if not frontier or not self.active():
                break
            edges = await self.follow(hop, frontier, record)
            await self.assess(hop, edges, hop < self.limits["graph_hops"])
            frontier = self.connect()
        if self.active():
            await self.assess(len(self.hops) or 1, [], False)
            self.connect()
        if not any(item["decision"] == "retained" for item in self.decisions.values()):
            record["notice"] = "No qualifying evidence was found for this highlighted claim."
