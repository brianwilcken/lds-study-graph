"""Export a knowledge graph as a self-contained Neo4j import script."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Iterable, Iterator
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TextIO

from scraper.corpus_queue import validate_library_corpus
from scraper.parser import conference_navigation_ends, extract_author_from_body
from scraper.reconcile_entities import reconcile_entities
from scraper.source_history import metadata
from scraper.sections import PASSAGE_FIELDS, SECTION_FIELDS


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
    talk.session = row.session, talk.url = row.url
FOREACH (_ IN CASE WHEN row.source_revision IS NULL THEN [] ELSE [1] END |
    SET talk += row{""" + ", ".join("." + key for key in SECTION_FIELDS) + """})
FOREACH (_ IN CASE WHEN row.passage_ids IS NULL THEN [] ELSE [1] END |
    SET talk.passage_ids = row.passage_ids)"""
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
_CORPUS_SCHEMA = """\
CREATE CONSTRAINT corpus_document_id IF NOT EXISTS
FOR (document:CorpusDocument) REQUIRE document.id IS UNIQUE;

CREATE CONSTRAINT corpus_chunk_id IF NOT EXISTS
FOR (chunk:CorpusChunk) REQUIRE chunk.id IS UNIQUE;

"""
_CORPUS_DOCUMENTS = """\
MERGE (document:CorpusDocument {id: row.id})
SET document += row"""
_CORPUS_CHUNKS = """\
MATCH (document:CorpusDocument {id: row.document_id})
MERGE (chunk:CorpusChunk {id: row.id, document_id: row.document_id, collection: row.collection, text: row.text})
SET chunk += row
MERGE (document)-[:HAS_CHUNK]->(chunk)"""
_CORPUS_EVIDENCE_SCHEMA = """\
CREATE CONSTRAINT corpus_evidence_id IF NOT EXISTS
FOR (evidence:CorpusEvidence) REQUIRE evidence.id IS UNIQUE;

CREATE INDEX corpus_evidence_relationship IF NOT EXISTS
FOR (evidence:CorpusEvidence) ON (evidence.relationship_id);

"""
_CORPUS_MENTIONS = """\
MATCH (entity:ConferenceEntity {id: row.owner_id}), (chunk:CorpusChunk {id: row.chunk_id})
MERGE (entity)-[mention:CORPUS_MENTIONED_IN {id: row.id}]->(chunk)
SET mention.text = row.text, mention.start = row.start, mention.end = row.end"""
_CORPUS_EVIDENCE = """\
MATCH (chunk:CorpusChunk {id: row.chunk_id})
MATCH (subject:ConferenceEntity {id: row.subject_id})
      -[relation:CONFERENCE_RELATES_TO {id: row.owner_id}]->
      (object:ConferenceEntity {id: row.object_id})
MERGE (evidence:CorpusEvidence {id: row.id})
SET evidence.relationship_id = row.owner_id, evidence.predicate = relation.predicate, evidence.text = row.text,
    evidence.chunk_id = row.chunk_id, evidence.start = row.start, evidence.end = row.end
MERGE (evidence)-[:FROM_CORPUS_CHUNK]->(chunk)
MERGE (evidence)-[:EVIDENCE_SUBJECT]->(subject)
MERGE (evidence)-[:EVIDENCE_OBJECT]->(object)"""
# The shared identity is a join key only. Private labels and predicates
# belong to mentions and evidence, never to global nodes or summary edges.
_PRIVATE_DOCUMENTS = """\
MERGE (document:CorpusDocument {id: row.id, collection: 'personal', source_revision: row.source_revision})
SET document += row"""
_PRIVATE_CHUNKS = """\
MATCH (document:CorpusDocument {id: row.document_id, collection: 'personal'})
MERGE (chunk:CorpusChunk {id: row.id, collection: 'personal', document_id: row.document_id, text: row.text})
SET chunk += row
MERGE (document)-[:HAS_CHUNK]->(chunk)"""
_PRIVATE_ENTITIES = "MERGE (:ConferenceEntity {id: row.id})"
_PRIVATE_MENTIONS = _CORPUS_MENTIONS + """
SET mention.entity_name = row.entity_name, mention.entity_type = row.entity_type"""
_PRIVATE_EVIDENCE = """\
MATCH (chunk:CorpusChunk {id: row.chunk_id, collection: 'personal'})
MATCH (subject:ConferenceEntity {id: row.subject_id}), (object:ConferenceEntity {id: row.object_id})
MERGE (evidence:CorpusEvidence {id: row.id})
SET evidence.relationship_id = row.owner_id, evidence.predicate = row.predicate,
    evidence.text = row.text, evidence.chunk_id = row.chunk_id, evidence.start = row.start, evidence.end = row.end,
    evidence.subject_name = row.subject_name, evidence.subject_type = row.subject_type,
    evidence.object_name = row.object_name, evidence.object_type = row.object_type
MERGE (evidence)-[:FROM_CORPUS_CHUNK]->(chunk)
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


def _spans(
    owner_id: str, spans: list[dict], sources: dict[str, dict], *, corpus: bool = False,
) -> Iterator[dict]:
    source_field = "chunk_id" if corpus else "talk_id"
    source_label = "corpus chunk" if corpus else "talk"
    for span in spans:
        source_id, start, end = span[source_field], span["start"], span["end"]
        if source_id not in sources:
            raise ValueError(f"Source span references unknown {source_label} {source_id!r}")
        text = span["text"]
        if (
            type(start) is not int or type(end) is not int or not 0 <= start < end
            or not isinstance(text, str) or end - start != len(text)
        ):
            raise ValueError(f"Source span for {source_label} {source_id!r} has invalid offsets")
        if corpus and sources[source_id]["text"][start:end] != text:
            raise ValueError(f"Source span does not match text in corpus chunk {source_id!r}")
        yield {
            "id": _stable_id(owner_id, source_id, start, end),
            "owner_id": owner_id,
            source_field: source_id,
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
            fields = []
            for key, value in row.items():
                path = (key in ("heading_path", "passage_ids") and isinstance(value, list) and all(type(v) is str for v in value))
                occurrences = (key == "heading_occurrences" and isinstance(value, list)
                               and all(type(v) is int for v in value))
                if not path and not occurrences and type(value) not in (str, int, float, type(None)):
                    raise ValueError(f"Unsupported Neo4j property type for {key}: {type(value).__name__}")
                # JSON escaping keeps strings and finite numbers inside Cypher literals.
                fields.append(f"{key}: {json.dumps(value, ensure_ascii=False, allow_nan=False)}")
            maps.append("  {" + ", ".join(fields) + "}")
        file.write("UNWIND [\n" + ",\n".join(maps) + "\n] AS row\n")
        file.write(query + ";\n\n")
        count += len(batch)
    return count


def write_corpus_nodes(
    file: TextIO, documents: Iterable[dict], chunks: Iterable[dict], *, batch_size: int = 100,
    private: bool = False,
) -> dict[str, int]:
    """Write the shared corpus document and passage schema and upserts."""
    document_fields = ("id", "title", "collection", "kind", "url", "source_url", "language",
                       "publisher", "publication_date", "publication_place", "accessed", "delivery_date",
                       "volume", "edition", "compiler", "author", "date", "source_revision", "original_title")
    chunk_fields = (
        "id", "document_id", "collection", "kind", "reference", "url", "text",
        "part", "chapter", "verse_start", "verse_end", "volume", "discourse",
        "paragraph", "speaker", "page_start", "page_end", "time_start", "time_end", "audio_url", "source_url",
        *PASSAGE_FIELDS,
    )
    # A colliding private ID must fail a uniqueness constraint, never
    # relabel an existing public document or attach to someone else's chunk.
    doc_query = _PRIVATE_DOCUMENTS if private else _CORPUS_DOCUMENTS
    chunk_query = _PRIVATE_CHUNKS if private else _CORPUS_CHUNKS
    file.write(_CORPUS_SCHEMA)
    return {
        "corpus documents": write_batches(file, doc_query, (
            {key: row[key] for key in document_fields if key in row} | metadata(row) for row in documents
        ), batch_size),
        "corpus chunks": write_batches(file, chunk_query, (
            {key: row[key] for key in chunk_fields if key in row} for row in chunks
        ), batch_size),
    }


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
    library_revision: str | None = None,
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

    private = library_revision is not None
    if private:
        directory = output_path.parent
        validate_library_corpus(graph, directory.name, library_revision)
        snapshot = json.loads((directory / "prepared.json").read_text(encoding="utf-8"))
        if (reconcile_existing or reconciliation_report or graph.get("failed_chunks")
                or any(graph[key] != snapshot[key] for key in ("documents", "chunks"))):
            raise ValueError("Private publication requires the complete original library snapshot")
    elif any(row.get("collection") == "personal" for key in ("documents", "chunks") for row in graph.get(key, [])):
        raise ValueError("Publish personal graphs through the library controller")

    entities = _rows_by_id(graph["nodes"], "entity")
    corpus = "documents" in graph
    talks = {} if corpus else _rows_by_id(graph["talks"], "talk")
    if corpus:
        documents = _rows_by_id(graph["documents"], "corpus document")
        chunks = _rows_by_id(graph["chunks"], "corpus chunk")
        for chunk in chunks.values():
            if chunk["document_id"] not in documents:
                raise ValueError(f"Corpus chunk {chunk['id']!r} references an unknown document")
    sources = chunks if corpus else talks
    authors_by_url = authors_by_url or {}
    talk_rows = []
    for talk in talks.values():
        row = {field: talk.get(field, "") for field in ("id", "title", "author", "conference", "session", "url")}
        row.update({key: talk[key] for key in (*SECTION_FIELDS, "passage_ids") if key in talk})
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

    mention_query, evidence_query = _MENTIONS, _EVIDENCE
    if private:
        mention_query, evidence_query = _PRIVATE_MENTIONS, _PRIVATE_EVIDENCE
    elif corpus:
        mention_query, evidence_query = _CORPUS_MENTIONS, _CORPUS_EVIDENCE

    def mentions():
        for entity_id, node in entities.items():
            for row in _spans(entity_id, node["mentions"], sources, corpus=corpus):
                if private:
                    row.update(entity_name=node["name"], entity_type=node["type"])
                yield row

    def evidence_rows():
        for edge_id, edge in relationships.items():
            for row in _spans(edge_id, edge["evidence"], sources, corpus=corpus):
                row.update(subject_id=edge["source"], object_id=edge["target"])
                if private:
                    subject, obj = entities[edge["source"]], entities[edge["target"]]
                    row.update(predicate=edge["predicate"], subject_name=subject["name"], subject_type=subject["type"],
                               object_name=obj["name"], object_type=obj["type"])
                yield row

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output_path.parent, delete=False) as file:
            temporary_path = Path(file.name)
            file.write(_SCHEMA)
            counts = {
                "entities": write_batches(file, _PRIVATE_ENTITIES if private else _ENTITIES, (
                    {"id": entity_id, "name": node["name"], "type": node["type"]}
                    for entity_id, node in entities.items()
                ), batch_size),
            }
            if corpus:
                counts.update(write_corpus_nodes(file, documents.values(), chunks.values(),
                                                 batch_size=batch_size, private=private))
                file.write(_CORPUS_EVIDENCE_SCHEMA)
            else:
                counts["talks"] = write_batches(file, _TALKS, talk_rows, batch_size)
            counts.update({
                "relationships": 0 if private else write_batches(file, _RELATIONSHIPS, (
                    {"id": edge_id, "source": edge["source"], "target": edge["target"], "predicate": edge["predicate"]}
                    for edge_id, edge in relationships.items()
                ), batch_size),
                "mentions": write_batches(file, mention_query, mentions(), batch_size),
                "evidence spans": write_batches(file, evidence_query, evidence_rows(), batch_size),
            })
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
