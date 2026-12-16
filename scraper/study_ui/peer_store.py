"""Boundary between private research records and portable, explicitly selected material."""
from copy import deepcopy
import json
from uuid import uuid4

from fastapi import HTTPException

from scraper.study_ui import (
    audit, branches, commentary, delve_settings, document_access, evidence_review, review, source_catalog, versions,
)


def initialize(db):
    schema = """
        CREATE TABLE IF NOT EXISTS peer_invites(
            id TEXT PRIMARY KEY, source TEXT NOT NULL REFERENCES research_sessions,
            reader TEXT REFERENCES users ON DELETE SET NULL, current TEXT NOT NULL, revoked TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS peer_active ON peer_invites(source,reader) WHERE revoked IS NULL;
        CREATE TABLE IF NOT EXISTS peer_packets(
            id TEXT PRIMARY KEY, invitation TEXT NOT NULL REFERENCES peer_invites,
            source TEXT NOT NULL REFERENCES research_sessions, author TEXT NOT NULL, created TEXT NOT NULL,
            proposal TEXT, previous TEXT, baseline TEXT, payload TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS peer_versions ON peer_packets(invitation,proposal);
        CREATE INDEX IF NOT EXISTS peer_submissions ON peer_packets(proposal);
        CREATE TABLE IF NOT EXISTS peer_forks(
            session_id TEXT PRIMARY KEY REFERENCES research_sessions, invitation TEXT REFERENCES peer_invites ON DELETE SET NULL,
            initial TEXT REFERENCES peer_packets ON DELETE SET NULL, latest TEXT REFERENCES peer_packets ON DELETE SET NULL,
            lineage TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS peer_links(
            fork TEXT NOT NULL REFERENCES peer_forks, upstream TEXT NOT NULL, local TEXT NOT NULL,
            baseline TEXT REFERENCES peer_packets, PRIMARY KEY(fork,upstream), UNIQUE(fork,local));
        CREATE TABLE IF NOT EXISTS peer_credits(
            revision TEXT PRIMARY KEY, authors TEXT NOT NULL, packet TEXT REFERENCES peer_packets ON DELETE SET NULL);
        CREATE TABLE IF NOT EXISTS peer_decisions(
            id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES research_sessions, packet TEXT REFERENCES peer_packets ON DELETE SET NULL,
            actor TEXT NOT NULL, created TEXT NOT NULL, history TEXT NOT NULL, UNIQUE(session_id,packet));
        CREATE TABLE IF NOT EXISTS peer_comments(
            id TEXT PRIMARY KEY, packet TEXT NOT NULL REFERENCES peer_packets, thread TEXT NOT NULL,
            author TEXT NOT NULL, created TEXT NOT NULL, target TEXT NOT NULL, body TEXT NOT NULL, revision INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS peer_threads ON peer_comments(packet,thread);
        CREATE TRIGGER IF NOT EXISTS close_peer_invites BEFORE DELETE ON users BEGIN
            UPDATE peer_invites SET revoked=CURRENT_TIMESTAMP WHERE revoked IS NULL AND
                (reader=OLD.username OR source IN (SELECT session_id FROM research_sessions WHERE owner=OLD.username));
        END;
    """
    # Older databases require live invitations and packets for every fork.
    # Rebuild the referencing tables together so independent copies can outlive them.
    if any(c["name"] == "invitation" and c["notnull"] for c in db.execute("PRAGMA table_info(peer_forks)")):
        tables = ("peer_forks", "peer_links", "peer_credits", "peer_decisions")
        rename = "".join(f"ALTER TABLE {t} RENAME TO old_{t};" for t in tables)
        copy = "".join(f"INSERT INTO {t} SELECT * FROM old_{t} ORDER BY rowid;" for t in tables)
        drop = "".join(f"DROP TABLE old_{t};" for t in reversed(tables))
        schema = "BEGIN IMMEDIATE;" + rename + schema + copy + drop + "COMMIT;"
    db.executescript(schema)


def uid():
    return uuid4().hex


