"""Graph investigations, active discoveries and reversible subtree removal."""

import json
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from scraper.study_ui import app, ask_workers, auth, commentary, delve_review, locations, research, retrieval

BOOK = "book-of-mormon"
HEADERS = {"X-Study-Request": "1"}


def excerpt(key, text, speaker="First speaker", revision="A"):
    return {"id": key, "text": text, "collection": BOOK, "document_id": "book",
            "chunk_id": key, "source_revision": revision, "title": "Teaching",
            "section_id": "chapter", "kind": "scripture", "speaker": speaker, "start": 0, "end": len(text)}


def entity(key, name):
    return {"id": key, "name": name, "type": "person"}


def relation(key, source, target, span):
    return {"relationship_id": key, "predicate": "taught", "source": source, "target": target,
            "excerpts": [{"direct_id": None, "excerpt": span}]}


class Study:
    def __init__(self, client):
        self.client = client
        self.first = excerpt("first", "Teach with patience.")
        self.second = excerpt("second", "Teach with faith.", "Second speaker")
        self.teacher = entity("one", "John")
        self.other = entity("two", "John")
        self.pupil = entity("pupil", "Jacob")
        result = {"passages": [retrieval._passage(p["id"], p, "search") for p in (self.first, self.second)]}
        graph = retrieval.EvidenceGraph(result, [BOOK])
        for key, source, target, pid in [
            ("one", self.teacher, self.pupil, "first"), ("two", self.other, self.pupil, "second"),
            ("reverse", self.pupil, self.teacher, "first"), ("lead", self.teacher, self.other, None),
        ]:
            graph.connect(relation(key, source, target, None), {pid: graph.passages[pid]} if pid else {})
        run = research.begin("reader", "How did the teachers teach?", {
            "model": "gemma4:12b", "collections": [BOOK], "graph_collections": [BOOK],
            "expand": True, "effort": "low",
        })
        run.checkpoint(result=graph.snapshot(), status="complete")
        self.base = "/api/research/" + run.session_id
        self.root = run.revision_id
        self.prompts, self.batches = [], []
        self.graph = Mock()
        self.graph.candidates.side_effect = self.candidates
        self.graph.seeds.side_effect = self.seeds
        self.score = 5
        self.revision = "A"

    def post(self, path, body, status=200):
        response = self.client.post(self.base + path, headers=HEADERS, json=body)
        assert response.status_code == status, response.text
        return response.json()

    def get(self, path):
        response = self.client.get(self.base + path)
        response.raise_for_status()
        return response.json()

    def create(self, parent=None, **kwargs):
        data = {"parent_revision_id": self.root}
        if parent:
            data.update(parent_id=parent["branch_id"], parent_revision_id=parent["revision_id"])
        return self.post("/branches", data | kwargs, 201)

    def branch(self, child):
        return self.get("/branches/" + child["branch_id"])

    def action(self, child, action, status=200):
        return self.post("/branches/" + child["branch_id"] + "/" + action,
                         {"revision_id": child["revision_id"]}, status)

    def candidates(self, hits, ids, collections, terms, visited):
        assert collections == [BOOK]
        if ids == ["one"]:
            return [relation("one", self.teacher, self.pupil, self.first),
                    relation("private", self.teacher, self.other, self.second | {"collection": "personal"})]
        if "new" in ids:
            return [relation("further", entity("new", "James"), entity("far", "Mary"),
                             excerpt("far", "A later teaching."))]
        return []

    def query(self, session, body, **kwargs):
        assert BOOK in json.dumps(body["filter"])
        return [{"id": "point", "payload": excerpt("match", "A shared passage.", revision=self.revision)}]

    def seeds(self, hits, collections):
        assert collections == [BOOK]
        return [{"passage_id": hit["id"], "entities": [entity("new", "James")]} for hit in hits]

    async def evaluate(self, client, url, model, batch):
        assert model == "gemma4:12b"
        self.batches.append(batch)
        return [(self.score, row["candidate_id"], "Relevant wording") for row in batch["candidates"]]

    async def receive(self, url, payload, consume, cancelled, received):
        received()
        prompt = json.loads(payload["messages"][1]["content"])
        self.prompts.append(prompt)
        row = {"text": "The source addresses the question.", "citations": [1]}
        if required := prompt.get("must_discuss"):
            row.update(citations=required, discussed=required, treatment="relevant",
                       text="These sources directly describe the teaching of Jacob.")
        if prompt["investigation"]["kind"] == "relationship":
            row.update(finding="qualification", context="The speakers teach different audiences.")
        consume(json.dumps({"paragraphs": [row]}))
        return {"done_reason": "stop"}


