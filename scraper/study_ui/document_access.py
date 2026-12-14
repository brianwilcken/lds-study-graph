"""Document grants and request-local authorization for in-flight Ask operations."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from scraper.study_ui import auth


class AccessChanged(Exception):
    """A previously authorized request must discard any unsaved results."""


NOTICE = "Document access changed. Refresh your sources and search again."


def initialize(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS document_grants (
            grant_id TEXT PRIMARY KEY,
            document_id TEXT NOT NULL REFERENCES library_documents(id) ON DELETE CASCADE,
            owner TEXT NOT NULL,
            recipient TEXT NOT NULL CHECK (recipient <> owner),
            granted_at TEXT NOT NULL,
            revoked_at TEXT
        )
    """)
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS active_document_grant
                  ON document_grants(recipient, document_id) WHERE revoked_at IS NULL""")
    db.execute("CREATE INDEX IF NOT EXISTS grants_by_document ON document_grants(document_id, granted_at)")
    # Preserve the historical parties, but never transfer a grant to a
    # newly created account that happens to use the same username.
    db.execute("""
        CREATE TRIGGER IF NOT EXISTS withdraw_document_grants BEFORE DELETE ON users
        BEGIN
            UPDATE document_grants SET revoked_at=strftime('%Y-%m-%dT%H:%M:%f+00:00','now')
            WHERE revoked_at IS NULL AND (owner=OLD.username OR recipient=OLD.username);
        END
    """)


def readable(db, username: str, identifier: str | None = None):
    query = """
        SELECT d.id, d.name, d.kind, d.title, d.created_at, d.source_url, d.encoding,
               d.sha256, g.owner AS shared_by, g.grant_id, g.granted_at
        FROM library_documents d LEFT JOIN document_grants g
          ON g.document_id=d.id AND g.owner=d.owner AND g.recipient=? AND g.revoked_at IS NULL
        WHERE (d.owner=? OR g.grant_id IS NOT NULL)
    """
    params = [username, username]
    if identifier is not None:
        query += " AND d.id=?"
        params.append(identifier)
    return db.execute(query + " ORDER BY d.created_at DESC, d.id", params).fetchall()


def active_ids(db, username: str) -> set[str]:
    return {row[0] for row in db.execute("""
        SELECT g.grant_id FROM document_grants g JOIN library_documents d
          ON g.document_id=d.id AND g.owner=d.owner
        WHERE g.recipient=? AND g.revoked_at IS NULL
    """, (username,))}


@dataclass(frozen=True)
class Access:
    recipient: str
    grants: dict[str, dict]
    owned: frozenset[str]

    @classmethod
    def from_settings(cls, recipient, settings):
        grants = {}
        owned = set()
        for group in ("documents", "graph_documents"):
            for identifier, doc in settings.get(group, {}).items():
                if grant := doc.get("grant"):
                    if identifier in grants and grants[identifier] != grant:
                        raise AccessChanged
                    grants[identifier] = grant
                else:
                    owned.add(identifier)
        return cls(recipient, grants, frozenset(owned))

    def __bool__(self):
        return bool(self.owned or self.grants)

    def check(self, db=None):
        if not self:
            return
        if db is None:
            with auth.connection() as connection:
                return self.check(connection)
        if self.owned:
            live = db.execute("SELECT id FROM library_documents WHERE owner=?", (self.recipient,))
            if not self.owned.issubset(row[0] for row in live):
                raise AccessChanged
        if self.grants:
            active = active_ids(db, self.recipient)
            if any(grant["grant_id"] not in active for grant in self.grants.values()):
                raise AccessChanged


# Async tasks and to_thread carry this binding through retrieval, graph
# expansion, ranking and commentary, including waits for a cluster worker.
_current = ContextVar("document_access", default=None)


@contextmanager
def watch(access: Access | None):
    token = _current.set(access)
    try:
        yield
    finally:
        _current.reset(token)


def check():
    if access := _current.get():
        access.check()
