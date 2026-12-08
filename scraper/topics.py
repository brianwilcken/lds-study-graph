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
from gensim.models.phrases import Phrases, Phraser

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
thou thy shalt thee hath
""".split())

_TOKEN_RE = re.compile(r"[a-z]+")
_BIGRAM_FILE = "bigram.phraser"
_TRIGRAM_FILE = "trigram.phraser"


@dataclass(frozen=True)
class Phrasers:
    """The two phrase transforms fitted on the training corpus."""

    bigram: Phraser
    trigram: Phraser

    def apply(self, tokens: list[str]) -> list[str]:
        return self.trigram[self.bigram[tokens]]

    def save(self, path: Path) -> None:
        self.bigram.save(str(path / _BIGRAM_FILE))
        self.trigram.save(str(path / _TRIGRAM_FILE))


@dataclass
class TopicResult:
    """Results of an LDA run."""
    topics: list[list[tuple[str, float]]]  # per topic: list of (term, weight)
    doc_topics: list[dict]  # per doc: {title, conference, dominant_topic, distribution}
    coherence: float | None = None
    num_topics: int = 0
    num_docs: int = 0
    vocab_size: int = 0
    # Set when the run should retain the trained model:
    model: object = None  # gensim LdaModel
    dictionary: object = None  # gensim corpora.Dictionary
    corpus: list = field(default_factory=list)
    phrasers: Phrasers | None = None


def load_talks(paths: Iterable[Path]) -> list[dict]:
    """Load talk dicts from one or more JSON files."""
    talks = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            talks.extend(json.load(f))
    return talks


def tokenize(text: str, *, phrasers: Phrasers | None = None) -> list[str]:
    """Extract words and apply the training phrasers when provided."""
    tokens = _TOKEN_RE.findall(text.lower())
    tokens = [t for t in tokens if t not in STOPWORDS and len(t) > 2]
    return phrasers.apply(tokens) if phrasers is not None else tokens


def load_phrasers(path: Path, dictionary: corpora.Dictionary) -> Phrasers | None:
    """Load both phrasers, with unigram fallback for older model directories."""
    bigram_path = path / _BIGRAM_FILE
    trigram_path = path / _TRIGRAM_FILE
    missing = [file.name for file in (bigram_path, trigram_path) if not file.is_file()]
    if not missing:
        return Phrasers(Phraser.load(str(bigram_path)), Phraser.load(str(trigram_path)))
    if len(missing) == 2 and not _has_phrase_tokens(dictionary):
        return None
    raise FileNotFoundError(
        f"Missing phrase models in {path}: {', '.join(missing)}. "
        "Restore both phrasers from training or retrain with the topics command."
    )


def _has_phrase_tokens(dictionary: corpora.Dictionary) -> bool:
    return any("_" in token for token in dictionary.token2id)


def build_corpus(talks: list[dict], progress=None):
    """Return the dictionary, bag-of-words corpus, and filtered token lists."""
    dictionary, corpus, docs, _ = _build_corpus(talks, progress=progress)
    return dictionary, corpus, docs


def _build_corpus(talks: list[dict], progress=None):
    total = len(talks)
    docs = []
    for i, talk in enumerate(talks, 1):
        tokens = tokenize(talk.get("body", ""))
        if tokens:
            docs.append(tokens)
        if progress:
            progress(i, total, "tokenize")
    if not docs:
        return corpora.Dictionary([]), [], [], None

    bigram = Phraser(Phrases(docs, min_count=2, threshold=10))
    docs_bigram = [bigram[doc] for doc in docs]
    trigram = Phraser(Phrases(docs_bigram, min_count=2, threshold=10))
    docs_phrased = [trigram[doc] for doc in docs_bigram]

    if progress:
        progress(total, total, "phrase_generation")
        progress(total, total, "dictionary")

    dictionary = corpora.Dictionary(docs_phrased)
    dictionary.filter_extremes(no_below=2, no_above=0.9)
    corpus = [dictionary.doc2bow(doc) for doc in docs_phrased]
    return dictionary, corpus, docs_phrased, Phrasers(bigram, trigram)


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
    model = _train_model(
        dictionary, corpus, num_topics, passes, alpha, random_state,
        progress=progress, workers=workers,
    )
    return model, dictionary, docs


def _train_model(
    dictionary, corpus, num_topics, passes, alpha, random_state,
    *, progress=None, workers=None,
) -> LdaModel:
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
    if progress:
        progress(0, passes, "train")
    return model_cls(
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


def _fit_one_seed(args):
    """Worker for multiprocessing: train one LDA fit and score it.

    Uses LdaModel (workers=1) inside each pool process so the pool itself
    provides the parallelism without oversubscribing cores.
    """
    dictionary, corpus, docs, num_topics, passes, alpha, seed, compute_coherence = args
    model = _train_model(dictionary, corpus, num_topics, passes, alpha, seed, workers=1)
    coherence = None
    if compute_coherence:
        # This fit is already running in a pool worker and cannot start children.
        coherence = coherence_for(model, docs, dictionary, num_topics, processes=1)
    return seed, model, coherence


def _fit_best_of(
    dictionary: corpora.Dictionary,
    corpus: list,
    docs: list[list[str]],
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
    cores by running single-core fits in parallel processes on the same corpus.
    When n_fits > 1, workers is ignored because the fits provide the parallelism.
    With one fit, coherence is left for the caller to compute.

    The worker is a module-level function so that spawn can pickle it.
    """
    if n_fits <= 1:
        model = _train_model(
            dictionary, corpus, num_topics, passes, alpha, random_state,
            progress=progress, workers=workers,
        )
        return model, None

    import multiprocessing as mp

    seeds = [random_state + i for i in range(n_fits)]
    worker_args = [(dictionary, corpus, docs, num_topics, passes, alpha, seed, compute_coherence)
                   for seed in seeds]
    if progress:
        progress(0, passes, "train")
    with mp.get_context("spawn").Pool(processes=n_fits) as pool:
        results = pool.map(_fit_one_seed, worker_args)

    if compute_coherence:
        best = max(results, key=lambda r: (r[2] is not None, r[2]))
    else:
        best = results[0]

    seed, model, coherence = best
    if progress:
        print(f"best fit from seed {seed}", file=sys.stderr)
    return model, coherence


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
    """Return the best fitted model, its dictionary, and the tokenized documents."""
    dictionary, corpus, docs, _ = _build_corpus(talks, progress=progress)
    model, _ = _fit_best_of(
        dictionary, corpus, docs, num_topics=num_topics, passes=passes, alpha=alpha,
        random_state=random_state, n_fits=n_fits, compute_coherence=compute_coherence,
        progress=progress, workers=workers,
    )
    return model, dictionary, docs


