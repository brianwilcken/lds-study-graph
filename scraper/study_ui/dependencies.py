"""Compare frozen parent inputs and trace recorded uses, independent of tree/graph edges."""
import json

from fastapi import HTTPException

from scraper.study_ui import audit, combined, evidence_review


def frozen(db, state):
    return json.loads(db.execute("SELECT payload FROM research_snapshots WHERE session_id=? AND snapshot_id=?",
                                 (state["session_id"], state["snapshot_id"])).fetchone()[0])


def selected(snapshot):
    ids = set(snapshot["included"])
    return {combined._identity(p): p for p in evidence_review.index(snapshot).values() if p["id"] in ids}


def baseline(db, state):
    if "inherited" in state:
        return state["inherited"]
    original = frozen(db, state)
    answer = original.get("commentary")
    return {"passages": selected(original), "revision_id": state["parent_revision_id"],
            "answer": (answer or {}).get("answer_id") or (audit.version(answer) if answer else None),
            "answer_version": state["parent_revision_id"]}


def changes(db, state, parent):
    before = baseline(db, state)
    after = selected(parent)
    local = {combined._identity(p): p["id"] for p in evidence_review.index(state).values()}
    discoveries = {m["passage_id"] for m in state.get("search", {}).get("matches", [])}
    rows = []
    for key in sorted(before["passages"].keys() ^ after.keys()):
        pid = local.get(key)
        p = after.get(key) or before["passages"][key]
        rows.append({"key": key, "passage_id": pid, "title": p["title"], "quote": p["quote"],
                     "inherited": key not in after, "proposed": key in after,
                     "local": pid in state["included"], "discovered": pid in discoveries,
                     "manual": state["manual"].get(pid)})
    answer = parent.get("commentary") or {}
    if before["answer"] != answer.get("answer_id"):
        rows.append({"key": "commentary", "inherited": before["answer_version"] if before["answer"] else None,
                     "proposed": parent["revision_id"] if answer else None,
                     "local": (state.get("commentary") or {}).get("answer_id")})
    return {"revision_id": parent["revision_id"], "inherited_revision": before["revision_id"], "items": rows}


def synchronize(db, state, parent, choices):
    proposal = changes(db, state, parent)
    if set(choices) != {r["key"] for r in proposal["items"]} or not choices:
        raise HTTPException(409, "Review each current parent change.")
    inherited, proposed = baseline(db, state), selected(parent)
    known = evidence_review.index(state)
    for row in proposal["items"]:
        key = row["key"]
        if not choices[key]:
            continue
        if key == "commentary":
            inherited.update(answer=(parent.get("commentary") or {}).get("answer_id"),
                             answer_version=parent["revision_id"])
            continue
        pid = row["passage_id"]
        if row["proposed"]:
            passage = inherited["passages"][key] = proposed[key]
            if not pid:
                pid = passage["id"] if passage["id"] not in known else key
                state["result"]["passages"].append(passage | {"id": pid})
            if pid not in state["included"] and state["manual"].get(pid) is not False:
                state["included"].append(pid)
            state.setdefault("accepted", {})[pid] = True
        else:
            del inherited["passages"][key]
            if pid in state["included"] and not row["discovered"] and not state["manual"].get(pid):
                state["included"].remove(pid)
            if pid:
                state.setdefault("accepted", {})[pid] = False
    if all(choices.values()):
        inherited["revision_id"] = parent["revision_id"]
    state["inherited"] = inherited
    evidence_review.graph(state)


