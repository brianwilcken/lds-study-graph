"""Named chapters, priority evidence and bounded commentary recovery."""
import asyncio
import json
from time import monotonic
from unittest.mock import Mock

import pytest

from scraper.study_ui import commentary, delve_review, delve_search, evidence_review, retrieval, scripture_refs

OT = "old-testament"
DC = "doctrine-and-covenants"
BOM = "book-of-mormon"


def scripture(pid, book, chapter, first, last, collection=OT):
    return {"id": pid, "chunk_id": pid, "kind": "scripture", "collection": collection,
            "source_revision": "edition", "reference": f"{book} {chapter}:{first}–{last}",
            "chapter": chapter, "verse_start": first, "verse_end": last, "text": "Words of scripture."}


ROWS = [scripture("a", "Zechariah", 8, 1, 9), scripture("b", "Zechariah", 8, 9, 16),
        scripture("c", "Zechariah", 8, 16, 23), scripture("d", "D&C", 107, 21, 28, DC),
        scripture("n", "3 Nephi", 11, 1, 8, BOM)]
INDEX = scripture_refs.index(ROWS)


@pytest.mark.parametrize("question,ids", [
    ("What is Zechariah chapter 8 about?", "abc"), ("Zechariah 8:9", "a"),
    ("Zechariah 8:9–16", "b"),
    ("Zech. 8:14–21 and D&C Section 107:22–24", "bcd"),
    ("Doctrine and Covenants 107, verses 22-24 and 3 Nephi 11", "dn"),
    ("3 NEPHI 11:4 and 3 Nephi 11:6", "n"), ("Zechariah 8:60", ""),
    ("Zechariah 80 and 8 years", ""), ("Zechariah 8:23-1", ""),
])
def test_reference_ranges(question, ids):
    assert "".join(scripture_refs.resolve(question, [OT, DC, BOM], [INDEX])) == ids
    assert not scripture_refs.resolve(question, ["personal", "imported:book"], [INDEX])


def test_reference_lookup_is_ordered_filtered_and_deduplicated(monkeypatch):
    session = Mock()
    points = [{"id": row["id"], "payload": row} for row in ROWS]
    session.post.return_value.json.return_value = {"result": points[::-1]}
    monkeypatch.setattr(retrieval.source_catalog, "scripture_ids", lambda *args: dict.fromkeys("abc", OT))
    monkeypatch.setattr(retrieval, "encode_query", lambda *args: ([1], {"indices": []}, "digest"))
    monkeypatch.setattr(retrieval, "query_points", lambda *args: [points[1], {"id": "other"}])
    found, notices = retrieval._ranked_points(session, "Zechariah 8", [OT], [])
    assert not notices
    assert [p["id"] for p in found] == ["a", "b", "c", "other"]
    assert all(p["explicit_reference"] for p in found[:3])
    session.post.return_value.json.return_value = {"result": [
        points[0], {"id": "b", "payload": ROWS[1] | {"section_archived": True}},
        {"id": "c", "payload": ROWS[2] | {"collection": "personal"}}]}
    monkeypatch.setattr(retrieval, "encode_query", Mock(side_effect=retrieval.RetrievalUnavailable()))
    found, notices = retrieval._ranked_points(session, "Zechariah 8", [OT], [])
    assert [p["id"] for p in found] == ["a"]
    assert len(notices) == 2


def test_delve_uses_current_question_and_frozen_scope(monkeypatch):
    scope = delve_search.Scope([OT, DC], {}, None, 0, [], [])
    monkeypatch.setattr(retrieval.source_catalog, "scripture_ids",
                        lambda q, keys: scripture_refs.resolve(q, keys, [INDEX]))
    fetch = Mock(return_value=[{"id": "b", "payload": ROWS[1]}])
    monkeypatch.setattr(retrieval, "reference_points", fetch)
    (step, hits), = asyncio.run(delve_search.references(
        {"question": "Zechariah 8:10 and D&C 107"}, scope, {OT, BOM}, monotonic() + 2))
    assert fetch.call_args.args[1] == {"b": OT}
    assert step["count"] == 1 and hits[0][1]["route"] == "reference"
    record = {"matches": [{"passage_id": "b", "routes": [hits[0][1]]}],
              "decisions": {"c": {"score": 5}, "a": {"score": 4}, "excluded": {"score": 5}}}
    assert evidence_review.priority_ids(record, ROWS) == ["b", "c"]


