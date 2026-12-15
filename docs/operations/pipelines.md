# Start and stop pipeline jobs

[Documentation](../README.md#operations)

See [the Jupiter migration runbook](jupiter-migration.md) for the host cutover.
For initial setup, see [Pluto SSH access](pluto-ssh.txt),
[historical scan transcription](historical-scans.md), and
[embedding services](embeddings.md).

Run these commands in Bash from the repository root on Jupiter. Paste these two
functions once per shell. Start commands run in the background and reuse the
existing checkpoints. Stop commands preserve saved work.

```bash
start_job() {
  local lock=$1 log=$2
  shift 2
  mkdir -p "$(dirname "$log")" || return
  setsid -f flock -n -F --verbose "$lock" bash -c '
    printf "%s\n" "$$" > "$1" || exit 1
    shift
    exec "$@"
  ' bash "${log%.log}.pid" "$@" >> "$log" 2>&1 </dev/null
}

stop_job() {
  local pid
  while read -r pid; do
    if [[ /proc/$pid/cwd -ef . ]]; then
      kill -TERM "$pid"
    fi
  done < <(pgrep -f -- "^(\.venv|data/retrieval/docling-venv)/bin/python -u -m $1")
}
```

## Remove or restore a worker during a run

Open **Cluster Workers** on Jupiter's Windows desktop, or run this from the
repository root in WSL.

```bash
python3 -m scripts.worker_pools
```

1. Find the machine under the correct job. Enter its number and confirm with
   `y`. Each entry controls one assignment.
2. **Draining** means the current extraction chunk, embedding batch or
   Docling page range is finishing. Wait for **Removed** before repurposing
   the machine. Check for other assignments on the same machine.
3. To restore it to that job, select its number again and confirm.
   Press Enter to refresh or `Q` to close. Use `--once` for a snapshot.

**Ask** uses the same host reservations for ranking, commentary and query
encoding. Medium and High use a LangGraph workflow in the FastAPI process.
Each hop reads up to 12 relationships per seed and ranks up to four batches
of six candidates. A host handles one batch at a time across searches.
Only hosts advertising the requested model receive inference requests. When
a host fails, another can take the batch within the hop deadline. The six
strongest supported relationships per hop can contribute evidence. Only new
branches advance. A hop may time out before the overall exploration deadline.

Commentary prefers Jupiter when available. Ask can reserve a busy worker
while its current assignment finishes. The **Cluster Workers** menu shows
the reservation. Set `LDS_STUDY_ASK_WAIT_SECONDS` to change the default
180-second wait for a commentary worker.

Run one Uvicorn process for the study UI. The active search IDs for Stop
are local to that process. The host reservations use the shared SQLite
registry on Jupiter. The browser posts `effort`, `expand`, `model` and
`follow_other_sources` with the question and collections to
`/api/search/stream`. Each newline contains one JSON event. The initial
`retrieval` event includes a `search_id` when graph work is enabled. POST
that ID as `{"search_id":"…"}` to `/api/search/stop` with the same account
and the usual study request header. Keep the original stream open for
`hop` snapshots, the `writing` transition and cited paragraphs.

Closing the window leaves the selection in effect. Removing every worker
pauses remaining work until you restore one. A job restart uses the workers
in its launch command. No remote services are stopped or models unloaded.
**Waiting for Ollama** means the extractor will retry that worker automatically.
Removing it also suspends those checks. Docling entries represent individual
worker processes launched by the coordinator, each controlling its own page requests.

## Jupiter's desktop cluster tools

**Cluster Status** checks worker services, Windows sessions, and Jupiter's
web, database, and import runners. **Cluster Workers** uses Jupiter's live
assignment registry. **Cluster Shutdown** can power off Saturn, Venus, Pluto,
Neptune, or Callisto individually or together. Jupiter handles the commands
and stays online.

To reinstall the shortcuts, run this in Jupiter PowerShell as the desktop user.

```powershell
$installer = wsl.exe --distribution Ubuntu --user bmwin --exec /usr/bin/cat /home/bmwin/lds-study-graph/scripts/install-cluster-shortcuts.ps1
if ($LASTEXITCODE -ne 0) { throw 'Could not read the cluster shortcut installer.' }
& ([scriptblock]::Create($installer -join [Environment]::NewLine))
```

## Enable SSH on a Windows worker

On Jupiter in Ubuntu, read `~/.ssh/lds_cluster.pub`. Copy only the public
key line. On the worker, use Administrator PowerShell in the Windows checkout.
The setup script installs or reuses OpenSSH, enables automatic startup, and
adds the coordinator key to the shared administrator key file. The default
coordinator address is `192.168.68.70`. Use `-CoordinatorAddress` to override it.
[Windows OpenSSH key management](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_keymanagement)

```powershell
$key = Read-Host 'Paste the public key from Jupiter'
.\scripts\enable-cluster-ssh.ps1 -CoordinatorPublicKey $key
```

If Windows cannot find the optional feature package, append
`-AllowPreviewFallback` to allow the checksum-pinned x64 Win32-OpenSSH Preview
installer. The script prints the host fingerprint. Compare it at the first
connection from Jupiter. [Win32-OpenSSH release](https://github.com/PowerShell/Win32-OpenSSH/releases/tag/10.4.0.0p1-Preview)

```bash
ssh -o UserKnownHostsFile=~/.ssh/lds_cluster_known_hosts -o HostKeyAlgorithms=ssh-ed25519 -o PreferredAuthentications=publickey \
  -o IdentitiesOnly=yes -i ~/.ssh/lds_cluster bmwin@192.168.68.57 hostname
```

### Administer the workers from Jupiter

Jupiter's Ubuntu `bmwin` account has its own `~/.ssh/lds_cluster` identity
and verified `~/.ssh/lds_cluster_known_hosts` file for Saturn, Venus, Pluto,
Neptune, and Callisto. The cluster scripts use these paths automatically.
Each worker has a dedicated `LdsClusterSshFromJupiter` firewall rule for
TCP 22 and accepts the Jupiter key from `192.168.68.70`.

```bash
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 \
  -o UserKnownHostsFile=~/.ssh/lds_cluster_known_hosts -o IdentitiesOnly=yes \
  -i ~/.ssh/lds_cluster bmwin@192.168.68.68 hostname
```

Jupiter can reach Ollama on TCP 11434 and FastEmbed on TCP 8001 on the same
five workers. Their `LdsCluster-EmbeddingsFromJupiter` rules allow these
ports from `192.168.68.70` on each worker's LAN address. Pluto's separate
Ollama block rule excludes the Ceres and Jupiter addresses.

## Verify Jupiter's worker connections

Run `python3 scripts/cluster_status.py --once` in Jupiter's Ubuntu checkout
or open **Cluster Status** on the desktop. Each online machine should show
SSH access, an Ollama response, and a SPLADE++ provider. **Windows only**
means a Windows check succeeded but the workspace and indexer in WSL could
not reach that service. The coordinator's local web, Qdrant, and Neo4j
checks should all say **Ready**.

| Service | Expected route from Jupiter |
| --- | --- |
| SSH | TCP 22 to each peer using the pinned host keys |
| Ollama and FastEmbed | TCP 11434 and 8001 to the six hosts in [the roster](../../scripts/cluster_hosts.py) |
| Saturn OCR | TCP 8002 on Saturn's mirrored WSL interface, scoped to Jupiter |
| OCR on Jupiter and Venus, speech on Jupiter, Venus, and Saturn | SSH tunnels to the loopback ports published by Docker |

**On demand** describes a configured worker. The controller starts and stops
containers as needed. **Assigned** includes startup. **OCR ready** means the
LAN health request succeeded. A dash indicates no media assignment for that
host. Test end to end with a one-page scan or a short speech recording in
[My library](../guides/workspace.md#verify-d006).

If the local FastEmbed service is reachable only in Windows, run
[enable-jupiter-fastembed.ps1](../../scripts/enable-jupiter-fastembed.ps1)
in Administrator PowerShell on Jupiter. Windows sees the request from its
own LAN address after WSL NAT. The rule permits only this source and
destination on TCP 8001.

If Saturn serves OCR inside Ubuntu but Jupiter cannot reach it, run
[enable-saturn-vision.ps1](../../scripts/enable-saturn-vision.ps1) in
Administrator PowerShell on Saturn. It adds a Private-profile WSL rule for
Jupiter alone. Keep the container's binding at `192.168.68.68:8002`.
When recreating it on Saturn, use the [current Compose file](../../compose.vllm.yaml)
with its curl health check and the existing cache volume.

```bash
VLLM_BIND_ADDRESS=192.168.68.68 VLLM_PORT=8002 docker compose -f compose.vllm.yaml create --no-build --pull never vllm
```

Run this only while Saturn is idle. Leave the service stopped for the
controller to start. During an OCR job, test from Jupiter with
`curl -fsS http://192.168.68.68:8002/v1/models`.

### Restore OCR on Venus

When Venus is idle, copy [compose.vllm.yaml](../../compose.vllm.yaml) and
[compose.venus.env](../../compose.venus.env) into `~/vllm-vision` in Ubuntu
on Venus. The settings reserve GPU memory for the desktop and limit the
RTX 3060 to one simultaneous page. Jupiter reaches `127.0.0.1:8002` through
SSH. No inbound firewall rule for port 8002 is needed.

```bash
cd ~/vllm-vision
vision=(docker compose --env-file compose.venus.env -f compose.vllm.yaml)
"${vision[@]}" pull vllm
"${vision[@]}" run --rm --no-deps -T --entrypoint hf vllm \
  download ibm-granite/granite-docling-v2-2b --revision 1188de9c73d1944d15bbd03ea8691fffe9d1ac09
"${vision[@]}" create --no-build --pull never vllm
```

Leave `vllm-vllm-1` stopped and retain the `vllm_vllm-cache` volume.
To test with all three workers idle, upload three different image-only
PDFs together in **My library**. In Cluster Status on Jupiter, look for
**OCR assigned** on Venus, then **OCR/speech on demand** once the task
finishes. Each library entry should show **Searchable** with at least one
passage.

## Docling

**Stop workers, then the coordinator.** Any unfinished page range can be
reclaimed when its five-minute lease expires.

```bash
stop_job 'scraper\.conference_vision_queue worker( |$)'
stop_job 'scraper\.conference_vision_queue serve( |$)'
```

**Start a standalone backfill with three LAN-bound workers.** These commands
assume all three endpoints are configured and reachable. The default import
controller uses a different arrangement described in [worker connections](#verify-jupiters-worker-connections). If a GPU host's existing
vLLM container is stopped, run `docker compose -f compose.vllm.yaml start vllm`
from that host's checkout first. See [Jupiter's runbook](jupiter-vllm.md) if its
container needs to be recreated.

```bash
export CONFERENCE_VISION_TOKEN_FILE="$PWD/data/retrieval/vision-token"
vision=data/retrieval/vision-run
start_job "$vision/coordinator.lock" "$vision/coordinator.log" \
  .venv/bin/python -u -m scraper.conference_vision_queue serve --host 127.0.0.1 --port 8078

for target in jupiter:70 saturn:68 venus:57; do
  worker=${target%:*}
  start_job "$vision/$worker.lock" "$vision/$worker.log" \
    env HF_HUB_OFFLINE=1 nice -n 10 data/retrieval/docling-venv/bin/python -u \
    -m scraper.conference_vision_queue worker --name "$worker" \
    --url http://127.0.0.1:8078 --vllm-url "http://192.168.68.${target#*:}:8002"
done
```

## Transcribe the BYU recordings

The speech containers use Whisper large-v3-turbo through vLLM. The drop-box
controller checks Jupiter, Venus, and Saturn for audio work in that order.
For a manual run, set `speech_service=cuda` from an eligible worker's
`~/vllm-speech` directory. The service listens on port 8003. Use
`sudo docker` if the worker runs Docker Engine under a root-owned socket.

```bash
docker compose -f compose.vllm-speech.yaml build "$speech_service"
docker compose -f compose.vllm-speech.yaml run --rm --no-deps -T --interactive=false \
  -e HF_HUB_OFFLINE=0 --entrypoint hf "$speech_service" \
  download openai/whisper-large-v3-turbo --revision 41f01f3fe87f28c78e2fbf8b568835947dd65ed9
docker compose -f compose.vllm-speech.yaml create --no-build "$speech_service"
docker compose -f compose.vllm-speech.yaml up -d --no-build --wait "$speech_service"
```

Start the service after the worker has drained from its previous GPU job.
On hosts running Docker Engine inside Ubuntu WSL, keep the WSL session that
started it open for the duration of the run. WSL can shut down after the
last shell exits.

For a manual transcription from Jupiter WSL, open a separate SSH tunnel to
the speech service on Jupiter Windows. Confirm its published port with
`docker port vllm-speech-cuda-1 8000/tcp` and substitute it below if necessary.

```bash
ssh -N -o ExitOnForwardFailure=yes -i ~/.ssh/lds_cluster \
  -o UserKnownHostsFile=~/.ssh/lds_cluster_known_hosts \
  -L 18003:127.0.0.1:8003 bmwin@192.168.68.70
```

From Jupiter, transcribe a pilot recording. Omit `--recording` to process all 16
audio files. Repeat `--endpoint` with the address of each ready speech
worker. Each endpoint works on one recording at a time.

```bash
data/retrieval/docling-venv/bin/python -u -m scraper.transcribe_speeches \
  --endpoint http://127.0.0.1:18003 \
  --recording 1964-09-29-seek-spirit
```

Outputs are under `data/retrieval/sources/bruce-r-mcconkie/byu-speeches/asr/`.
Each completed recording has Docling JSON, Markdown, WebVTT, and a source
record. Add `--enqueue` to send each completed recording to both processing
queues. The command reuses completed recordings on restart. Use
`docker compose -f compose.vllm-speech.yaml stop "$speech_service"` when that
worker has finished.

## Queue new material for graph extraction and embeddings

Run the McConkie intake from Jupiter. It queues the 1966 edition of *Mormon
Doctrine*, the BYU text transcripts, and completed Docling speech transcripts.
You can rerun it after new recordings are transcribed.

```bash
data/retrieval/docling-venv/bin/python -m scraper.mcconkie_corpus
.venv/bin/python -m scraper.corpus_queue status
```

For other sources, pass a prepared corpus JSON with `documents` and `chunks`.
Identical submissions reuse the same queue entry.

```bash
.venv/bin/python -m scraper.corpus_queue enqueue path/to/corpus.json
```

Start both runners with the [drop-box launcher](#import-files-from-the-drop-folder).
Each runner processes its pending batches in submission order and stays
available for new submissions. Both runners share the locks used by the
standalone historical commands.

Per-batch logs and stage markers are under `data/retrieval/intake/jobs/`.
Graph exports are under `data/knowledge-graph/intake/<job-id>/`. The drop-box
controller publishes these prepared batches to Neo4j after graph extraction.
Qdrant writes to `lds_passages`. If a stage fails, requeue it with
`.venv/bin/python -m scraper.corpus_queue retry graph <job-id>` or use `embeddings` in
place of `graph`. The rerun reuses saved work.

Both stages consume identical passage IDs. *Mormon Doctrine* is split
within each alphabetic entry, with reformatted PDF page citations. BYU
transcripts are split within each speech. Both use up to 1,400 characters
per passage. For recordings, the chunker groups consecutive Docling
segments and preserves the original time range.

## Import files from the drop folder

On Jupiter, copy central files
to `data/retrieval/imports/inbox/`. In the local
[study workspace](http://localhost:8080/#imports), open **Imports** to
drop files, choose files, or check progress for each stage.
Use **Pause** or **Resume** on a prepared batch to change its queue
assignment. **Pause queues** stops dispatch across the import pipeline.
Graph extraction saves its current chunks and Qdrant confirms its current
batches before stopping. Preparation or Neo4j publication already in
progress can finish. Use **Resume** on a row to run just that import while
the queues are paused. **Resume queues** starts stopped runners and resumes
all eligible batches from saved progress. Individually paused batches stay
paused until resumed on their row.
Use **Rename** as soon as a file appears in **Import status**, including
while a browser upload is in progress. A file keeps its default name unless
you save a title. The title appears in Imports and search results, and
clearing it restores the filename. Renames preserve passage IDs and saved work.

```bash
DOCKER_HOST="unix://${XDG_RUNTIME_DIR%/}/lds-study-graph-docker.sock" bash scripts/start_import_pipeline.sh --workers-only
```

The launcher starts Neo4j and Qdrant, both queue runners, the drop-box
controller, and leaves Jupiter's existing web service running. If the
Docling environment is missing the audio dependency, install it with
`.venv/bin/python -m pip --python data/retrieval/docling-venv/bin/python install imageio-ffmpeg==0.6.0`.

The same `scraper.import_dropbox` controller schedules central imports and
[personal library submissions](../guides/workspace.md#my-library) by arrival time.
Run it on the workspace host with the same `LDS_STUDY_AUTH_DB` as the web
service, or pass that database path to `--library-db`. The web service owns
the account registry. The controller reads it and writes progress and
checkpoints beside each private original. Only central records are listed in
**Imports**. The global pause applies to both.

When upgrading from the initial D006 release, restart the web service first
to migrate the registry, then restart the idle import controller. Existing
private originals enter the common preparation stages automatically. The
controller saves their validated corpus as `prepared.json` in the document
directory.

For D007, restart the idle embeddings watcher as well. The standard
`scraper.corpus_queue run embeddings --watch` command picks up existing and
new private snapshots alongside central batches. For a custom queue, pass
`--library-db` to the embeddings runner and controller. Use the same workspace
database and Qdrant settings as the web service. Each private document keeps
its own `embeddings.log`, progress and completion markers next to
`prepared.json`. **Retry** in **My library** resumes failed indexing.

For D008, restart the idle graph watcher and import controller as well.
The graph watcher picks up indexed private documents, including existing
D007 imports. Set the same `--library-db` on both watchers and the
controller when using a custom database. Each document keeps its own
`graph.log`, graph progress markers, `graph/extractions.sqlite3`, graph
export, Cypher script and publication log in its library directory.
The controller checks that the complete graph matches the registered
snapshot and the document still has an owner before writing to the
existing Neo4j service. Only completed publications become visible in
Ask. Use **Retry graph** in **My library** for deferred passages or
publication failures. The central partial publication controls do not
apply to private documents.

The controller checks file size and modification time before archiving a file.
Originals go into `data/retrieval/imports/originals/` by type. Duplicate copies
and unsupported files are kept in their own archive locations. The UI accepts
up to 512 MiB per upload. Use the folder for larger local files.

D011 adds [section metadata](../guides/workspace.md#verify-d011) to new
central and personal imports. Restart the idle controller and web server
when upgrading. Prepared snapshots retain the source revision, original
title and one-based passage order within each document. The importers
split at recognized boundaries before wrapping long passages. Each
`section_id` is derived from the document ID, revision, heading hierarchy
and the occurrence of each heading among its siblings. The fields
`heading_path`, `heading_occurrences`, `section_label`, `section_type` and
`boundary_evidence` describe the result.

The parsers use scripture chapter and section records, speech or discourse
entries, HTML and Markdown headings, standalone numbered headings, and
PDF outline or Docling headings that match extracted text. Page breaks,
recording timestamps and chunk limits alone leave the current section
unchanged. Passages without a reliable boundary keep their position and
locators with an unknown section type and no section ID. Line numbers
refer to the input text or the extracted text on an individual page.
HTML review retains heading occurrences and numbers the kept passages
in reading order. Pre-chunked JSON submissions keep the metadata supplied
by their producer. D013 covers backfill.

[D012](../guides/workspace.md#verify-d012) runs during preparation of new
imports and scanned corpus builds. Restart the idle import controller and
web server when upgrading. For text without a recognized boundary, the
controller uses Gemma 4 26B on a reserved cluster worker after transcription
or HTML review. It checks up to 16 paragraph openings at a time. Each
nonblank extracted line, HTML block or transcript segment supplies a
candidate start. Wrapping a long paragraph never creates a candidate.

The model must return ordered references with matching page, paragraph,
offset and opening words. Paragraphs start at 1 within the unresolved
span. Offsets count characters from 0 in that span with whitespace
normalized to single spaces. A high-confidence proposal also needs a
title, speaker introduction or explicit topic transition supported by
the text. Generated labels stay in `inferred_heading`, separate from
the source title, heading path, reference and quotation.

The import directory holds `section-analysis/` checkpoints keyed to the
document, revision, prompt, model and candidate inputs. Standalone scan
builders keep these checkpoints alongside their output. Invalid references
leave the batch unknown. An unavailable worker leaves the rest of that
span unknown. Both outcomes are saved. Embedding and graph extraction
consume the same finished passages. Opening a document or saved answer
never contacts the recovery model. Deleting a library copy removes its
checkpoints with its other files.

The drop box extracts text and headings from saved `.html` and `.htm` files.
**Import URL** fetches one public HTML page, archives the response, and uses the
final webpage address for citations. Linked pages and other resources stay outside
that import. Identical downloads of the same page reuse the existing import.
Save a copy containing the page text if the site loads its content with JavaScript.
Gemma 4 26B reviews every candidate passage before the file enters either queue.
Only passages classified as substantive source text are queued. Completed
decisions are saved with the import and reused on retry. The source link
downloads the archived HTML.

Text and searchable PDF pages use their embedded text. For scanned pages,
the controller checks Saturn, Jupiter, and Venus in that order. It sends
audio to the speech containers and retains timestamps. The controller looks
for a free worker first. If needed, it lets one graph worker checkpoint its
current chunk, uses that worker for the file, and returns it to extraction.
Use `--idle-only` on the controller to keep existing worker assignments in
place. The controller uses the cluster SSH credentials and opens local tunnels
for services that listen only on the worker. It uses the LAN binding when
available and stops services it started after the file finishes.

The existing graph and embeddings watchers process the prepared passages.
Once graph extraction completes, the controller runs the Neo4j import using
the local Compose service. The **Imports** page shows saved passage counts
and percentages for graph extraction and Qdrant, including reused work.
It also shows the status of Neo4j publication. If graph extraction is **Partial**,
use **Publish saved graph** in the import row to load the available work into
Neo4j. This action also works while the queues are paused. Once all expected
passages are indexed, the published source is selectable with a **Partial
graph** label. Coverage counts distinct expected passage IDs present in
Neo4j. Passages missing from the graph remain available in Qdrant. The
optional **Retry missing passages** action reuses the extraction checkpoint.
Use **Retry** for a failed stage.
Saved passages, OCR pages, speech segments, graph results, and embeddings are
reused where available.

### Resume the historical reports through the drop box

The historical reports are queued as `1c46e4930ab7`. The three McConkie
batches were submitted first. The historical graph stage uses the checkpoint
copied to `data/knowledge-graph/intake/<job-id>/extractions.sqlite3`, and the
embedding stage reuses matching points in `lds_passages`. Use the drop-box
launcher for both stages. Check the queue and worker assignments with these
commands.

```bash
.venv/bin/python -m scraper.corpus_queue status
.venv/bin/python -m scripts.worker_pools --once
```

If you are pausing a standalone run before switching workflows, pause the
idle queue runners first so they cannot pick up another batch when the
standalone locks are released. In **Cluster Workers**, remove all assignments
for the standalone run and wait until each shows **Removed**. Then stop the
standalone process with its command below. Keep the graph checkpoint and
Qdrant data so the same passages can resume from saved work.

## Backfill section metadata

Run the following from the project root on Jupiter. The default is a dry
run. It compares the published passages in Qdrant and Neo4j against the
original snapshots. Use `--details` to list affected point IDs. Repeat
`--collection` to select multiple collections or omit it to check all.

```bash
.venv/bin/python -m scraper.backfill_sections --dry-run --collection saints --details
.venv/bin/python -m scraper.backfill_sections --apply --collection saints --max-batches 1
.venv/bin/python -m scraper.backfill_sections --apply --collection saints
.venv/bin/python -m scraper.backfill_sections --dry-run --collection saints
```

Apply while the pipeline locks are free. Each batch checks up to 256
original passages by default (`--batch-size` accepts 1–512). Repeat the
same command after interruption. The two stores record progress, so the
limit counts only batches with changes. A completed repeat should report
zero affected records, missing targets and new vectors. Investigate missing
targets in both indexes. A text or revision mismatch stops the run.

The backfill reuses the importers, cached page layouts and existing
section decisions. It leaves uncertain sections unknown and runs no new
OCR or model-based heading recovery. It defers unfinished imports. Run
it again when their publication completes. Only attached, published
library documents are eligible.

For older central imports with **Partial graph** coverage, run the
metadata-only backfill after publishing the saved graph. This mode verifies
the published export version and preserves the original passage boundaries.
It records revision and order for Delve even when a passage has no graph
entry. Only IDs listed as deferred in that export may lack a Neo4j target.
The command never creates missing graph entries or requests new vectors.

```bash
.venv/bin/python -m scraper.backfill_sections --partial-only --dry-run
.venv/bin/python -m scraper.backfill_sections --partial-only --apply
```

The `passage_only` count records those expected graph gaps. Investigate
any nonzero `missing` count separately.

Unchanged passages keep their IDs and vectors. For a split, the existing
embedding pipeline indexes the new pieces in a hidden state. Neo4j links
each piece to its original with character offsets. Qdrant then exposes the
pieces for search and archives the original for saved citations. Only
splits need embedding workers. Use `--all-workers` to include compatible
fallback workers from the start.

For a separate central snapshot, use `--corpus PATH` and optionally
`--structured PATH` for its reprocessed counterpart with matching document
IDs, revision and wording. Keep the original snapshot for subsequent runs.
Use `--talks PATH` for a separate General Conference archive.
See [Verify D013](../guides/workspace.md#verify-d013) to compare both
read paths in the workspace.

## Node and edge extraction

**Stop either job** by running its line.

```bash
stop_job 'scraper\.knowledge_graph --corpus data/retrieval/corpus\.json( |$)'
stop_job 'scraper\.knowledge_graph data/all-talks\.json( |$)'
```

**Start the corpus extraction** on Pluto.

```bash
start_job data/knowledge-graph/corpus/run.lock data/knowledge-graph/corpus/run.log \
  .venv/bin/python -u -m scraper.knowledge_graph \
  --corpus data/retrieval/corpus.json --model gemma4:26b \
  --ollama-url http://192.168.68.58:11434
```

**Resume the conference backfill** on Pluto to retry deferred chunks.

```bash
start_job data/knowledge-graph/2026-run.lock data/knowledge-graph/backfill.log \
  .venv/bin/python -u -m scraper.knowledge_graph data/all-talks.json \
  --newest-first --model gemma4:26b --ollama-url http://192.168.68.58:11434 \
  --reuse-checkpoint gemma4:31b 17ba34c06c801ba22f6047bab21ced9429c6d43e0e42ecf339b0f3e5a61e8d97 \
  --output-dir data/knowledge-graph
```

**Prepare the historical conference reports.** The builder checks the completed
Docling queue against the scan manifest and writes a separate corpus in newest
conference order. Passages cite their PDF page. Generate it before starting the
historical extractor.

```bash
data/retrieval/docling-venv/bin/python -m scraper.build_conference_corpus
```

**Standalone historical node and edge extraction** on Jupiter, Saturn, Venus,
and Pluto. The migrated Ceres batch resumes with the
[drop-box launcher](#resume-the-historical-reports-through-the-drop-box).
Use the command below for a standalone run on a separate deployment.

```bash
start_job data/knowledge-graph/historical-conference-reports/run.lock \
  data/knowledge-graph/historical-conference-reports/run.log \
  .venv/bin/python -u -m scraper.knowledge_graph \
  --corpus data/retrieval/historical-conference-reports.json --model gemma4:26b \
  --ollama-url http://192.168.68.70:11434 \
  --ollama-url http://192.168.68.68:11434 \
  --ollama-url http://192.168.68.57:11434 \
  --ollama-url http://192.168.68.58:11434 \
  --output-dir data/knowledge-graph/historical-conference-reports
```

```bash
stop_job 'scraper\.knowledge_graph --corpus data/retrieval/historical-conference-reports\.json( |$)'
```

## Qdrant embeddings

**Stop indexing.** The Qdrant collection stays available.

```bash
stop_job 'scraper\.index_qdrant( |$)'
```

**Start indexing** with the cluster embedding pool. If local
Docker Desktop is stopped, run `docker desktop start` first.

```bash
docker compose up -d --wait qdrant &&
  start_job data/retrieval/qdrant-index.lock data/retrieval/qdrant-index.log \
    .venv/bin/python -u -m scraper.index_qdrant \
    --talks data/all-talks.json --corpus data/retrieval/corpus.json \
    --cluster-workers
```

**Resume corpus-only indexing** on Neptune and Callisto. Each available worker
takes one batch at a time. The indexer reuses completed points in `lds_passages`.
Both indexing commands share the same run lock.

```bash
docker compose up -d --wait qdrant &&
  start_job data/retrieval/qdrant-index.lock data/retrieval/qdrant-index.log \
    .venv/bin/python -u -m scraper.index_qdrant --corpus data/retrieval/corpus.json --cluster-workers
```

**Start or resume historical conference embeddings** on Neptune and Callisto.
This indexes the prepared PDF passages in `lds_passages` with the same passage
IDs used by the historical graph extractor. The command uses the shared
indexing lock and log.

```bash
docker compose up -d --wait qdrant &&
  start_job data/retrieval/qdrant-index.lock data/retrieval/qdrant-index.log \
    .venv/bin/python -u -m scraper.index_qdrant \
    --corpus data/retrieval/historical-conference-reports.json \
    --cluster-workers
```

The import queue uses `--cluster-workers` automatically. Neptune and Callisto
share the work. If neither can embed, the indexer reserves one of Saturn,
Jupiter, Venus, or Pluto, in that order. The reservation waits for any active
graph chunk to finish. The indexer checks for the primary workers to return
and resumes dispatching to them when ready.

Ollama serves `bge-m3:latest` on port `11434`. FastEmbed serves
`prithivida/Splade_PP_en_v1` on port `8001`. A custom endpoint pair can be
passed with `--worker OLLAMA_URL FASTEMBED_URL`. The indexer checks the BGE-M3
digest against Qdrant and validates the sparse model before cluster dispatch.

To provision sparse embeddings on a Windows worker, run this from the repo in
Administrator PowerShell. Replace the LAN address with the worker’s address and
set `-Provider CPUExecutionProvider` when the GPU is reserved for other work.
The installer defaults to DirectML and registers FastEmbed to start at boot.

```powershell
.\scripts\install-windows-sparse-embeddings.ps1 -LanIp 192.168.68.58
```
