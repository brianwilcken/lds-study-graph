"""Read the evidence-backed portion of Neo4j around retrieved passages."""

import os
from pathlib import Path
from urllib.parse import quote

import requests

from scraper.sections import PASSAGE_FIELDS, SECTION_FIELDS
from scraper.study_ui import document_access


# Both entry and expansion require a visible source, before any ordering,
# aggregation or limits. A shared entity ID alone never authorizes a path.
_VISIBLE_CHUNK = """
    coalesce(chunk.section_archived, false) = false AND
    chunk.document_id = document.id AND chunk.collection = document.collection AND
    (chunk.source_revision IS NULL OR chunk.source_revision = document.source_revision) AND
    ((chunk.collection <> 'personal' AND
      CASE WHEN chunk.collection = 'imported' THEN 'imported:' + document.id
           ELSE chunk.collection END IN $collections) OR
     (chunk.collection = 'personal' AND document.source_revision = $revisions[document.id]))
"""

_SEEDS = """
UNWIND $hits AS hit
CALL (hit) {
    MATCH (talk:ConferenceTalk {id: hit.talk_id})<-[mention:CONFERENCE_MENTIONED_IN]-
          (entity:ConferenceEntity)
    WHERE 'general-conference' IN $collections AND hit.document_id IS NULL
          AND (hit.revision IS NULL OR hit.revision = talk.source_revision)
          AND mention.start >= hit.start AND mention.end <= hit.end
    RETURN entity{.id, .name, .type} AS label, mention{.id, .start, .end, .text} AS mention
    UNION ALL
    MATCH (document:CorpusDocument)-[:HAS_CHUNK]->(chunk:CorpusChunk {id: hit.chunk_id})
    WHERE hit.talk_id IS NULL AND """ + _VISIBLE_CHUNK + """
          AND ((chunk.collection = 'personal' AND document.id = hit.document_id) OR
               (chunk.collection <> 'personal' AND hit.document_id IS NULL))
    OPTIONAL MATCH (document)-[:HAS_CHUNK]->(original:CorpusChunk)-[piece:SPLIT_INTO]->(chunk)
    WITH document, chunk, coalesce(original, chunk) AS cited, coalesce(piece.start, 0) AS base
    MATCH (entity:ConferenceEntity)-[mention:CORPUS_MENTIONED_IN]->(cited)
    WHERE mention.start >= base AND mention.end <= base + size(chunk.text)
          AND (hit.revision IS NULL OR hit.revision = coalesce(chunk.source_revision, document.source_revision))
          AND (hit.span_start IS NULL OR
               (mention.start >= base + hit.span_start AND mention.end <= base + hit.span_end))
    RETURN CASE WHEN chunk.collection = 'personal'
        THEN {id: entity.id, name: mention.entity_name, type: mention.entity_type}
        ELSE entity{.id, .name, .type} END AS label,
        mention{.id, .text, start: mention.start - base, end: mention.end - base} AS mention
}
WITH hit, label, mention ORDER BY mention.start, mention.id
WITH hit, label, head(collect(mention{.id, .start, .end, .text})) AS first_mention
ORDER BY first_mention.start, label.id
RETURN hit.id AS passage_id, collect(label{.*, mention: first_mention})[..3] AS entities
"""

# The same fields travel with newly prepared search and graph excerpts.
_TALK_FIELDS = ", ".join(f"{key}: talk.{key}" for key in SECTION_FIELDS)
_CHUNK_FIELDS = ", ".join(f"{key}: chunk.{key}" for key in PASSAGE_FIELDS if key != "source_revision")

