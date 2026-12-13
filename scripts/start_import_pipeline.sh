#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

intake=data/retrieval/intake
imports=${LDS_IMPORT_ROOT:-data/retrieval/imports}
docling_python=data/retrieval/docling-venv/bin/python

# Validate dependencies before launching any workers.
.venv/bin/python -c 'import scraper.corpus_queue'
"$docling_python" -c 'import imageio_ffmpeg, scraper.import_dropbox'
docker compose up -d --wait --wait-timeout 60 neo4j qdrant

start_job() {
  local log=$1
  shift
  mkdir -p -- "$(dirname -- "$log")"
  setsid -f flock -n -F --verbose "${log%.log}.lock" bash -c '
    printf "%s\n" "$$" > "$1" || exit 1
    shift
    exec "$@"
  ' bash "${log%.log}.pid" "$@" >> "$log" 2>&1 </dev/null
}

for stage in graph embeddings; do
  start_job "$intake/$stage-watch.log" .venv/bin/python -u -m scraper.corpus_queue run "$stage" --watch
done
start_job "$imports/watch.log" "$docling_python" -u -m scraper.import_dropbox
if [[ ${1:-} != --workers-only ]]; then
  start_job "$imports/ui.log" .venv/bin/python -u -m uvicorn scraper.study_ui.app:app --host 127.0.0.1 --port 8080
fi
