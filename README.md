# LDS Conference Scraper

Scrapes General Conference talks from [The Church of Jesus Christ of Latter-day Saints](https://www.churchofjesuschrist.org/study/general-conference).

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Usage

```bash
# List all available conferences
.venv/bin/python -m scraper list-conferences

# List talks in a specific conference
.venv/bin/python -m scraper list-talks 2026/04

# Scrape all talks and save to JSON
.venv/bin/python -m scraper scrape 2026/04 -o data/2026-04.json

# Scrape every talk across all years (1971-present)
.venv/bin/python -m scraper scrape-all -o data/all-talks.json

# Scrape only specific years
.venv/bin/python -m scraper scrape-all --years 2020,2021,2022 -o data/2020s.json

# Adjust request delay (default 1 second)
.venv/bin/python -m scraper --delay 2.0 scrape 2026/04 -o data/2026-04.json

# Run LDA topic modeling over scraped talks
.venv/bin/python -m scraper topics data/all-2026.json -k 8 -o data/topics-2026.json

# Also generate an interactive pyLDAvis HTML visualization
.venv/bin/python -m scraper topics data/all-2026.json -k 8 --viz data/topics-2026.html

# Combine multiple corpora and tune topic count / seed
.venv/bin/python -m scraper topics data/all-2026.json data/2026-04.json -k 15 --seed 7
```

> **Note:** Scraping all ~112 conferences (1971–2026) makes ~5,000+ requests.
> At the default 1-second delay that's roughly 1.5–2 hours. Be polite — consider
> a larger `--delay` and run it overnight.

## Output Format

Each conference is saved as a JSON array where each object contains:

```json
{
  "title": "Introduction",
  "author": "",
  "session": "",
  "conference": "2026/04",
  "url": "https://www.churchofjesuschrist.org/study/general-conference/2026/04/11oaks?lang=eng",
  "body": "..."
}
```

## Structure

- `scraper/client.py` — HTTP client with rate limiting
- `scraper/models.py` — Data classes (`Talk`, `Conference`)
- `scraper/parser.py` — HTML parsing logic
- `scraper/scraper.py` — Main orchestration
- `scraper/topics.py` — LDA topic modeling (gensim)
- `scraper/__main__.py` — CLI entry point
- `tests/` — Unit tests

## Topic Modeling

The `topics` command runs unsupervised LDA over scraped talk bodies:

```bash
.venv/bin/python -m scraper topics data/all-2026.json -k 8 -o data/topics-2026.json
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
`--model-output PATH` to choose a different directory. With one fit, the model
and feature dictionary are saved as soon as training finishes, before coherence
scoring. Use `--no-coherence` to skip that score. With multiple fits, coherence
is used to select the model before saving it. Load the saved files with
`LdaModel.load("models/all-2026/model")` and
`Dictionary.load("models/all-2026/dictionary")`; use the dictionary's
`doc2bow()` method to create model input vectors.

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

Use a single model trained over all years when comparing conference breakdowns
so topic IDs and meanings stay aligned.

Open the `--viz` HTML file in a browser to explore topics interactively (term
relevance, topic proximity, and document distribution). Requires `pyLDAvis`,
which is installed via `requirements.txt`.

## Notes

- The site uses ISO-8859-1 encoding; the client forces UTF-8.
- Talk pages are React-rendered but include useful `<meta>` and `<article>` tags server-side.
- Rate limiting is built in to avoid overwhelming the server.
