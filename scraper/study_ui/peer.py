"""Named invitations and immutable proposals. The owner APIs remain owner-only."""
import json
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from scraper.study_ui import audit, auth, branches, combined, peer_store as store
from scraper.study_ui.peer_store import fail, get, uid

router = APIRouter(prefix="/api/peer")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Pick(Input):
    key: str
    version_id: str
    passages: list[str] | None = None


class Selection(Input):
    session_id: str
    selections: list[Pick]
    recipient: str | None = None
    invitation_id: str | None = None
    contribute: StrictBool = False
    previous_id: str | None = None
    deletions: list[str] = Field(default_factory=list)


class Publish(Selection):
    fingerprint: str


class Version(Input):
    version_id: str


class Revoke(Version):
    invitation_id: str


def invitation(db, identifier):
    return get(db, """SELECT i.*,s.owner FROM peer_invites i JOIN research_sessions s ON s.session_id=i.source
                      WHERE i.id=?""", (identifier,))


def packet(db, vid):
    row = get(db, "SELECT * FROM peer_packets WHERE id=?", (vid,))
    return row | {"payload": json.loads(row["payload"])}


def active_share(db, vid, username):
    row = packet(db, vid)
    inv = invitation(db, row["invitation"])
    if row["proposal"] or inv["revoked"] or inv["current"] != vid or username not in (inv["reader"], inv["owner"]):
        fail()
    return row, inv


def proposal(db, vid, username):
    row = packet(db, vid)
    inv = invitation(db, row["invitation"])
    if not row["proposal"] or username not in (inv["reader"], inv["owner"]):
        fail()
    return row, inv


def last_submission(db, pid):
    return get(db, "SELECT id FROM peer_packets WHERE proposal=? ORDER BY rowid DESC LIMIT 1", (pid,))["id"]


def fork_info(db, sid):
    row = db.execute("SELECT * FROM peer_forks WHERE session_id=?", (sid,)).fetchone()
    if row:
        return dict(row) | {"lineage": json.loads(row["lineage"])}


def deletable(db, inv, tree):
    # A later omission is not a withdrawal of a branch from a fork.
    known = {}
    for row in db.execute("SELECT payload FROM peer_packets WHERE invitation=? AND proposal IS NULL ORDER BY rowid",
                          (inv["id"],)):
        payload = json.loads(row[0])
        for item in payload["items"]:
            if item["kind"] == "branch":
                known[item["key"]] = item["question"]
        for key in payload["deletions"]:
            known.pop(key, None)
    for b in [tree["root"], *tree["branches"]]:
        known.pop("branch:" + b.get("branch_id", ""), None)
    return known


@router.get("")
def dashboard(request: Request, session_id: str | None = None):
    name = request.state.user["username"]
    with auth.connection() as db:
        db.execute("BEGIN")
        info = {}
        if session_id:
            tree = branches.tree(db, session_id, name)
            invites = []
            for row in db.execute("SELECT * FROM peer_invites WHERE source=? ORDER BY rowid DESC", (session_id,)):
                invites.append(dict(row) | {"deletable": {} if row["revoked"] else deletable(db, row, tree)})
            info["invitations"] = invites
            fork = fork_info(db, session_id)
            if fork:
                inv = invitation(db, fork["invitation"]) if fork["invitation"] else None
                fork["incoming"] = inv["current"] if inv and not inv["revoked"] else None
                info["fork"] = fork
            info["history"] = [dict(r) | {"history": json.loads(r["history"])} for r in db.execute(
                "SELECT * FROM peer_decisions WHERE session_id=? ORDER BY rowid DESC", (session_id,))]
        else:
            info["shares"] = [dict(r) for r in db.execute("""SELECT p.id,p.author,p.created,
                json_array_length(p.payload,'$.items') AS count FROM peer_invites i JOIN peer_packets p ON p.id=i.current
                WHERE i.reader=? AND i.revoked IS NULL ORDER BY p.rowid DESC""", (name,))]
        info["proposals"] = []
        for row in db.execute("""SELECT p.id,p.proposal,p.author,p.created,p.source AS fork,i.source AS original,s.owner,
                d.id AS decided, EXISTS(SELECT 1 FROM peer_comments WHERE packet=p.id AND revision=1) AS requested
                FROM peer_packets p JOIN peer_invites i ON p.invitation=i.id JOIN research_sessions s ON i.source=s.session_id
                LEFT JOIN peer_decisions d ON d.packet=p.id AND d.session_id=i.source
                WHERE p.proposal IS NOT NULL AND (i.reader=? OR s.owner=?) ORDER BY p.rowid DESC""", (name, name)):
            target = row["original"] if row["owner"] == name else row["fork"]
            if session_id and session_id != target:
                continue
            if any(p["proposal"] == row["proposal"] for p in info["proposals"]):
                continue
            info["proposals"].append(store.subset(dict(row), "id proposal author created owner requested decided")
                                     | {"reviewer": row["owner"] == name, "session_id": target})
        return info


