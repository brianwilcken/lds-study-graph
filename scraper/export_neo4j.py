"""Export a conference knowledge graph as a self-contained Neo4j import script."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Iterable, Iterator
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TextIO

from scraper.parser import conference_navigation_ends, extract_author_from_body
from scraper.reconcile_entities import reconcile_entities


_SCHEMA = """\
CREATE CONSTRAINT conference_entity_id IF NOT EXISTS
FOR (entity:ConferenceEntity) REQUIRE entity.id IS UNIQUE;

CREATE CONSTRAINT conference_talk_id IF NOT EXISTS
FOR (talk:ConferenceTalk) REQUIRE talk.id IS UNIQUE;

CREATE CONSTRAINT conference_evidence_id IF NOT EXISTS
FOR (evidence:ConferenceEvidence) REQUIRE evidence.id IS UNIQUE;

CREATE INDEX conference_evidence_relationship IF NOT EXISTS
FOR (evidence:ConferenceEvidence) ON (evidence.relationship_id);

"""
_ENTITIES = """\
MERGE (entity:ConferenceEntity {id: row.id})
SET entity.name = row.name, entity.type = row.type"""
_TALKS = """\
MERGE (talk:ConferenceTalk {id: row.id})
SET talk.title = row.title,
    talk.author = CASE WHEN trim(row.author) <> '' THEN row.author ELSE coalesce(talk.author, '') END,
    talk.conference = row.conference,
    talk.session = row.session, talk.url = row.url"""
_RELATIONSHIPS = """\
MATCH (source:ConferenceEntity {id: row.source}), (target:ConferenceEntity {id: row.target})
MERGE (source)-[relation:CONFERENCE_RELATES_TO {id: row.id}]->(target)
SET relation.predicate = row.predicate"""
_MENTIONS = """\
MATCH (entity:ConferenceEntity {id: row.owner_id}), (talk:ConferenceTalk {id: row.talk_id})
MERGE (entity)-[mention:CONFERENCE_MENTIONED_IN {id: row.id}]->(talk)
SET mention.text = row.text, mention.chunk_id = row.chunk_id,
    mention.start = row.start, mention.end = row.end"""
_EVIDENCE = """\
MATCH (talk:ConferenceTalk {id: row.talk_id})
MATCH (subject:ConferenceEntity {id: row.subject_id})
      -[relation:CONFERENCE_RELATES_TO {id: row.owner_id}]->
      (object:ConferenceEntity {id: row.object_id})
MERGE (evidence:ConferenceEvidence {id: row.id})
SET evidence.relationship_id = row.owner_id, evidence.predicate = relation.predicate, evidence.text = row.text,
    evidence.chunk_id = row.chunk_id, evidence.start = row.start, evidence.end = row.end
