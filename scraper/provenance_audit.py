"""Read-only audit and repeatable, metadata-only maintenance of shared collections."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import fcntl
import json
from pathlib import Path

from scraper import corpus_queue, index_qdrant, source_history as history
from scraper.backfill_sections import Stores, _index_url
from scraper.study_ui import audit, retrieval

DATA = corpus_queue.ROOT / "data"
REPORTS = "historical-conference-reports"
CONFERENCE = "general-conference"
DISCOURSES = "journal-of-discourses"


def differences(stages):
    """Report the first loss along each route. Neo4j and Qdrant are parallel publications."""
    original, missing = stages["corpus"], {}
    for target in ("graph", "index"):
        if stages[target] is None:
            missing[target] = "awaiting publication"
            continue
        lost = set()
        for stage in (target, target + " retrieval", target + " display"):
            for k, v in original.items():
                if k not in lost and v not in (None, "") and stages[stage].get(k) != v:
                    missing.setdefault(stage, []).append(k)
                    lost.add(k)
    return missing


def audit_sample(stores, point, payload):
    talk = payload["collection"] == CONFERENCE
    if talk:
        rows = stores.graph._read("""MATCH (t:ConferenceTalk {id:$id}) WHERE $chunk IN t.passage_ids
            RETURN t{.*,talk_id:t.id,chunk_id:$chunk} AS p""", id=payload["talk_id"], chunk=payload["chunk_id"])
    else:
        rows = stores.graph._read("""MATCH (d:CorpusDocument)-[:HAS_CHUNK]->(c:CorpusChunk {id:$chunk})
            WHERE d.collection=$collection AND d.id=$id RETURN properties(d) AS doc, c{.*,chunk_id:c.id} AS p""",
                                  chunk=point, id=payload["document_id"], collection=payload["collection"])
    fields = ("chunk_id", "document_id", "talk_id", "page_start", "page_end", "date", "start", "end", *history.FIELDS)
    stages = {"corpus": {k: payload.get(k) for k in fields}}
    graph = None
    if rows:
        graph = rows[0]["p"]
        if talk:
            # Talk chunks are offsets in the full body, not independent graph nodes.
            graph.update(kind="conference_talk", collection=CONFERENCE, text=payload["text"])
            for k in ("start", "end"):
                stages["corpus"].pop(k)
        else:
            doc = rows[0]["doc"]
            graph.update({k: doc.get(k) for k in (*history.FIELDS, "date", "title", "author")})
    index = stores.points_by_id(iter([point])).get(point)
    for name, row in (("graph", graph), ("index", index)):
        stages[name] = row
        if row:
            row.update(history.metadata({"date": row.get("date"), "conference": row.get("conference")}))
            source = retrieval._passage("sample", row, "graph" if name == "graph" else "search")["source"]
            stages[name + " retrieval"] = source
            stages[name + " display"] = dict(history.citation(source))
    return {"point": point, "first_loss": differences(stages),
            "index_text_and_offsets": bool(index and all(index.get(k) == payload.get(k) for k in ("start","end","text"))),
            "graph_text": None if talk else bool(graph and graph["text"] == payload["text"])}


def graph_counts(graph):
    queries = [
        """MATCH (t:ConferenceTalk)
           RETURN 'general-conference' AS collection, count(t) AS documents, count(t.conference) AS dated,
           min(t.conference) AS earliest,max(t.conference) AS latest,
           count(CASE WHEN coalesce(trim(t.author),'')='' THEN 1 END) AS missing_author,
           count(CASE WHEN coalesce(trim(t.session),'')='' THEN 1 END) AS missing_session,
           count(CASE WHEN coalesce(trim(t.url),'')='' THEN 1 END) AS missing_url""",
        """MATCH (d:CorpusDocument) WHERE d.collection <> 'personal'
           RETURN d.collection AS collection,count(d) AS documents,count(d.date) AS dated,
              count(d.scan_sha1) AS scans,count(d.conference) AS months,count(d.transcription_revision) AS transcriptions""",
        """MATCH (e:ConferenceEvidence) OPTIONAL MATCH (e)-[:FROM_CONFERENCE_TALK]->(t:ConferenceTalk)
           RETURN 'general-conference' AS collection,count(e) AS evidence,count(t) AS linked,
           count(CASE WHEN e.start>=0 AND e.end=e.start+size(e.text) THEN 1 END) AS offsets""",
        """MATCH (e:CorpusEvidence) OPTIONAL MATCH (e)-[:FROM_CORPUS_CHUNK]->(c:CorpusChunk)<-[:HAS_CHUNK]-(d:CorpusDocument)
           WITH e,c,d WHERE d IS NULL OR d.collection <> 'personal'
           RETURN coalesce(d.collection,'unlinked') AS collection,count(e) AS evidence,count(d) AS linked,
           count(CASE WHEN e.start>=0 AND e.end=e.start+size(e.text)
           AND substring(c.text,e.start,e.end-e.start)=e.text THEN 1 END) AS offsets"""]
    result = defaultdict(dict)
    for q in queries:
        for row in graph._read(q):
            key = row.pop("collection")
            result[key].update(row)
    return result


def conference_offsets(graph):
    # Check the actual source characters, including Unicode and paragraph breaks.
    from scraper.knowledge_graph import _digest

    bodies = {}
    for talk in json.loads((DATA / "all-talks.json").read_text()):
        source = {k: talk.get(k, "") for k in ("title", "author", "conference", "session", "url")}
        if body := talk.get("body"):
            bodies[_digest([source, body])] = body
    exact = 0
    keys = list(bodies)
    for i in range(0, len(keys), 250):
        rows = graph._read("""UNWIND $ids AS id MATCH (t:ConferenceTalk {id:id})<-[:FROM_CONFERENCE_TALK]-(e:ConferenceEvidence)
            RETURN t.id AS id,e.start AS start,e.end AS end,e.text AS text""", ids=keys[i:i + 250])
        exact += sum(bodies[row["id"]][row["start"]:row["end"]] == row["text"] for row in rows)
    return exact


def report(stores):
    result = graph_counts(stores.graph)
    result[CONFERENCE]["exact_body_offsets"] = conference_offsets(stores.graph)
    candidates, seen = {}, set()
    for point, p in index_qdrant._conference_passages(DATA / "all-talks.json"):
        if p["passage_order"] == 1:
            candidates[p["talk_id"]] = history.candidate(p)
        if "sample" not in result[CONFERENCE]:
            result[CONFERENCE]["sample"] = audit_sample(stores, point, p)
    result[CONFERENCE]["corpus_documents"] = len(candidates)
    root = DATA / "retrieval"
    counts = Counter()
    headers = {}
    for path in [root / "corpus.json", root / "historical-conference-reports.json",
                 *sorted((root / "intake/jobs").glob("*/corpus.json"))]:
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        docs = {d["id"]: d for d in data["documents"] if d["collection"] != "personal" and d["id"] not in seen}
        seen.update(docs)
        for d in docs.values():
            group = result[d["collection"]]
            group["corpus_documents"] = group.get("corpus_documents", 0) + 1
        for row in data["chunks"]:
            doc = docs.get(row["document_id"])
            if not doc:
                continue
            key = row["collection"]
            group = result[key]
            group["passages"] = group.get("passages", 0) + 1
            if row.get("page_start"):
                group["page_linked"] = group.get("page_linked", 0) + 1
            opening = key == DISCOURSES and row.get("part") == 1
            if not opening and "sample" in group:
                continue
            p = row | {"chunk_id": row["id"], "title": doc["title"]} | history.metadata(doc)
            if opening:
                counts["entries"] += 1
                counts["speaker"] += bool(row.get("speaker"))
                counts["date_in_opening"] += bool(history.DATE.search(row["text"][:300]))
                c = history.candidate(p)
                counts["delivery_candidates"] += bool(c["date"])
                key_id = f'{row["document_id"]}:{row["discourse"]}'
                headers[row["id"]] = key_id, row["text"]
                candidates[key_id] = c
            if "sample" not in group:
                group["sample"] = audit_sample(stores, row["id"], p)
    for chunk, p in stores.points_by_id(iter(headers)).items():
        key, text = headers[chunk]
        if p["text"] == text and p["collection"] == DISCOURSES and p["chunk_id"] == chunk:
            candidates[key]["source_revision"] = p.get("source_revision")
    result[DISCOURSES].update(counts)
    for group in result.values():
        group["pending_documents"] = max(0, group.get("corpus_documents", 0) - group.get("documents", 0))
    return dict(result), candidates


def editions(stores, apply):
    """Restore edition fields on published passages including section splits, without changing vectors."""
    rows = stores.graph._read("""MATCH (d:CorpusDocument)-[:HAS_CHUNK]->(c:CorpusChunk)
        WHERE d.collection IN $collections AND d.source_revision = c.source_revision
        AND NOT coalesce(c.section_archived,false)
        RETURN d.id AS document_id, d.collection AS collection, c.id AS chunk_id, c.text AS text,
               d.source_revision AS source_revision, d.edition AS edition, d.compiler AS compiler""",
        collections=["mormon-doctrine-1966", "teachings-of-the-prophet-joseph-smith"])
    changes = {}
    pending = 0
    for i in range(0, len(rows), 400):
        batch = rows[i:i + 400]
        points = stores.points_by_id(r["chunk_id"] for r in batch)
        for row in batch:
            key = row["chunk_id"]
            point = points.get(key)
            if not point:
                pending += 1
                continue
            fields = {k: row.pop(k) for k in ("compiler", "edition")}
            if any(point.get(k) != v for k, v in row.items()):
                raise ValueError(f"Unverified point {key}")
            if patch := missing(point, history.metadata(fields)):
                point.pop("content_hash", None)
                changes[key] = patch | {"content_hash": index_qdrant.payload_digest(point | patch)}
    if apply:
        publish(stores, changes)
    return {"checked": len(rows), "pending": pending, "index_points": len(changes)}


def publish(stores, changes):
    ids = list(changes)
    for i in range(0, len(ids), 256):
        stores.publish_fields({key: changes[key] for key in ids[i:i+256]})


def reports(stores, apply):
    """Restrict changes to identified public scans, preserving graph relationships and vectors."""
    path = DATA / "retrieval/historical-conference-reports.json"
    data = json.loads(path.read_text())
    docs = {d["id"]: d for d in data["documents"]}
    published = {r["id"]: r for r in stores.graph._read("""MATCH (d:CorpusDocument {collection:$collection})
        RETURN d.id AS id,d.source_revision AS revision,properties(d) AS fields""", collection=REPORTS)}
    graph, totals = [], Counter()
    for key, d in docs.items():
        if d["collection"] != REPORTS or published.get(key, {}).get("revision") != d["scan_sha1"]:
            raise ValueError(f"Unverified scan {key}")
        fields = missing(published[key]["fields"], history.metadata(d))
        if fields:
            graph.append({"id": key, "revision": d["scan_sha1"], "fields": fields})
    totals["graph_documents"] = len(graph)
    changes = {}
    for offset in range(0, len(data["chunks"]), 400):
        batch = data["chunks"][offset:offset+400]
        points = stores.points_by_id(c["id"] for c in batch)
        for c in batch:
            p = points.get(c["id"])
            if not p:
                totals["pending_points"] += 1
                continue
            doc = docs[c["document_id"]]
            if (p.get("source_revision") != doc["scan_sha1"] or p["collection"] != REPORTS or p["chunk_id"] != c["id"]
                    or p["text"] != c["text"] or p["document_id"] != doc["id"]):
                raise ValueError(f"Unverified point {c['id']}")
            if fields := missing(p, history.metadata(doc)):
                p.pop("content_hash", None)
                changes[c["id"]] = fields | {"content_hash": index_qdrant.payload_digest(p | fields)}
    totals["index_points"] = len(changes)
    if apply and graph:
        response = stores.session.post(stores.graph.url, auth=stores.graph.auth, timeout=60,
            json={"statement": """UNWIND $rows AS row MATCH (d:CorpusDocument {collection:$collection,id:row.id,
                 source_revision:row.revision}) SET d += row.fields RETURN count(d)""",
                  "parameters": {"rows": graph, "collection": REPORTS}})
        response.raise_for_status()
        if response.json().get("data", {}).get("values") != [[len(graph)]]:
            raise RuntimeError("Recheck graph publication")
    if apply:
        publish(stores, changes)
    return dict(totals)


def missing(record, fields):
    if any(k in record and record[k] != value for k, value in fields.items()):
        raise ValueError("Conflicting metadata requires review")
    return {k: v for k, v in fields.items() if k not in record}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--editions", action="store_true")
    task.add_argument("--reports", action="store_true")
    task.add_argument("--promote", help="Approved staged candidate digest")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply and not (args.reports or args.editions):
        parser.error("--apply is only for --reports or --editions")
    with ExitStack() as stack:
        if args.apply:
            for path in corpus_queue.PIPELINE_LOCKS.values():
                fcntl.flock(stack.enter_context(path.open("a")), fcntl.LOCK_EX | fcntl.LOCK_NB)
        stores = Stores(stack.enter_context(index_qdrant._session()), _index_url())
        if args.editions:
            print(json.dumps(editions(stores, args.apply)))
            return
        if args.reports:
            print(json.dumps(reports(stores, args.apply)))
            return
        coverage, rows = report(stores)
        digest = audit.version(rows)
        directory = DATA / "provenance"
        directory.mkdir(exist_ok=True)
        stage = directory / f"{digest}.json"
        stage.write_text(json.dumps(rows, ensure_ascii=False, sort_keys=True))
        if args.promote:
            if digest != args.promote:
                raise ValueError("Staged candidates changed")
            previous = history.candidates()
            if any(key not in rows or any(value[k] != rows[key][k] for k in ("chunk_id", "span_sha256"))
                   for key, value in previous.items()):
                raise ValueError("Existing evidence links would change. Review the staged records.")
            tmp = directory / "active.tmp"
            tmp.write_text(digest)
            tmp.replace(directory / "active")
        print(json.dumps({"collections": coverage, "candidate_version": digest, "candidates": len(rows)}, indent=2))


if __name__ == "__main__":
    main()