@router.get("/item")
def inspect(request: Request, session_id: str, key: str, version_id: str):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN")
        branches.tree(db, session_id, user["username"])
        return store.export(db, session_id, user, key, version_id)


def prepare(db, user, data):
    sid, name = data.session_id, user["username"]
    tree = branches.tree(db, sid, name)
    fork = fork_info(db, sid)
    lineage = fork["lineage"] if fork else []
    inv, previous, baseline, pid = None, None, None, None
    if data.contribute:
        if not fork or data.recipient or data.invitation_id or data.deletions:
            fail("Contributions require an independent fork.", 422)
        inv = invitation(db, fork["invitation"])
        if inv["revoked"] or inv["reader"] != name:
            fail()
        recipient = inv["owner"]
        baseline = fork["latest"]
        if data.previous_id:
            old, _ = proposal(db, data.previous_id, name)
            pid = old["proposal"]
            if old["source"] != sid or old["id"] != last_submission(db, pid) or decided(db, old["id"]):
                fail("Only the latest undecided submission can be revised.", 409)
            previous, baseline = old["id"], old["baseline"]
    else:
        if data.previous_id:
            fail("Choose an invitation for an update.", 422)
        if data.invitation_id:
            inv = invitation(db, data.invitation_id)
            if inv["source"] != sid or inv["owner"] != name or inv["revoked"] or not inv["reader"]:
                fail()
            recipient, previous = inv["reader"], inv["current"]
            if data.recipient and recipient != data.recipient:
                fail()
        else:
            recipient = (data.recipient or "").strip().lower()
            if not recipient or recipient == name or not db.execute("SELECT 1 FROM users WHERE username=?", (recipient,)).fetchone():
                fail("Choose another registered researcher by username.", 422)
            if db.execute("SELECT 1 FROM peer_invites WHERE source=? AND reader=? AND revoked IS NULL",
                          (sid, recipient)).fetchone():
                fail("Update this reader’s existing invitation.", 409)
        if data.deletions and (not inv or set(data.deletions) - deletable(db, inv, tree).keys()):
            fail("Only previously disclosed, removed branches may be marked deleted.", 409)
    if not data.selections and not data.deletions:
        fail("Select work to share.", 422)
    if len({s.key for s in data.selections}) != len(data.selections):
        fail("Select one version per item.", 422)
    items = {}
    for pick in data.selections:
        item = store.export(db, sid, user, pick.key, pick.version_id, pick.passages)
        if not item["passages"] and not item["paragraphs"]:
            fail("This selection has no saved evidence.", 422)
        if data.contribute and name not in item["authors"]:
            item["authors"].append(name)
        items[pick.key] = item
    # Establish parentage only inside this selection. Omitted ancestors,
    # source version chains and siblings never become navigable.
    for b in tree["branches"]:
        key, parent = "branch:" + b["branch_id"], "branch:" + (b["parent_id"] or "")
        if key in items and parent in items:
            items[key]["parent"] = parent
    payload = {"items": list(items.values()), "deletions": list(dict.fromkeys(data.deletions)),
               "lineage": lineage}
    if data.contribute:
        refs = {}
        for link in db.execute("SELECT * FROM peer_links WHERE fork=?", (sid,)):
            if link["local"] in items:
                refs[link["local"]] = {"key": link["upstream"], "baseline": link["baseline"]}
        payload["references"] = refs
    return {"source": sid, "author": name, "recipient": recipient, "invitation": inv["id"] if inv else None,
            "baseline": baseline, "previous": previous, "proposal": pid, "payload": payload}


@router.post("/preview")
def preview(data: Selection, request: Request):
    with auth.connection() as db:
        db.execute("BEGIN")
        draft = prepare(db, request.state.user, data)
        return {"author": draft["author"], "recipient": draft["recipient"], "baseline": draft["baseline"],
                "payload": store.subset(draft["payload"], "items deletions lineage"), "fingerprint": audit.version(draft)}