def coherence_for(
    model: LdaModel, docs: list[list[str]], dictionary, num_topics: int, *, processes: int = -1
):
    """Compute c_v coherence for a trained model (returns None on failure)."""
    try:
        vocabulary = dictionary.token2id
        texts = [[w for w in doc if w in vocabulary] for doc in docs]
        cm = CoherenceModel(
            model=model, texts=texts, dictionary=dictionary, coherence="c_v",
            processes=processes,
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
    *,
    model_output: Path | None = None,
) -> TopicResult:
    """Full pipeline: tokenize, build dictionary, train LDA, summarize.

    If model_output is provided, save the selected model, dictionary, and
    phrasers before inference and any remaining coherence scoring.

    The optional ``progress(current, total, stage)`` callback receives updates
    during ``tokenize`` and ``infer``, after ``phrase_generation``, at the start
    of ``dictionary``, ``train`` and ``coherence``, when the ``model_saved``
    event occurs, and when the pipeline is ``done``. At the start of training,
    ``total`` is the number of passes per fit.
    """
    if not talks:
        raise ValueError("No talks provided")

    dictionary, corpus, docs, phrasers = _build_corpus(talks, progress=progress)
    model, coherence = _fit_best_of(
        dictionary, corpus, docs,
        num_topics=num_topics,
        passes=passes,
        alpha=alpha,
        random_state=random_state,
        n_fits=n_fits,
        compute_coherence=compute_coherence,
        progress=progress,
        workers=workers,
    )

    total_docs = len(talks)
    if model_output is not None:
        _save_model_files(model, dictionary, model_output, phrasers)
        if progress:
            progress(total_docs, total_docs, "model_saved")

    topics = [model.show_topic(i, topn=top_n) for i in range(num_topics)]

    if compute_coherence and n_fits <= 1:
        if progress:
            progress(total_docs, total_docs, "coherence")
        coherence = coherence_for(model, docs, dictionary, num_topics)

    doc_topics = []
    for i, talk in enumerate(talks, 1):
        bow = dictionary.doc2bow(tokenize(talk.get("body", ""), phrasers=phrasers))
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

    result = TopicResult(
        topics=topics,
        doc_topics=doc_topics,
        coherence=coherence,
        num_topics=num_topics,
        num_docs=len(talks),
        vocab_size=len(dictionary),
    )
    if keep_model:
        result.model = model
        result.dictionary = dictionary
        result.corpus = corpus
        result.phrasers = phrasers
    if progress:
        progress(total_docs, total_docs, "done")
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
    """Save the model, feature dictionary, and fitted phrasers in a directory."""
    if result.model is None:
        raise ValueError("TopicResult has no trained model (keep_model=False?)")
    if result.dictionary is None:
        raise ValueError("TopicResult has no feature dictionary (keep_model=False?)")
    _save_model_files(result.model, result.dictionary, path, result.phrasers)


def _save_model_files(
    model: LdaModel,
    dictionary: corpora.Dictionary,
    path: Path,
    phrasers: Phrasers | None,
) -> None:
    if path.exists() and not path.is_dir():
        raise ValueError(
            f"Model output path must be a directory, but a file exists at {path}. "
            "Move the existing Gensim model prefix and its sidecar files first."
        )
    if phrasers is None and _has_phrase_tokens(dictionary):
        raise ValueError("The trained phrasers are required to save a phrase-based model")
    path.mkdir(parents=True, exist_ok=True)
    model.save(str(path / "model"))
    dictionary.save(str(path / "dictionary"))
    if phrasers is not None:
        phrasers.save(path)
    else:
        (path / _BIGRAM_FILE).unlink(missing_ok=True)
        (path / _TRIGRAM_FILE).unlink(missing_ok=True)