def login(client, user):
    token = user[0] * 43
    with auth.connection() as db:
        db.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,unixepoch()+3600)", (auth.token_hash(token), user))
    client.cookies.set(auth.SECURE_COOKIE, token)


@pytest.fixture
def study(research_db, monkeypatch):
    with TestClient(app.app, base_url="https://testserver") as client:
        login(client, "reader")
        study = Study(client)
        monkeypatch.setattr(retrieval, "ready_collections", lambda: {BOOK})
        monkeypatch.setattr(retrieval, "PassageGraph", lambda *a, **kw: study.graph)
        monkeypatch.setattr(retrieval, "query_points", Mock(side_effect=study.query))
        monkeypatch.setattr(retrieval, "encode_query", Mock(return_value=([1.0], {"indices": []}, "digest")))
        monkeypatch.setattr(locations, "_point", lambda key: {"first": study.first, "second": study.second}[key])
        monkeypatch.setattr(delve_review, "evaluate", study.evaluate)
        monkeypatch.setattr(ask_workers, "commentary_models", lambda _, model, fallback: {ask_workers.LLM_ENDPOINTS[0]: model})
        monkeypatch.setattr(commentary, "_receive", study.receive)
        yield study


def test_blank_follow_up_continues_the_nearest_question_across_graph_branches(study):
    question = "How was Jacob taught?"
    parent = study.create(passage_id="first", follow_up=question)
    entity_branch = study.create(parent, entity_id="entity-one")
    claim = study.create(entity_branch, edge_id="relationship-one", follow_up="")
    for branch in (entity_branch, claim):
        saved = study.branch(branch)
        assert saved["question"] == saved["parent_question"] == question
        assert saved["follow_up"] is None
        assert saved["original_question"] == "How did the teachers teach?"
    redirected = study.create(claim, passage_id="first", follow_up="Who was the teacher?")
    descendant = study.create(redirected, passage_id="second")
    assert study.branch(descendant)["question"] == "Who was the teacher?"
    assert study.branch(claim)["question"] == question


@pytest.mark.parametrize("effort", ["low", "medium", "high"])
def test_entity_selects_exact_identity_then_maps_excerpts(study, effort):
    parent = study.create(passage_id="first", follow_up="Earlier question")
    child = study.create(parent, entity_id="entity-one", preset=effort, follow_up="How was Jacob taught?")
    assert study.action(child, "run")["status"] == "complete"
    saved = study.branch(child)
    assert saved["start"]["entity"]["id"] == "entity-one"
    assert study.graph.candidates.call_args_list[0].args[1] == ["one"]
    assert study.batches[0]["investigation"]["research_path"][0]["question"] == "Earlier question"
    assert study.prompts[0]["investigation"]["entity"]["id"] == "entity-one"
    assert study.prompts[0]["question"] == "How was Jacob taught?"
    assert study.prompts[0]["investigation"]["research_path"] == [{"start": "Teaching"}]
    assert "Earlier question" not in str(study.prompts)
    assert saved["original_question"] not in str(study.prompts)
    assert saved["search"]["focus"]["research_path"][0]["question"] == "Earlier question"
    assert "Second speaker" not in str(study.batches)
    assert [call.args[1] for call in retrieval.encode_query.call_args_list] == [study.first["text"]]
    record = saved["search"]
    via = record["operations"][0]["via"]
    assert record["decisions"][via]["decision"] == "retained"
    assert any(m["passage_id"] == via and m["routes"][0]["edge_id"] == "relationship-one" for m in record["matches"])
    pid, = record["mapped"]
    assert record["mapped"][pid] == ["new"]
    assert next(m for m in record["matches"] if m["passage_id"] == pid)["routes"][0]["via"] == via
    assert ("relationship-further" in record["decisions"]) == (effort != "low")
    assert len(record["hops"]) <= saved["retrieval"]["effective"]["graph_hops"]
    assert len(saved["commentary"]["paragraphs"]) == 1 and "discussion_paragraph" not in saved["commentary"]