@router.post("/publish")
def publish(data: Publish, request: Request):
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        draft = prepare(db, request.state.user, data)
        if data.fingerprint != audit.version(draft):
            fail("The selection changed. Preview this recipient’s version again.", 409)
        vid, inv = uid(), draft["invitation"] or uid()
        pid = (draft["proposal"] or uid()) if data.contribute else None
        if not draft["invitation"]:
            db.execute("INSERT INTO peer_invites VALUES(?,?,?,?,NULL)", (inv, data.session_id, draft["recipient"], vid))
        elif not pid:
            db.execute("UPDATE peer_invites SET current=? WHERE id=?", (vid, inv))
        db.execute("INSERT INTO peer_packets VALUES(?,?,?,?,?,?,?,?,?)",
                   (vid, inv, data.session_id, draft["author"], audit.now(), pid, draft["previous"],
                    draft["baseline"], json.dumps(draft["payload"])))
        return {"version_id": vid, "invitation_id": inv, "proposal_id": pid}


@router.post("/revoke")
def revoke(data: Revoke, request: Request):
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        inv = invitation(db, data.invitation_id)
        if inv["owner"] != request.state.user["username"] or inv["revoked"] or inv["current"] != data.version_id:
            fail()
        db.execute("UPDATE peer_invites SET revoked=? WHERE id=?", (audit.now(), inv["id"]))
        return {"revoked": True}


@router.get("/snapshot")
def snapshot(version_id: str, request: Request):
    with auth.connection() as db:
        db.execute("BEGIN")
        row, inv = active_share(db, version_id, request.state.user["username"])
        return store.subset(row, "id author source created payload") | {"can_fork": inv["reader"] == request.state.user["username"]}


def ordered(items):
    pending = {i["key"]: i for i in items}
    while pending:
        key = next(k for k, i in pending.items() if i.get("parent") not in pending)
        yield pending.pop(key)


@router.post("/fork")
def fork(data: Version, request: Request, include_items: bool = False):
    user = request.state.user
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row, inv = active_share(db, data.version_id, user["username"])
        if inv["reader"] != user["username"] or not row["payload"]["items"]:
            fail()
        sid = store.new_session(db, user, row["author"])
        lineage = row["payload"]["lineage"] + [store.subset(row, "author source id created")]
        db.execute("INSERT INTO peer_forks VALUES(?,?,?,?,?)",
                   (sid, inv["id"], row["id"], row["id"], json.dumps(lineage)))
        local = {}
        for item in ordered(row["payload"]["items"]):
            parent = local.get(item.get("parent"), "")[7:] or None
            key, _ = store.install(db, sid, user, row, item, parent=parent)
            local[item["key"]] = key
            db.execute("INSERT INTO peer_links VALUES(?,?,?,?)", (sid, item["key"], key, row["id"]))
        return {"session_id": sid, "items": local} if include_items else {"session_id": sid}


class Target(Input):
    key: str
    kind: Literal["passage", "claim", "edge", "paragraph"]
    id: str


class Comment(Version):
    target: Target | None = None
    thread_id: str | None = None
    text: str = Field(max_length=10000)
    request_revision: StrictBool = False


def decided(db, vid):
    return db.execute("SELECT history FROM peer_decisions WHERE packet=?", (vid,)).fetchone()


def requested(db, vid):
    return bool(db.execute("SELECT 1 FROM peer_comments WHERE packet=? AND revision=1", (vid,)).fetchone())


def by_key(row):
    return {i["key"]: i for i in row["payload"]["items"]}


def check_target(row, target):
    item = by_key(row).get(target.key)
    if not item:
        fail()
    if target.kind == "passage":
        ids = [p["id"] for p in item["passages"]]
    elif target.kind == "edge":
        ids = [e["id"] for e in item["graph"]["edges"]]
    elif target.kind == ("claim" if item["kind"] == "synthesis" else "paragraph"):
        ids = [str(n) for n in range(1, len(item["paragraphs"]) + 1)]
    else:
        fail()
    if target.id not in ids:
        fail()


@router.post("/comment")
def comment(data: Comment, request: Request):
    name = request.state.user["username"]
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row, inv = proposal(db, data.version_id, name)
        vid, cid = row["id"], uid()
        if not data.text.strip() or bool(data.thread_id) == bool(data.target):
            fail("Choose a target or reply to a thread and enter a comment.", 422)
        if data.request_revision and (inv["owner"] != name or decided(db, vid)
                                      or last_submission(db, row["proposal"]) != vid):
            fail("Only the reviewer can request changes to the current submission.", 409)
        if data.target:
            check_target(row, data.target)
            target = json.dumps(data.target.model_dump())
        else:
            target = get(db, "SELECT target FROM peer_comments WHERE packet=? AND id=? AND thread=id",
                         (vid, data.thread_id))["target"]
        db.execute("INSERT INTO peer_comments VALUES(?,?,?,?,?,?,?,?)",
                   (cid, vid, data.thread_id or cid, name, audit.now(), target, data.text.strip(), data.request_revision))
        return {"id": cid}


