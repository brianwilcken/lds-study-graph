#!/usr/bin/env python
"""Unsupervised LDA topic modeling over scraped conference talks."""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from gensim import corpora
from gensim.models import CoherenceModel, LdaModel, LdaMulticore

# Small, general English stopword list (avoids an nltk download at runtime).
STOPWORDS = frozenset("""
a about above after again against all am an and any are aren't as at be because
been before being below between both but by can't cannot could couldn't did
didn't do does doesn't doing don't down during each few for from further had
hadn't has hasn't have haven't having he her here hers herself him himself his
how i if in into is isn't it it's its itself let's me more most mustn't my
myself no nor not of off on once only or other ought our ours ourselves out
over own same shan't she should shouldn't so some such than that the their
theirs them themselves then there these they this those through to too under
until up very was wasn't we were weren't what when where which while who whom
why won't would wouldn't you your yours yourself yourselves also may might
upon whence whether would one two three four five many much thing things get
got would could said say says one's lot like still even back well made find
""".split())

_TOKEN_RE = re.compile(r"[a-z]+")


@dataclass
class TopicResult:
    """Results of an LDA run."""
    topics: list[list[tuple[str, float]]]  # per topic: list of (term, weight)
    doc_topics: list[dict]  # per doc: {title, conference, dominant_topic, distribution}
    coherence: float | None = None
    num_topics: int = 0
    num_docs: int = 0
    vocab_size: int = 0
    # Set when the run should support visualization:
    model: object = None  # gensim LdaModel
    dictionary: object = None  # gensim corpora.Dictionary
    corpus: list = field(default_factory=list)


def load_talks(paths: Iterable[Path]) -> list[dict]:
    """Load talk dicts from one or more JSON files."""
    talks = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            talks.extend(json.load(f))
    return talks


def _progress(current: int, total: int, stage: str) -> None:
    """Print a progress line to stderr (no-op when total <= 0)."""
    if total <= 0:
        return
    print(f"\r[{current}/{total}] {stage}", end="", flush=True, file=sys.stderr)


def tokenize(text: str) -> list[str]:
    """Lowercase, split on non-letters, drop stopwords and very short tokens."""
    tokens = _TOKEN_RE.findall(text.lower())
    return [t for t in tokens if t not in STOPWORDS and len(t) > 2]


def build_corpus(talks: list[dict], progress=None):
    """Return (dictionary, bow corpus, filtered token lists).

    progress: optional callback ``progress(current, total, stage)`` invoked
    as tokenization advances through the talk list.
    """
    total = len(talks)
    docs = []
    for i, talk in enumerate(talks, 1):
        docs.append(tokenize(talk.get("body", "")))
        if progress:
            progress(i, total, "tokenize")
    if progress:
        progress(total, total, "dictionary")
    docs = [d for d in docs if d]
    dictionary = corpora.Dictionary(docs)
    dictionary.filter_extremes(no_below=2, no_above=0.5)
    corpus = [dictionary.doc2bow(doc) for doc in docs]
    if progress:
        progress(total, total, "done")
        print(file=sys.stderr)
    return dictionary, corpus, docs


