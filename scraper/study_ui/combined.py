"""Read-only projection of discoveries in the active research tree."""

from scraper.study_ui import audit, branches


def _identity(passage):
    # Local citation IDs can change between branches. A source revision,
    # location and quoted text together identify the passage across runs.
    source = passage["source"]
    start = source.get("start", 0)
    return "passage-" + audit.version([
        passage["collection"], source.get("document_id"), source.get("talk_id"),
        source.get("source_revision") or source.get("content_hash") or source.get("edition"),
        source.get("chunk_id", passage["id"]),
        start, source.get("end", start + len(passage["quote"])), audit.version(passage["quote"]),
    ])


def build(db, session_id, owner, root):
    nodes, edges, passages = {}, {}, {}

    def contribute(summary, result, graph, routes):
        def origin(item_id):
            return {"branch_id": summary.get("branch_id"), "revision_id": summary["revision_id"],
                    "item_id": item_id}

        ids = {}
        for p in result["passages"]:
            pid = p["id"]
            if pid not in routes:
                continue
            key = ids[pid] = _identity(p)
            item = passages.setdefault(key, {
                "id": key, "label": p["title"], "revision": p["source"].get("source_revision"),
                "quote": p["quote"], "contributors": [],
            })
            item["contributors"].append(origin(pid) | {"routes": routes[pid]})

        node_ids = {}
        for n in graph["nodes"]:
            key = ids.get(n.get("passage_id"), n["id"])
            node_ids[n["id"]] = key
            node = nodes.setdefault(key, {"id": key, "kind": n["kind"], "label": n["label"], "contributors": []})
            node["contributors"].append(origin(n["id"]))

        for edge in graph["edges"]:
            source, target = node_ids[edge["source"]], node_ids[edge["target"]]
            key = "edge-" + audit.version([source, edge["label"], target])
            merged = edges.setdefault(key, {"id": key, "source": source, "target": target, "label": edge["label"],
                                            "evidence": [], "contributors": []})
            evidence = [ids[pid] for pid in edge["evidence"] if pid in ids]
            merged["evidence"].extend(pid for pid in evidence if pid not in merged["evidence"])
            merged["contributors"].append(origin(edge["id"]) | {
                "evidence": evidence, "paths": edge.get("paths", []), "lead": edge.get("lead", False),
            })

    tree = branches.tree(db, session_id, owner)
    result = root["result"]
    contribute(tree["root"], result, result["graph"],
               {p["id"]: [{"route": p["origin"]}] for p in result["passages"] if "included" not in root or p["id"] in root["included"]})
    for entry in tree["branches"]:
        if entry["status"] == "pending":
            continue
        snapshot, branch = branches.load(db, session_id, entry["branch_id"], owner)
        search = branch.get("search")
        if not search:
            continue
        # Inherited snapshots are for replay. Count only this branch's own
        # results so a saved copy never manufactures another discovery path.
        routes = {m["passage_id"]: m["routes"] for m in search["matches"]}
        if search.get("seed_id"):
            routes[search["seed_id"]] = [{"route": "start"}]
        if "evidence_changed" in snapshot:
            routes = {pid: path for pid, path in routes.items() if pid in snapshot["included"]}
            for pid, chosen in snapshot.get("manual", {}).items():
                if chosen:
                    routes.setdefault(pid, [{"route": "manual"}])
        result = snapshot["result"]
        graph = result["graph"] if search.get("mode") in ("delve", "shared") else {"nodes": [], "edges": []}
        contribute(entry, result, graph, routes)
    return {"nodes": list(nodes.values()), "edges": list(edges.values()), "passages": list(passages.values())}