@router.get("/review")
def review_version(request: Request, version_id: str):
    name = request.state.user["username"]
    with auth.connection() as db:
        db.execute("BEGIN")
        row, inv = proposal(db, version_id, name)
        versions = [dict(r) for r in db.execute("SELECT id,created FROM peer_packets WHERE proposal=? ORDER BY rowid DESC",
                                               (row["proposal"],))]
        comments = [dict(r) | {"target": json.loads(r["target"])} for r in db.execute(
            "SELECT * FROM peer_comments WHERE packet=? ORDER BY rowid", (version_id,))]
        # Never return the reviewer's local identifiers, changes or private comparisons to a submitter.
        decision = decided(db, version_id)
        actions = {d["key"]: d["action"] for d in json.loads(decision[0])["decisions"]} if decision else None
        reviewer = inv["owner"] == name
        return store.subset(row, "id author created proposal previous baseline") | {
            "items": row["payload"]["items"], "versions": versions, "comments": comments, "reviewer": reviewer,
            "session_id": inv["source"] if reviewer else row["source"], "decisions": actions,
            "requested": requested(db, version_id), "active": not inv["revoked"], "owner": inv["owner"]}


class Comparison(Version):
    session_id: str


class Resolution(Comparison):
    fingerprint: str
    choices: dict[str, Literal["take", "keep", "copy"]]


def content(item):
    return store.subset(item, "question passages paragraphs graph model status") if item else None


def comparison(db, user, data):
    sid, name, vid = data.session_id, user["username"], data.version_id
    tree = branches.tree(db, sid, name)
    row = packet(db, vid)
    if row["proposal"]:
        row, inv = proposal(db, vid, name)
        if inv["owner"] != name or inv["source"] != sid:
            fail()
        if last_submission(db, row["proposal"]) != vid or decided(db, vid):
            fail("Open the latest undecided proposal.", 409)
        fork_id, baseline = row["source"], row["baseline"]
    else:
        row, inv = active_share(db, vid, name)
        fork = fork_info(db, sid)
        if not fork or fork["invitation"] != inv["id"] or inv["reader"] != name:
            fail()
        if fork["latest"] == vid:
            fail("This version has already been reviewed.", 409)
        fork_id, baseline = sid, fork["latest"]
    links = {r["upstream"]: r for r in db.execute("SELECT * FROM peer_links WHERE fork=?", (fork_id,))}
    active = {"branch:" + b.get("branch_id", "") for b in [tree["root"], *tree["branches"]]}
    pins = {p["identity"]: p["pin_id"] for p in db.execute(
        "SELECT identity,pin_id FROM research_pins WHERE session_id=?", (sid,))}
    incoming, bases, rows = by_key(row), {}, []
    for key in [*incoming, *row["payload"]["deletions"]]:
        item = incoming.get(key)
        if row["proposal"]:
            ref = row["payload"]["references"].get(key, {})
            upstream = ref.get("key")
            base_id = ref.get("baseline") or baseline
            local_key = upstream
        else:
            link = links.get(key)
            upstream = key
            base_id = link["baseline"] if link and link["baseline"] else baseline
            local_key = link["local"] if link else None
        if base_id not in bases:
            bases[base_id] = by_key(packet(db, base_id))
        base = bases[base_id].get(upstream)
        if not row["proposal"] and content(base) == content(item) and (item or not local_key):
            continue
        local = None
        if local_key and (local_key in active or local_key.startswith("synthesis:")):
            local = store.export(db, sid, user, local_key)
        removed = {}
        retained = {combined._identity(p) for p in item["passages"]} if item else set()
        for source in (base, local):
            for p in source["passages"] if source else []:
                identity = combined._identity(p)
                if identity in pins and identity not in retained:
                    removed[pins[identity]] = p
        descendants = []
        if not item and local:
            for b in tree["branches"]:
                if b["parent_id"] == local_key[7:] or b["parent_id"] in descendants:
                    descendants.append(b["branch_id"])
        rows.append({"key": key, "base": base, "base_id": base_id, "local": local, "local_key": local_key,
                     "incoming": item, "deleted": not item, "pinned": list(removed.values()), "descendants": descendants,
                     "affected": [store.subset(b, "branch_id revision_id question") for b in tree["branches"]
                                  if b["branch_id"] in descendants],
                     "conflict": content(local) != content(base) and content(local) != content(item),
                     "commentary_conflict": bool(base and item and local and
                         len({audit.version(i["paragraphs"]) for i in (base, local, item)}) == 3)})
    result = {"rows": rows, "session_id": sid, "version_id": vid, "author": row["author"], "baseline": baseline,
              "proposal": row["proposal"], "requested": bool(row["proposal"] and requested(db, vid))}
    return row, result | {"fingerprint": audit.version(result)}


