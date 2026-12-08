"""Apply a saved LDA model to conference talks and export topic breakdowns.

Example::

    .venv/bin/python -m scraper.analyze_topics data/all-talks.json \
        --conference 2026/04 --model-dir models/all-talks
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from heapq import nlargest
from operator import itemgetter
from pathlib import Path

import numpy as np
from gensim import corpora
from gensim.models import LdaModel

from scraper.topics import Phrasers, load_phrasers, load_talks, tokenize


def _load_model(model_dir: Path) -> tuple[LdaModel, corpora.Dictionary, Phrasers | None]:
    model_path = model_dir / "model"
    dictionary_path = model_dir / "dictionary"
    if not model_path.exists():
        raise FileNotFoundError(f"Trained model not found: {model_path}")
    if not dictionary_path.exists():
        raise FileNotFoundError(f"Feature dictionary not found: {dictionary_path}")

    model = LdaModel.load(str(model_path))
    dictionary = corpora.Dictionary.load(str(dictionary_path))
    return model, dictionary, load_phrasers(model_dir, dictionary)


def _topic_shares(model: LdaModel, bow: list[tuple[int, int]]) -> np.ndarray:
    gamma, _ = model.inference([bow])
    topic_weights = gamma[0]
    return topic_weights / topic_weights.sum()


def _rank_words(
    topic_shares: list[float] | np.ndarray,
    topic_word_probabilities: np.ndarray,
    dictionary: corpora.Dictionary,
    top_words: int,
) -> list[tuple[str, float]]:
    # P(word | talk) = sum over topics of P(topic | talk) * P(word | topic).
    word_probabilities = np.dot(topic_shares, topic_word_probabilities)
    return [
        (dictionary[word_id], float(probability))
        for word_id, probability in nlargest(
            top_words, enumerate(word_probabilities), key=itemgetter(1)
        )
    ]


def analyze_conference(
    input_paths: list[Path],
    conference: str,
    model_dir: Path,
    output_dir: Path,
    top_words: int = 10,
) -> tuple[Path, Path]:
    """Write talk and conference breakdowns and return the two topic CSV paths."""
    if top_words < 1:
        raise ValueError("top_words must be at least 1")
    model, dictionary, phrasers = _load_model(model_dir)
    talks = [
        talk for talk in load_talks(input_paths)
        if talk.get("conference") == conference
    ]
    if not talks:
        raise ValueError(f"No talks found for conference {conference!r}")

    topic_ids = range(model.num_topics)
    topic_terms = {
        topic_id: ", ".join(word for word, _ in model.show_topic(topic_id, topn=10))
        for topic_id in topic_ids
    }
    topic_word_probabilities = model.get_topics()

    totals = [0.0] * model.num_topics
    dominant_counts: Counter[int] = Counter()
    scored_talks = 0

    slug = conference.replace("/", "-")
    output_dir.mkdir(parents=True, exist_ok=True)
    per_talk_path = output_dir / f"{slug}-talks.csv"
    summary_path = output_dir / f"{slug}-topics.csv"
    word_summary_path = output_dir / f"{slug}-words.csv"

    with per_talk_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "conference",
            "title",
            "author",
            "url",
            "in_vocabulary_tokens",
            "dominant_topic",
            "dominant_topic_terms",
            *[f"topic_{topic_id}_share" for topic_id in topic_ids],
            "top_words",
        ])

        for talk in talks:
            bow = dictionary.doc2bow(tokenize(talk.get("body", ""), phrasers=phrasers))
            in_vocabulary_tokens = sum(count for _, count in bow)
            if not bow:
                writer.writerow([
                    conference,
                    talk.get("title", ""),
                    talk.get("author", ""),
                    talk.get("url", ""),
                    0,
                    "",
                    "",
                    *[""] * (model.num_topics + 1),
                ])
                continue

            probabilities = _topic_shares(model, bow).tolist()
            dominant_topic = max(topic_ids, key=lambda topic_id: probabilities[topic_id])
            for topic_id, probability in enumerate(probabilities):
                totals[topic_id] += probability
            dominant_counts[dominant_topic] += 1
            scored_talks += 1
            ranked_words = _rank_words(
                probabilities, topic_word_probabilities, dictionary, top_words
            )

            writer.writerow([
                conference,
                talk.get("title", ""),
                talk.get("author", ""),
                talk.get("url", ""),
                in_vocabulary_tokens,
                dominant_topic,
                topic_terms[dominant_topic],
                *[round(probability, 6) for probability in probabilities],
                ", ".join(word for word, _ in ranked_words),
            ])

    with summary_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "conference",
            "talks_in_conference",
            "talks_scored",
            "topic_id",
            "top_terms",
            "mean_talk_share_pct",
            "dominant_talks",
        ])
        for topic_id in topic_ids:
            mean_share_pct = (
                100.0 * totals[topic_id] / scored_talks if scored_talks else 0.0
            )
            writer.writerow([
                conference,
                len(talks),
                scored_talks,
                topic_id,
                topic_terms[topic_id],
                round(mean_share_pct, 2),
                dominant_counts[topic_id],
            ])

    with word_summary_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["conference", "rank", "word", "probability"])
        if scored_talks:
            mean_topic_shares = [total / scored_talks for total in totals]
            ranked_words = _rank_words(
                mean_topic_shares, topic_word_probabilities, dictionary, top_words
            )
            for rank, (word, probability) in enumerate(ranked_words, 1):
                writer.writerow([conference, rank, word, probability])

    return per_talk_path, summary_path


def _group_talks_by_conference(input_paths: list[Path]) -> dict[str, list[dict]]:
    talks_by_conference = defaultdict(list)
    for talk in load_talks(input_paths):
        conference = talk.get("conference")
        if conference:
            talks_by_conference[conference].append(talk)
    if not talks_by_conference:
        raise ValueError("No talks with a conference code found")
    return talks_by_conference


def analyze_all_conferences(
    input_paths: list[Path],
    model_dir: Path,
    output_dir: Path,
    top_words: int = 10,
) -> Path:
    """Write one row of ranked words per conference in the input files."""
    if top_words < 1:
        raise ValueError("top_words must be at least 1")
    model, dictionary, phrasers = _load_model(model_dir)
    topic_word_probabilities = model.get_topics()
    talks_by_conference = _group_talks_by_conference(input_paths)

    rows = []
    for conference, talks in sorted(talks_by_conference.items()):
        totals = np.zeros(model.num_topics)
        scored_talks = 0
        for talk in talks:
            bow = dictionary.doc2bow(tokenize(talk.get("body", ""), phrasers=phrasers))
            if bow:
                totals += _topic_shares(model, bow)
                scored_talks += 1

        words = []
        if scored_talks:
            ranked_words = _rank_words(
                totals / scored_talks, topic_word_probabilities, dictionary, top_words
            )
            words = [word for word, _ in ranked_words]
        blanks = [""] * (top_words - len(words))
        rows.append([conference, len(talks), scored_talks, *words, *blanks])

    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "all-conferences-words.csv"
    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "conference", "talks_in_conference", "talks_scored",
            *[f"word_{rank}" for rank in range(1, top_words + 1)],
        ])
        writer.writerows(rows)
    return output_path


def sum_top_word_probabilities(
    input_paths: list[Path],
    model_dir: Path,
    output_dir: Path,
    top_words: int = 10,
) -> tuple[Path, Path]:
    """Export per-talk top words and sum their probabilities by conference."""
    if top_words < 1:
        raise ValueError("top_words must be at least 1")
    model, dictionary, phrasers = _load_model(model_dir)
    topic_word_probabilities = model.get_topics()
    talks_by_conference = _group_talks_by_conference(input_paths)

    output_dir.mkdir(parents=True, exist_ok=True)
    per_talk_path = output_dir / "all-conferences-talk-top-words.csv"
    summary_path = output_dir / "all-conferences-word-probability-sums.csv"
    with (
        per_talk_path.open("w", encoding="utf-8", newline="") as talk_file,
        summary_path.open("w", encoding="utf-8", newline="") as summary_file,
    ):
        talk_writer = csv.writer(talk_file)
        summary_writer = csv.writer(summary_file)
        talk_writer.writerow(["conference", "title", "author", "url", "rank", "word", "probability"])
        summary_writer.writerow([
            "conference", "talks_in_conference", "talks_scored", "rank", "word", "probability_sum",
        ])
        for conference, talks in sorted(talks_by_conference.items()):
            probability_sums: dict[str, float] = defaultdict(float)
            scored_talks = 0
            for talk in talks:
                talk_fields = [
                    conference, talk.get("title", ""), talk.get("author", ""), talk.get("url", ""),
                ]
                bow = dictionary.doc2bow(tokenize(talk.get("body", ""), phrasers=phrasers))
                if not bow:
                    talk_writer.writerow([*talk_fields, "", "", ""])
                    continue

                scored_talks += 1
                ranked_words = _rank_words(
                    _topic_shares(model, bow), topic_word_probabilities, dictionary, top_words
                )
                for rank, (word, probability) in enumerate(ranked_words, 1):
                    talk_writer.writerow([*talk_fields, rank, word, probability])
                    probability_sums[word] += probability

            conference_fields = [conference, len(talks), scored_talks]
            if not probability_sums:
                summary_writer.writerow([*conference_fields, "", "", ""])
            ranked_sums = sorted(probability_sums.items(), key=lambda item: (-item[1], item[0]))
            for rank, (word, probability_sum) in enumerate(ranked_sums, 1):
                summary_writer.writerow([*conference_fields, rank, word, probability_sum])

    return per_talk_path, summary_path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Apply a saved LDA model to conference talks."
    )
    parser.add_argument(
        "input",
        nargs="+",
        type=Path,
        help="Talk JSON file(s), such as data/all-talks.json",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--conference",
        help="Conference code, such as 2026/04",
    )
    mode.add_argument(
        "--all-conferences",
        action="store_true",
        help="Write a single CSV with ranked words for every conference in the input files",
    )
    mode.add_argument(
        "--sum-top-word-probabilities",
        action="store_true",
        help="Rank words per talk and sum their top-word probabilities by conference",
    )
    parser.add_argument(
        "--model-dir",
        type=Path,
        default=Path("models/all-talks"),
        help="Directory containing the saved model files (default: models/all-talks)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/conference-analysis"),
        help="Directory for output CSV files (default: data/conference-analysis)",
    )
    parser.add_argument(
        "--top-words",
        type=int,
        default=10,
        help="Number of words to rank across all topics (default: 10)",
    )
    args = parser.parse_args(argv)
    if args.top_words < 1:
        parser.error("--top-words must be at least 1")

    for path in args.input:
        if not path.is_file():
            parser.error(f"input file not found: {path}")

    if args.all_conferences:
        output_path = analyze_all_conferences(
            args.input, args.model_dir, args.output_dir, top_words=args.top_words
        )
        print(f"Saved conference word rankings to {output_path}")
        return

    if args.sum_top_word_probabilities:
        per_talk_path, summary_path = sum_top_word_probabilities(
            args.input, args.model_dir, args.output_dir, top_words=args.top_words
        )
        print(f"Saved per-talk word probabilities to {per_talk_path}")
        print(f"Saved conference word probability sums to {summary_path}")
        return

    per_talk_path, summary_path = analyze_conference(
        args.input,
        conference=args.conference,
        model_dir=args.model_dir,
        output_dir=args.output_dir,
        top_words=args.top_words,
    )
    print(f"Saved per-talk topic breakdown to {per_talk_path}")
    print(f"Saved conference topic summary to {summary_path}")
    print(f"Saved conference word rankings in {args.output_dir}")


if __name__ == "__main__":
    main()
