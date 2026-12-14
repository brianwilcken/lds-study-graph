"""Read the evidence-backed portion of Neo4j around retrieved passages."""

import os
from pathlib import Path
from urllib.parse import quote

import requests


_SEEDS = """
UNWIND $hits AS hit
CALL (hit) {
    MATCH (:ConferenceTalk {id: hit.talk_id})<-[mention:CONFERENCE_MENTIONED_IN]-
          (entity:ConferenceEntity)
    WHERE mention.start < hit.end AND mention.end > hit.start
    RETURN entity, mention
    UNION ALL
    MATCH (:CorpusChunk {id: hit.chunk_id})<-[mention:CORPUS_MENTIONED_IN]-
          (entity:ConferenceEntity)
    WHERE hit.talk_id IS NULL
    RETURN entity, mention
}
WITH hit, entity, mention ORDER BY mention.start, mention.id
WITH hit, entity, head(collect(mention{.id, .start, .end, .text})) AS first_mention
ORDER BY first_mention.start, entity.id
RETURN hit.id AS passage_id, collect(entity{.id, .name, .type, mention: first_mention})[..3] AS entities
"""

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
            title: talk.title, url: talk.url, author: talk.author, conference: talk.conference} AS passage
        UNION ALL
        MATCH (evidence:CorpusEvidence)-[:FROM_CORPUS_CHUNK]->(chunk:CorpusChunk)
              <-[:HAS_CHUNK]-(document:CorpusDocument)
        WHERE chunk.collection IN $collections
        RETURN evidence{.id, .text, .chunk_id, .start, .end, .relationship_id,
            kind: chunk.kind, collection: chunk.collection, title: document.title, author: document.author,
            document_id: document.id, edition: document.edition, date: document.date,
            reference: chunk.reference, url: chunk.url, source_url: chunk.source_url, speaker: chunk.speaker,
            part: chunk.part, chapter: chunk.chapter, verse_start: chunk.verse_start, verse_end: chunk.verse_end,
            page_start: chunk.page_start, page_end: chunk.page_end, volume: chunk.volume, discourse: chunk.discourse,
            time_start: chunk.time_start, time_end: chunk.time_end} AS passage
    }
    MATCH (source:ConferenceEntity)<-[:EVIDENCE_SUBJECT]-(evidence)
          -[:EVIDENCE_OBJECT]->(target:ConferenceEntity)
    MATCH (source)-[relation:CONFERENCE_RELATES_TO {id: passage.relationship_id}]->(target)
    WITH source, target, relation, passage, head([hit IN $hits WHERE
        (passage.talk_id IS NULL AND passage.chunk_id = hit.chunk_id) OR
        (passage.talk_id = hit.talk_id AND passage.start >= hit.start AND passage.end <= hit.end)
        | hit.id]) AS match_id
"""

_NEIGHBORS = _EVIDENCE + """
    ORDER BY passage.id
    WITH source, target, relation, head(collect(CASE WHEN match_id IS NOT NULL THEN
         {id: match_id, excerpt: passage} END)) AS direct,
         head(collect(CASE WHEN match_id IS NULL THEN passage END)) AS extra
    ORDER BY direct IS NOT NULL DESC,
        (source.id IN $seed_ids AND target.id IN $seed_ids) DESC, relation.id
    LIMIT 3
    RETURN source{.id, .name, .type} AS source, target{.id, .name, .type} AS target,
        relation.id AS relationship_id, relation.predicate AS predicate,
        direct.id AS direct_id, direct.excerpt AS direct_span, extra
}
RETURN DISTINCT source, target, relationship_id, predicate, direct_id, direct_span, extra
ORDER BY direct_id IS NOT NULL DESC, relationship_id
LIMIT 16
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
    WITH source, target, relation, passage.collection AS collection,
         head(collect({direct_id: match_id, excerpt: passage})) AS support, max(relevance) AS score
    ORDER BY score DESC, collection
    WITH source, target, relation, collect(support)[..3] AS excerpts, max(score) AS relevance
    ORDER BY relevance DESC, relation.id
    LIMIT 12
    RETURN source{.id, .name, .type} AS source, target{.id, .name, .type} AS target,
           relation.id AS relationship_id, relation.predicate AS predicate, excerpts, relevance
}
RETURN DISTINCT source, target, relationship_id, predicate, excerpts, relevance
ORDER BY relevance DESC, relationship_id
"""


class PassageGraph:
    def __init__(self, session: requests.Session):
        self.session = session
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
        response = self.session.post(
            self.url, auth=self.auth, allow_redirects=False, timeout=(3, 12),
            json={"statement": statement, "parameters": parameters, "accessMode": "Read"},
        )
        response.raise_for_status()
        result = response.json()
        if errors := result.get("errors"):
            raise RuntimeError(errors[0]["message"])
        data = result["data"]
        return [dict(zip(data["fields"], values)) for values in data["values"]]

    def seeds(self, hits: list[dict]) -> list[dict]:
        return self._read(_SEEDS, hits=hits)

    def neighbors(self, hits: list[dict], seed_ids: list[str], collections: list[str]) -> list[dict]:
        return self._read(_NEIGHBORS, hits=hits, seed_ids=seed_ids, collections=collections)

    def candidates(self, hits, seed_ids, collections, terms, visited) -> list[dict]:
        return self._read(_CANDIDATES, hits=hits, seed_ids=seed_ids, collections=collections,
                          terms=terms, visited=visited)

    def published_chunks(self, collections: list[str]) -> dict[str, set[str]]:
        rows = self._read(
            """MATCH (:CorpusDocument)-[:HAS_CHUNK]->(chunk:CorpusChunk)
            WHERE chunk.collection IN $collections
            RETURN chunk.collection AS collection, collect(DISTINCT chunk.id) AS ids""",
            collections=collections,
        )
        return {row["collection"]: set(row["ids"]) for row in rows}

    def published_talks(self) -> set[str]:
        row, = self._read("MATCH (talk:ConferenceTalk) RETURN collect(talk.id) AS ids")
        return set(row["ids"])