def train_lda(
    talks: list[dict],
    num_topics: int = 8,
    passes: int = 20,
    alpha: str = "auto",
    random_state: int = 42,
    compute_coherence: bool = True,
    progress=None,
    workers: int | None = None,
) -> tuple[LdaModel, corpora.Dictionary, list[list[str]]]:
    """Train an LDA model over the talk bodies."""
    dictionary, corpus, docs = build_corpus(talks, progress=progress)
    # LdaModel is single-threaded. LdaMulticore trains a single model across
    # multiple worker processes, each handling corpus chunks.
    if workers is None:
        workers = 1  # default: single-core LdaModel; opt in via --workers
    if workers < 1:
        raise ValueError("workers must be at least 1")
    # Avoid starting idle processes on corpora with fewer documents.
    workers = min(workers, max(1, len(corpus)))
    if workers > 1 and alpha == "auto":
        # LdaMulticore cannot tune alpha; use a fixed symmetric prior instead.
        alpha = "symmetric"
    model_cls = LdaMulticore if workers > 1 else LdaModel
    # Ensure the corpus is divided into chunks small enough to give each
    # worker work on small corpora, while retaining Gensim's 2000-doc cap.
    chunksize = min(2000, max(1, (len(corpus) + workers - 1) // workers))
    model = model_cls(
        corpus=corpus,
        id2word=dictionary,
        num_topics=num_topics,
        passes=passes,
        alpha=alpha,
        random_state=random_state,
        iterations=200,
        per_word_topics=True,
        **({"workers": workers, "chunksize": chunksize} if workers > 1 else {}),
    )
    return model, dictionary, docs


def _fit_one_seed(args):
    """Worker for multiprocessing: train one LDA fit and score it.

    Uses LdaModel (workers=1) inside each pool process so the pool itself
    provides the parallelism without oversubscribing cores.
    """
    talks, num_topics, passes, alpha, seed, compute_coherence = args
    model, dictionary, docs = train_lda(
        talks, num_topics=num_topics, passes=passes,
        alpha=alpha, random_state=seed, workers=1,
    )
    coherence = coherence_for(model, docs, dictionary, num_topics) if compute_coherence else None
    return seed, model, dictionary, docs, coherence


def fit_best_of(
    talks: list[dict],
    num_topics: int = 8,
    passes: int = 20,
    alpha: str = "auto",
    random_state: int = 42,
    n_fits: int = 1,
    compute_coherence: bool = True,
    progress=None,
    workers: int | None = None,
):
    """Fit n_fits independent LDA models (varying seed) and keep the best.

    LDA is stochastic, so different seeds converge to different local optima;
    picking the highest-coherence fit is a cheap way to exploit multiple CPU
    cores by running single-core fits in parallel processes. When n_fits > 1,
    workers is ignored because the fits themselves provide the parallelism.
    With n_fits == 1 it behaves like train_lda.

    Note: the worker closure must be a module-level function so that spawn
    can pickle it; talk data is passed via arguments instead.
    """
    if n_fits <= 1:
        return train_lda(
            talks, num_topics=num_topics, passes=passes,
            alpha=alpha, random_state=random_state, progress=progress,
            workers=workers,
        )

    import multiprocessing as mp

    seeds = [random_state + i for i in range(n_fits)]
    worker_args = [(talks, num_topics, passes, alpha, seed, compute_coherence)
                   for seed in seeds]
    with mp.get_context("spawn").Pool(processes=n_fits) as pool:
        results = pool.map(_fit_one_seed, worker_args)

    if compute_coherence:
        best = max(results, key=lambda r: (r[4] is not None, r[4]))
    else:
        best = results[0]

    seed, model, dictionary, docs = best[:4]
    if progress:
        print(f"best fit from seed {seed}", file=sys.stderr)
    return model, dictionary, docs


def coherence_for(model: LdaModel, docs: list[list[str]], dictionary, num_topics: int):
    """Compute c_v coherence for a trained model (returns None on failure)."""
    try:
        texts = [[w for w in doc if w in set(dictionary.token2id)] for doc in docs]
        cm = CoherenceModel(
            model=model, texts=texts, dictionary=dictionary, coherence="c_v"
        )
        return float(cm.get_coherence())
    except Exception:
        return None


def run_lda(
    talks: list[dict],
    num_topics: int = 8,
    passes: int = 20,
    alpha: str = "auto",
    random_state: int = 42,
    top_n: int = 15,
    compute_coherence: bool = True,
    keep_model: bool = False,
    progress=None,
    n_fits: int = 1,
    workers: int | None = None,
) -> TopicResult:
    """Full pipeline: tokenize, build dictionary, train LDA, summarize.

    progress: optional callback ``progress(current, total, stage)`` receiving
    ("tokenize",) while tokenizing, ("train", 1, passes) per LDA pass,
    ("infer",) per document topic inference, and ("done",) at completion.
    """
    if not talks:
        raise ValueError("No talks provided")

    model, dictionary, docs = fit_best_of(
        talks,
        num_topics=num_topics,
        passes=passes,
        alpha=alpha,
        random_state=random_state,
        n_fits=n_fits,
        compute_coherence=compute_coherence,
        progress=progress,
        workers=workers,
    )

    topics = [model.show_topic(i, topn=top_n) for i in range(num_topics)]

    coherence = None
    if compute_coherence:
        if progress:
            progress(len(talks), len(talks), "coherence")
        coherence = coherence_for(model, docs, dictionary, num_topics)

    doc_topics = []
    total_docs = len(talks)
    for i, talk in enumerate(talks, 1):
        bow = dictionary.doc2bow(tokenize(talk.get("body", "")))
        if progress:
            progress(i, total_docs, "infer")
        if not bow:
            continue
        dist = model.get_document_topics(bow, minimum_probability=0.0)
        dominant = max(dist, key=lambda x: x[1])[0] if dist else 0
        doc_topics.append({
            "title": talk.get("title", ""),
            "conference": talk.get("conference", ""),
            "url": talk.get("url", ""),
            "dominant_topic": dominant,
            "distribution": {str(t): round(p, 4) for t, p in dist},
        })
    if progress:
        progress(total_docs, total_docs, "done")
        print(file=sys.stderr)

    result = TopicResult(
        topics=topics,
        doc_topics=doc_topics,
        coherence=coherence,
        num_topics=num_topics,
        num_docs=len(talks),
        vocab_size=len(dictionary),
    )
    if keep_model:
        _, corpus, _ = build_corpus(talks)
        result.model = model
        result.dictionary = dictionary
        result.corpus = corpus
    return result


def summarize(result: TopicResult, top_n: int = 10) -> str:
    """Human-readable summary of topic results."""
    lines = []
    lines.append(
        f"Documents: {result.num_docs} | Vocabulary: {result.vocab_size} | "
        f"Topics: {result.num_topics}"
    )
    if result.coherence is not None:
        lines.append(f"Coherence (c_v): {result.coherence:.4f}")
    lines.append("")

    # Topic counts across documents.
    counts = Counter(d["dominant_topic"] for d in result.doc_topics)
    for i, terms in enumerate(result.topics):
        top = ", ".join(f"{w} ({p:.3f})" for w, p in terms[:top_n])
        n_docs = counts.get(i, 0)
        lines.append(f"Topic {i}  [{n_docs} dominant docs]")
        lines.append(f"  {top}")
        lines.append("")
    return "\n".join(lines)


def _patch_pyldavis_encoder() -> None:
    """pyLDAvis 3.4's NumPyEncoder cannot serialize numpy complex128 values that
    gensim 4.4 produces during sVD/MDS. Patch it to coerce complex -> real."""
    import numpy as np
    from pyLDAvis import _prepare

    _orig = _prepare.NumPyEncoder

    class _Encoder(_orig):
        def default(self, obj):
            if isinstance(obj, np.complexfloating):
                return float(obj.real)
            if isinstance(obj, np.integer):
                return int(obj)
            if isinstance(obj, np.floating):
                return float(obj)
            return _orig.default(self, obj)

    _prepare.NumPyEncoder = _Encoder


def save_visualization(result: TopicResult, path: Path) -> None:
    """Save an interactive pyLDAvis HTML visualization of a trained model."""
    if result.model is None or result.dictionary is None:
        raise ValueError("TopicResult has no trained model (keep_model=False?)")

    import pyLDAvis
    import pyLDAvis.gensim_models as gensimvis

    _patch_pyldavis_encoder()
    data = gensimvis.prepare(
        result.model, result.corpus, result.dictionary, sort_topics=False
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    pyLDAvis.save_html(data, str(path))


def save_results(result: TopicResult, path: Path) -> None:
    """Save topic results as JSON."""
    payload = {
        "num_topics": result.num_topics,
        "num_docs": result.num_docs,
        "vocab_size": result.vocab_size,
        "coherence": result.coherence,
        "topics": [
            [{"term": w, "weight": round(float(p), 6)} for w, p in terms]
            for terms in result.topics
        ],
        "documents": result.doc_topics,
    }

    def _default(obj):
        if hasattr(obj, "item"):  # numpy scalar
            val = obj.item()
            if isinstance(val, complex):
                return val.real
            return val
        raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, default=_default)


def save_model(result: TopicResult, path: Path) -> None:
    """Save the model and its feature dictionary inside a directory."""
    if result.model is None:
        raise ValueError("TopicResult has no trained model (keep_model=False?)")
    if result.dictionary is None:
        raise ValueError("TopicResult has no feature dictionary (keep_model=False?)")
    if path.exists() and not path.is_dir():
        raise ValueError(
            f"Model output path must be a directory, but a file exists at {path}. "
            "Move the existing Gensim model prefix and its sidecar files first."
        )
    path.mkdir(parents=True, exist_ok=True)
    result.model.save(str(path / "model"))
    result.dictionary.save(str(path / "dictionary"))
