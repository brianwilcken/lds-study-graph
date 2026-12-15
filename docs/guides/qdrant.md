# Index text and embeddings in Qdrant

[Documentation](../README.md#guides)

Use [conference talks](conference-talks.md) or the [prepared corpus](knowledge-graph.md#extract-entities-and-relationships-from-the-prepared-corpus)
as input. Check that the [embedding services](../operations/embeddings.md)
are available before starting the indexer.

Run the indexer from the repository root on the coordinator. The pilot indexes four
conference chunks and four prepared corpus chunks in `lds_passages`.

```bash
~/.local/bin/lds-study-compose up -d --wait qdrant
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

The [embeddings watcher](../operations/pipelines.md#import-files-from-the-drop-folder)
also indexes personal documents in this collection. The `personal` payload
collection and `document_id` identify each private source. Ask authorizes the
selected IDs from the account database and applies the selection to both
prefetches and the fused query. Direct Qdrant access bypasses workspace
permissions. Keep the service on loopback and protect backups as private data.

```bash
curl --fail-with-body -sS http://127.0.0.1:6333/collections/lds_passages
```