def fail(message="Shared research not found.", status=404):
    raise HTTPException(status, message)


def get(db, query, params):
    row = db.execute(query, params).fetchone()
    if not row:
        fail()
    return dict(row)


def subset(row, keys):
    return {k: row[k] for k in keys.split() if k in row}


def quotation(p):
    # Never copy storage URLs, grants, surrounding text, document settings or audit records.
    source = subset(p["source"], "id document_id talk_id chunk_id source_revision text_sha256 start end reference "
                    "section_id passage_order edition author speaker conference date page_start page_end volume content_hash "
                    "compiler publisher publication_place publication_date delivery_date chapter verse_start verse_end "
                    "time_start time_end paragraph part discourse")
    if p["collection"] not in ("personal", "imported") and p["source"].get("title"):
        source["title"] = p["source"]["title"]
    return subset(p, "id title detail quote collection kind origin") | {"source": source, "url": ""}


def graph_for(graph, ids):
    # Only directly supported, directed claims. A traversal or a span in a
    # neighbouring chunk may reveal a different, unselected quotation.
    nodes = {n["id"]: subset(n, "id kind label type") for n in graph["nodes"] if n["kind"] == "entity"}
    edges, used = [], set()
    for e in graph["edges"]:
        ends = {e["source"], e["target"]}
        if not ends <= nodes.keys() or not e.get("evidence") or not set(e["evidence"]) <= ids.keys() or e.get("lead"):
            continue
        if any(s.get("text") and s["text"] not in ids.get(s["passage_id"], "") for s in e.get("spans", [])):
            continue
        used.update(ends)
        edges.append(subset(e, "id source target label predicate evidence") | {"paths": [], "spans": []})
    return {"nodes": [v for k, v in nodes.items() if k in used], "edges": edges}


def authors(db, key, version, owner):
    direct = db.execute("SELECT authors FROM peer_credits WHERE revision=?", (version,)).fetchone()
    if direct:
        return json.loads(direct[0])
    if key.startswith("branch:"):
        rows = db.execute("""WITH RECURSIVE chain(id) AS (VALUES(?) UNION ALL SELECT previous_id
                          FROM research_versions JOIN chain ON version_id=chain.id WHERE previous_id IS NOT NULL)
                          SELECT authors FROM chain JOIN peer_credits ON id=revision""", (version,))
    else:
        rows = db.execute("""WITH RECURSIVE chain(id) AS (VALUES(?) UNION ALL SELECT previous_id
                          FROM research_syntheses JOIN chain ON version_id=chain.id WHERE previous_id IS NOT NULL)
                          SELECT authors FROM chain JOIN peer_credits ON id=revision""", (version,))
    names = [name for row in rows for name in json.loads(row[0])]
    return list(dict.fromkeys(names + [owner]))