@router.post("/compare")
def compare(data: Comparison, request: Request):
    with auth.connection() as db:
        db.execute("BEGIN")
        return comparison(db, request.state.user, data)[1]


@router.post("/apply")
def apply(data: Resolution, request: Request):
    user, sid, vid = request.state.user, data.session_id, data.version_id
    with auth.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        packet_row, plan = comparison(db, user, data)
        if plan["requested"] or data.fingerprint != plan["fingerprint"]:
            fail("The comparison changed or a revision is required. Reopen the review.", 409)
        rows = {r["key"]: r for r in plan["rows"]}
        if rows.keys() != data.choices.keys():
            fail("Choose a resolution for every change.", 422)
        contributing = bool(plan["proposal"])
        mapping = {}
        for link in db.execute("SELECT * FROM peer_links WHERE fork=?", (packet_row["source"] if contributing else sid,)):
            a, b = link["upstream"], link["local"]
            mapping[b if contributing else a] = a if contributing else b
        decisions = []
        keys = [i["key"] for i in ordered(packet_row["payload"]["items"]) if i["key"] in rows]
        # Prune children first. Never allow accepting a deletion to silently
        # override an explicit choice to retain one of its children.
        deletions = sorted((r for r in rows.values() if r["deleted"]), key=lambda r: len(r["descendants"]))
        for key in keys + [r["key"] for r in deletions]:
            r, action = rows[key], data.choices[key]
            item, local = r["incoming"], r["local"]
            before = local and local["version_id"]
            target, after = r["local_key"], before
            if action == "copy" and (not item or not local):
                fail("Only an existing item can be preserved alongside a copy.", 422)
            if action != "keep":
                if item:
                    parent = mapping.get(item.get("parent"))
                    if parent and not db.execute("""SELECT 1 FROM research_branches
                            WHERE session_id=? AND branch_id=? AND pruned_by IS NULL""", (sid, parent[7:])).fetchone():
                        parent = None
                    target, after = store.install(db, sid, user, packet_row, item,
                                                  local["key"] if local and action == "take" else None,
                                                  parent[7:] if parent else None)
                    mapping[key] = target
                    if contributing and target != r["local_key"]:
                        db.execute("""INSERT INTO peer_links VALUES(?,?,?,NULL)
                                   ON CONFLICT(fork,local) DO UPDATE SET upstream=excluded.upstream,baseline=NULL""",
                                   (packet_row["source"], target, key))
                    elif not contributing:
                        db.execute("""INSERT INTO peer_links VALUES(?,?,?,?)
                                   ON CONFLICT(fork,upstream) DO UPDATE SET local=excluded.local,baseline=excluded.baseline""",
                                   (sid, key, target, vid))
                elif local:
                    if any(other["local_key"] and other["local_key"][7:] in r["descendants"]
                           and data.choices[other["key"]] == "keep" for other in rows.values()):
                        fail("Keep the parent to preserve a descendant you chose to keep.", 409)
                    branches.move(db, sid, target[7:], user["username"], before, restore=False)
                    after = None
            decisions.append({"key": key, "action": action, "local_key": r["local_key"], "result_key": target,
                              "before": before, "after": after, "baseline": r["base_id"],
                              "incoming": item and item["version_id"], "authors": item and item["authors"]})
        if not contributing:
            db.execute("UPDATE peer_forks SET latest=? WHERE session_id=?", (vid, sid))
        identifier = uid()
        history = {"baseline": plan["baseline"], "author": plan["author"], "proposal": plan["proposal"],
                   "decisions": decisions}
        db.execute("INSERT INTO peer_decisions VALUES(?,?,?,?,?,?)",
                   (identifier, sid, vid, user["username"], audit.now(), json.dumps(history)))
        return {"id": identifier, "history": history}