MERGE (evidence)-[:FROM_CONFERENCE_TALK]->(talk)
MERGE (evidence)-[:EVIDENCE_SUBJECT]->(subject)
MERGE (evidence)-[:EVIDENCE_OBJECT]->(object)"""
_RECONCILE_EXISTING = """\
MATCH (original:ConferenceEntity {id: row.original_id}), (canonical:ConferenceEntity {id: row.canonical_id})
MERGE (original)-[:RECONCILED_INTO]->(canonical)
SET original:ConferenceEntityAlias, original.original_type = original.type
REMOVE original:ConferenceEntity, original.type"""


def _stable_id(*parts: str | int) -> str:
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode("utf-8")).hexdigest()


def _rows_by_id(rows: list[dict], label: str) -> dict[str, dict]:
    by_id = {}
    for row in rows:
        row_id = row["id"]
        if not isinstance(row_id, str) or not row_id or row_id in by_id:
            raise ValueError(f"Expected a unique, nonempty ID for each {label}")
        by_id[row_id] = row
    return by_id


def _spans(owner_id: str, spans: list[dict], talks: dict[str, dict]) -> Iterator[dict]:
    for span in spans:
        talk_id, start, end = span["talk_id"], span["start"], span["end"]
        if talk_id not in talks:
            raise ValueError(f"Source span references unknown talk {talk_id!r}")
        text = span["text"]
        if (
            type(start) is not int or type(end) is not int or not 0 <= start < end
            or not isinstance(text, str) or end - start != len(text)
        ):
            raise ValueError(f"Source span for talk {talk_id!r} has invalid offsets")
        yield {
            "id": _stable_id(owner_id, talk_id, start, end),
            "owner_id": owner_id,
            "talk_id": talk_id,
            "chunk_id": span["chunk_id"],
            "start": start,
            "end": end,
            "text": text,
        }


def write_batches(file: TextIO, query: str, rows: Iterable[dict], batch_size: int) -> int:
    """Write Cypher statements with bounded batches of literal data rows."""
    count = 0
    rows = iter(rows)
    while batch := list(islice(rows, batch_size)):
        maps = []
        for row in batch:
            if any(type(value) not in (str, int, type(None)) for value in row.values()):
                raise ValueError("Neo4j import properties must be strings, integers, or null")
            # Property keys come from the exporter; JSON escaping keeps values inside Cypher literals.
            fields = ", ".join(f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in row.items())
            maps.append("  {" + fields + "}")
        file.write("UNWIND [\n" + ",\n".join(maps) + "\n] AS row\n")
        file.write(query + ";\n\n")
        count += len(batch)
    return count


def load_talk_authors(paths: Iterable[Path]) -> dict[str, str]:
    """Read recorded authors or recover bylines from legacy raw talk text."""
    talks = []
    for path in paths:
        with path.open(encoding="utf-8") as file:
            rows = json.load(file)
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError(f"Expected an array of talk records in {path}")
        talks.extend(rows)
    navigation_ends = conference_navigation_ends(talks)
    authors = {}
    for talk in talks:
        url = talk.get("url")
        if not url:
            continue
        if author := (talk.get("author") or "").strip():
            authors[url] = author
        elif url not in authors:
            start = navigation_ends.get(talk.get("conference"), 0)
            if author := extract_author_from_body((talk.get("body") or "")[start:]):
                authors[url] = author
    return authors


def export_neo4j(
    graph_path: Path, output_path: Path, *, batch_size: int = 200,
    authors_by_url: dict[str, str] | None = None,
    reconcile_existing: bool = False, reconciliation_report: Path | None = None,
) -> dict[str, int]:
    """Convert an existing graph export into rerunnable Cypher with stable IDs."""
    if batch_size < 1:
        raise ValueError("Batch size must be positive")
    if graph_path.resolve() == output_path.resolve():
        raise ValueError("The Cypher output path must differ from the graph JSON path")
    if reconciliation_report is not None and reconciliation_report.resolve() in {
        graph_path.resolve(), output_path.resolve(),
    }:
        raise ValueError("The reconciliation report needs a separate output path")
    with graph_path.open(encoding="utf-8") as file:
        graph = json.load(file)

    entities = _rows_by_id(graph["nodes"], "entity")
    talks = _rows_by_id(graph["talks"], "talk")
    authors_by_url = authors_by_url or {}
    talk_rows = []
    for talk in talks.values():
        row = {field: talk.get(field, "") for field in ("id", "title", "author", "conference", "session", "url")}
        if not (row["author"] or "").strip():
            row["author"] = authors_by_url.get(row["url"], "")
        talk_rows.append(row)
    relationships = {}
    for edge in graph["edges"]:
        source, target, predicate = edge["source"], edge["target"], edge["predicate"]
        if source not in entities or target not in entities:
            raise ValueError(f"Relationship {source!r} -> {target!r} references an unknown entity")
        if not isinstance(predicate, str) or not predicate:
            raise ValueError("Each relationship must have a nonempty predicate")
        edge_id = _stable_id(source, predicate, target)
        if edge_id in relationships:
            raise ValueError(f"Duplicate relationship {source!r} -> {target!r} with predicate {predicate!r}")
        relationships[edge_id] = edge

    entities, reconciled, review = reconcile_entities(entities, relationships.values())
    relationships = {_stable_id(edge["source"], edge["predicate"], edge["target"]): edge for edge in reconciled}

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output_path.parent, delete=False) as file:
            temporary_path = Path(file.name)
            file.write(_SCHEMA)
            counts = {
                "entities": write_batches(file, _ENTITIES, (
                    {"id": entity_id, "name": node["name"], "type": node["type"]}
                    for entity_id, node in entities.items()
                ), batch_size),
                "talks": write_batches(file, _TALKS, talk_rows, batch_size),
                "relationships": write_batches(file, _RELATIONSHIPS, (
                    {"id": edge_id, "source": edge["source"], "target": edge["target"], "predicate": edge["predicate"]}
                    for edge_id, edge in relationships.items()
                ), batch_size),
                "mentions": write_batches(file, _MENTIONS, (
                    row for entity_id, node in entities.items()
                    for row in _spans(entity_id, node["mentions"], talks)
                ), batch_size),
                "evidence spans": write_batches(file, _EVIDENCE, (
                    {**row, "subject_id": edge["source"], "object_id": edge["target"]}
                    for edge_id, edge in relationships.items()
                    for row in _spans(edge_id, edge["evidence"], talks)
                ), batch_size),
            }
            if reconcile_existing:
                write_batches(file, _RECONCILE_EXISTING, review["redirects"], batch_size)
        temporary_path.replace(output_path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    if reconciliation_report is not None:
        review["chunks_processed"] = graph.get("chunks_processed")
        review["input_entities"] = len(graph["nodes"])
        review["exported_entities"] = len(entities)
        reconciliation_report.parent.mkdir(parents=True, exist_ok=True)
        reconciliation_report.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return counts


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input", nargs="?", type=Path, default=Path("data/knowledge-graph/knowledge-graph.json"),
        help="Knowledge graph JSON file (default: data/knowledge-graph/knowledge-graph.json)",
    )
    parser.add_argument("-o", "--output", type=Path, help="Cypher file (default: neo4j-import.cypher beside the input)")
    parser.add_argument("--talk-source", type=Path, action="append", default=[],
                        help="Raw talk JSON or verified URL and author records used to fill missing authors (repeatable)")
    parser.add_argument("--reconcile-existing", action="store_true",
                        help="After import, relabel superseded entity nodes as aliases and link them to their canonical node")
    parser.add_argument("--reconciliation-report", type=Path,
                        help="Write a JSON report with redirects and unresolved shared names")
    args = parser.parse_args(argv)
    output = args.output or args.input.with_name("neo4j-import.cypher")
    try:
        counts = export_neo4j(
            args.input, output, authors_by_url=load_talk_authors(args.talk_source),
            reconcile_existing=args.reconcile_existing, reconciliation_report=args.reconciliation_report,
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Saved Neo4j import script to {output}")
    print(", ".join(f"{count:,} {label}" for label, count in counts.items()))


if __name__ == "__main__":
    main()