def export(db, sid, user, key, version=None, selection=None):
    """Return a positive projection. The caller must own sid, including for syntheses."""
    owner = user["username"]
    if key.startswith("branch:"):
        bid = key[7:] or None
        state = review.load(db, sid, bid, user, version)
        if state["status"] in ("running", "pending"):
            fail("Finish the branch before sharing.", 409)
        version = state["revision_id"]
        index = evidence_review.index(state)
        ids = state["included"]
        if bid and state.get("search", {}).get("mode") not in ("delve", "shared") and "evidence_changed" not in state:
            ids = [m["passage_id"] for m in state.get("search", {}).get("matches", [])]
        if selection is not None:
            if not selection or set(selection) - set(ids):
                fail("Choose passages from this saved selection.", 422)
            ids = [pid for pid in ids if pid in selection]
        passages = [quotation(index[pid]) for pid in ids if pid in index]
        visible = {p["id"]: p["quote"] for p in passages}
        answer = state.get("commentary") or {}
        paragraphs = [subset(p, "text citations finding assessment") for p in answer.get("paragraphs", [])
                      if p.get("citations") and set(p["citations"]) <= visible.keys()]
        result = {"kind": "branch", "status": state["status"], "question": state["question"], "passages": passages,
                  "paragraphs": paragraphs, "graph": graph_for(state["result"]["graph"], visible),
                  "model": answer.get("model") or state["model"], "created": answer.get("created_at") or state["created_at"]}
    elif key.startswith("synthesis:"):
        if selection is not None:
            fail("A synthesis requires its complete saved evidence.", 422)
        row = get(db, """SELECT * FROM research_syntheses WHERE session_id=? AND series_id=?
                         AND (? IS NULL OR version_id=?) AND status IN ('complete','partial') ORDER BY rowid DESC LIMIT 1""",
                  (sid, key[10:], version, version))
        version = row["version_id"]
        inputs, output = json.loads(row["inputs"]), json.loads(row["output"])
        # Use only the supporting quotations and final findings. Routes, pin
        # omissions, internal batch data and branch dependencies stay private.
        passages = [quotation(r["passage"]) | {"id": str(r["number"])} for r in inputs["evidence"]]
        paragraphs = [{"text": f["text"], "finding": f["kind"], "citations": list(map(str, f["citations"]))}
                      for f in output["findings"]]
        result = {"kind": "synthesis", "question": inputs["question"], "passages": passages, "paragraphs": paragraphs,
                  "model": inputs["model"], "created": row["created"], "status": row["status"],
                  "graph": {"nodes": [], "edges": []}}
    else:
        fail()
    return result | {"key": key, "version_id": version, "authors": authors(db, key, version, owner)}


def materialize(db, user, item):
    """Bind local source capabilities solely to the recipient's current grants."""
    passages = deepcopy(item["passages"])
    collections, documents = [], {}
    for p in passages:
        src = p["source"]
        collection = p["collection"]
        if collection == "personal":
            doc = src["document_id"]
            rows = document_access.readable(db, user["username"], doc)
            if not rows or rows[0]["sha256"] != src.get("source_revision"):
                p.update(access_revoked=True, quotation_only=True)
                continue
            row = rows[0]
            documents[doc] = {"title": p["title"], "revision": row["sha256"]}
            if row["grant_id"]:
                grant = {"grant_id": row["grant_id"], "owner": row["shared_by"], "granted_at": row["granted_at"]}
                documents[doc]["grant"] = grant
                src["acquisition"] = grant | {"recipient": user["username"], "acquired_at": audit.now()}
        elif collection == "imported" and user["role"] != "elevated":
            p.update(access_revoked=True, quotation_only=True)
        else:
            key = source_catalog.source_key(collection, src.get("document_id"))
            if key not in collections:
                collections.append(key)
    settings = {"model": item["model"], "effort": "low", "expand": False, "collections": collections,
                "graph_collections": [], "documents": documents}
    return passages, settings


def new_session(db, owner, author):
    sid, vid, now = uid(), uid(), audit.now()
    settings = {"collections": [], "graph_collections": [], "effort": "low",
                "expand": False, "model": commentary.default_model(), "fork_container": True}
    db.execute("INSERT INTO research_sessions VALUES(?,?,?)", (sid, owner["username"], now))
    db.execute("INSERT INTO research_revisions VALUES(?,?,1,?,?,?,'complete')",
               (vid, sid, "Fork of research by " + author + " · " + sid[:8], json.dumps(settings), settings["model"]))
    result = {"passages": [], "graph": {"nodes": [], "edges": []}, "graph_expanded": False}
    db.execute("INSERT INTO research_evidence VALUES(?,?,?,?)", (vid, now, owner["role"], json.dumps(result)))
    return sid


