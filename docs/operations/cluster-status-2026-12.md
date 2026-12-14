# Cluster snapshot for December 2026

[Documentation](../README.md#operations)

This snapshot records conditions on December 11, 2026, with a conference
backfill update from December 12. For current procedures, see the
[pipeline runbook](pipelines.md).

- **Historical conference scans.** The Docling queue has checkpointed 2,525
  of 21,449 pages. Jupiter, Saturn, and Venus are running Granite Docling V2
  2B through vLLM. Ceres runs the coordinator, renders PDF pages, and saves the
  results. Exported transcriptions are staged for review before corpus ingestion.
  See [the current queue guide](historical-scans.md#monitoring-the-jupiter-vision-queue).
- **Conference knowledge graph.** The newest-first backfill reached April
  1971. The December 12 retry recovered the two deferred chunks, bringing the
  published graph to 12,237 of 12,237 chunks. The latest snapshot is
  `data/knowledge-graph/knowledge-graph-backfill.json`.
- **Scripture and book knowledge graph.** Pluto is running Gemma 4 26B and
  has reached chunk 41,313 of 43,746 in *Saints*. The latest published graph
  includes 39,443 saved chunks through the Topical Guide. Follow the active run
  in `data/knowledge-graph/corpus/run.log`. [Load the published corpus graph into Neo4j](../guides/neo4j.md#update-neo4j-from-the-latest-corpus-extraction).
- **Study workspace.** Hybrid retrieval, Neo4j traversal, and cited Gemma
  commentary are implemented. Ceres's Neo4j, Qdrant, and study UI endpoints
  were offline at this check. The last logged Qdrant run indexed 18,045 passages
  and reused 1,748. Use the [indexer](../guides/qdrant.md) and
  [graph import](../guides/neo4j.md) to bring the services up to date with newer
  corpus material. Saturn's FastEmbed endpoint was reachable. The study UI's
  configured Ollama endpoints on Saturn and Jupiter were unavailable during
  the vision run.
