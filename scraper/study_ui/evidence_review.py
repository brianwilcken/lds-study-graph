"""Read ranking records without confusing an empty selection with a negative judgment."""
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from scraper.study_ui import audit, document_access, locations, retrieval


def index(state):
    return {p["id"]: p for p in state["result"]["passages"]}


def candidates(state):
    search = state.get("search", {})
    rows = {}
    for p in index(state).values():
        rows[p["id"]] = {"routes": [{"route": p["origin"]}], "decision": "inherited" if search else "retained"}
    for match in search.get("matches", []):
        rows.setdefault(match["passage_id"], {}).update(routes=match["routes"])
    for pid, item in search.get("decisions", {}).items():
        if item["kind"] == "passage":
            row = rows.setdefault(pid, {"routes": [{"route": "start"}]})
            row.update(item)
            if "score" in item or item["decision"] in ("omitted", "rejected"):
                row["model"] = search.get("model")
    skipped = []
    if not search:
        for op in (state.get("run_record") or {}).get("operations", []):
            skipped.extend(op.get("skipped", []))
            unsent = {"outcome": "skipped", "candidates": op.get("unranked", [])}
            for batch in [*op.get("batches", []), unsent]:
                for item in batch.get("candidates", []):
                    for ref in item["evidence"]:
                        pid = ref["passage_id"]
                        row = rows.setdefault(pid, {"routes": [], "reference": ref})
                        decision = item.get("decision") or batch["outcome"]
                        if decision == "retained" and ref["number"] not in item.get("selected", []):
                            decision = "omitted"
                        route = {"route": "graph", "hop": op.get("hop"), "edge_id": item["edge_id"],
                                 "relationship": item["relationship"], "decision": decision}
                        if batch["outcome"] == "complete":
                            route.update(model=batch.get("model"), score=item.get("score"), reason=item.get("reason"))
                        row["routes"].append(route)
                        if (not row.get("reference") or not row.get("decision")
                                or row["decision"] != "retained" and batch["outcome"] == "complete"):
                            row["reference"] = ref
                            row.update({k: v for k, v in route.items() if k in ("decision", "model", "score", "reason")})
    return rows, skipped


def acquire(state, user, ref):
    """Resolve compact references only on explicit inspection, never on a batch edit."""
    chunk, collection = ref.get("chunk_id"), ref.get("collection")
    if not chunk or not ref.get("source_revision") or not ref.get("text_sha256"):
        raise locations._unavailable()
    source = dict(ref)
    document = source.get("document_id")
    titles = {}
    if collection == "personal":
        if not document:
            raise locations._unavailable()
        access = document_access.Access.from_settings(user["username"], state["settings"])
        if grant := access.grants.get(document):
            source.setdefault("acquisition", grant | {"recipient": user["username"], "acquired_at": audit.now(),
                                                     "revision_id": state["revision_id"]})
        elif document not in access.owned:
            raise locations._unavailable()
        titles[document] = ref.get("locator") or "Personal document"
    locations._authorize(user, collection, source)
    talk = collection == "general-conference"
    row = locations._point(str(uuid5(NAMESPACE_URL, f"general-conference:{chunk}")) if talk else chunk)
    base = row.get("start") if talk else 0
    start, end = source.get("start", base), source.get("end")
    if type(base) is not int or type(start) is not int:
        raise locations._unavailable()
    text = row.get("text", "")
    end = base + len(text) if end is None else end
    if type(end) is not int or not base <= start < end <= base + len(text):
        raise locations._unavailable()
    quote = text[start - base:end - base]
    if (sha256(quote.encode()).hexdigest() != ref["text_sha256"] or
            any(row.get(k) != source[k] for k in ("collection", "chunk_id", "source_revision", "document_id",
                                                  "talk_id", "section_id", "passage_order") if k in source)):
        raise locations._unavailable()
    passage = retrieval._passage(ref["passage_id"], row | {"text": quote, "start": start, "end": end},
                                 "graph", titles)
    if "acquisition" in source:
        passage["source"]["acquisition"] = source["acquisition"]
    locations._authorize(user, collection, source)
    return passage


def graph(state):
    """Project support from the unfiltered graph so re-inclusion is reversible."""
    selected, known = set(state["included"]), index(state)
    original = state["full_graph"]
    nodes = {n["id"]: n for n in original["nodes"]}
    edges = {edge["id"]: edge.copy() for edge in original["edges"]}
    search = state.get("search", {})
    relations = list(search.get("decisions", {}).values()) if search else [
        item for op in (state.get("run_record") or {}).get("operations", [])
        for batch in [*op.get("batches", []), {"candidates": op.get("unranked", [])}]
        for item in batch.get("candidates", [])]
    for item in relations:
        if not item.get("endpoints"):
            continue
        key = item.get("edge_id") or item["id"]
        ids = [r["passage_id"] if isinstance(r, dict) else r for r in item["evidence"]]
        added = [pid for pid in ids if pid in selected and state["manual"].get(pid)]
        if not added:
            continue
        endpoints = []
        for entity in item["endpoints"]:
            nid = "entity-" + entity["id"]
            nodes[nid] = {"id": nid, "label": entity["name"], "kind": "entity", "type": entity.get("type")}
            endpoints.append(nid)
        predicate = item["relationship"][1]
        edge = edges.setdefault(key, {"id": key, "source": endpoints[0], "target": endpoints[1],
                                      "label": predicate.replace("_", " "), "predicate": predicate,
                                      "paths": item.get("paths", []), "evidence": [], "spans": []})
        for pid in added:
            if pid not in edge["evidence"]:
                edge["evidence"] = edge["evidence"] + [pid]
                edge["spans"] = edge.get("spans", []) + [{"passage_id": pid, "text": known[pid]["quote"],
                                                         "source": known[pid]["source"]}]
    active, used = [], set()
    for edge in edges.values():
        evidence = [pid for pid in edge["evidence"] if pid in selected]
        if edge["evidence"] and not evidence:
            continue
        used.update((edge["source"], edge["target"]))
        active.append(edge | {"evidence": evidence,
                              "spans": [s for s in edge.get("spans", []) if s["passage_id"] in evidence]})
    state["result"]["graph"] = {"edges": active, "nodes": [n for k, n in nodes.items() if k in used]}


def priority_ids(record, passages):
    """Only selected evidence can become a discussion requirement."""
    direct = {m["passage_id"] for m in record.get("matches", [])
              if any(route["route"] == "reference" for route in m["routes"])}
    scores = record.get("decisions", {})
    return [p["id"] for p in passages if p["id"] in direct
            or (not record and p.get("explicit_reference"))
            or scores.get(p["id"], {}).get("score") == 5]


def checklist(answer, ids):
    result = []
    for pid in ids:
        links = []
        for number, paragraph in enumerate(answer["paragraphs"], 1):
            if pid not in paragraph["citations"]:
                continue
            treatment = paragraph.get("treatments", {}).get(pid) or paragraph.get("assessment")
            if treatment:
                links.append({"paragraph": number, "treatment": treatment})
        result.append({"passage_id": pid, "links": links, "status": "Discussed" if links else "Unaddressed"})
    return result