def new_branch(db, sid, user, item, settings, parent):
    parent_state = review.load(db, sid, parent, user)
    # Do not copy any local parent's evidence into an accepted selection.
    snapshot = {"session_id": sid, "created_at": audit.now(), "acquired_at": audit.now(), "access_role": user["role"],
                "settings": settings, "included": [], "result": {"passages": [], "graph": {"nodes": [], "edges": []}},
                "commentary": None, "commentary_ref": None, "run_record": None, "original_question": item["question"],
                "model": item["model"], "revision_id": parent_state["revision_id"]}
    snapshot_id, bid, vid = uid(), uid(), uid()
    db.execute("INSERT INTO research_snapshots VALUES(?,?,?)", (sid, snapshot_id, json.dumps(snapshot)))
    retrieval = delve_settings.resolve(snapshot, {}, delve_settings.Choices())
    db.execute("""INSERT INTO research_branches(session_id,branch_id,revision_id,parent_id,parent_revision_id,
               parent_question,snapshot_id,created_at,follow_up,question,start,context_window,status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'complete')""",
               (sid, bid, vid, parent, parent_state["revision_id"], parent_state["question"], snapshot_id,
                audit.now(), item["question"], item["question"], json.dumps({"title": item["question"]}),
                retrieval["effective"]["context_window"]))
    branches._save_settings(db, bid, vid, retrieval)
    return review.load(db, sid, bid, user)


def install(db, sid, user, packet, item, local=None, parent=None):
    passages, settings = materialize(db, user, item)
    vid, now = uid(), audit.now()
    credit = {"authors": item["authors"], "packet": packet["id"], "source_version": item["version_id"]}
    if item["kind"] == "synthesis":
        series = local[10:] if local else vid
        previous = export(db, sid, user, local)["version_id"] if local else None
        inputs = {"question": item["question"], "model": item["model"], "previous_id": previous,
                  "source_settings": settings,
                  "evidence": [{"number": int(p["id"]), "passage": p, "paths": []} for p in passages],
                  "pins": [], "selections": [], "conflicts": [], "unavailable": [], "accepted": {}, "credit": credit}
        output = {"pins": [], "batches": [], "findings": [{"kind": p["finding"], "text": p["text"],
                  "citations": list(map(int, p["citations"]))} for p in item["paragraphs"]]}
        db.execute("INSERT INTO research_syntheses VALUES(?,?,?,?,?,?,?,?)",
                   (vid, sid, series, previous, now, item["status"], json.dumps(inputs), json.dumps(output)))
        key = "synthesis:" + series
    else:
        old = review.load(db, sid, local[7:] or None, user) if local else new_branch(db, sid, user, item, settings, parent)
        state = deepcopy(old)
        ids = [p["id"] for p in passages]
        state.update(included=ids, manual={}, full_graph=item["graph"], settings=settings, model=item["model"],
                     result={"passages": passages, "graph": item["graph"], "graph_expanded": bool(item["graph"]["nodes"])},
                     status=item["status"], revision_id=vid, commentary=None, commentary_ref=None, run_record=None,
                     evidence_changed=False, credit=credit)
        if old.get("branch_id"):
            # Treat imported selections as saved research. Fresh Delve runs
            # start from a selected passage, never a withheld search path.
            state["retrieval"]["model"] = item["model"]
            state.update(search={"mode": "shared", "operations": [], "matches": [
                {"passage_id": pid, "routes": [{"route": "shared"}]} for pid in ids]})
            if ids:
                p = passages[0]
                state["start"] = {"passage_id": p["id"], "title": p["title"], "quote": p["quote"],
                                  "source": p["source"], "collection": p["collection"], "edge_id": None,
                                  "origin": p["origin"]}
        if item["paragraphs"]:
            state["commentary"] = {"paragraphs": item["paragraphs"], "evidence_ids": ids, "model": item["model"],
                                   "created_at": item["created"], "notice": "", "authors": item["authors"]}
            review.prepare_answer(state, state["commentary"])
            state["commentary_ref"] = state["commentary"]["answer_id"]
        if local:
            versions.append(db, old, state, "peer review", credit, vid=vid)
        else:
            versions.insert(db, state, None, "shared", now, credit, False)
        key = "branch:" + (old.get("branch_id") or "")
    db.execute("INSERT INTO peer_credits VALUES(?,?,?)", (vid, json.dumps(item["authors"]), packet["id"]))
    return key, vid