def draft(question="What is Zechariah chapter 8 about?"):
    return {"question": question, "graph": {"nodes": [], "edges": []},
            "passages": [{"id": pid, "title": pid, "quote": "Selected passage.", "detail": ""}
                         for pid in ("guide", "chapter", "other")],
            "priority_ids": ["chapter", "other"],
            "delve": {"counterarguments": False, "context": {}}}


def simulate(monkeypatch, result, *answers):
    prompts = []

    async def receive(url, payload, consume, cancelled, received):
        received()
        prompts.append(json.loads(payload["messages"][1]["content"]))
        consume(json.dumps(answers[len(prompts) - 1]))
        return {"done_reason": "stop"}

    monkeypatch.setattr(commentary, "_receive", receive)
    return commentary.generate(result), prompts


ASSESSMENT = {"assessment": "inconclusive", "explanation": "The guide only names the prophet here."}
BODY = {"text": "The chapter connects restoration with honest dealings among neighbors.",
        "citations": [2, 3], "discussed": [2, 3], "treatment": "relevant"}


def test_assessment_only_is_supplemented_after_normal_stop(monkeypatch):
    answer, prompts = simulate(monkeypatch, draft(), {"paragraphs": [], "starting_excerpt": ASSESSMENT},
                               {"paragraphs": [BODY], "starting_excerpt": ASSESSMENT})
    assert len(prompts) == 2
    assert prompts[0]["must_discuss"] == prompts[1]["continuation"]["missing_excerpts"] == [2, 3]
    assert not answer["notice"] and len(answer["explanation"]) == 2
    assert answer["explanation"][1]["treatments"] == {"chapter": "relevant", "other": "relevant"}


def test_bare_citations_are_not_discussion_and_retry_is_bounded(monkeypatch):
    row = {"paragraphs": [BODY | {"discussed": [2]}], "starting_excerpt": ASSESSMENT}
    answer, prompts = simulate(monkeypatch, draft(), row, row)
    assert prompts[1]["continuation"]["missing_excerpts"] == [3]
    assert len(prompts) == 2 and len(answer["explanation"]) == 2
    assert "unaddressed" in answer["notice"]


@pytest.mark.parametrize("finish", ["stop", "length"])
def test_coverage_pass_cannot_append_a_second_chapter_summary(monkeypatch, finish):
    result = draft("Carefully decompose this")
    result["delve"]["original_question"] = "Give me a synopsis of Alma 32."
    first = BODY | {"text": "Alma describes how poverty humbled his listeners.",
                    "citations": [2], "discussed": [2]}
    recap = first | {"text": "Poverty taught Alma's listeners to be humble."}
    missing = BODY | {"text": "The later address applies this principle to caring for others.",
                      "citations": [2, 3], "discussed": [3]}
    sent, streamed = [], []

    async def receive(url, payload, consume, cancelled, received):
        received()
        sent.append(payload)
        if len(sent) == 1:
            consume(json.dumps({"paragraphs": [first], "starting_excerpt": ASSESSMENT}))
            return {"done_reason": "stop"}
        # Simulate a worker ignoring the schema, including a bare citation
        # to the remaining passage and a paraphrase after the useful addition.
        consume('{"paragraphs":[' + json.dumps(recap))
        consume("," + json.dumps(recap | {"citations": [2, 3]}))
        if finish == "stop":
            consume("," + json.dumps(missing))
            consume("," + json.dumps(missing | {"text": "A later talk also applies this principle."}) + "]}")
        return {"done_reason": finish}

    monkeypatch.setattr(commentary, "_receive", receive)
    answer = commentary.generate(result, emit=lambda p, m: streamed.append(p))
    original, supplement = sent
    before, after = [json.loads(p["messages"][1]["content"]) for p in sent]
    assert before["question"] == after["question"] == result["question"]
    assert "original_question" not in str(sent)
    assert result["delve"]["original_question"] not in str(sent)
    assert before["must_discuss"] == [2, 3] and after["must_discuss"] == [3]
    assert after["excerpts"] == before["excerpts"]
    assert "starting_excerpt" in original["format"]["properties"]
    assert "starting_excerpt" not in supplement["format"]["properties"]
    assert supplement["format"]["properties"]["paragraphs"]["maxItems"] == 1
    assert "trace its progression" not in supplement["messages"][0]["content"]
    assert answer["explanation"][1:] == streamed
    assert [p["text"] for p in streamed] == [first["text"]] + ([missing["text"]] if finish == "stop" else [])
    assert ("unaddressed" in answer["notice"]) == (finish == "length")


