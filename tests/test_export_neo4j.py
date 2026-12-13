import json
import re

import pytest

from scraper.export_neo4j import export_neo4j, load_talk_authors
from scraper.reconcile_entities import entity_id, reconcile_entities


def test_export_preserves_ids_direction_and_source_evidence(tmp_path):
    quote = 'He said, "Read Romans."\nA quotation includes \\ and é.'
    source = {
        "talk_id": "talk-1", "chunk_id": "chunk-1", "start": 12, "end": 12 + len(quote),
        "text": quote,
    }
    graph = {
        "talks": [{"id": "talk-1", "url": "https://example.test/talk", "conference": "2026/04"}],
        "nodes": [
            {"id": "paul", "name": "Paul", "type": "person", "mentions": [source]},
            {"id": "romans", "name": "Romans", "type": "scripture", "mentions": []},
        ],
        "edges": [{"source": "paul", "target": "romans", "predicate": "authored", "evidence": [source]}],
    }
    graph_path = tmp_path / "knowledge-graph.json"
    graph_path.write_text(json.dumps(graph), encoding="utf-8")
    output_path = tmp_path / "neo4j-import.cypher"
    counts = export_neo4j(graph_path, output_path, batch_size=1)
    script = output_path.read_text(encoding="utf-8")

    assert counts == {"entities": 2, "talks": 1, "relationships": 1, "mentions": 1, "evidence spans": 1}
    assert script.count("UNWIND [") == 6
    relation = re.search(r'id: "([a-f0-9]{64})", source: "paul", target: "romans", predicate: "authored"', script)
    assert relation
    assert f'owner_id: "{relation[1]}", talk_id: "talk-1"' in script
    assert 'MERGE (source)-[relation:CONFERENCE_RELATES_TO {id: row.id}]->(target)' in script
    assert 'MERGE (evidence)-[:FROM_CONFERENCE_TALK]->(talk)' in script
    assert 'MERGE (evidence)-[:EVIDENCE_SUBJECT]->(subject)' in script
    assert 'MERGE (evidence)-[:EVIDENCE_OBJECT]->(object)' in script
    assert 'evidence.predicate = relation.predicate' in script
    assert 'subject_id: "paul", object_id: "romans"' in script
    assert 'url: "https://example.test/talk"' in script
    assert f'chunk_id: "chunk-1", start: 12, end: {12 + len(quote)}' in script
    assert f'text: {json.dumps(quote, ensure_ascii=False)}' in script

    export_neo4j(graph_path, output_path, batch_size=1)
    assert output_path.read_text(encoding="utf-8") == script


def test_export_rejects_dangling_relationships_before_replacing_file(tmp_path):
    graph_path = tmp_path / "knowledge-graph.json"
    graph_path.write_text(json.dumps({
        "talks": [],
        "nodes": [{"id": "paul", "name": "Paul", "type": "person", "mentions": []}],
        "edges": [{"source": "paul", "target": "missing", "predicate": "authored", "evidence": []}],
    }), encoding="utf-8")
    output_path = tmp_path / "neo4j-import.cypher"
    output_path.write_text("previous export", encoding="utf-8")

    with pytest.raises(ValueError, match="unknown entity"):
        export_neo4j(graph_path, output_path)
    assert output_path.read_text(encoding="utf-8") == "previous export"


def test_corpus_export_keeps_fractional_audio_offsets(tmp_path):
    graph_path = tmp_path / "graph.json"
    output_path = tmp_path / "import.cypher"
    data = {
        "documents": [{"id": "speech", "title": "A speech", "kind": "speech"}],
        "chunks": [{"id": "part", "document_id": "speech", "time_start": 12.375, "time_end": 25.125}],
        "nodes": [],
        "edges": [],
    }
    graph_path.write_text(json.dumps(data))
    assert export_neo4j(graph_path, output_path)["corpus chunks"] == 1
    script = output_path.read_text()
    assert "time_start: 12.375, time_end: 25.125" in script

    data["chunks"][0]["time_end"] = float("inf")
    graph_path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        export_neo4j(graph_path, output_path)
    assert output_path.read_text() == script