@pytest.mark.parametrize("reason", ["empty", "irrelevant", "budget"])
def test_no_fallback_search(study, reason):
    if reason == "empty":
        study.graph.candidates.side_effect = lambda *args: []
    if reason == "irrelevant":
        study.score = 1
    child = study.create(entity_id="entity-one", counterarguments=True,
                         overrides={"candidate_limit": 1 if reason == "budget" else 12})
    study.action(child, "search", 422)
    study.action(child, "run")
    saved = study.branch(child)
    assert saved["search"]["notice"] and not saved["search"]["operations"]
    retrieval.encode_query.assert_not_called()
    retrieval.query_points.assert_not_called()
    if reason != "budget":
        assert not saved["included"] and not study.prompts
    else:
        assert sum(len(b["ids"]) for b in saved["search"]["batches"]) == 1


def test_direction_speakers_and_investigative_leads(study):
    for key, left, right, speaker in [
        ("one", "one", "pupil", "First speaker"), ("two", "two", "pupil", "Second speaker"),
        ("reverse", "pupil", "one", "First speaker"), ("lead", "one", "two", None),
    ]:
        child = study.create(edge_id="relationship-" + key, counterarguments=key == "reverse")
        study.action(child, "run")
        saved = study.branch(child)
        prompt = study.prompts[-1]
        claim = prompt["investigation"]
        assert claim["subject"]["id"] == "entity-" + left and claim["object"]["id"] == "entity-" + right
        assert claim["predicate"] == "taught"
        assert bool(claim["support_count"]) == bool(speaker)
        edge = next(e for e in saved["result"]["graph"]["edges"] if e["id"] == "relationship-" + key)
        assert edge["lead"] and bool(edge["evidence"]) == bool(speaker)
        if speaker:
            assert speaker in prompt["excerpts"][0]["source_detail"]
            assert prompt["excerpts"][0]["text"] == saved["start"]["supports"][0]["quote"]
        else:
            assert not prompt["related_graph_edges"]
        assert saved["commentary"]["paragraphs"][0]["finding"] == "qualification"
        assert any(op["route"] == "counterarguments" for op in saved["search"]["operations"]) == (key == "reverse")


def test_combined_graph_preserves_versions_directions_and_local_ids(study):
    children = []
    for revision in ("A", "A", "B"):
        study.revision = revision
        child = study.create(entity_id="entity-one")
        study.action(child, "run")
        children.append(child["branch_id"])
    union = study.get("/graph")
    assert len([n for n in union["nodes"] if n["label"] == "John"]) == 2
    edge, = [e for e in union["edges"] if e["source"] == "entity-one" and e["target"] == "entity-pupil"]
    assert [c["branch_id"] for c in edge["contributors"]] == [None, *children]
    assert any(e["source"] == "entity-pupil" and e["target"] == "entity-one" for e in union["edges"])
    shared = [p for p in union["passages"] if p["quote"] == "A shared passage."]
    assert len(shared) == 2
    assert [len(p["contributors"]) for p in shared] == [2, 1]
    for item in shared:
        for contributor in item["contributors"]:
            branch = study.branch(contributor)
            assert contributor["item_id"] in branch["included"]
            assert contributor["routes"][0]["via"] in branch["included"]


