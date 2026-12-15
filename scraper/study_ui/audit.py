"""Compact, per-revision record of Ask operations. Never retain raw model prompts."""

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from hashlib import sha256
import json
from uuid import uuid4


# Scope instrumentation to one lookup or producer. Async tasks and to_thread
# inherit this context. Only the run's serial checkpoint writer mutates its record.
_sink = ContextVar("ask_audit_sink", default=None)


@contextmanager
def capture(send):
    token = _sink.set(send)
    try:
        yield
    finally:
        _sink.reset(token)


def now():
    return datetime.now(timezone.utc).isoformat()


def report(action, **fields):
    if send := _sink.get():
        send({"type": "audit", "action": action, "time": now(), **fields})


def version(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(encoded.encode()).hexdigest()


def reference(passage):
    source = passage.get("source", {})
    return {"passage_id": passage["id"], "collection": passage.get("collection"),
            "locator": (source.get("reference") or passage.get("title") or "")[:100],
            **{key: source[key] for key in ("id", "document_id", "chunk_id", "talk_id", "start", "end",
                                           "source_revision", "section_id", "passage_order",
                                           "text_sha256", "acquisition") if key in source}}


def unranked(row, passages):
    """Keep enough information to inspect a capped candidate without storing new text."""
    refs = [reference(p) for p in passages if p["source"].get("chunk_id") and p["source"].get("source_revision")]
    if not refs:
        return {}
    return {"candidate": {"edge_id": "relationship-" + row["relationship_id"],
                          "endpoints": [row["source"], row["target"]],
                          "relationship": [row["source"]["name"], row["predicate"], row["target"]["name"]],
                          "evidence": refs}}


def operation(kind, at, inputs, settings):
    return {"operation_id": uuid4().hex, "kind": kind, "started_at": at, "ended_at": None,
            "input_version": inputs, "output_version": None, "settings": settings,
            "model": None, "outcome": "running"}


def begin(revision_id, question, settings, started):
    query = version({"question": question, "settings": settings})
    sources = {"collections": settings.get("collections", [])}
    if documents := settings.get("documents"):
        sources["document_ids"] = list(documents)
    search = operation("search", started, query, sources)
    return {"revision_id": revision_id, "started_at": started, "ended_at": None,
            "operations": [search]}


def close_batches(op, outcome, at):
    for batch in op.get("batches", []):
        if batch["outcome"] in ("queued", "running"):
            batch.update(outcome=outcome, ended_at=at)
        for attempt in batch["attempts"]:
            if attempt["outcome"] == "running":
                attempt.update(outcome=outcome, ended_at=at)


def finish(record, status, at):
    record["ended_at"] = at
    for op in record["operations"]:
        if op["outcome"] == "running":
            op.update(outcome=status, ended_at=at)
        for attempt in op.get("attempts", []):
            if attempt.get("outcome") == "running":
                attempt.update(outcome=status, ended_at=at)
        close_batches(op, status, at)


def needs_checkpoint(event):
    # Commit a successful batch with the projected graph in the immediately
    # following batch checkpoint. A crash must not separate scores from evidence.
    return not (event["action"] == "batch_end" and event["outcome"] == "complete")


def observe(record, event):
    """Consume ordered operational events before publishing their progress."""
    operations = record["operations"]
    op = operations[-1]
    action, at = event["action"], event["time"]
    if action == "search_settings":
        op["settings"].update(event["settings"])
    elif action == "hop_start":
        op = operation("graph", at, op["output_version"], event["settings"])
        op.update(hop=event["hop"], batches=[], skipped=[], seed_ids=event["seed_ids"])
        operations.append(op)
    elif action == "skipped":
        for skipped in event["items"]:
            entry = skipped.copy()
            if candidate := entry.pop("candidate", None):
                op.setdefault("unranked", []).append(candidate | {"decision": entry["decision"]})
            op["skipped"].append(entry)
    elif action == "plan":
        op["known_ids"] = event["known_ids"]
        for number, item in enumerate(event["batches"], 1):
            batch = operation("ranking", at, item["input_version"], event["settings"])
            batch.update(number=number, candidates=item["candidates"], attempts=[], outcome="queued")
            op["batches"].append(batch)
    elif action == "budget":
        op["settings"]["ranking_seconds"] = event["seconds"]
    elif action == "dispatch":
        op["model"] = event["model"]
        batch = op["batches"][event["index"]]
        batch.update(model=event["model"], outcome="running")
        batch["attempts"].append({"started_at": at, "worker": event["worker"], "outcome": "running"})
    elif action == "batch_end":
        batch = op["batches"][event["index"]]
        batch["attempts"][-1].update(ended_at=at, outcome=event["outcome"])
        if event["outcome"] == "failed":
            batch["outcome"] = "queued"  # eligible for another host
        else:
            batch.update(outcome=event["outcome"], ended_at=at)
        if event["outcome"] == "complete":
            picks = event["picks"]
            batch["output_version"] = version(picks)
            for item in batch["candidates"]:
                chosen = [(score, ids) for score, key, ids in picks if key == item["number"]]
                if chosen:
                    item["score"] = max(score for score, _ in chosen)
                    item["selected"] = sorted({i for _, ids in chosen for i in ids})
                else:
                    item["decision"] = "omitted"
    elif action == "hop_end":
        outcome = event["outcome"]
        if outcome == "complete" and any(b["outcome"] != "complete" for b in op["batches"]):
            outcome = "deadline"
        op.update(outcome=outcome, ended_at=at)
        close_batches(op, outcome, at)
    elif action == "writing":
        op = operation("commentary", at, op["output_version"], event["settings"])
        op.update(attempts=[], evidence_ids=[], citations=[])
        operations.append(op)
    elif action == "prompt":
        op["settings"].update(event["settings"])
        op["attempts"].append({"started_at": at, "model": event["model"], "worker": event["worker"],
                               "outcome": "running", "continuation": event.get("continuation", False),
                               "settings": event["settings"],
                               "prompt_version": event["prompt_version"], "received": False})
    elif action == "received":
        attempt = op["attempts"][-1]
        attempt["received"] = True
        op.update(model=attempt["model"], evidence_ids=event["ids"], relationship_ids=event["edges"],
                  excerpt_lengths=event["lengths"])
    elif action == "generation":
        attempt = op["attempts"][-1]
        attempt.update(outcome=event["outcome"], ended_at=at)
        for key in ("input_tokens", "output_tokens", "done_reason"):
            if event.get(key) is not None:
                attempt[key] = event[key]


def evidence(record, result, at):
    op = record["operations"][-1]
    passages = result["passages"]
    edges = result.get("graph", {}).get("edges", [])
    op["output_version"] = version([passages, result.get("graph")])
    op["passage_ids"] = [row["id"] for row in passages]
    if op["kind"] == "search":
        op.update(outcome="complete" if passages else "no_results", ended_at=at,
                  sources=[reference(p) for p in passages])
    elif op["kind"] == "graph":
        retained = {edge["id"] for edge in edges}
        previous = record["operations"][:-1]
        old_edges = {link["edge_id"] for step in previous for link in step.get("links", [])}
        old_passages = set(previous[-1].get("passage_ids", []))
        op["sources"] = [reference(p) for p in passages if p["id"] not in old_passages]
        op["links"] = [{"edge_id": edge["id"], "passage_ids": edge["evidence"], "paths": edge.get("paths", [])}
                       for edge in edges if edge["id"] not in old_edges]
        for batch in op["batches"]:
            for item in batch["candidates"]:
                if "score" in item:
                    item["decision"] = "retained" if item["edge_id"] in retained else "branch_limit"


def commentary(record, answer, status, at):
    op = record["operations"][-1]
    paragraphs = answer["explanation"]
    if answer.get("model"):
        op.update(model=answer["model"], evidence_ids=answer["evidence_ids"])
    op["citations"] = [{"paragraph": i, "passage_ids": row["citations"]}
                       for i, row in enumerate(paragraphs, 1)]
    op["output_version"] = version([op["model"], op["evidence_ids"], paragraphs, answer.get("notice", "")])
    if status != "running":
        outcome = "complete"
        if answer.get("notice"):
            outcome = "partial" if paragraphs else "no_answer" if answer.get("model") else "unavailable"
        op.update(outcome=outcome, ended_at=at, notice=answer.get("notice", ""))
