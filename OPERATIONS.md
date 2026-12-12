# Start and stop pipeline jobs

Run these commands in Bash from the repository root on Ceres. Paste these two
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

Open **Cluster Workers** on Ceres's Windows desktop, or run this from the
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

Closing the window leaves the selection in effect. Removing every worker
pauses remaining work until you restore one. A job restart uses the workers
in its launch command. No remote services are stopped or models unloaded.
**Waiting for Ollama** means the extractor will retry that worker automatically.
Removing it also suspends those checks. Docling entries represent individual
worker processes launched from Ceres, each controlling its own page requests.

## Enable SSH on a Windows worker

On Venus, Jupiter, or Neptune, open **Administrator PowerShell** in the
Windows checkout and run the script below. It installs or reuses OpenSSH,
sets it to start at boot, and adds Ceres's public key to Windows OpenSSH's
shared administrator key file. The standard OpenSSH firewall rules permit
`192.168.68.69` on all network profiles. Run the script with `-CeresAddress`
if the laptop address changes.
[Windows OpenSSH key management](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_keymanagement)

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\enable-cluster-ssh.ps1
```

If Windows cannot find the optional feature package, append
`-AllowPreviewFallback` to allow the checksum-pinned x64 Win32-OpenSSH Preview
installer. The script prints the host fingerprint. Compare it at the first
connection from Ceres. [Win32-OpenSSH release](https://github.com/PowerShell/Win32-OpenSSH/releases/tag/10.4.0.0p1-Preview)

```bash
ssh -o HostKeyAlgorithms=ssh-ed25519 -o PreferredAuthentications=publickey \
  -o IdentitiesOnly=yes -i ~/.ssh/lds_cluster bmwin@192.168.68.57 hostname
```

Use `192.168.68.57` for Venus, `192.168.68.70` for Jupiter, or `192.168.68.59`
for Neptune.

## Docling

**Stop workers, then the coordinator.** Any unfinished page range can be
reclaimed when its five-minute lease expires.

```bash
stop_job 'scraper\.conference_vision_queue worker( |$)'
stop_job 'scraper\.conference_vision_queue serve( |$)'
```

**Start the coordinator and the three workers.** If a GPU host's existing
vLLM container is stopped, run `docker compose -f compose.vllm.yaml start vllm`
from that host's checkout first. See [Jupiter's runbook](JUPITER-VLLM.md) if its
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

**Start historical node and edge extraction** on Jupiter, Saturn, Venus, and
Pluto. Use the same command to resume from the historical checkpoint.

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

**Start indexing** with Neptune for both dense and sparse embeddings. If local
Docker Desktop is stopped, run `docker desktop start` first.

```bash
docker compose up -d --wait qdrant &&
  start_job data/retrieval/qdrant-index.lock data/retrieval/qdrant-index.log \
    .venv/bin/python -u -m scraper.index_qdrant \
    --talks data/all-talks.json --corpus data/retrieval/corpus.json \
    --ollama-url http://192.168.68.59:11434 --fastembed-url http://192.168.68.59:8001
```

**Resume corpus-only indexing** on Neptune and Callisto. Each available worker
takes one batch at a time. The indexer reuses completed points in `lds_passages`.
Both indexing commands share the same run lock.

```bash
docker compose up -d --wait qdrant &&
  start_job data/retrieval/qdrant-index.lock data/retrieval/qdrant-index.log \
    .venv/bin/python -u -m scraper.index_qdrant --corpus data/retrieval/corpus.json \
    --worker http://192.168.68.59:11434 http://192.168.68.59:8001 \
    --worker http://192.168.68.74:11434 http://192.168.68.74:8001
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
    --worker http://192.168.68.59:11434 http://192.168.68.59:8001 \
    --worker http://192.168.68.74:11434 http://192.168.68.74:8001
```

Ollama serves `bge-m3:latest` on port `11434`. FastEmbed serves
`prithivida/Splade_PP_en_v1` on port `8001`. To use another worker, supply its
address to the corresponding flags above. Keep the BGE-M3 model digest and
SPLADE++ model revision consistent when switching workers.

To provision sparse embeddings on a Windows worker, run this from the repo in
Administrator PowerShell. Replace the LAN address with the worker’s address and
set `-Provider CPUExecutionProvider` when the GPU is reserved for other work.
The installer defaults to DirectML and registers FastEmbed to start at boot.

```powershell
.\scripts\install-windows-sparse-embeddings.ps1 -LanIp 192.168.68.58
```
