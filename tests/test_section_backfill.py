"""Exercise the D013 migration without contacting the real cluster."""

from copy import deepcopy
import json
from unittest.mock import Mock
from uuid import NAMESPACE_URL, uuid5

import pytest

from scraper import backfill_sections as migration, section_plan
from scraper.build_corpus import _document, _passage, structured_prose
from scraper.sections import Structure
from scraper.study_ui import locations, retrieval


def sample():
    doc = _document("Example", "book-of-mormon", "book", "book", "source")
    raw = "Chapter 1\nAlma and faith.\nChapter 2\nAlma and faith."
    old = [_passage(doc, "Page 1", "book", " ".join(raw.split())),
           _passage(doc, "Page 2", "book", "Closing remarks.")]
    old[0].update(page_start=1, page_end=1)
    structure = Structure(doc.copy(), "version")
    rows = list(structured_prose(structure, "Book", "book", raw + "\nClosing remarks."))
    return {"documents": [doc], "chunks": old}, {doc["id"]: (structure.document, rows)}


class MemoryStores(migration.Stores):
    def __init__(self, plans):
        self.points = {t.point: t.payload.copy() for t in plans}
        self.nodes = {t.point: dict(id=t.point, owner=t.owner, collection=t.payload["collection"],
                                    payload=t.payload.copy(), revision=None, children=[]) for t in plans}
        self.graph = Mock()
        self.graph._read.side_effect = lambda _, ids: [self.nodes[key] for key in ids]
        self.vectors = {t.point: object() for t in plans}
        self.writes = []

    def points_by_id(self, ids):
        return {key: self.points[key] for key in ids if key in self.points}

    def embed(self, additions):
        self.writes.append("vectors")
        for pid, payload in additions.items():
            assert pid not in self.vectors
            assert payload["section_archived"]
            self.vectors[pid] = object()
            self.points[pid] = payload

    def publish_graph(self, rows, conference):
        assert not conference
        self.writes.append("graph")
        for row in rows:
            node = self.nodes[row["id"]]
            node["payload"].update(row["metadata"])
            node.update(revision=row["metadata"]["source_revision"],
                        children=[p | p["fields"] for p in row["children"]])

    def publish_fields(self, changes):
        self.writes.append("payloads")
        for pid, change in changes.items():
            self.points[pid].update(change)


@pytest.mark.parametrize("failure", ["publish_graph", "publish_fields"])
def test_dry_run_resume_and_repeat_never_reembed_unchanged_text(failure, monkeypatch):
    corpus, parsed = sample()
    before = deepcopy(corpus)
    batch = list(section_plan.targets(corpus, structured=parsed))
    first, second = batch
    stores = MemoryStores(batch)
    old_vectors = stores.vectors.copy()
    counts = stores.reconcile(batch, apply=False)
    assert counts["split"] == 1 and counts["vectors"] == 2 and counts["affected"] == 2
    assert stores.writes == [] and corpus == before

    with monkeypatch.context() as m:
        m.setattr(stores, failure, Mock(side_effect=OSError("interrupted")))
        with pytest.raises(OSError):
            stores.reconcile(batch, apply=True)
    assert "section_archived" not in stores.points[first.point]
    assert all(stores.points[p["id"]]["section_archived"] for p in first.children)

    for item in section_plan.targets(corpus, structured=parsed):
        stores.reconcile([item], apply=True)
    assert stores.writes.count("vectors") == 1
    assert old_vectors.items() <= stores.vectors.items()
    original = stores.points[first.point]
    assert original["section_archived"] and original["text"] == before["chunks"][0]["text"]
    a, b = [stores.points[p["id"]] for p in first.children]
    assert [a["page_start"], b["page_start"]] == [1, 1]
    assert a["section_id"] != b["section_id"] == stores.points[second.point]["section_id"]
    assert [p["passage_order"] for p in (a, b, stores.points[second.point])] == [1, 2, 3]
    assert not a["section_archived"] and not b["section_archived"]
    assert " ".join([a["text"], b["text"]]) == original["text"]
    stores.writes.clear()
    assert stores.reconcile(batch, apply=True)["unchanged"] == 2
    assert stores.writes == [] and corpus == before

    # Pre-migration citation still identifies the original, unabridged text.
    saved = retrieval._passage(first.point, first.payload, "search")
    monkeypatch.setattr(locations, "_point", stores.points.__getitem__)
    resolved = locations.resolve({"passages": [saved]}, {"role": "normal"}, first.point)
    assert resolved["archived"] and resolved["text"] == saved["quote"]


def test_reject_changed_wording_or_different_live_revision():
    corpus, parsed = sample()
    plans = list(section_plan.targets(corpus, structured=parsed))
    stores = MemoryStores(plans)
    stores.points[plans[-1].point]["source_revision"] = "new edition"
    with pytest.raises(ValueError, match="mismatch"):
        stores.reconcile(plans, apply=True)
    assert stores.writes == []
    corpus["chunks"][0]["text"] += "Additional words."
    with pytest.raises(ValueError, match="wording"):
        list(section_plan.targets(corpus, structured=parsed))


def test_unknown_legacy_text_keeps_id_and_order():
    corpus, _ = sample()
    a, b = section_plan.targets(corpus)
    assert a.metadata["source_revision"] == b.metadata["source_revision"]
    assert a.metadata["section_type"] == "unknown" and "section_id" not in a.metadata
    assert b.metadata["passage_order"] == 2 and b.point == corpus["chunks"][1]["id"]