def uses(state, key, pid):
    answer = state.get("commentary") or {}
    search = state.get("search", {})
    found = []
    if pid in answer.get("evidence_ids", []):
        paragraphs = [{"number": i, "other_support": [c for c in p["citations"] if c != pid]}
                      for i, p in enumerate(answer["paragraphs"], 1) if pid in p["citations"]]
        found.append({"kind": "cited" if paragraphs else "exposed", "paragraphs": paragraphs,
                      "revision_id": answer.get("revision_id", state["revision_id"]),
                      "operation_id": answer["operation_id"]})
    prior = answer.get("prior")
    while prior:
        for item in prior["dependencies"]:
            if item["key"] == key:
                found.append({"kind": "prior", "branch_id": prior["branch_id"], "revision_id": prior["revision_id"],
                              "operation_id": prior["operation_id"], "source_paragraphs": item["paragraphs"]})
        prior = prior.get("prior")
    if not pid:
        return found
    rev = search.get("revision_id", state["revision_id"])
    for batch in search.get("batches", []):
        if pid in batch["ids"] and batch["outcome"] == "complete":
            found.append({"kind": "ranked", "revision_id": rev,
                          "operation_id": batch.get("operation_id") or audit.version([rev, batch])})
    matches = search.get("matches", [])
    for i, op in enumerate(search.get("operations", [])):
        if op.get("via", search.get("query_seed", search.get("seed_id"))) == pid:
            discovered = [m["passage_id"] for m in matches if any(
                r["route"] == op["route"] and r.get("via", pid) == pid for r in m["routes"])]
            found.append({"kind": "semantic", "route": op["route"], "discoveries": discovered,
                          "revision_id": rev, "operation_id": op.get("operation_id") or audit.version([rev, i, op])})
    seed = search.get("query_seed", search.get("seed_id"))
    if pid in search.get("mapped", {}) or pid == seed and search.get("hops") and not search.get("graph_error"):
        discovered = [m["passage_id"] for m in matches if any(
            r["route"] == "graph" and (pid == seed or any(
                any(edge.startswith("mention-passage-" + pid + "-") for edge in path)
                for path in search["decisions"].get(r.get("edge_id"), {}).get("paths", [])))
            for r in m["routes"])]
        found.append({"kind": "expansion", "discoveries": discovered, "revision_id": rev,
                      "operation_id": next((h["operation_id"] for h in search["hops"] if h.get("operation_id")),
                                           audit.version([rev, "expand", pid]))})
    for m in matches:
        if m["passage_id"] == pid and any(r["route"] not in ("start", "support") for r in m["routes"]):
            found.append({"kind": "rediscovered", "routes": m["routes"], "revision_id": rev,
                          "operation_id": audit.version([rev, m])})
    return found


def local_changes(state):
    answer = state.get("commentary") or {}
    removed = set(answer.get("selection", [])) - set(state["included"])
    rows = []
    for pid, p in evidence_review.index(state).items():
        if pid in removed:
            for use in uses(state, combined._identity(p), pid):
                rows.append(use | {"title": p["title"], "passage_id": pid})
    return rows


def warnings(db, state, ancestor, parent):
    """Follow the actual frozen inputs of each ancestor along the path to this child."""
    rows = []
    local = {combined._identity(p): p["id"] for p in evidence_review.index(state).values()}
    proposals = changes(db, ancestor, parent)["items"]
    # Synchronizing changes the inherited set. It cannot change evidence
    # already used by an earlier operation or an explicitly supplied answer.
    if "inherited" in ancestor:
        original = dict(ancestor)
        original.pop("inherited")
        existing = {r["key"] for r in proposals}
        proposals.extend(r | {"accepted": True} for r in changes(db, original, parent)["items"]
                         if r["key"] not in existing)
    for change in proposals:
        key = change["key"]
        if key == "commentary":
            prior = (state.get("commentary") or {}).get("prior")
            while prior:
                if prior["branch_id"] == parent.get("branch_id") and prior["revision_id"] != parent["revision_id"]:
                    rows.append({"key": key, "kind": "prior", "revision_id": prior["revision_id"],
                                 "operation_id": prior["operation_id"], "branch_id": prior["branch_id"]})
                prior = prior.get("prior")
            continue
        pid = local.get(key)
        actual = uses(state, key, pid) if change["inherited"] else []
        if not actual and ancestor is state and not change.get("accepted"):
            actual = [{"kind": "inherited"}]
        for use in actual:
            rows.append({"title": change["title"], "key": key, "passage_id": pid, **use})
    return [r | {"changed_branch": parent.get("branch_id"), "changed_version": parent["revision_id"],
                 "from_revision": ancestor["parent_revision_id"]} for r in rows]
