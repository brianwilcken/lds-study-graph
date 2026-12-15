"""Exercise named invitations, merges and reviews through the authenticated HTTP boundary."""
import json

from scraper.study_ui import auth
from test_delve_graph import study, login, HEADERS
from test_evidence_review import edit, read
from test_synthesis import run, choices, calls, pin


def peer(study, path="", data=None, status=200):
    url = "/api/peer" + path
    response = study.client.get(url) if data is None else study.client.post(url, headers=HEADERS, json=data)
    assert response.status_code == status, response.text
    return response.json()


def pick(child):
    return {"key": "branch:" + child.get("branch_id", ""), "version_id": child["revision_id"]}


def send(study, *selections, **opts):
    data = {"session_id": study.base.split("/")[-1], "selections": selections, **opts}
    shown = peer(study, "/preview", data)
    result = peer(study, "/publish", data | {"fingerprint": shown["fingerprint"]})
    return result, shown["payload"]["items"]


def switch(study, name, base):
    login(study.client, name)
    study.base = base


def fork(study, version):
    sid = peer(study, "/fork", {"version_id": version})["session_id"]
    study.base = "/api/research/" + sid
    return study.get("/branches")["branches"]


def compare(study, vid):
    query = {"session_id": study.base.split("/")[-1], "version_id": vid}
    plan = peer(study, "/compare", query)
    return plan, query | {"fingerprint": plan["fingerprint"]}


def test_share_visibility_and_lineage(study, calls):
    base = study.base
    with auth.connection() as db:
        db.execute("INSERT INTO users VALUES ('other','normal',X'',X'')")
    child = study.create(passage_id="first", follow_up="Which texts?")
    study.action(child, "run")
    study.post("/notebook/note", {"target": {"branch_id": child["branch_id"], "revision_id": child["revision_id"], "kind": "branch"}, "text": "Hidden note"})
    root = {"revision_id": study.root}
    saved = run(study, choices(root))
    synthesis = {"key": "synthesis:" + saved["series_id"], "version_id": saved["version_id"]}
    a, items = send(study, pick(child), synthesis, recipient="admin")
    b, _ = send(study, pick(root), recipient="other")
    assert "parent" not in items[0] and "Hidden note" not in json.dumps(items)
    assert study.root not in json.dumps(items) and "operations" not in json.dumps(items)
    url = "/snapshot?version_id=" + a["version_id"]
    login(study.client, "other")
    peer(study, url, status=404)
    login(study.client, "admin")
    assert study.client.get(base + "/evidence").status_code == 404
    assert peer(study, url)["payload"]["items"] == items
    copied, = fork(study, a["version_id"])
    second = study.base
    assert not copied["parent_id"] and study.branch(copied)["credit"]["authors"] == ["reader"]
    assert len(study.get("/synthesis")) == 1
    study.get("/synthesis?version_id=" + study.get("/synthesis")[0]["version_id"])
    modified = edit(study, copied, "revise", model="gemma4:12b")
    c, items = send(study, pick(copied) | {"version_id": modified["revision_id"]}, recipient="other")
    assert items[0]["authors"] == ["reader", "admin"]
    login(study.client, "other")
    nested, = fork(study, c["version_id"])
    assert len(peer(study, "?session_id=" + study.base.split("/")[-1])["fork"]["lineage"]) == 2
    third = study.base
    switch(study, "reader", base)
    changed, _ = send(study, synthesis, invitation_id=a["invitation_id"])
    peer(study, "/revoke", {k: b[k] for k in ("version_id", "invitation_id")})
    switch(study, "other", third)
    peer(study, "/snapshot?version_id=" + b["version_id"], status=404)
    assert study.branch(nested)["credit"]["authors"] == ["reader", "admin"]
    switch(study, "admin", second)
    peer(study, url, status=404)
    assert len(peer(study, "/snapshot?version_id=" + changed["version_id"])["payload"]["items"]) == 1
    assert study.branch(copied)["revision_id"] == modified["revision_id"]
    switch(study, "reader", base)
    peer(study, "/revoke", {k: changed[k] for k in ("version_id", "invitation_id")})
    switch(study, "admin", second)
    assert not peer(study)["shares"]
    study.action(copied | modified, "prune")