def test_prune_restore_offline_and_nested_removals(study, monkeypatch):
    first = study.create(entity_id="entity-one")
    sibling = study.create(entity_id="entity-one")
    for item in first, sibling:
        study.action(item, "run")
    child = study.create(first, edge_id="relationship-one")
    study.action(child, "run")
    grandchild = study.create(child, passage_id="first")
    saved = study.branch(child)
    before = study.get("/graph")
    original = study.get("/branches")
    assert study.action(first, "prune")["changed"] == 3
    study.action(first, "prune", 409)
    assert [r["branch_id"] for r in study.get("/branches")["branches"]] == [sibling["branch_id"]]
    assert len(study.get("/branches")["recycle_bin"]) == 3
    history = study.branch(child)
    assert history["commentary"] == saved["commentary"] and history["pruned_by"] == first["branch_id"]
    assert first["branch_id"] not in json.dumps(study.get("/graph"))
    assert sibling["branch_id"] in json.dumps(study.get("/graph"))
    study.action(grandchild, "run", 409)
    study.action(grandchild, "settings", 409)
    study.action(child, "restore", 409)
    study.post("/branches", {"parent_id": child["branch_id"], "parent_revision_id": child["revision_id"],
                             "passage_id": "first"}, 409)
    offline = Mock(side_effect=AssertionError("Offline"))
    for name in ("PassageGraph", "encode_query", "ready_collections"):
        monkeypatch.setattr(retrieval, name, offline)
    monkeypatch.setattr(ask_workers, "commentary_models", offline)
    with TestClient(app.app, base_url="https://testserver") as restarted:
        login(restarted, "reader")
        study.client = restarted
        assert study.action(first, "restore")["changed"] == 3
        study.action(first, "restore", 409)
        assert study.get("/branches") == original
        assert study.get("/graph") == before
        assert study.branch(child) == saved
        study.action(child, "prune")
        study.action(first, "prune")
        study.action(child, "restore", 409)
        study.action(first, "restore")
        assert len(study.get("/branches")["recycle_bin"]) == 2
        study.action(child, "restore")
        assert study.get("/graph") == before
        offline.assert_not_called()


def test_invalid_graph_targets_stale_revisions_and_other_accounts(study):
    for target in ({"entity_id": "John"}, {"edge_id": "relationship-unknown"}):
        study.post("/branches", target | {"parent_revision_id": study.root}, 404)
    study.post("/branches", {"entity_id": "entity-one", "passage_id": "first", "parent_revision_id": study.root}, 422)
    child = study.create(entity_id="entity-one")
    study.action(child | {"revision_id": "f" * 32}, "prune", 409)
    study.post("/branches/" + study.root + "/prune", {"revision_id": study.root}, 404)
    login(study.client, "admin")
    assert study.client.get(study.base + "/graph").status_code == 404
    study.action(child, "prune", 404)
    study.action(child, "restore", 404)


def test_late_entity_selection_preserves_both_routes(study, monkeypatch):
    """A low-scoring first set must not discard later useful candidates."""
    def candidates(*_):
        return [relation(f"row-{i}", study.teacher, study.pupil, excerpt(f"span-{i}", f"Text {i}"))
                for i in range(5)]

    async def evaluate(client, url, model, batch):
        return [(1 if c.get("text") in ("Text 0", "Text 1", "Text 2") else 5, c["candidate_id"], "Reason")
                for c in batch["candidates"]]

    study.graph.candidates.side_effect = candidates
    monkeypatch.setattr(delve_review, "evaluate", evaluate)
    child = study.create(entity_id="entity-one")
    study.action(child, "run")
    saved = study.branch(child)
    assert {call.args[1] for call in retrieval.encode_query.call_args_list} == {"Text 3", "Text 4"}
    match, = [m for m in saved["search"]["matches"] if any("via" in r for r in m["routes"])]
    assert {r["via"] for r in match["routes"]} == {"evidence-span-3", "evidence-span-4"}


def test_no_conflict_finding_without_context_or_valid_citation(study, monkeypatch):
    async def receive(url, payload, consume, cancelled, received):
        received()
        row = {"finding": "potential conflict", "text": "The passages might conflict.", "citations": [1]}
        consume(json.dumps({"paragraphs": [row | {"context": ""}, row | {"context": "Wrong.", "citations": [1000]},
                                           row | {"context": "The two audiences differed."}]}))
        return {"done_reason": "stop"}

    monkeypatch.setattr(commentary, "_receive", receive)
    child = study.create(edge_id="relationship-one")
    study.action(child, "run")
    answer, = study.branch(child)["commentary"]["paragraphs"]
    assert answer["context"] == "The two audiences differed." and answer["citations"] == ["first"]


def test_remove_rejects_a_running_descendant_atomically(study):
    parent = study.create(entity_id="entity-one")
    child = study.create(parent, entity_id="entity-two")
    with auth.connection() as db:
        db.execute("UPDATE research_branches SET status='running' WHERE branch_id=?", (child["branch_id"],))
    study.action(parent, "prune", 409)
    assert len(study.get("/branches")["branches"]) == 2
    assert not study.get("/branches")["recycle_bin"]
