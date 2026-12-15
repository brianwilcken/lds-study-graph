# Import into Neo4j

[Documentation](../README.md#guides)

[Compose](../../compose.yaml) uses one credential file at two paths.

| Where | Path | Used by |
| --- | --- | --- |
| Host, relative to the repository root | `data/neo4j/auth.txt` | Compose secret source and the workspace default for `LDS_STUDY_NEO4J_AUTH_FILE` |
| Inside the Neo4j container | `/run/secrets/neo4j_auth` | `NEO4J_AUTH_FILE` and the container health check |

Compose mounts the host file read-only when it creates the container.
Git ignores `data/`, so a fresh clone needs the host file. If you are
reusing an existing database volume, restore its matching credentials
before starting Neo4j. Generating a new file will not reset that password.

For a new database, run the following from the repository root.
[Neo4j Docker Compose documentation](https://neo4j.com/docs/operations-manual/current/docker/docker-compose-standalone/)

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

## Update Neo4j from the latest backfill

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

## Update Neo4j from the latest corpus extraction

Run this from the repository root on the coordinator after setting up Neo4j above. It
loads nodes, relationships, and source evidence from the prepared corpus,
including the standard works, *Jesus the Christ*, and the other books and
resources. The extractor publishes a cumulative
`data/knowledge-graph/corpus/knowledge-graph-corpus.json` after each collection.
The most recent `Published` line in `data/knowledge-graph/corpus/run.log`
shows which collection the snapshot covers.

```bash
~/.local/bin/lds-study-compose up -d --wait neo4j &&
.venv/bin/python -m scraper.export_neo4j \
  data/knowledge-graph/corpus/knowledge-graph-corpus.json &&
~/.local/bin/lds-study-compose exec -T neo4j sh -c \
  'NEO4J_PASSWORD="$(cut -d/ -f2- "$NEO4J_AUTH_FILE")" cypher-shell --fail-fast -a bolt://127.0.0.1:7687 -u neo4j -d neo4j' \
  < data/knowledge-graph/corpus/neo4j-import.cypher
```

Rerun the full command when a newer snapshot is published. The exporter
regenerates the Cypher, and the import uses stable IDs and `MERGE` to add or
update records without duplication. Corpus and conference imports share
canonical entity IDs. `CorpusEvidence` links each supported claim to its source
passage through `FROM_CORPUS_CHUNK` and records offsets into the passage text.

### Private library graphs

The [shared pipeline](../operations/pipelines.md#import-files-from-the-drop-folder)
publishes personal and central documents to the same `neo4j` database. A
personal `CorpusDocument` carries the registry ID and source revision. Private
mentions and evidence use the same entity IDs as central sources. Names and
types from a manuscript stay on its mentions and evidence. Its predicates
stay on `CorpusEvidence`, linked to the subject, object and source chunk.
Private uploads cannot overwrite a shared label or create a global
`CONFERENCE_RELATES_TO` summary. A private-only entity can therefore have
an ID without a global display name.

Ask resolves permitted document revisions from the account registry for
each request. The Cypher queries check the source of every mention and
evidence span before ranking or applying limits. Counts and the inspector
use the resulting graph. Raw database access bypasses these workspace
checks. Keep database credentials, logs and backups private.

### Verify a central import

To verify the import in Neo4j Browser, count the supporting evidence by collection.

```cypher
MATCH (document:CorpusDocument)-[:HAS_CHUNK]->(:CorpusChunk)<-[:FROM_CORPUS_CHUNK]-(evidence:CorpusEvidence)
WHERE document.collection <> 'personal'
RETURN document.collection AS collection, count(evidence) AS evidence_count
ORDER BY evidence_count DESC;
```