def test_three_way_merge(study, calls):
    base = study.base
    root = {"revision_id": study.root}
    child = study.create(passage_id="first")
    study.action(child, "run")
    a, _ = send(study, pick(root), pick(child), recipient="admin")
    login(study.client, "admin")
    local, old = fork(study, a["version_id"])
    second = study.base
    pin(study, local)
    changed = edit(study, local, "revise", model="gemma4:12b")
    switch(study, "reader", base)
    study.action(child, "prune")
    new = study.create(passage_id="second")
    study.action(new, "run")
    edited = edit(study, root, "evidence", changes={"first": False})
    b, _ = send(study, pick(edited), pick(new), deletions=[pick(child)["key"]], invitation_id=a["invitation_id"])
    switch(study, "admin", second)
    plan, data = compare(study, b["version_id"])
    assert plan["rows"][0]["pinned"] and plan["rows"][0]["conflict"] and plan["rows"][2]["deleted"]
    actions = {pick(child)["key"]: "keep", "branch:": "keep", pick(new)["key"]: "take"}
    peer(study, "/apply", data | {"choices": {}}, 422)
    peer(study, "/apply", data | {"choices": actions})
    peer(study, "/apply", data | {"choices": actions}, 409)
    assert study.branch(local)["revision_id"] == changed["revision_id"]
    assert len(study.get("/branches")["branches"]) == 3 and study.get("/notebook")["pins"]
    switch(study, "reader", base)
    c, _ = send(study, pick(new), invitation_id=a["invitation_id"])
    switch(study, "admin", second)
    plan, data = compare(study, c["version_id"])
    assert plan["rows"] == []


def test_review_versions(study, calls):
    original = study.base
    root = edit(study, {"revision_id": study.root}, "revise", model="gemma4:12b")
    saved = run(study, choices(root))
    syn = {"key": "synthesis:" + saved["series_id"], "version_id": saved["version_id"]}
    a, _ = send(study, pick(root), syn, recipient="admin")
    login(study.client, "admin")
    local, = fork(study, a["version_id"])
    second = study.base
    saved = study.get("/synthesis")[0]
    syn = {"key": "synthesis:" + saved["series_id"], "version_id": saved["version_id"]}
    p, items = send(study, pick(local), syn, contribute=True)
    vid = p["version_id"]
    switch(study, "reader", original)
    plan, data = compare(study, vid)
    for kind, identifier in (("passage", "first"), ("paragraph", "1"), ("edge", "relationship-one"), ("claim", "1")):
        target = {"key": items[int(kind == "claim")]["key"], "kind": kind, "id": identifier}
        comment = peer(study, "/comment", {"version_id": vid, "target": target, "text": "Please clarify.",
                                           "request_revision": kind == "passage"})
    peer(study, "/apply", data | {"choices": {i["key"]: "take" for i in items}}, 409)
    switch(study, "admin", second)
    peer(study, "/comment", {"version_id": vid, "thread_id": comment["id"], "text": "Done."})
    revised, _ = send(study, pick(local) | {"passages": ["second"]}, syn, contribute=True, previous_id=vid)
    switch(study, "reader", original)
    assert len(peer(study, "/review?version_id=" + vid)["comments"]) == 5
    peer(study, "/apply", data | {"choices": {i["key"]: "take" for i in items}}, 409)
    plan, data = compare(study, revised["version_id"])
    assert len(plan["rows"][0]["incoming"]["passages"]) == 1
    act = {items[0]["key"]: "take", syn["key"]: "keep"}
    peer(study, "/apply", data | {"choices": act})
    peer(study, "/apply", data | {"choices": act}, 409)
    assert read(study)["included"] == ["second"]
    assert peer(study, "/review?version_id=" + revised["version_id"])["decisions"] == act
    switch(study, "admin", second)
    assert len(read(study, local)["included"]) == 2


