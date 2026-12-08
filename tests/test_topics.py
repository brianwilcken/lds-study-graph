import csv
import json
from itertools import product

import numpy as np
import pytest
from gensim.corpora import Dictionary

from scraper import analyze_topics
from scraper.analyze_topics import analyze_all_conferences, analyze_conference
from scraper.topics import load_phrasers, run_lda, save_model, tokenize


def test_saved_model_applies_both_phrasers_for_inference(tmp_path):
    talks = [
        {"body": body, "title": str(i), "conference": "2026/04"}
        for i, body in enumerate(["holy ghost guidance"] * 4 + ["eternal life"] * 4)
    ]
    # Distinct filler words give the short fixture enough vocabulary for phrase scoring.
    fillers = ["filler" + "".join(letters) for letters in product("abcdef", repeat=3)]
    talks.append({"body": " ".join([*fillers, "holy"]), "title": "Filler"})
    talks.append({"body": "", "title": "Empty"})
    training_path = tmp_path / "training"

    result = run_lda(
        talks, num_topics=2, passes=1, compute_coherence=False,
        keep_model=True, model_output=training_path,
    )
    assert result.dictionary.token2id.keys() == {"holy_ghost_guidance", "eternal_life"}
    assert [doc["title"] for doc in result.doc_topics] == [str(i) for i in range(8)]

    export_path = tmp_path / "export"
    save_model(result, export_path)
    for model_path in (training_path, export_path):
        dictionary = Dictionary.load(str(model_path / "dictionary"))
        phrasers = load_phrasers(model_path, dictionary)
        assert tokenize("holy ghost guidance", phrasers=phrasers) == ["holy_ghost_guidance"]
        assert tokenize("eternal life", phrasers=phrasers) == ["eternal_life"]

    input_path = tmp_path / "talks.json"
    input_path.write_text(json.dumps(talks), encoding="utf-8")
    output_path = tmp_path / "analysis"
    per_talk_path, _ = analyze_conference([input_path], "2026/04", training_path, output_path)
    with per_talk_path.open(encoding="utf-8", newline="") as f:
        assert [row["in_vocabulary_tokens"] for row in csv.DictReader(f)] == ["1"] * 8

    all_conferences_path = analyze_all_conferences([input_path], training_path, output_path)
    with all_conferences_path.open(encoding="utf-8", newline="") as f:
        row = next(csv.DictReader(f))
    assert row["talks_scored"] == "8"
    assert {row["word_1"], row["word_2"]} == {"holy_ghost_guidance", "eternal_life"}

    (export_path / "trigram.phraser").unlink()
    with pytest.raises(FileNotFoundError, match="trigram.phraser"):
        load_phrasers(export_path, result.dictionary)
    assert load_phrasers(tmp_path, Dictionary([["legacy"]])) is None


def test_sum_top_word_probabilities_by_conference(tmp_path, monkeypatch):
    dictionary = Dictionary([["alpha", "bravo", "charlie"]])

    class FixedTopicModel:
        def get_topics(self):
            return np.array([
                [0.5, 0.375, 0.125],
                [0.125, 0.625, 0.25],
                [0.375, 0.125, 0.5],
            ])

        def inference(self, corpus):
            [(word_id, _)] = corpus[0]
            return np.eye(3)[[word_id]], None

    monkeypatch.setattr(analyze_topics, "_load_model", lambda _: (FixedTopicModel(), dictionary, None))
    talks = [
        {"conference": conference, "title": title, "body": body}
        for conference, title, body in [
            ("2026/04", "First", "alpha alpha"),
            ("2026/04", "Second", "bravo"),
            ("2026/04", "Third", "charlie"),
            ("2026/04", "Unscored", "unknown"),
            ("2026/10", "Fourth", "bravo"),
            ("2027/04", "Empty conference", ""),
        ]
    ]
    input_path = tmp_path / "talks.json"
    input_path.write_text(json.dumps(talks), encoding="utf-8")
    analyze_topics.main([
        str(input_path), "--sum-top-word-probabilities", "--top-words", "2",
        "--output-dir", str(tmp_path),
    ])

    with (tmp_path / "all-conferences-talk-top-words.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 10
    assert [(row["rank"], row["word"], row["probability"]) for row in rows[:2]] == [
        ("1", "alpha", "0.5"), ("2", "bravo", "0.375"),
    ]
    assert next(row for row in rows if row["title"] == "Unscored")["word"] == ""

    summary_path = tmp_path / "all-conferences-word-probability-sums.csv"
    with summary_path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [(row["conference"], row["word"], row["probability_sum"]) for row in rows] == [
        ("2026/04", "bravo", "1.0"),
        ("2026/04", "alpha", "0.875"),
        ("2026/04", "charlie", "0.75"),
        ("2026/10", "bravo", "0.625"),
        ("2026/10", "charlie", "0.25"),
        ("2027/04", "", ""),
    ]
    assert [row["talks_scored"] for row in rows] == ["3", "3", "3", "1", "1", "0"]
