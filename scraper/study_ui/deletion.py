"""Permanent removal of a single library copy, with durable, idempotent retries."""

import asyncio
import logging
import re
import shutil
import sqlite3

import requests

from scraper import library_store
from scraper.pipeline_control import PAUSED_FILE
from scraper.study_ui import audit, auth, retrieval
from scraper.study_ui.graph import PassageGraph

_LOG = logging.getLogger(__name__)


def initialize(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS library_deletions (
            document_id TEXT PRIMARY KEY,
            owner TEXT REFERENCES users(username) ON DELETE SET NULL,
            deleted_at TEXT NOT NULL,
            completed_at TEXT
        )
    """)
    db.execute("""CREATE INDEX IF NOT EXISTS pending_library_deletions
                  ON library_deletions(owner) WHERE completed_at IS NULL""")


def detach(db, owner: str, identifier: str):
    # The caller verified ownership under BEGIN IMMEDIATE. Keep the detached
    # row until the controller has released active work and borrowed workers.
    now = audit.now()
    db.execute("INSERT INTO library_deletions(document_id,owner,deleted_at) VALUES (?,?,?)",
               (identifier, owner, now))
    db.execute("UPDATE document_grants SET revoked_at=? WHERE document_id=? AND revoked_at IS NULL",
               (now, identifier))
    db.execute("UPDATE library_documents SET owner=NULL WHERE id=? AND owner=?", (identifier, owner))


def _remove_files(directory):
    if not directory.exists():
        return
    # Let active stage processes exit at their next checkpoint. The exclusive
    # lease also covers a worker that was already committing its final batch.
    (directory / PAUSED_FILE).touch()
    with library_store.lease(directory, exclusive=True) as fd:
        if fd is None:
            return
        if library_store.processing_state(directory).get("borrowed"):
            raise BlockingIOError("Waiting for the controller to restore the borrowed worker")
        shutil.rmtree(directory)


def _remove_points(session, identifier):
    points = retrieval._index_url() + "/points/"
    scope = {"must": [{"key": "collection", "match": {"value": "personal"}},
                      {"key": "document_id", "match": {"value": identifier}}]}
    response = session.post(points + "delete?wait=true", json={"filter": scope},
                            allow_redirects=False, timeout=(3, 20))
    response.raise_for_status()
    if response.json()["result"]["status"] != "completed":
        raise RuntimeError("Qdrant deletion not confirmed")
    check = session.post(points + "count", json={"filter": scope, "exact": True},
                         allow_redirects=False, timeout=(3, 20))
    check.raise_for_status()
    if check.json()["result"]["count"] != 0:
        raise RuntimeError("Qdrant still has points for the deleted document")


# A private graph has no global predicates or names. Only remove unnamed
# identity keys if no other evidence, mentions or central edges use them.
_REMOVE_GRAPH = """
MATCH (d:CorpusDocument {collection:'personal', id:$id})
OPTIONAL MATCH (d)-[:HAS_CHUNK]->(c:CorpusChunk {collection:'personal', document_id:$id})
OPTIONAL MATCH (c)<-[:CORPUS_MENTIONED_IN]-(m:ConferenceEntity)
WITH d, c, collect(DISTINCT m) AS mentions
OPTIONAL MATCH (c)<-[:FROM_CORPUS_CHUNK]-(s:CorpusEvidence)
OPTIONAL MATCH (s)-[:EVIDENCE_SUBJECT|EVIDENCE_OBJECT]->(n:ConferenceEntity)
WITH d, collect(DISTINCT c) AS chunks, collect(DISTINCT s) AS spans,
     collect(DISTINCT n) AS endpoints, collect(DISTINCT mentions) AS groups
FOREACH (span IN spans | DETACH DELETE span)
FOREACH (chunk IN chunks | DETACH DELETE chunk)
DETACH DELETE d
WITH endpoints, groups
UNWIND groups + [endpoints] AS candidates
UNWIND candidates AS entity
WITH DISTINCT entity WHERE entity.name IS NULL AND NOT (entity)--()
DELETE entity
RETURN count(*) AS removed
"""


def _remove_graph(session, identifier):
    graph = PassageGraph(session)
    # Publication creates identity nodes before linking mentions. Never
    # sweep an identity in the middle of another private import.
    with library_store.lease(library_store.root(), exclusive=True):
        response = session.post(graph.url, auth=graph.auth, allow_redirects=False, timeout=(3, 30),
                                json={"statement": _REMOVE_GRAPH, "parameters": {"id": identifier}})
    response.raise_for_status()
    result = response.json()
    if result.get("errors") or "data" not in result:
        raise RuntimeError("Neo4j deletion not confirmed")


def clean(identifier: str) -> bool:
    """Never remove files or publish deletes without a committed deletion request."""
    if not re.fullmatch("[0-9a-f]{32}", identifier):
        raise ValueError("Invalid library identifier")
    try:
        with auth.connection() as db:
            pending = db.execute("""SELECT 1 FROM library_deletions WHERE document_id=? AND completed_at IS NULL""",
                                 (identifier,)).fetchone()
        if not pending:
            return False
        _remove_files(library_store.root() / identifier)
        with requests.Session() as session:
            session.trust_env = False
            # An outage in one store must not delay removal from the other.
            complete = True
            for store, remove in (("Qdrant", _remove_points), ("Neo4j", _remove_graph)):
                try:
                    remove(session, identifier)
                except BlockingIOError:
                    complete = False
                except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
                    _LOG.warning("Library deletion will retry %s (%s)", store, type(exc).__name__)
                    complete = False
            if not complete:
                return False
        with auth.connection() as db:
            db.execute("DELETE FROM library_documents WHERE id=? AND owner IS NULL", (identifier,))
            db.execute("""UPDATE library_deletions SET completed_at=?, owner=NULL
                          WHERE document_id=? AND completed_at IS NULL""", (audit.now(), identifier))
        return True
    except BlockingIOError:
        return False
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, sqlite3.Error) as exc:
        _LOG.warning("Library deletion will retry (%s)", type(exc).__name__)
        return False


async def retry_pending(stop: asyncio.Event):
    def pending():
        with auth.connection() as db:
            return [row[0] for row in db.execute(
                "SELECT document_id FROM library_deletions WHERE completed_at IS NULL ORDER BY deleted_at")]

    while not stop.is_set():
        try:
            for identifier in await asyncio.to_thread(pending):
                if stop.is_set():
                    return
                await asyncio.to_thread(clean, identifier)
        except sqlite3.Error:
            _LOG.warning("Could not check pending library deletions")
        try:
            await asyncio.wait_for(stop.wait(), timeout=10)
        except TimeoutError:
            pass