def test_private_quotation_on_fork_needs_independent_grant(study):
    from scraper.study_ui import research, retrieval
    with auth.connection() as db:
        db.execute("""INSERT INTO library_documents(id,owner,name,kind,title,sha256,created_at)
                      VALUES('A','reader','text','file','Test','A','today')""")
    doc = study.first | {"document_id": "A", "collection": "personal", "url": "https://example.test/private"}
    original = research.begin("reader", "Why?", {"documents": {"A": {"revision": "A"}}, "collections": []})
    p = retrieval._passage("first", doc, "search", {"A": "First"})
    original.checkpoint(result={"passages": [p | {"cache": "PRIVATE"}], "graph": {"nodes": [], "edges": []}},
                        status="complete")
    source = study.base = "/api/research/" + original.session_id
    a, _ = send(study, {"key": "branch:", "version_id": original.revision_id}, recipient="admin")
    login(study.client, "admin")
    data = peer(study, "/snapshot?version_id=" + a["version_id"])
    assert all(t not in json.dumps(data) for t in ("example.test", "/api/library", "PRIVATE", "acquisition"))
    assert data["payload"]["items"][0]["passages"][0]["quote"] == doc["text"]
    child, = fork(study, a["version_id"])
    assert study.branch(child)["result"]["passages"][0]["access_revoked"]
    study.post("/branches", {"parent_id": child["branch_id"], "parent_revision_id": child["revision_id"],
                             "passage_id": "first"}, 404)
    with auth.connection() as db:
        db.execute("INSERT INTO document_grants VALUES ('grant','A','reader','admin','today',NULL)")
    active, = fork(study, a["version_id"])
    assert study.branch(active)["result"]["passages"][0]["source"]["acquisition"]["grant_id"] == "grant"
    copy = study.base
    switch(study, "reader", source)
    peer(study, "/revoke", {k: a[k] for k in ("version_id", "invitation_id")})
    switch(study, "admin", copy)
    study.create(active, passage_id="first")
    with auth.connection() as db:
        db.execute("UPDATE document_grants SET revoked_at='now'")
    study.post("/branches", {"parent_id": active["branch_id"], "parent_revision_id": active["revision_id"],
                             "passage_id": "first"}, 404)
    assert study.branch(active)["result"]["passages"][0]["quote"] == doc["text"]


def test_fixed_proposal_selection_and_decision_history(study, calls):
    from scraper.study_ui import research
    original = study.base
    root = {"revision_id": study.root}
    with auth.connection() as db:
        db.execute("INSERT INTO users VALUES ('other','normal',X'',X'')")
    send(study, pick(root), recipient="other")
    a, _ = send(study, pick(root), recipient="admin")
    login(study.client, "admin")
    local, = fork(study, a["version_id"])
    copy = study.base
    work = []
    for topic in ("A", "B", "Withheld C"):
        branch = study.create(local, passage_id="first", follow_up=topic)
        study.action(branch, "run")
        work.append(pick(branch))
    study.post("/notebook/note", {"target": {"branch_id": local["branch_id"], "revision_id": local["revision_id"],
                                              "kind": "branch"}, "text": "Unpublished private thoughts"})
    saved = run(study, choices(local))
    syn = {"key": "synthesis:" + saved["series_id"], "version_id": saved["version_id"]}
    p, _ = send(study, *work[:2], syn, contribute=True)
    url = "/review?version_id=" + p["version_id"]
    login(study.client, "other")
    peer(study, url, status=404)
    peer(study, "/comment", {"version_id": p["version_id"], "text": "More", "thread_id": "x"}, 404)
    switch(study, "reader", original)
    data = peer(study, url)
    assert len(data["items"]) == 3
    assert all(t not in json.dumps(data) for t in ("Withheld C", "private thoughts", work[2]["key"]))
    assert study.client.get(copy + "/branches").status_code == 404
    plan, apply = compare(study, p["version_id"])
    assert all(r["local"] is None for r in plan["rows"])
    actions = {work[0]["key"]: "take", work[1]["key"]: "keep", syn["key"]: "keep"}
    peer(study, "/apply", apply | {"choices": actions})
    research.initialize()
    accepted, = study.get("/branches")["branches"]
    assert study.branch(accepted)["credit"]["authors"] == ["admin"]
    assert len(study.get("/synthesis")) == 0
    history = peer(study, "?session_id=" + original.split("/")[-1])["history"]
    assert len(history) == 1 and len(history[0]["history"]["decisions"]) == 3
    switch(study, "admin", copy)
    assert len(study.get("/branches")["branches"]) == 4
    assert peer(study, url)["decisions"] == actions