def test_export_recovers_legacy_authors_by_url_and_preserves_talk_ids(tmp_path):
    navigation = "Saturday Morning Session\n\nTalk One\n\nTalk Two\n\nSunday Morning Session\n\n"
    sources = tmp_path / "raw.json"
    sources.write_text(json.dumps([
        {"url": "https://example.test/one", "conference": "2026/10",
         "body": navigation + "By Elder Gérald Caussé\n\nA talk."},
        {"url": "https://example.test/two", "conference": "2026/10",
         "body": navigation + "Of the Presidency of the Seventy\n\nAnother talk."},
    ]), encoding="utf-8")
    supplemental = tmp_path / "verified.json"
    supplemental.write_text(json.dumps([
        {"url": "https://example.test/two", "author": "Edward Dube"},
    ]), encoding="utf-8")
    graph_path = tmp_path / "graph.json"
    graph_path.write_text(json.dumps({
        "talks": [
            {"id": "one", "url": "https://example.test/one", "author": ""},
            {"id": "two", "url": "https://example.test/two"},
        ], "nodes": [], "edges": [],
    }), encoding="utf-8")
    output = tmp_path / "import.cypher"
    authors = load_talk_authors([sources, supplemental])
    export_neo4j(graph_path, output, authors_by_url=authors)
    script = output.read_text(encoding="utf-8")
    assert 'id: "one", title: "", author: "Gérald Caussé"' in script
    assert 'id: "two", title: "", author: "Edward Dube"' in script
    assert "ELSE coalesce(talk.author, '') END" in script


def test_export_reconciles_confirmed_types_and_preserves_ambiguous_names(tmp_path):
    def span(start):
        return {"talk_id": "talk", "chunk_id": "chunk", "start": start, "end": start + 4, "text": "John"}

    nodes = [
        {"id": "old-jesus", "name": "Jesus Christ", "type": "concept", "mentions": [span(0), span(4)]},
        {"id": "jesus", "name": "Jesus Christ", "type": "person", "mentions": [span(0)]},
        {"id": "john", "name": "John", "type": "person", "mentions": []},
        {"id": "john-book", "name": "John", "type": "scripture", "mentions": []},
        {"id": "old-verse", "name": "John 3:16", "type": "work", "mentions": []},
    ]
    graph = {"talks": [{"id": "talk"}], "nodes": nodes, "edges": [
        {"source": "old-jesus", "predicate": "called", "target": "john", "evidence": [span(0), span(4)]},
        {"source": "jesus", "predicate": "called", "target": "john", "evidence": [span(0), span(8)]},
        {"source": "john", "predicate": "authored", "target": "john-book", "evidence": []},
        {"source": "old-jesus", "predicate": "is", "target": "jesus", "evidence": []},
    ]}
    graph_path = tmp_path / "graph.json"
    graph_path.write_text(json.dumps(graph), encoding="utf-8")
    output = tmp_path / "import.cypher"
    report = tmp_path / "report.json"

    counts = export_neo4j(graph_path, output, reconcile_existing=True, reconciliation_report=report)
    assert counts == {"entities": 4, "talks": 1, "relationships": 2, "mentions": 2, "evidence spans": 3}
    script = output.read_text(encoding="utf-8")
    assert 'source: "jesus", target: "john", predicate: "called"' in script
    assert 'source: "john", target: "john-book", predicate: "authored"' in script
    assert script.count('subject_id: "jesus", object_id: "john"') == 3
    assert f'id: "{entity_id("John 3:16", "scripture")}", name: "John 3:16", type: "scripture"' in script
    assert 'original_id: "old-jesus", original_type: "concept", canonical_id: "jesus"' in script
    assert "MERGE (original)-[:RECONCILED_INTO]->(canonical)" in script
    assert "REMOVE original:ConferenceEntity, original.type" in script
    review = json.loads(report.read_text(encoding="utf-8"))
    assert list(review["unresolved_names"]) == ["john"]
    assert review["removed_self_relationships"] == 1


def test_canonical_id_is_stable_when_the_correctly_typed_entity_appears():
    name = "Book of Mormon"
    old_id = entity_id(name, "work")
    expected_id = entity_id(name, "scripture")
    old = {"id": old_id, "name": name, "type": "work", "mentions": []}
    new = {"id": expected_id, "name": name, "type": "scripture", "mentions": []}
    for entities in ({old_id: old}, {old_id: old, expected_id: new}):
        reconciled, _, _ = reconcile_entities(entities, [])
        assert list(reconciled) == [expected_id]