def test_revision_uses_excerpt_ids_and_does_not_restart_on_coverage_pass(monkeypatch):
    result = draft()
    result.pop("delve")
    result["revision"] = {"must_discuss": [2, 3]}
    result["passages"][1]["quote"] = "42 The fruit is sweet."
    invalid = BODY | {"text": "This uses a verse as a citation.", "citations": [2, 42], "discussed": [42]}
    first = BODY | {"text": "The passage describes the fruit as sweet.", "citations": [2], "discussed": [2]}
    sent = []

    async def receive(url, payload, consume, cancelled, received):
        received()
        sent.append(payload)
        rows = [invalid, first] if len(sent) == 1 else [BODY]
        consume(json.dumps({"paragraphs": rows}))
        return {"done_reason": "stop"}

    monkeypatch.setattr(commentary, "_receive", receive)
    answer = commentary.generate(result)
    original, followup = sent
    assert "Write a fresh full answer" in original["messages"][0]["content"]
    assert "Write a fresh full answer" not in followup["messages"][0]["content"]
    for request in sent:
        fields = request["format"]["$defs"]["_ReviewParagraph"]["properties"]
        for field in ("citations", "discussed"):
            assert fields[field]["items"]["enum"] == [1, 2, 3]
    assert [p["text"] for p in answer["explanation"]] == [first["text"], BODY["text"]]
    assert not answer["notice"]


@pytest.mark.parametrize("brief", [False, True])
def test_ask_depth_check_respects_brevity(monkeypatch, brief):
    result = draft("Explain the chapter" + (" briefly" if brief else ""))
    del result["delve"], result["priority_ids"]
    result["passages"][0]["quote"] = "Selected passage. " * 150
    answer, prompts = simulate(monkeypatch, result, {"paragraphs": [BODY]},
                               {"paragraphs": [BODY | {"text": "A further development. " * 35}]})
    assert len(prompts) == (1 if brief else 2)
    assert not answer["notice"]


def test_trailing_marker_is_removed_only_after_complete_sentence_with_matching_id():
    full = "The promise of peace concerns the city."
    assert commentary._clean_text(full + " 1", [1]) == full
    assert commentary._clean_text(full + " 1, 2", [1, 2]) == full
    assert commentary._clean_text(full + " 3", [1]) == full + " 3"
    assert commentary._clean_text("An unfinished point about chapter 1", [1]).endswith("chapter 1")
    assert commentary._clean_text(full + " Zechariah 8:1–9", [1]) == full


def test_named_passage_keeps_narrow_graph_seed_verbatim():
    review = object.__new__(delve_review.Review)
    review.known, review.passages, review.matches, review.decisions = {}, {}, {}, {}
    full = retrieval._passage("full", ROWS[0], "semantic")
    seed = full | {"id": "seed", "origin": "delve", "quote": "Words"}
    assert review._add(seed, {"route": "start"}) == "seed"
    assert review._add(full, {"route": "reference"}) == "full"
    assert review._add(full, {"route": "corpus"}) == "full"
    assert list(review.passages.values()) == [seed, full]
