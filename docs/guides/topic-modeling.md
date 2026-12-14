# Topic Modeling

[Documentation](../README.md#guides)

The `topics` command runs unsupervised LDA over scraped talk bodies:

```bash
.venv/bin/python -m scraper topics data/all-2026.json -k 8 -o data/topic-results/topics-2026.json
```

Options: `-k/--num-topics` (default 8), `--passes` (default 20), `--seed`
(default 42 for reproducibility), `--top-n` terms shown per topic, `-o` to save
results, `--viz` to save an interactive pyLDAvis HTML file. The output JSON
contains per-topic term weights, per-document dominant topics and full
distributions, plus c_v coherence. You can pass multiple files to model over a
combined corpus. `--fits N` trains N independent single-core models in parallel
and keeps the best coherence score. For one fit, `--workers N` trains a single
model with Gensim's `LdaMulticore`; it defaults to 1 and changes `alpha=auto` to
`symmetric`. `--workers` is ignored when `--fits` is greater than 1.
The trained Gensim model is saved automatically in a directory beside the first
input file, using the input filename without its extension; pass
`--model-output PATH` to choose a different directory. The directory contains
the model, feature dictionary, and fitted `bigram.phraser` and
`trigram.phraser` files. With one fit, these files are saved as soon as training
finishes, before coherence scoring. Use `--no-coherence` to skip that score.
With multiple fits, coherence is used to select the model before saving it.
The analysis modes apply the saved phrasers before looking up tokens in the
dictionary. For custom inference, load the saved model and dictionary with
`LdaModel.load("models/all-2026/model")` and
`Dictionary.load("models/all-2026/dictionary")`. Use
`load_phrasers(model_dir, dictionary)` from `scraper.topics` and pass the result to
`tokenize(text, phrasers=phrasers)` before calling `dictionary.doc2bow()`.

To analyze one conference with a model trained on the full corpus, run:

```bash
.venv/bin/python -m scraper.analyze_topics data/all-talks.json \
  --conference 2026/04 --model-dir models/all-talks --top-words 15
```

This writes `2026-04-talks.csv` with topic shares and ranked words for each talk,
`2026-04-topics.csv` with average topic shares and dominant-talk counts, and
`2026-04-words.csv` with each top word's rank and probability for the conference.
`--top-words` defaults to 10. For each word, the script weights its probability
in every topic by that topic's share of the talk, then adds those contributions.
The conference ranking gives each scored talk equal weight. The rankings use the
model's full vocabulary, so they can include words absent from the talk.

To export the ranked words for every conference in one CSV, run:

```bash
.venv/bin/python -m scraper.analyze_topics data/all-talks.json \
  --all-conferences --model-dir models/all-talks --top-words 15
```

The file `data/conference-analysis/all-conferences-words.csv` has one row per
conference, sorted by conference code. It includes talk counts and columns
`word_1` through `word_15`, with the highest ranked word first. Conferences with
no scored talks have blank word columns.

To sum the probabilities of each talk's top K words and phrases by conference,
set K with `--top-words`:

```bash
.venv/bin/python -m scraper.analyze_topics data/all-talks.json \
  --sum-top-word-probabilities --model-dir models/all-talks-100v2 --top-words 15
```

`all-conferences-talk-top-words.csv` lists the rank and probability of each
selected term for each talk. `all-conferences-word-probability-sums.csv` lists
every selected term per conference, ranked by the sum of its probabilities
from the talks whose top K includes it. Talks with no in-vocabulary tokens
have blank term fields and contribute no probabilities.

To plot a word or phrase over the report's full conference date range, run:

```bash
.venv/bin/python -m scraper.plot_topic_word testimony \
  -o data/conference-analysis/testimony-probability.png
```

The Matplotlib plot uses the reported `probability_sum` for each conference.
The dotted line is the overall linear least-squares fit against conference
date. Dashed lines fit each presidency separately and run from its first to
its last scored conference. A presidency needs at least two scored conferences
for a fit. A talk contributes zero when the word falls outside its top K.
Conferences with no scored talks appear as gaps and are excluded from the fits.
Use `--input` to select a probability sums CSV from another analysis run.

The shaded bands show when each Church president served within the plotted
conference date range. [Church Newsroom presidency dates](https://newsroom.churchofjesuschrist.org/article/church-presidents)

The October 2025 conference occurred in the gap between Russell M. Nelson
and Dallin H. Oaks. [Church Newsroom leadership update](https://newsroom.churchofjesuschrist.org/article/download-updated-march-2026-chart-of-general-authorities-general-officers)

To plot a Seaborn heatmap for the top 100 terms across the same date range, run:

```bash
.venv/bin/python -m scraper.plot_topic_word --top-words-heatmap 100 \
  -o data/conference-analysis/top-100-topic-word-heatmap.png
```

Rows are terms ranked by their total probability sums across all conferences,
and columns are conference dates. A cell shows the reported `probability_sum`
for that term and conference. Missing terms have a zero in scored conferences,
and gray cells indicate conferences with no scored talks. Color intensity
uses a square-root scale to make small sums easier to distinguish.

Use a single model trained over all years when comparing conference breakdowns
so topic IDs and meanings stay aligned.

Open the `--viz` HTML file in a browser to explore topics interactively (term
relevance, topic proximity, and document distribution). Requires `pyLDAvis`,
which is installed via `requirements.txt`.