_EVIDENCE = """
UNWIND $seed_ids AS seed_id
MATCH (seed:ConferenceEntity {id: seed_id})
CALL (seed) {
    MATCH (seed)<-[:EVIDENCE_SUBJECT|EVIDENCE_OBJECT]-(evidence)
    WITH DISTINCT evidence
    CALL (evidence) {
        MATCH (evidence:ConferenceEvidence)-[:FROM_CONFERENCE_TALK]->(talk:ConferenceTalk)
        WHERE 'general-conference' IN $collections
        RETURN evidence{.id, .text, .chunk_id, .start, .end, talk_id: talk.id,
            .relationship_id, kind: 'conference_talk', collection: 'general-conference',
            title: talk.title, url: talk.url, author: talk.author, conference: talk.conference,
            session: talk.session, passage_order: head([i IN range(0, coalesce(size(talk.passage_ids), 0)-1)
                WHERE talk.passage_ids[i] = evidence.chunk_id | i+1]),
            """ + _TALK_FIELDS + """} AS passage
        UNION ALL
        MATCH (evidence:CorpusEvidence)-[:FROM_CORPUS_CHUNK]->(original:CorpusChunk)
              <-[:HAS_CHUNK]-(document:CorpusDocument)
        OPTIONAL MATCH (original)-[piece:SPLIT_INTO]->(target:CorpusChunk)<-[:HAS_CHUNK]-(document)
        WHERE piece.start <= evidence.start AND piece.end >= evidence.end
        WITH evidence, document, coalesce(target, original) AS chunk, coalesce(piece.start, 0) AS base
        WHERE """ + _VISIBLE_CHUNK + """
        RETURN evidence{.id, .text, chunk_id: chunk.id, start: evidence.start - base,
            end: evidence.end - base, .relationship_id,
            source_revision: coalesce(chunk.source_revision, document.source_revision),
            kind: chunk.kind, collection: chunk.collection, title: document.title, author: document.author,
            document_id: document.id, edition: document.edition, date: document.date,
            date_precision: document.date_precision, compiler: document.compiler, conference: document.conference,
            publisher: document.publisher, publication_date: document.publication_date, paragraph: chunk.paragraph,
            publication_place: document.publication_place, accessed: document.accessed, delivery_date: document.delivery_date,
            scan_sha1: document.scan_sha1, transcription: document.transcription,
            transcription_revision: document.transcription_revision,
            reference: chunk.reference, url: chunk.url, source_url: chunk.source_url, speaker: chunk.speaker,
            part: chunk.part, chapter: chunk.chapter, verse_start: chunk.verse_start, verse_end: chunk.verse_end,
            page_start: chunk.page_start, page_end: chunk.page_end, volume: chunk.volume, discourse: chunk.discourse,
            time_start: chunk.time_start, time_end: chunk.time_end, audio_url: chunk.audio_url,
            """ + _CHUNK_FIELDS + """} AS passage
    }
    MATCH (source:ConferenceEntity)<-[:EVIDENCE_SUBJECT]-(evidence)
          -[:EVIDENCE_OBJECT]->(target:ConferenceEntity)
    WITH CASE WHEN passage.collection = 'personal'
           THEN {id: source.id, name: evidence.subject_name, type: evidence.subject_type}
           ELSE source{.id, .name, .type} END AS source,
         CASE WHEN passage.collection = 'personal'
           THEN {id: target.id, name: evidence.object_name, type: evidence.object_type}
           ELSE target{.id, .name, .type} END AS target,
         {id: passage.relationship_id, predicate: evidence.predicate} AS relation,
         passage, head([hit IN $hits WHERE
        (passage.talk_id IS NULL AND passage.chunk_id = hit.chunk_id) OR
        (passage.talk_id = hit.talk_id AND passage.start >= hit.start AND passage.end <= hit.end)
        | hit.id]) AS match_id
"""

_NEIGHBORS = _EVIDENCE + """
    WITH source, target, relation, passage, match_id,
         (CASE WHEN passage.collection = 'personal' THEN passage.document_id
               WHEN passage.collection = 'imported' THEN 'imported:' + passage.document_id
               ELSE passage.collection END) IN $other_sources AS other
    ORDER BY other DESC, passage.id
    WITH source, target, relation, head(collect(CASE WHEN match_id IS NOT NULL THEN
         {id: match_id, excerpt: passage} END)) AS direct,
         head(collect(CASE WHEN match_id IS NULL THEN {excerpt: passage, other: other} END)) AS extra
    ORDER BY direct IS NOT NULL DESC,
        (source.id IN $seed_ids AND target.id IN $seed_ids) DESC, relation.id
    WITH coalesce(extra.other, false) AS other, collect({source: source, target: target,
         relation: relation, direct: direct, extra: extra.excerpt})[..3] AS choices
    UNWIND range(0, size(choices)-1) AS i
    WITH choices[i] AS choice, other AND i = 0 AS bridge, i
    ORDER BY bridge DESC, choice.direct IS NOT NULL DESC, i, choice.relation.id
    LIMIT 3
    RETURN choice.source AS source, choice.target AS target, bridge,
        choice.relation.id AS relationship_id, choice.relation.predicate AS predicate,
        choice.direct.id AS direct_id, choice.direct.excerpt AS direct_span, choice.extra AS extra
}
WITH source, target, relationship_id, predicate, direct_id, direct_span, extra, max(bridge) AS preferred
ORDER BY preferred DESC, direct_id IS NOT NULL DESC, relationship_id
LIMIT 16
RETURN source, target, relationship_id, predicate, direct_id, direct_span, extra
"""