def test_explicit_reparse_recovers_unknown_sections_and_checks_word_boundaries():
    corpus, parsed = sample()
    structure = Structure(corpus["documents"][0], "version")
    for row in corpus["chunks"]:
        structure.stamp(row)
    assert not any(t.children for t in section_plan.targets(corpus, structured=parsed))
    first, _ = section_plan.targets(corpus, structured=parsed, explicit=True)
    assert len(first.children) == 2
    corpus["chunks"][0]["text"] = corpus["chunks"][0]["text"].replace("Alma and", "Al maand")
    with pytest.raises(ValueError, match="wording"):
        list(section_plan.targets(corpus, structured=parsed, explicit=True))


def test_conference_absolute_offsets_and_repeated_words(tmp_path, monkeypatch):
    path = tmp_path / "talk.json"
    path.write_text(json.dumps([{"title": "A talk", "url": "https://example.org",
                                 "body": "Word faith 🌿 " * 500, "conference": "1998/04"}]))
    a, b = section_plan.talks(path)
    payload = b.payload
    assert payload["start"] > 0 and a.metadata["section_id"] == b.metadata["section_id"]
    assert b.talk_passages == [a.payload["chunk_id"], payload["chunk_id"]]
    assert b.point == str(uuid5(NAMESPACE_URL, "general-conference:" + payload["chunk_id"]))
    offset = payload["text"].rindex("faith")
    span = payload | {"text": "faith", "start": payload["start"] + offset,
                      "end": payload["start"] + offset + 5}
    graph = retrieval._passage("evidence", span, "graph")
    direct = retrieval._passage(b.point, payload, "search")
    point = Mock(return_value=payload)
    monkeypatch.setattr(locations, "_point", point)
    result = {"passages": [direct, graph]}
    source = locations.resolve(result, {"role": "normal"}, "evidence")
    assert source["start"] == offset and source["source"]["passage_order"] == 2
    assert source["source"] == locations.resolve(result, {"role": "normal"}, b.point)["source"]
    assert all(c.args == (b.point,) for c in point.call_args_list)


def test_partial_graph_metadata_reaches_deferred_passages_without_new_nodes_or_vectors(monkeypatch):
    corpus, _ = sample()
    targets = list(section_plan.targets(corpus))
    known, missing = targets
    stores = MemoryStores(targets)
    for point in stores.points.values():
        point.pop("source_revision", None)
    del stores.nodes[missing.point]
    monkeypatch.setattr(stores.graph, "_read", lambda _, ids: [stores.nodes[i] for i in ids if i in stores.nodes])
    assert stores.reconcile(targets, apply=False)["missing"] == 1
    missing.graph_deferred = True
    preview = stores.reconcile(targets, apply=False)
    assert preview["passage_only"] == 1 and preview["payloads"] == 2 and preview["graph"] == 1
    assert not preview["missing"] and not preview["vectors"] and not stores.writes
    stores.points[missing.point]["text"] += " changed"
    with pytest.raises(ValueError, match="mismatch"):
        stores.reconcile(targets, apply=True)
    assert not stores.writes
    stores.points[missing.point]["text"] = missing.payload["text"]
    assert stores.reconcile(targets, apply=True) == preview
    assert stores.writes == ["graph", "payloads"] and set(stores.nodes) == {known.point}
    assert stores.points[missing.point]["source_revision"] == known.metadata["source_revision"]
    assert stores.reconcile(targets, apply=True)["unchanged"] == 2
    del stores.points[missing.point]
    assert stores.reconcile(targets, apply=False)["missing"] == 1


def test_partial_backfill_uses_published_version_and_preserves_passage_boundaries(tmp_path, monkeypatch):
    corpus, _ = sample()
    queue = tmp_path / "queue"
    root = tmp_path / "imports"
    job, _ = migration.corpus_queue.enqueue(queue, corpus)
    monkeypatch.setattr(migration.corpus_queue, "DEFAULT_QUEUE", queue)
    monkeypatch.setattr(migration.corpus_queue, "GRAPH_EXPORTS", tmp_path / "exports")
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(root))
    directory, = migration.import_store.register_prepared_jobs(root, queue)
    (job / "graph.partial").touch()
    (job / "embeddings.done").touch()
    assert not list(migration.partial_sources([]))
    export = migration.corpus_queue.graph_export(job.name)
    export.parent.mkdir(parents=True)
    export.write_text(json.dumps({"failed_chunks": [{"chunk_id": corpus["chunks"][1]["id"]}]}))
    state = directory / "state.json"
    record = json.loads(state.read_text())
    migration.import_store.save_json(state, record | {
        "neo4j": "partial", "neo4j_graph_version": migration.corpus_queue.graph_export_version(export)})
    batch, = migration.partial_sources(["book-of-mormon"])
    assert [t.graph_deferred for t in batch] == [False, True]
    assert [t.point for t in batch] == [p["id"] for p in corpus["chunks"]]
    assert not any(t.children for t in batch)
    assert not list(migration.partial_sources(["old-testament"]))
    export.write_text("{}")
    with pytest.raises(ValueError, match="Published graph changed"):
        list(migration.partial_sources([]))
