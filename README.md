# Scripture Study Graph

An independent study tool for Latter-day Saint scriptures, general conference
talks, and Church history.

## Project status

Snapshot from December 11, 2026.

- **Historical conference scans.** The Docling queue has checkpointed 2,525
  of 21,449 pages. Jupiter, Saturn, and Venus are running Granite Docling V2
  2B through vLLM. Ceres runs the coordinator, renders PDF pages, and saves the
  results. Exported transcriptions are staged for review before corpus ingestion.
  See [the Ceres queue](#monitoring-the-ceres-vision-queue).
- **Conference knowledge graph.** The newest-first backfill reached April
  1971. The December 12 retry recovered the two deferred chunks, bringing the
  published graph to 12,237 of 12,237 chunks. The latest snapshot is
  `data/knowledge-graph/knowledge-graph-backfill.json`.
- **Scripture and book knowledge graph.** Pluto is running Gemma 4 26B and
  has reached chunk 41,313 of 43,746 in *Saints*. The latest published graph
  includes 39,443 saved chunks through the Topical Guide. Follow the active run
  in `data/knowledge-graph/corpus/run.log`. [Load the published corpus graph into Neo4j](#update-neo4j-from-the-latest-corpus-extraction).
- **Study workspace.** Hybrid retrieval, Neo4j traversal, and cited Gemma
  commentary are implemented. Ceres's Neo4j, Qdrant, and study UI endpoints
  were offline at this check. The last logged Qdrant run indexed 18,045 passages
  and reused 1,748. Use the [indexer](#index-text-and-embeddings-in-qdrant) and
  [graph import](#import-into-neo4j) to bring the services up to date with newer
  corpus material. Saturn's FastEmbed endpoint was reachable. The study UI's
  configured Ollama endpoints on Saturn and Jupiter were unavailable during
  the vision run.

## Setup

To set up a new machine, clone the GitHub repository and enter the checkout.

```bash
git clone https://github.com/brianwilcken/lds-study-graph.git
cd lds-study-graph
```

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Local research workspace

Create the first account from the checkout before opening the workspace.
The command prompts for a password of 15 to 256 characters.

```bash
.venv/bin/python -m scraper.study_ui.auth create your-username elevated
```

```bash
docker compose up -d --wait neo4j qdrant
.venv/bin/python -m uvicorn scraper.study_ui.app:app --host 127.0.0.1 --port 8080
```

Open [the study workspace](http://127.0.0.1:8080), sign in, choose your sources,
and ask a question. The workspace uses [NEPTUNE](#serve-embeddings-on-neptune) for
dense BGE-M3 and sparse SPLADE++ embeddings. Jupiter serves dense embeddings
if NEPTUNE's Ollama request fails and Jupiter has the same BGE-M3 model
digest as the Qdrant index. Qdrant combines the two
rankings with reciprocal rank fusion. The workspace displays those matches
before looking up their entities in Neo4j.

With **Follow graph connections** enabled, choose **Effort** independently
of **Model**. Low follows one relationship using the fast path. Medium scores
up to three hops in 45 seconds and High scores up to five in 120 seconds.
These limits cover graph exploration after Qdrant. The search may finish
early. **Follow connections into other sources** lets the graph bring in
passages from other published collections available to your account.
The initial search always uses just the checked sources.

Ask shows the current hop, completed batches, active workers and new evidence.
Select a connection to inspect its supporting passages with an elevated account.
**Stop exploration** keeps the results so far, including completed batches in
the current hop, and starts the cited answer. The same Gemma model ranks the
connections and writes commentary. Each paragraph appears after its citation
numbers resolve to displayed passages. Read the linked excerpts to check the
claims. If commentary fails, the passages and graph remain available.

See the [design and evaluation questions](AGENTIC-RETRIEVAL.md) and the
[pilot results and reproduction commands](RETRIEVAL-EVALUATION.md).

The source picker lists collections after their passages are indexed in Qdrant
and their extraction is published in Neo4j. Check the **Imports** page for
queued material. Use the [indexing command](#index-text-and-embeddings-in-qdrant)
to populate Qdrant and the [graph import](#import-into-neo4j) to load Neo4j.
Live results display source text, relationship evidence, and links to the
original publications. The live graph inspector is read-only.

Use the workspace’s **Imports** page with an elevated account to drop files and track text
preparation, graph extraction, Qdrant, and Neo4j. The desktop drop folder
feeds the same pipeline. See the [import runbook](OPERATIONS.md#import-files-from-the-drop-folder).
On Ceres, run `bash scripts/start_import_pipeline.sh` to start the pipeline.
The historical conference reports resume through this queue.

### Accounts and roles

| Role | Access |
| --- | --- |
| `normal` | Ask, including graph-assisted answers and Connections within Ask. |
| `elevated` | Ask, the Graph inspector, Imports, and Ask access to the Imported files collection. |

Manage accounts on the machine hosting the workspace. Run these commands as
the same OS user as the web service. Use the same `LDS_STUDY_AUTH_DB` path if
the service overrides the default `data/study-auth.sqlite3`.

```bash
.venv/bin/python -m scraper.study_ui.auth create reader normal
.venv/bin/python -m scraper.study_ui.auth list
.venv/bin/python -m scraper.study_ui.auth set-password reader
.venv/bin/python -m scraper.study_ui.auth set-role reader elevated
.venv/bin/python -m scraper.study_ui.auth remove reader
```

Accounts are provisioned through the command line. Sessions last up to 24 hours.
Changing a password or role, or removing an account, revokes its sessions.
Restart Uvicorn after updating the checkout so the API and browser UI use the same version.
For Jupiter, keep Uvicorn bound to `127.0.0.1` and use HTTPS at Cloudflare.
Create the first elevated account on Jupiter using the same command above.

### Service configuration

| Environment variable | Default |
| --- | --- |
| `LDS_STUDY_OLLAMA_URL` | `http://192.168.68.59:11434` |
| `LDS_STUDY_OLLAMA_FALLBACK_URL` | Cluster fallback order |
| `LDS_STUDY_FASTEMBED_URL` | `http://192.168.68.59:8001` |
| `LDS_STUDY_COMMENTARY_URL` | `http://192.168.68.70:11434` |
| `LDS_STUDY_COMMENTARY_MODEL` | `gemma4:e4b` |
| `LDS_STUDY_ASK_WAIT_SECONDS` | `180` |
| `LDS_STUDY_QDRANT_URL` | `http://127.0.0.1:6333` |
| `LDS_STUDY_QDRANT_COLLECTION` | `lds_passages` |
| `LDS_STUDY_NEO4J_URL` | `http://127.0.0.1:7474` |
| `LDS_STUDY_NEO4J_DATABASE` | `neo4j` |
| `LDS_STUDY_NEO4J_AUTH_FILE` | `data/neo4j/auth.txt` in the repository |
| `LDS_STUDY_AUTH_DB` | `data/study-auth.sqlite3` in the repository |

Dense and sparse query encoding default to Neptune, Callisto, Saturn, Jupiter,
Venus, then Pluto. Set `LDS_STUDY_OLLAMA_FALLBACK_URL` to override the dense
fallback or to an empty value to use only the primary Ollama endpoint.
To open the sample session with its removal preview without connecting to any
services, start Uvicorn with `LDS_STUDY_MODE=sample`.

### Commentary workers

Install the models offered by Ask on each worker with `ollama pull gemma4:e4b`,
`ollama pull gemma4:12b`, and `ollama pull gemma4:26b`. The workspace requests
16,384 tokens of context on E4B and 12B and 8,192 on 26B. It shares an
excerpt budget across the displayed passages, with up to 2,600 characters each.
Run `ollama ps` on the worker shown in Ask to check its loaded models.
[Ollama model loading](https://docs.ollama.com/faq#how-does-ollama-handle-concurrent-requests)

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
.venv/bin/python -m scraper topics data/all-2026.json -k 8 -o data/topic-results/topics-2026.json

# Also generate an interactive pyLDAvis HTML visualization
.venv/bin/python -m scraper topics data/all-2026.json -k 8 --viz data/topic-results/topics-2026.html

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
  "author": "Dallin H. Oaks",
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
- `scraper/knowledge_graph.py` — knowledge graph extraction with Ollama
- `scraper/__main__.py` — CLI entry point
- `tests/` — Unit tests

## Topic Modeling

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

## Knowledge Graph

Use an Ollama endpoint that this machine can reach. Its `/api/tags` response
should include `gemma4:31b`, the default model. Start with a few chunks from a
single conference to check the extracted entities and relationships.

```bash
.venv/bin/python -m scraper.knowledge_graph data/all-talks.json \
  --ollama-url http://jupiter:11434 --conference 2026/04 --limit-chunks 5
```

Replace `jupiter` with the Ollama host's reachable address. Omit
`--conference` and `--limit-chunks` to process the full corpus. The extractor
removes shared conference navigation, splits talks into overlapping chunks,
and requests typed entities and directed relationships as structured JSON.

The output directory defaults to `data/knowledge-graph`. It contains
`knowledge-graph.json` with nodes, edges, and source talks. Mentions and
relationship evidence include quotations and zero-based character offsets
into the original talk bodies, with exclusive end offsets. Entity names are
matched by normalized spelling and type.

Successful chunks are checkpointed in `extractions.sqlite3`. Rerun with the
same output directory, model, and chunk settings to reuse completed
extractions. The JSON report records how many chunks were processed and how
many were in the selected conference or corpus.

### Backfill from the newest conference

Run this from the repository root on Ceres to resume or retry the backfill.
The command lists the four configured Gemma 4 26B hosts and reuses the chunks
previously extracted with Gemma 4 31B. The lock is shared with the earlier 2026 run.

```bash
mkdir -p data/knowledge-graph
setsid -f flock --verbose -n -F data/knowledge-graph/2026-run.lock \
  bash -c 'printf "%s\n" "$$" > data/knowledge-graph/backfill.pid
    exec .venv/bin/python -u -m scraper.knowledge_graph data/all-talks.json \
      --newest-first --model gemma4:26b \
      --ollama-url http://192.168.68.70:11434 \
      --ollama-url http://192.168.68.68:11434 \
      --ollama-url http://192.168.68.57:11434 \
      --ollama-url http://192.168.68.58:11434 \
      --reuse-checkpoint gemma4:31b 17ba34c06c801ba22f6047bab21ced9429c6d43e0e42ecf339b0f3e5a61e8d97 \
      --output-dir data/knowledge-graph' \
  >> data/knowledge-graph/backfill.log 2>&1 </dev/null
```

`--newest-first` runs conferences in descending date order and publishes
`knowledge-graph-backfill.json` after each completed conference. The file
includes all conferences processed so far. Each successful chunk is saved
to `extractions.sqlite3`, including chunks from a conference in progress.
The extractor adjusts sampling when Ollama reports a repeated-token error.
After retries, it logs and defers isolated extraction failures, records them
in `failed_chunks` in the next graph export, and tries them again on restart.
Repeat `--ollama-url` to add servers. Each server takes one chunk at a time
from the same queue, so the faster server completes more chunks. The servers
must report the same model digest at startup. During a multi-server run, a
worker that loses its connection returns its chunk to the queue. The extractor
checks that worker every 30 seconds and resumes assigning work once it reports
the same model digest. Available workers keep processing. If all workers go
offline, the run waits for one to recover. Three consecutive chunk extraction
failures still stop the run with the checkpoint intact.
To see progress, run `tail -f data/knowledge-graph/backfill.log`. To stop
the job, verify the PID in `data/knowledge-graph/backfill.pid` belongs to
the running extractor, then send it `kill`. Rerun the same command to
continue using the saved extractions.
If the log reports that the launcher could not get the lock, check the
existing worker with `ps -p "$(cat data/knowledge-graph/backfill.pid)" -o pid,etime,args`.

When switching models mid-backfill, use `--model` for the new model and add
`--reuse-checkpoint MODEL DIGEST` with the previous model and its full digest
from the backfill graph. The run uses that model's saved results for chunks
missing from the new model's cache. The export records the reused chunk IDs
in `reused_checkpoint`. Include both options on later restarts.

### Extract entities and relationships from the prepared corpus

Run from the repository root. This uses the prepared passages in `corpus.json`,
including the standard works, *Jesus the Christ*, and the additional collections
below. The extraction uses the same passage IDs as Qdrant, keeps a separate
checkpoint, and publishes its graph under `data/knowledge-graph/corpus` after
each collection. Pluto is handling extraction during the vision run. The
command retains all four Ollama endpoints so workers can rejoin when their
Ollama services are available again.

```bash
mkdir -p data/knowledge-graph/corpus
setsid -f flock -n -F data/knowledge-graph/corpus/run.lock \
  .venv/bin/python -u -m scraper.knowledge_graph \
    --corpus data/retrieval/corpus.json --model gemma4:26b \
    --ollama-url http://192.168.68.70:11434 \
    --ollama-url http://192.168.68.68:11434 \
    --ollama-url http://192.168.68.57:11434 \
    --ollama-url http://192.168.68.58:11434 \
  >> data/knowledge-graph/corpus/run.log 2>&1 </dev/null
```

Rerun the command to reuse completed extractions. Add `--limit-chunks` and
point `--output-dir` at a separate directory for a pilot. Follow the full run
with `tail -f data/knowledge-graph/corpus/run.log`.

You can load each published snapshot while extraction continues.
[Update Neo4j from the latest corpus extraction](#update-neo4j-from-the-latest-corpus-extraction).

#### Historical works in the corpus

- *Journal of Discourses* uses all 26 volumes of Ben Crowder’s Wikisource-based
  EPUBs, staged as `data/retrieval/sources/journal-of-discourses/volume-NN.epub`.
  The corresponding `volume-NN-index.html` files are the Wikisource volume
  indexes. The builder retains the discourse title and speaker, and uses the
  original page range and direct link when it can identify the entry in the index.
  [EPUB editions and credits](https://bencrowder.net/journal-of-discourses/) ·
  [Wikisource volume indexes](https://en.wikisource.org/wiki/Journal_of_Discourses)
- *Teachings of the Prophet Joseph Smith* uses the 1940 second edition of
  Joseph Fielding Smith’s compilation. The Internet Archive OCR and pagination
  are staged as `ocr.xml` and `scandata.xml` under
  `data/retrieval/sources/teachings-of-the-prophet-joseph-smith`. Passages link
  to the printed page in the scan.
  [Internet Archive edition](https://archive.org/details/teachingsofproph00smit)

Run `.venv/bin/python -m scraper.build_corpus` to rebuild from the staged
sources. The builder appends these collections with their own stable IDs.
Rerun the extraction and Qdrant indexing commands to pick up the additions
and reuse saved work. An active extraction reads the corpus at startup.

#### Additional publisher sources

The corpus builder also reads the staged HTML ZIPs under
`data/retrieval/sources/additional-church/`. These include the Bible
Dictionary, Guide to the Scriptures, Joseph Smith Translation Appendix,
Topical Guide, *Saints* volumes 1–3, *Preach My Gospel*, the 2024–2026
*Come, Follow Me* manuals, and *Teachings of Presidents of the Church:
Joseph Smith*. Passages link to the publisher's chapter or entry. The
publisher's section path determines the passage ID, including when two
sections share a title. The new collections follow the existing collections
in the extraction queue.

#### Transcribe historical conference scans with Docling

The scan manifest is
`data/retrieval/sources/additional-church/conference-reports/scan-downloads.json`.
It records the archived PDF, checksum, and page-image archive when available.
The transcription command defaults to Granite Docling V2 500M and supports
Granite Docling V2 2B via `--preset granite_docling_v2_2b`. Both read the
PDF page images.
[Docling VLM pipeline](https://docling-project.github.io/docling/usage/model_catalog/)

Install Docling in an isolated CPU environment. Run these commands from the
repository root.

```bash
python3 -m venv --without-pip data/retrieval/docling-venv
.venv/bin/python -m pip --python data/retrieval/docling-venv/bin/python install \
  --index-url https://download.pytorch.org/whl/cpu torch torchvision
.venv/bin/python -m pip --python data/retrieval/docling-venv/bin/python install \
  docling 'transformers>=5.23'
```

Run one page first. The first conversion downloads model weights into the
cache below. The output directory contains Markdown, Docling JSON with page
provenance, and a record of the scanned source and model.

```bash
HF_HOME="$PWD/data/retrieval/docling-cache" \
  data/retrieval/docling-venv/bin/python -m scraper.transcribe_conference_reports \
  --report conferencereport1880a --pages 7 7
```

Omit `--pages` to process a whole report or omit both filters to process all
reports in the manifest. The command reuses successfully saved conversions
that match the scan and model configuration. Transcriptions are staged under
`conference-reports/docling/` for review before corpus ingestion.

For a GPU run, copy the scan manifest and its `scans/` directory together
to the GPU host. Install a CUDA build of PyTorch in the Docling environment
there. Pass `--device cuda` to require GPU inference and use `--manifest` if
you stored the scans outside the default repository path.
[PyTorch installation](https://pytorch.org/get-started/locally/)

Run a 2B pilot on a GPU host from the repository root. Install Docling with
V2 preset support and Transformers 5.23 or newer in the GPU environment.
The first run downloads the 2B weights. The separate output directory keeps
both models' transcriptions available for comparison.
[Granite Docling V2 2B model card](https://huggingface.co/ibm-granite/granite-docling-v2-2b)

```bash
HF_HOME="$PWD/data/retrieval/docling-cache" \
  data/retrieval/docling-venv/bin/python -m scraper.transcribe_conference_reports \
  --device cuda --preset granite_docling_v2_2b \
  --report conferencereport1897sa --pages 5 5 \
  --output-dir data/retrieval/docling-pilot-2b
```

#### Run the historical vision queue on multiple GPUs

The coordinator keeps the queue and completed transcriptions in SQLite. The
workers read local copies of the scans and use Granite Docling V2 2B through
either local CUDA or a vLLM endpoint. Use a persistent host for the coordinator.
Workers can join while a queue is running.

##### Monitoring the Ceres vision queue

Ceres runs the coordinator at `http://127.0.0.1:8078` and all three worker
processes locally. Each worker sends page images to its assigned GPU host.

| Worker | vLLM endpoint |
| --- | --- |
| `jupiter` | `http://192.168.68.70:8002` |
| `saturn` | `http://192.168.68.68:8002` |
| `venus` | `http://192.168.68.57:8002` |

```bash
.venv/bin/python -m scraper.conference_vision_queue status
tail -F data/retrieval/vision-run/{coordinator,jupiter,saturn,venus}.log
```

Completed ranges live in SQLite. The export command below writes their
Markdown, Docling JSON, and provenance to `data/retrieval/vision-transcriptions/`.
For Jupiter's LAN binding and deployment checks, see [the Jupiter vLLM runbook](JUPITER-VLLM.md).

##### Initialize and run the queue

The staged queue is `data/retrieval/sources/additional-church/conference-reports/vision-queue.sqlite3`.
To create it from the manifest, run the initialization command in the Docling
environment. It verifies the scan checksums and creates eight-page ranges.
An identical initialization preserves completed ranges.

```bash
data/retrieval/docling-venv/bin/python -m scraper.conference_vision_queue init
.venv/bin/python -m scraper.conference_vision_queue status
```

For a pilot, use a separate database and add `--report conferencereport1897sa
--pages 5 5` to `init`. Put `--db data/retrieval/docling-pilot.sqlite3`
before the subcommand on each coordinator command for that pilot.

On the coordinator, create a token file once and copy it to each worker.
Allow TCP port 8078 from the workers on the private LAN. For a coordinator
on a host with a direct LAN interface, bind to that interface's address.

```bash
(umask 077
  set -o noclobber
  .venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))' > data/retrieval/vision-token
)
export CONFERENCE_VISION_TOKEN_FILE="$PWD/data/retrieval/vision-token"
.venv/bin/python -m scraper.conference_vision_queue serve --host 0.0.0.0
```

When worker processes run on Ceres alongside the coordinator, serve on
`127.0.0.1` and use `--url http://127.0.0.1:8078`. When worker processes run on
other LAN machines, publish the coordinator port from Ceres's Windows host
to its WSL 2 address. Use Administrator PowerShell on Ceres and refresh the
forward if the WSL address changes after a reboot.
[Microsoft WSL networking](https://learn.microsoft.com/en-us/windows/wsl/networking#accessing-a-wsl-2-distribution-from-your-local-area-network-lan)

```powershell
$lanIp = '192.168.68.69'
$wslIp = (wsl.exe -d Ubuntu -- hostname -I).Trim().Split(' ')[0]
netsh interface portproxy add v4tov4 listenaddress=$lanIp listenport=8078 connectaddress=$wslIp connectport=8078
New-NetFirewallRule -DisplayName 'Conference Vision Queue' -Direction Inbound -Action Allow `
  -LocalAddress $lanIp -Protocol TCP -LocalPort 8078 -Profile Private -RemoteAddress LocalSubnet
```

On each GPU worker, copy the scan manifest and its `scans/` directory and
place the token file at `data/retrieval/vision-token`. Create the worker
environment with `python3 -m venv data/retrieval/docling-venv` and install
CUDA PyTorch into it with the installer linked above. Install the pinned
Docling and Transformers versions next. The first conversion downloads
the pinned IBM model revision. Point `--url` at the coordinator's LAN
address.

```bash
data/retrieval/docling-venv/bin/python -m pip install 'docling==2.158.0' 'transformers==5.27.0'
export HF_HOME="$PWD/data/retrieval/docling-cache"
export CONFERENCE_VISION_TOKEN_FILE="$PWD/data/retrieval/vision-token"
data/retrieval/docling-venv/bin/python -u -m scraper.conference_vision_queue \
  worker --url http://192.168.68.69:8078
```

Each worker renews its lease while it transcribes. If it drops offline, an
available worker can reclaim its range after five minutes without a renewal.
Restart the coordinator against the same local database to resume after a
reboot. Use `status` to see ranges that reached the retry limit and
`retry-failed` after resolving the cause.

```bash
.venv/bin/python -m scraper.conference_vision_queue export \
  --output-dir data/retrieval/vision-transcriptions
```

The export includes Markdown, Docling JSON and provenance for each completed
range. Compare representative pages against the scans, the Internet Archive
OCR and Pulpit Vault's talk text before corpus ingestion.
[Pulpit Vault methodology](https://pulpit.restorationcommons.org/error-rate/)

#### Run vLLM as a reusable Docker service

`compose.vllm.yaml` runs the official vLLM OpenAI-compatible server with
one NVIDIA GPU, a persistent cache, and a health check. The default model
is the pinned Granite Docling V2 2B revision used by the vision queue.
Use a host with a free GPU and a driver compatible with the image's
CUDA 13.2 runtime. Windows hosts use a Linux Docker engine with WSL 2 GPU
support.
[vLLM v0.35.0 release](https://github.com/vllm-project/vllm/releases/tag/v0.35.0) ·
[vLLM Docker setup](https://docs.vllm.ai/en/stable/deployment/docker/)

```bash
docker compose -f compose.vllm.yaml up -d --wait --wait-timeout 900
curl -fsS http://127.0.0.1:8002/v1/models
```

Use `http://127.0.0.1:8002/v1` as the base URL in an OpenAI-compatible
client and use the ID returned by `/v1/models` as the model name. The
service binds to loopback by default. For a LAN client, set
`VLLM_BIND_ADDRESS` and `VLLM_API_KEY` in a private Compose env file,
restrict port 8002 to the client hosts, and use the same key in the
client. Pass the file with `docker compose --env-file PATH -f
compose.vllm.yaml` when starting the service.

The vision worker can send page images to a local or remote vLLM service.
Set `CONFERENCE_VISION_TOKEN_FILE` as above. If the vLLM server uses an API
key, export `VLLM_API_KEY` in the worker environment too.
The worker checks that the API advertises the exact queued model
revision before taking work. It renders PDFs and assembles Docling
documents locally while vLLM handles inference.

```bash
data/retrieval/docling-venv/bin/python -u -m scraper.conference_vision_queue \
  worker --name jupiter --url http://127.0.0.1:8078 --vllm-url http://192.168.68.70:8002
```

This example runs on Ceres. Select the name and endpoint for the GPU host
you want to join.

Run the coordinator against the pilot database first. Use a separate
pilot database for each backend when benchmarking the same pages.
Completed ranges record the inference backend and, for vLLM, the number
of parallel page requests. Tune `VLLM_MAX_NUM_SEQS`,
`VLLM_MAX_NUM_BATCHED_TOKENS`, and `VLLM_GPU_MEMORY_UTILIZATION` in Compose
and `--vllm-concurrency` on the worker using timings and peak VRAM from
the pilot.

To serve another model, set `VLLM_MODEL`, `VLLM_MODEL_REVISION`, and
`VLLM_MODEL_IMPL` in the Compose env file. Set `VLLM_MODEL_REVISION=main`
for the model's default branch, `VLLM_MODEL_IMPL=auto` for vLLM's default
backend selection, and tune `VLLM_MAX_MODEL_LEN` for the available VRAM.
The same Compose service can then serve that model to other apps.

### Import into Neo4j

To run Neo4j locally with Docker Compose, create a password file and start
the service. The database uses a named volume and the password stays under
the Git-ignored `data/` directory. [Neo4j Docker Compose documentation](https://neo4j.com/docs/operations-manual/current/docker/docker-compose-standalone/)

```bash
(
  umask 077
  mkdir -p data/neo4j
  chmod 0700 data/neo4j
  if [ ! -e data/neo4j/auth.txt ]; then
    set -C
    python3 -c 'import secrets; print("neo4j/" + secrets.token_hex(24))' > data/neo4j/auth.txt
  fi
  chmod 0444 data/neo4j/auth.txt
)
docker compose up -d --wait
```

The directory limits access to the local owner. The file is readable by
Neo4j's container user through the Compose secret mount.

Open [Neo4j Browser](http://localhost:7474/) and sign in as `neo4j` with the
password after the slash in `data/neo4j/auth.txt`. The local Bolt address is
`bolt://localhost:7687`.

#### Update Neo4j from the latest backfill

From the repository root, generate the Cypher file from the latest published
snapshot and apply it to the running Neo4j service.

```bash
.venv/bin/python -m scraper.export_neo4j data/knowledge-graph/knowledge-graph-backfill.json \
  --talk-source data/all-talks.json &&
docker compose exec -T neo4j sh -c \
  'NEO4J_PASSWORD="$(cut -d/ -f2- "$NEO4J_AUTH_FILE")" cypher-shell --fail-fast -a bolt://127.0.0.1:7687 -u neo4j -d neo4j' \
  < data/knowledge-graph/neo4j-import.cypher
```

Rerun this command as the backfill publishes more conferences. The import
uses stable IDs and `MERGE` to add or update records without duplicating them.
For a standalone extraction, pass `data/knowledge-graph/knowledge-graph.json`.

`--talk-source` recovers missing author metadata from the original talk text
while preserving the talk IDs used by the extraction checkpoint. Repeat it
with a JSON array of verified `url` and `author` pairs for bylines missing
from the archived text. If available, pass
`--talk-source data/knowledge-graph/talk-authors-verified.json` to include
locally verified bylines. Blank authors in an import preserve existing
author values in Neo4j.

You can also use a local Cypher Shell to connect to your Neo4j instance
with its address and database name. [Cypher Shell documentation](https://neo4j.com/docs/operations-manual/current/cypher-shell/)

```bash
cypher-shell -a neo4j://localhost:7687 -u neo4j -d neo4j \
  -f data/knowledge-graph/neo4j-import.cypher
```

The exporter uses stable IDs and reconciles known type conflicts before
writing the import. For example, it maps a `concept` named Jesus Christ to
the `person` entity and a `work` named John 3:16 to `scripture`. It combines
their mentions and supporting quotes. Ambiguous names such as the person
John and the book of John keep their separate identities.

Add `--reconciliation-report data/knowledge-graph/neo4j-reconciliation.json`
to see confirmed redirects and other names shared by multiple types. For a
database imported before reconciliation, add `--reconcile-existing` when
exporting a cumulative snapshot that covers the existing conference data.
The import writes the canonical graph first, then moves superseded nodes to
`:ConferenceEntityAlias` and links them with `:RECONCILED_INTO`. This keeps
their original IDs, types, and relationships available for audit.

Each `ConferenceEvidence` node links to its source talk and directly to the
subject and object of the supported claim. Its `predicate` describes the
relationship between those entities. The graph links alone can retrieve a
claim and its evidence.

```cypher
MATCH (talk:ConferenceTalk)<-[:FROM_CONFERENCE_TALK]-(evidence:ConferenceEvidence)
MATCH (subject:ConferenceEntity)<-[:EVIDENCE_SUBJECT]-(evidence)-[:EVIDENCE_OBJECT]->(object:ConferenceEntity)
RETURN subject.name, evidence.predicate, object.name, evidence.text, talk.title, talk.url
LIMIT 25;
```

#### Update Neo4j from the latest corpus extraction

Run this from the repository root on Ceres after setting up Neo4j above. It
loads nodes, relationships, and source evidence from the prepared corpus,
including the standard works, *Jesus the Christ*, and the other books and
resources. The extractor publishes a cumulative
`data/knowledge-graph/corpus/knowledge-graph-corpus.json` after each collection.
The most recent `Published` line in `data/knowledge-graph/corpus/run.log`
shows which collection the snapshot covers.

```bash
docker compose up -d --wait neo4j &&
.venv/bin/python -m scraper.export_neo4j \
  data/knowledge-graph/corpus/knowledge-graph-corpus.json &&
docker compose exec -T neo4j sh -c \
  'NEO4J_PASSWORD="$(cut -d/ -f2- "$NEO4J_AUTH_FILE")" cypher-shell --fail-fast -a bolt://127.0.0.1:7687 -u neo4j -d neo4j' \
  < data/knowledge-graph/corpus/neo4j-import.cypher
```

Rerun the full command when a newer snapshot is published. The exporter
regenerates the Cypher, and the import uses stable IDs and `MERGE` to add or
update records without duplication. Corpus and conference imports share
canonical entity IDs. `CorpusEvidence` links each supported claim to its source
passage through `FROM_CORPUS_CHUNK` and records offsets into the passage text.

To verify the import in Neo4j Browser, count the supporting evidence by collection.

```cypher
MATCH (document:CorpusDocument)-[:HAS_CHUNK]->(:CorpusChunk)<-[:FROM_CORPUS_CHUNK]-(evidence:CorpusEvidence)
RETURN document.collection AS collection, count(evidence) AS evidence_count
ORDER BY evidence_count DESC;
```

### FastEmbed sparse embeddings

Start the local SPLADE++ service with Docker Compose. The first start
downloads the model into the `fastembed-cache` volume.

```bash
docker compose up -d --wait fastembed
```

The endpoint accepts a batch of texts and returns sparse `indices` and
`values` in `data`. Set `input_type` to `passage` when indexing and `query`
when searching. Ollama serves BGE-M3 for dense embeddings. [SPLADE guide](https://qdrant.tech/documentation/fastembed/fastembed-splade/)

```bash
curl --fail-with-body -sS http://127.0.0.1:8001/v1/sparse-embeddings \
  -H 'Content-Type: application/json' \
  -d '{"input":["general conference and scripture study"],"input_type":"query"}'
```

#### Serve embeddings on NEPTUNE

NEPTUNE runs both embedding services in Windows on its Radeon RX 560.
Ollama uses Vulkan for BGE-M3. FastEmbed uses DirectML for SPLADE++ and
checks that its startup inference actually executes a DirectML operator.
Its health response reports `DmlExecutionProvider`.
[ONNX Runtime DirectML](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html)

To rebuild the FastEmbed environment, run these commands from a Windows
checkout with `uv` on PATH. The service uses a local copy of the same model
snapshot as the CPU container. [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/guides/cli)

```powershell
$root = Join-Path $env:LOCALAPPDATA 'LdsStudyGraph\FastEmbed'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $root 'managed-python'
$venv = Join-Path $root 'venv'
$python = Join-Path $venv 'Scripts\python.exe'
uv venv --python 3.13 $venv
uv pip install --python $python fastembed==0.8.0 onnxruntime==1.24.4 numpy==2.4.4 tokenizers==0.22.2 fastapi==0.135.2 uvicorn==0.42.0
uv pip uninstall --python $python onnxruntime
uv pip install --python $python onnxruntime-directml==1.24.4
& (Join-Path $venv 'Scripts\hf.exe') download Qdrant/Splade_PP_en_v1 `
  model.onnx config.json special_tokens_map.json tokenizer.json tokenizer_config.json `
  --revision 600ce23fd7611e71694fcf724f46778f1ad24c1c --local-dir (Join-Path $root 'model')
Copy-Item .\scripts\serve-neptune-fastembed.py $root
```

Use the Windows account that owns the Ollama model cache. From Administrator
PowerShell, run [`scripts/register-neptune-boot.ps1`](scripts/register-neptune-boot.ps1)
to register the `NEPTUNE FastEmbed Boot` and `NEPTUNE Ollama Boot` tasks.
They start in Session 0 at boot with S4U and retry if a server exits.
Task logs are under `%LOCALAPPDATA%\LdsStudyGraph`. The old Ollama Startup
shortcut is backed up there and the former WSL FastEmbed logon task is
disabled. [Windows Task Scheduler logon types](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-tsch/6daca1c9-6766-46f4-9378-5f5a9260c967)

From Administrator PowerShell, run
[`scripts/publish-neptune-embeddings.ps1`](scripts/publish-neptune-embeddings.ps1).
Both boot tasks listen directly on IPv4, including loopback. The script
allows Ceres (`192.168.68.69`) to reach NEPTUNE's LAN ports 11434 and 8001
through the Private firewall profile and removes the old forwards. Direct
listeners also accept traffic once Wi-Fi obtains its address at boot.
If the cluster addresses change, pass `-LanIp` and `-ClientIp` to update
the firewall rule and update the client URLs.
[Windows Firewall rules](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall/configure-with-command-line)

```powershell
Start-ScheduledTask -TaskName 'NEPTUNE Ollama Boot'
Start-ScheduledTask -TaskName 'NEPTUNE FastEmbed Boot'
ollama pull bge-m3:latest
curl.exe -fsS http://127.0.0.1:11434/api/tags
curl.exe -fsS http://127.0.0.1:8001/health
```

Ollama's runner uses an app-local `vulkan-1.dll` beside `llama-server.exe`
under `%LOCALAPPDATA%\Programs\Ollama\lib\ollama`. On this host, the
loader is a copy of the signed Windows driver file
`%SystemRoot%\System32\vulkan-1-999-0-0-0.dll`. After an Ollama update,
send a dense embedding request and check that `ollama ps` reports
`100% GPU` for `bge-m3:latest`. If the update removed the local loader
and the runner falls back to CPU, restore the verified copy and reload
the model. [Ollama Vulkan support](https://docs.ollama.com/gpu#vulkan-gpu-support)

The AMD utilities `clinfo.exe` and `AMDRSServ.exe` require `OpenCL.dll`.
NEPTUNE's AMD OpenCL driver package maps its signed `AMD_OpenCL64.dll` to
`System32\OpenCL.dll` and `AMD_OpenCL32.dll` to `SysWOW64\OpenCL.dll`.
Use the installed driver package to restore these files if Windows reports
them missing after servicing.

From Ceres, verify both URLs and compare the BGE-M3 digest from `/api/tags`
against `result.config.metadata.dense_model_digest` from the existing Qdrant
collection before switching it over. The indexer and study UI each enforce
the digest match.

```bash
curl -fsS --connect-timeout 5 http://192.168.68.59:11434/api/tags
curl -fsS --connect-timeout 5 http://192.168.68.59:8001/health
curl -fsS --connect-timeout 5 http://127.0.0.1:6333/collections/lds_passages
```

For an existing study UI checkout, set
`LDS_STUDY_OLLAMA_URL=http://192.168.68.59:11434` and
`LDS_STUDY_FASTEMBED_URL=http://192.168.68.59:8001` in its launch environment.

#### Run FastEmbed on Saturn

Saturn uses the native Windows DirectML service for SPLADE++. Run this from the
checkout in Administrator PowerShell under the account that owns the model cache.
The installer registers the `SATURN FastEmbed Boot` task and allows Ceres to
reach port `8001`.

```powershell
.\scripts\install-windows-sparse-embeddings.ps1 -LanIp 192.168.68.68
```

From Ceres, check that the endpoint reports `DmlExecutionProvider`.

```bash
curl -fsS --connect-timeout 5 http://192.168.68.68:8001/health
```

#### Optional CUDA container on Saturn

Use this procedure when selecting the CUDA container as an alternative to
DirectML. Disable and stop the `SATURN FastEmbed Boot` task before starting a
container on port `8001`.

Copy `compose.fastembed-saturn.yaml` to Saturn. It builds a CUDA-enabled
FastEmbed image and requests one NVIDIA GPU. Docker Desktop needs its WSL 2
backend and an NVIDIA driver with CUDA support. From the folder containing
the file, run the firewall command in Administrator PowerShell and start
the service. [Docker Desktop GPU setup](https://docs.docker.com/desktop/features/gpu/)

```powershell
New-NetFirewallRule -Name 'FastEmbed-from-Ceres' -DisplayName 'FastEmbed from Ceres' `
  -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8001 `
  -LocalAddress 192.168.68.68 -RemoteAddress 192.168.68.69
docker compose -f .\compose.fastembed-saturn.yaml up -d --build --wait --wait-timeout 600
```

If Saturn's LAN address changes, set `$env:SATURN_LAN_IP` to the new address
before running Compose. For an existing deployment, update the firewall rule
in Administrator PowerShell and recreate the container using the existing image.
The named volume retains the downloaded model.

```powershell
Set-NetFirewallRule -Name 'FastEmbed-from-Ceres' -LocalAddress 192.168.68.68
docker compose -f .\compose.fastembed-saturn.yaml up -d --force-recreate --wait --wait-timeout 600
docker compose -f .\compose.fastembed-saturn.yaml ps
```

Use the same LAN address for the firewall rule and the requests from Ceres.
`docker compose ps` should show `192.168.68.68:8001->8000/tcp` with the default address.

From Ceres, confirm the health response shows `CUDAExecutionProvider` in
`sparse_provider` and test an embedding request.

```bash
curl -fsS --connect-timeout 5 http://192.168.68.68:8001/health
curl -fsS --connect-timeout 5 http://192.168.68.68:8001/v1/sparse-embeddings \
  -H 'Content-Type: application/json' \
  -d '{"input":["general conference and scripture study"],"input_type":"passage"}'
```

After the test passes, stop the existing indexer on Ceres and rerun it with
`--fastembed-url http://192.168.68.68:8001`. The indexer reuses the existing
Qdrant collection and its completed points.

#### Start Saturn's Ollama before Windows sign-in

Copy `scripts/register-saturn-startup.ps1` to a local Windows folder on Saturn.
Run it in Administrator PowerShell under the Windows account that installed
Ollama and registered the `Ubuntu` WSL distro. Enter that account's password
in the credential prompt.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\register-saturn-startup.ps1
```

The `Saturn Ollama` task runs `ollama serve` at system startup using that
account's model directory and environment. Use `-OllamaPath` if the executable
is outside the standard user installation directory. Disable Ollama's sign-in
startup entry in Windows **Settings → Apps → Startup** so the boot task owns
the server. [Ollama environment settings](https://docs.ollama.com/faq#setting-environment-variables-on-windows)

#### Optional CUDA container startup before Windows sign-in

Docker Desktop starts at sign-in. To run FastEmbed at boot, move the Compose
project to Docker Engine inside Saturn's `Ubuntu` WSL 2 distro. In Saturn
PowerShell, save the existing FastEmbed image while Docker Desktop is running.
[Docker Desktop startup settings](https://docs.docker.com/desktop/settings-and-maintenance/settings/)

```powershell
docker image save --output "$env:USERPROFILE\saturn-fastembed.tar" saturn-fastembed-fastembed
```

In Docker Desktop, disable WSL integration for the Ubuntu distro and disable
the start-at-sign-in setting. Release port 8001 by stopping the Desktop
container from Windows PowerShell, then quit Docker Desktop from the tray.

```powershell
docker.exe --context desktop-linux stop saturn-fastembed-fastembed-1
```

In Ubuntu, add
`systemd=true` under `[boot]` in `/etc/wsl.conf`. On Saturn, add
`networkingMode=mirrored` under `[wsl2]` in
`%USERPROFILE%\.wslconfig` so Ubuntu can publish on Saturn's LAN address.
Merge the entries into any existing sections. Run `wsl.exe --shutdown` from
PowerShell, then reopen Ubuntu. [WSL systemd](https://learn.microsoft.com/windows/wsl/systemd) · [WSL mirrored networking](https://learn.microsoft.com/windows/wsl/networking#mirrored-mode-networking)

Inside Ubuntu, install Docker Engine with its Compose plugin from Docker's
Ubuntu repository. Install the NVIDIA Container Toolkit and configure it
for Docker. Then load the exported image and start FastEmbed from the
repository. The new engine creates its model cache during the first startup.
[Docker Engine installation](https://docs.docker.com/engine/install/ubuntu/) · [NVIDIA Container Toolkit installation](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)

```bash
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
sudo docker info --format '{{.OperatingSystem}}'
```

Confirm the engine reports Ubuntu before loading the image. If the socket
is missing, run `sudo systemctl start docker`. If the daemon is already
active and the socket path is still missing, run
`sudo systemctl restart docker.socket docker.service` to recreate it.
A missing `docker.service` means the Ubuntu Docker Engine still needs to be
installed.

```bash
sudo docker image inspect saturn-fastembed-fastembed:latest >/dev/null 2>&1 ||
  sudo docker load -i /mnt/c/Users/bmwin/saturn-fastembed.tar
cd ~/lds-conference-scraper
sudo docker compose -f compose.fastembed-saturn.yaml up -d --no-build --wait --wait-timeout 600
```

From Ceres, check `http://192.168.68.68:8001/health`. If Ubuntu reports the
container healthy and Ceres cannot connect, allow Ceres through the WSL
Hyper-V firewall in Administrator PowerShell.
[Hyper-V firewall rules](https://learn.microsoft.com/windows/security/operating-system-security/network-security/windows-firewall/hyper-v-firewall)

```powershell
New-NetFirewallHyperVRule -Name 'Saturn-FastEmbed-from-Ceres' -DisplayName 'Saturn FastEmbed from Ceres' `
  -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Direction Inbound -Action Allow `
  -Protocol TCP -LocalPorts 8001 -LocalAddresses 192.168.68.68 -RemoteAddresses 192.168.68.69
```

Register the boot task from Administrator PowerShell. Use the Ubuntu path
printed by `pwd` in the repository as `-WslRepoPath`.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\register-saturn-startup.ps1 `
  -WslDistro Ubuntu -WslRepoPath /home/bmwin/lds-conference-scraper
```

The `Saturn FastEmbed` task keeps WSL running after Compose reports the
container healthy. Test both ports from Ceres after reboot while Saturn is
still at the Windows sign-in screen. FastEmbed's health response should
report `CUDAExecutionProvider`.

```bash
curl -fsS --connect-timeout 5 http://192.168.68.68:11434/api/tags
curl -fsS --connect-timeout 5 http://192.168.68.68:8001/health
```

### Index text and embeddings in Qdrant

Run the indexer from the repository root on Ceres. The pilot indexes four
conference chunks and four prepared corpus chunks in `lds_passages`.

```bash
docker compose up -d --wait qdrant
.venv/bin/python -m scraper.index_qdrant \
  --talks data/all-talks.json --corpus data/retrieval/corpus.json \
  --ollama-url http://192.168.68.59:11434 \
  --fastembed-url http://192.168.68.59:8001 --limit-per-source 4
```

Drop `--limit-per-source 4` to index all the supplied passages. Supply only
`--talks` or `--corpus` to index one input. To regenerate `corpus.json` from
the staged scripture and book sources, run `.venv/bin/python -m scraper.build_corpus`.
If Windows can reach Ollama but Python in WSL cannot, add `--ollama-via-windows`.

Each point stores the original text and source metadata with a 1,024-value
BGE-M3 `dense` vector and a SPLADE++ `sparse` vector. For long passages the
indexer combines the maximum weight for each term across smaller windows.
The `chunk_id` and `talk_id` payload fields let conference results link to
Neo4j. FastEmbed processes the sparse windows in small batches to limit
memory use. Rerunning skips points whose text and metadata already match.
Use a new `--collection` name if you change embedding models.

```bash
curl --fail-with-body -sS http://127.0.0.1:6333/collections/lds_passages
```

## Notes

- The site uses ISO-8859-1 encoding; the client forces UTF-8.
- Talk pages are React-rendered but include useful `<meta>` and `<article>` tags server-side.
- Rate limiting is built in to avoid overwhelming the server.