def test_stale_comparison_and_explicit_subtree_removal(study, calls):
    original = study.base
    child = study.create(passage_id="first")
    study.action(child, "run")
    shared, _ = send(study, pick(child), recipient="admin")
    login(study.client, "admin")
    local, = fork(study, shared["version_id"])
    copy = study.base
    switch(study, "reader", original)
    study.action(child, "prune")
    removed, _ = send(study, invitation_id=shared["invitation_id"], deletions=[pick(child)["key"]])
    switch(study, "admin", copy)
    _, earlier = compare(study, removed["version_id"])
    nested = study.create(local, passage_id="first")
    decisions = {"choices": {pick(child)["key"]: "take"}}
    peer(study, "/apply", earlier | decisions, 409)
    plan, current = compare(study, removed["version_id"])
    assert plan["rows"][0]["descendants"] == [nested["branch_id"]]
    peer(study, "/apply", current | decisions)
    assert len(study.get("/branches")["recycle_bin"]) == 2
    study.action(local, "restore")
    assert len(study.get("/branches")["branches"]) == 2


def test_competing_commentary_prior_version_and_repeat_update(study, calls, monkeypatch):
    from scraper.study_ui import commentary
    original = study.base
    root = edit(study, {"revision_id": study.root}, "revise", model="gemma4:12b")
    a, _ = send(study, pick(root), recipient="admin")
    login(study.client, "admin")
    local, = fork(study, a["version_id"])
    copy = study.base
    wording = "My local interpretation."

    async def receive(url, payload, consume, cancelled, received):
        received()
        consume(json.dumps({"paragraphs": [{"text": wording, "citations": [1]}]}))
        return {"done_reason": "stop"}

    monkeypatch.setattr(commentary, "_receive", receive)
    local_revision = edit(study, local, "revise", model="gemma4:12b")
    switch(study, "reader", original)
    wording = "An upstream interpretation."
    incoming = edit(study, root, "revise", model="gemma4:12b")
    update, _ = send(study, pick(incoming), invitation_id=a["invitation_id"])
    switch(study, "admin", copy)
    plan, data = compare(study, update["version_id"])
    row, = plan["rows"]
    assert row["commentary_conflict"]
    assert row["base"]["paragraphs"][0]["text"] == "This is a direct source statement."
    assert row["local"]["paragraphs"][0]["text"] == "My local interpretation."
    assert row["incoming"]["paragraphs"][0]["text"] == wording
    peer(study, "/apply", data | {"choices": {"branch:": "take"}})
    assert study.branch(local)["commentary"]["paragraphs"][0]["text"] == wording
    old = peer(study, "/item?session_id=" + copy.split("/")[-1] + "&key=" + pick(local)["key"]
               + "&version_id=" + local_revision["revision_id"])
    assert old["paragraphs"][0]["text"] == "My local interpretation."
    switch(study, "reader", original)
    assert read(study)["revision_id"] == incoming["revision_id"]
    again, _ = send(study, pick(incoming), invitation_id=a["invitation_id"])
    switch(study, "admin", copy)
    assert compare(study, again["version_id"])[0]["rows"] == []


def test_preview_bound_to_recipient_and_exact_selection(study):
    root = {"key": "branch:", "version_id": study.root}
    sid = study.base.split("/")[-1]
    with auth.connection() as db:
        db.execute("INSERT INTO users VALUES ('other','normal',X'',X'')")
    draft = {"selections": [root | {"passages": ["first"]}], "session_id": sid, "recipient": "admin"}
    shown = peer(study, "/preview", draft)
    serialized = json.dumps(shown)
    assert "Teach with faith." not in serialized and "relationship-two" not in serialized
    assert "relationship-one" in serialized
    draft["fingerprint"] = shown["fingerprint"]
    peer(study, "/publish", draft | {"recipient": "other"}, 409)
    peer(study, "/publish", draft | {"selections": [root]}, 409)
    assert not peer(study, "?session_id=" + sid)["invitations"]
    issued = peer(study, "/publish", draft)
    login(study.client, "admin")
    peer(study, "/item?session_id=" + sid + "&key=branch:&version_id=" + study.root, status=404)
    peer(study, "/revoke", {k: issued[k] for k in ("invitation_id", "version_id")}, 404)
    peer(study, "/publish", draft, 404)
    assert study.client.get(study.base + "/graph").status_code == 404
    assert study.client.get(study.base + "/notebook").status_code == 404
    local, = fork(study, issued["version_id"])
    assert study.branch(local)["result"]["graph"]["edges"]
    assert all(not edge["paths"] for edge in study.branch(local)["result"]["graph"]["edges"])
    assert {p["quote"] for p in study.get("/graph")["passages"]} == {"Teach with patience."}
