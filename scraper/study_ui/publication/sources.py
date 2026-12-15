"""Read only the owner's authorized, saved selections. Never re-fetch a document for publication."""
import json
from fastapi import HTTPException

from scraper.study_ui import branches, corrections, evidence_review, notebook, peer_store, review, synthesis
from scraper.study_ui.peer_store import subset


def require(condition, message):
    if not condition:
        raise HTTPException(409, message)


def scope(db, sid, user):
    tree = branches.tree(db, sid, user["username"])
    active = {b.get("branch_id", "") for b in [tree["root"], *tree["branches"]]}
    if db.execute("SELECT 1 FROM peer_forks WHERE session_id=?", (sid,)).fetchone():
        active.discard("")
    return tree, active


def classify(kind, paragraph):
    finding = paragraph.get("finding")
    if finding in ("unresolved", "unresolved question"):
        return "questions"
    if finding in ("alternative reading", "potential conflict", "interpretation", "difference"):
        return "interpretations"
    return "findings" if kind == "synthesis" else "commentary"


def load(db, sid, user, selection, tree, active):
    key, version = selection.key, selection.version_id
    warnings, stats, paragraphs = [], [], []
    graph = {"nodes": [], "edges": []}
    decisions, note_inputs = {}, []
    authors = peer_store.authors(db, key, version, user["username"])
    if key.startswith("branch:"):
        branch = key[7:]
        require(branch in active, "Choose an active branch or restore it before publishing.")
        state = review.load(db, sid, branch or None, user, version)
        require(state["status"] not in ("pending", "running"), "Choose a finished version.")
        kind = "branch" if branch else "answer"
        question = state["question"]
        index = evidence_review.index(state)
        ids = state["included"]
        if branch and state.get("search", {}).get("mode") not in ("delve", "shared") and "evidence_changed" not in state:
            ids = list(notebook.routes(state))
        if set(ids) - index.keys():
            warnings.append("Some included excerpts are missing from this version.")
        passages = {k: index[k] for k in ids if k in index}
        answer = state.get("commentary") or {}
        paragraphs = answer.get("paragraphs", [])
        if answer.get("researcher_notes"):
            note_inputs = [n["version_id"] for n in answer["researcher_notes"]]
            warnings.append("Private notes informed the generated text. Check it for personal details before distribution.")
        if state.get("evidence_changed"):
            warnings.append("The evidence changed after commentary was generated. Check its dependencies.")
        if answer.get("prior"):
            warnings.append("A previous interpretation informed this commentary.")
        graph = state["result"]["graph"]
        model = answer.get("model")
        search = state.get("search") or {}
        acquired = search.get("retrieved_at") or search.get("ended_at") or state.get("acquired_at") or state["created_at"]
        candidates = evidence_review.candidates(state)[0]
        for pid, p in passages.items():
            decision = subset(candidates.get(pid, {}), "decision score hop")
            decisions[pid] = decision | {"origin": p.get("origin"), "manual": state["manual"].get(pid)}
        created = answer.get("created_at") or acquired
        effort = state.get("retrieval", {}).get("preset") or state["settings"].get("effort")
        method = ("A Delve branch" if branch else "An Ask search") + (f" used {effort} effort." if effort else " was reviewed.")
        for record in ((state.get("run_record") or {}), search):
            for op in record.get("operations", []):
                stats.append(subset(op, "kind model started_at ended_at outcome"))
        for event in answer.get("events", []):
            if event.get("action") in ("dispatch", "received", "complete"):
                stats.append(subset(event, "action model time"))
    elif key.startswith("synthesis:"):
        row = peer_store.get(db, """SELECT * FROM research_syntheses WHERE session_id=? AND series_id=?
              AND version_id=? AND status IN ('complete','partial')""", (sid, key[10:], version))
        inputs, output = json.loads(row["inputs"]), json.loads(row["output"])
        kind, acquired, created = "synthesis", row["created"], row["created"]
        question, model = inputs["question"], inputs["model"]
        passages = {str(e["number"]): e["passage"] | {"id": str(e["number"])} for e in inputs["evidence"]}
        for entry in inputs["evidence"]:
            pid = str(entry["number"])
            decisions[pid] = {"pinned": bool(entry.get("pin_id")), "discovery_paths": len(entry["paths"])}
            passages[pid]["accessed"] = min((path["discovered_at"] for path in entry["paths"]
                                             if path.get("discovered_at")), default=None)
        paragraphs = [{"text": f["text"], "finding": f["kind"], "citations": list(map(str, f["citations"]))}
                      for f in output["findings"]]
        stats = [subset(b, "batch stage status input_tokens output_tokens") for b in output.get("batches", [])]
        method = "Selected evidence was synthesized across the saved research paths."
        if row["status"] == "partial":
            warnings.append("This synthesis is incomplete.")
        if synthesis.changes(db, sid, user, tree, inputs):
            warnings.append("A dependency of the saved synthesis changed. Review its original citations.")
        for s in inputs["selections"]:
            authors.extend(peer_store.authors(db, "branch:" + (s["branch_id"] or ""), s["revision_id"], user["username"]))
    else:
        row = peer_store.get(db, "SELECT * FROM assessments WHERE session_id=? AND id=?", (sid, version))
        require(key == "assessment:" + version and (row["branch"] in active or row["branch"].startswith("synthesis:")),
                "Choose an assessment of active research.")
        payload = json.loads(row["payload"])
        kind, acquired, created = "assessment", row["created"], row["created"]
        question, model = payload["question"], payload.get("model")
        method = "Historical provenance review · " + payload["mode"] + " · Registry " + row["registry"]
        if payload.get("as_of"):
            method += " · Through " + payload["as_of"]
        authors = peer_store.authors(db, row["branch"] if row["branch"].startswith("synthesis:") else
                                    "branch:" + row["branch"], row["revision"], user["username"])
        passages = {}
        for r in payload["records"]:
            if not r["eligible"]:
                continue
            pid = str(r["number"])
            src = subset(r, "chunk_id start end edition compiler publication date")
            decisions[pid] = {"determination": r["authority"], "registry": row["registry"]}
            src.update(title=r["title"], reference=r["title"], url=r.get("locator"),
                       source_revision=r.get("revision"), text_sha256=r.get("sha256"),
                       speaker=payload["registry"]["people"].get(r.get("person"), [None])[0])
            passages[pid] = dict(id=pid, title=r["title"], collection=r["collection"], source=src, quote=r["text"])
        for f in payload["findings"] + (payload.get("analysis") or {}).get("findings", []):
            paragraphs.append(dict(text=f["text"], finding=f.get("kind", "interpretation"),
                                   citations=list(map(str, f["citations"]))))
        warnings += [c["warning"] for c in payload["checks"] if c.get("warning")]
    # Quotation rights survive loss of access. Graph expansion, source links and publisher lookups do not.
    for p in passages.values():
        p["available"] = not p.get("quotation_only") and notebook.available(p, user)
    permitted = {pid: p["quote"] for pid, p in passages.items() if p["available"]}
    visible = peer_store.graph_for(graph, permitted)
    return dict(key=key, version_id=version, kind=kind, question=question, authors=list(dict.fromkeys(authors)),
                passages=passages, graph=visible, paragraphs=paragraphs, model=model, created=created,
                acquired=acquired, method=method, stats=stats, warnings=warnings,
                decisions=decisions, note_inputs=note_inputs)


def options(item):
    return dict(passages=[dict(id=k, title=p["title"], available=p["available"], quote=p["quote"])
                          for k, p in item["passages"].items()],
                graph=item["graph"], question=item["question"], authors=item["authors"],
                sections=sorted({classify(item["kind"], p) for p in item["paragraphs"]}),
                model=item["model"], warnings=item["warnings"])


def correction_ids(db, passages, user):
    selected = {"result": {"passages": list(passages.values())}}
    return {notice["passage_id"] for notice, _ in corrections.notices(db, selected, user)}
