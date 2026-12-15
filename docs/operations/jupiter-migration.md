# Move PONDER Restoration Studies from Ceres to Jupiter

[Documentation](../README.md#operations)

Ceres runs from `~/lds-conference-scraper`. Jupiter runs from
`~/lds-study-graph`, with its own rootless Docker engine and loopback-only
Neo4j, Qdrant, and Uvicorn. The matching database images are Neo4j `5.26.34`
and Qdrant `v1.20.3`. Jupiter's private staging directory is
`~/.local/state/scripture-study-graph/migration`.

## Quiesce Ceres and record the baseline

Pause the imports queue. Use [the operations runbook](pipelines.md) to
drain and stop the workers and coordinators, including standalone extraction,
embeddings, historical Docling workers, and the three drop-box runners. Stop
the Ceres web service before copying state so uploads and account changes
cannot race with the transfer. Wait for in-flight Neo4j publication to finish.
Keep the original volumes and checkout available for rollback.

Record the exact Qdrant point count, the Neo4j node and relationship counts,
and the account count before restoring. `lds_passages` is the only Qdrant
collection and there are no aliases at preflight. Recheck those details if
the source configuration changes.

## Stage the backups on Ceres

Run from `~/lds-conference-scraper` during cutover. The Neo4j dump requires
the source Neo4j service to be offline. The Qdrant snapshot uses its running
HTTP service with all import and indexing writers stopped. [Neo4j dump and load](https://neo4j.com/docs/operations-manual/current/docker/dump-load/) · [Qdrant snapshots](https://qdrant.tech/documentation/operations/snapshots/)

```bash
umask 077
stage="$HOME/.local/state/scripture-study-graph/migration"
install -d -m 700 "$stage"

curl -fsS -H 'Content-Type: application/json' -d '{"exact":true}' \
  http://127.0.0.1:6333/collections/lds_passages/points/count > "$stage/qdrant-count.json"
snapshot=$(curl -fsS -X POST 'http://127.0.0.1:6333/collections/lds_passages/snapshots?wait=true' \
  | python3 -c 'import json, sys; print(json.load(sys.stdin)["result"]["name"])')
curl -fsS "http://127.0.0.1:6333/collections/lds_passages/snapshots/$snapshot" \
  -o "$stage/lds_passages.snapshot"

docker compose exec -T neo4j sh -c \
  'export NEO4J_PASSWORD="$(cut -d/ -f2- "$NEO4J_AUTH_FILE")"; exec cypher-shell -a bolt://127.0.0.1:7687 -u neo4j -d neo4j --format plain "MATCH (n) RETURN count(n) AS nodes; MATCH ()-[r]->() RETURN count(r) AS relationships;"' \
  > "$stage/neo4j-counts.txt"
docker compose stop neo4j
docker compose run --rm --no-deps -T neo4j neo4j-admin database dump neo4j --to-stdout \
  > "$stage/neo4j.dump"

python3 - "$stage/study-auth.sqlite3" <<'PY'
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

source = Path("data/study-auth.sqlite3").resolve().as_uri() + "?mode=ro"
with closing(sqlite3.connect(source, uri=True)) as current, closing(sqlite3.connect(sys.argv[1])) as backup:
    current.backup(backup)
    with backup:
        backup.execute("DELETE FROM sessions")
        backup.execute("DELETE FROM login_attempts")
    assert backup.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    print("Accounts:", backup.execute("SELECT count(*) FROM users").fetchone()[0])
PY

(cd "$stage" && sha256sum neo4j.dump lds_passages.snapshot study-auth.sqlite3 > SHA256SUMS)
```

The application account backup preserves usernames, roles, and passwords.
People sign in again on Jupiter. Jupiter keeps its own Neo4j service password
and Docker configuration.

## Transfer into Jupiter's staging directory

Run from Ceres. These commands preserve source files, graph and vision
checkpoints, imports, queue pause markers, and job logs. Jupiter uses its
locally installed Python environments and its own worker registry.

```bash
transport='ssh -F /dev/null -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes -o UserKnownHostsFile=/home/bmwin/.ssh/lds_cluster_known_hosts -i /home/bmwin/.ssh/lds_cluster'
target=bmwin@192.168.68.70:/home/bmwin/.local/state/scripture-study-graph/migration
remote_rsync='wsl.exe -d Ubuntu --user bmwin -- rsync'

rsync -a --partial -e "$transport" --rsync-path="$remote_rsync" \
  "$stage/"{neo4j.dump,lds_passages.snapshot,study-auth.sqlite3,SHA256SUMS,neo4j-counts.txt,qdrant-count.json} "$target/"
rsync -a --partial -e "$transport" --rsync-path="$remote_rsync" \
  --exclude='docling-venv/' --exclude='docling-cache/' --exclude='worker-pools.sqlite3*' \
  --exclude='study-auth.sqlite3*' --exclude='/neo4j/' --exclude='*.pid' --exclude='*.lock' --exclude='*.running' \
  data/ "$target/data/"
```

## Restore on Jupiter

Verify that the destination databases still have no application data before
restoring. The `neo4j` load replaces the destination application database.
Keep write clients stopped until both restorations and the file copy finish.

```bash
cd ~/lds-study-graph
stage="$HOME/.local/state/scripture-study-graph/migration"
(cd "$stage" && sha256sum -c SHA256SUMS)

systemctl --user stop lds-study-graph-health.timer lds-study-graph-health.service \
  lds-study-graph-web.service lds-study-graph-db.service
rsync -a "$stage/data/" data/
install -m 600 "$stage/study-auth.sqlite3" data/study-auth.sqlite3

~/.local/bin/lds-study-compose run --rm --no-deps -T neo4j \
  neo4j-admin database load neo4j --from-stdin --overwrite-destination=true < "$stage/neo4j.dump"
systemctl --user start lds-study-graph-db.service
curl -fsS -X POST -F "snapshot=@$stage/lds_passages.snapshot" \
  'http://127.0.0.1:6333/collections/lds_passages/snapshots/upload?wait=true&priority=snapshot'
```

The Qdrant upload reconstructs the collection when it is absent. [Qdrant upload and recovery](https://api.qdrant.tech/api-reference/snapshots/recover-from-uploaded-snapshot)

## Verify and cut over

Compare Neo4j counts and Qdrant's exact point count with the saved baseline.
Check the BGE-M3 digest in the restored collection metadata. Start the web
service and watchdog with
`systemctl --user start lds-study-graph-web.service lds-study-graph-health.timer`.
Sign in using a migrated account, run a known Ask query, and verify that
Imports shows the saved checkpoint counts and pause states.

After acceptance, start drop-box runners on Jupiter with
`DOCKER_HOST="unix://${XDG_RUNTIME_DIR%/}/lds-study-graph-docker.sock" bash scripts/start_import_pipeline.sh --workers-only`.
Use the [Docling start commands](pipelines.md#docling) if continuing the
historical page queue. Bring workers back as needed once Jupiter is the sole
coordinator. Route the chosen Cloudflare hostname to Jupiter's loopback
web service only after the authenticated smoke test succeeds.