# Keep one supporting span per source for each relationship, including spans
# outside the original hits. Prefer question terms when cutting down large hubs.
_CANDIDATES = _EVIDENCE + """
    WHERE NOT relation.id IN $visited
    WITH source, target, relation, passage, match_id,
         toLower(source.name + ' ' + target.name + ' ' + relation.predicate + ' ' + passage.text) AS words
    WITH source, target, relation, passage, match_id,
         size([term IN $terms WHERE words CONTAINS term]) AS relevance
    ORDER BY relevance DESC, match_id IS NOT NULL DESC, passage.id
    WITH source, target, relation,
         CASE WHEN passage.collection = 'personal' THEN passage.document_id
               WHEN passage.collection = 'imported' THEN 'imported:' + passage.document_id ELSE passage.collection END AS collection,
         head(collect({direct_id: match_id, excerpt: passage})) AS support, max(relevance) AS score
    ORDER BY score DESC, collection
    WITH source, target, relation, collect(support)[..3] AS excerpts, max(score) AS relevance
    ORDER BY relevance DESC, relation.id
    LIMIT 12
    RETURN source, target,
           relation.id AS relationship_id, relation.predicate AS predicate, excerpts, relevance
}
RETURN DISTINCT source, target, relationship_id, predicate, excerpts, relevance
ORDER BY relevance DESC, relationship_id
"""


class PassageGraph:
    def __init__(self, session: requests.Session, *, documents: dict | None = None):
        self.session = session
        self.revisions = {key: doc["revision"] for key, doc in (documents or {}).items()}
        base = os.getenv("LDS_STUDY_NEO4J_URL", "http://127.0.0.1:7474").rstrip("/")
        database = quote(os.getenv("LDS_STUDY_NEO4J_DATABASE", "neo4j"), safe="")
        self.url = f"{base}/db/{database}/query/v2"
        default_auth = Path(__file__).resolve().parents[2] / "data/neo4j/auth.txt"
        credentials = Path(os.getenv("LDS_STUDY_NEO4J_AUTH_FILE", default_auth)).read_text(
            encoding="utf-8",
        ).strip()
        username, _, password = credentials.partition("/")
        if not username or not password:
            raise ValueError("The Neo4j auth file must contain username/password.")
        self.auth = (username, password)

    def _read(self, statement: str, **parameters) -> list[dict]:
        document_access.check()
        response = self.session.post(
            self.url, auth=self.auth, allow_redirects=False, timeout=(3, 12),
            json={"statement": statement, "parameters": parameters, "accessMode": "Read"},
        )
        document_access.check()
        response.raise_for_status()
        result = response.json()
        if errors := result.get("errors"):
            raise RuntimeError(errors[0]["message"])
        data = result["data"]
        return [dict(zip(data["fields"], values)) for values in data["values"]]

    def seeds(self, hits: list[dict], collections: list[str]) -> list[dict]:
        return self._read(_SEEDS, hits=hits, collections=collections, revisions=self.revisions)

    def neighbors(self, hits: list[dict], seed_ids: list[str], collections: list[str]) -> list[dict]:
        # Reserve one of the three places per seed for support from an
        # authorized library document absent from the hits, or a central
        # collection when every hit came from the library.
        represented = {hit.get("document_id") for hit in hits}
        other = sorted(self.revisions.keys() - represented)
        if hits and None not in represented:
            other.extend(collections)
        return self._read(_NEIGHBORS, hits=hits, seed_ids=seed_ids, collections=collections,
                          revisions=self.revisions, other_sources=other)

    def candidates(self, hits, seed_ids, collections, terms, visited) -> list[dict]:
        return self._read(_CANDIDATES, hits=hits, seed_ids=seed_ids, collections=collections,
                          terms=terms, visited=visited, revisions=self.revisions)

    def published_chunks(self, collections: list[str]) -> dict[str, set[str]]:
        rows = self._read(
            """MATCH (doc:CorpusDocument)-[:HAS_CHUNK]->(chunk:CorpusChunk)
            WHERE chunk.collection <> 'personal'
              AND (chunk.collection <> 'imported' OR
                   (doc.collection = 'imported' AND chunk.document_id = doc.id))
            WITH chunk, CASE WHEN chunk.collection = 'imported' THEN 'imported:' + doc.id
                             ELSE chunk.collection END AS collection
            WHERE collection IN $collections
            RETURN collection, collect(DISTINCT chunk.id) AS ids""",
            collections=collections,
        )
        return {row["collection"]: set(row["ids"]) for row in rows}

    def published_talks(self) -> set[str]:
        row, = self._read("MATCH (talk:ConferenceTalk) RETURN collect(talk.id) AS ids")
        return set(row["ids"])
