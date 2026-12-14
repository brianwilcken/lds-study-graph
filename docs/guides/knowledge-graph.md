# Knowledge Graph

[Documentation](../README.md#guides)

Start with [downloaded talks](conference-talks.md) or skip to the
[prepared corpus](#extract-entities-and-relationships-from-the-prepared-corpus)
for scriptures and books. After extraction, [import the graph into Neo4j](neo4j.md)
and [index the matching passages in Qdrant](qdrant.md).

## Extract a sample from one conference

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

## Backfill from the newest conference

Run this from the repository root on Jupiter to resume or retry the backfill.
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

## Extract entities and relationships from the prepared corpus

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
[Update Neo4j from the latest corpus extraction](neo4j.md#update-neo4j-from-the-latest-corpus-extraction).

### Historical works in the corpus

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

### Additional publisher sources

The corpus builder also reads the staged HTML ZIPs under
`data/retrieval/sources/additional-church/`. These include the Bible
Dictionary, Guide to the Scriptures, Joseph Smith Translation Appendix,
Topical Guide, *Saints* volumes 1–3, *Preach My Gospel*, the 2024–2026
*Come, Follow Me* manuals, and *Teachings of Presidents of the Church:
Joseph Smith*. Passages link to the publisher's chapter or entry. The
publisher's section path determines the passage ID, including when two
sections share a title. The new collections follow the existing collections
in the extraction queue.
