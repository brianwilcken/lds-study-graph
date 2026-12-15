# PONDER Restoration Studies documentation

*Platform for Organizing and Navigating Documentary Evidence of the Restoration*

The [PONDER research method](../README.md#the-ponder-research-method)
guides an investigation from the initial question to a record of the findings.

Start with [installation and sample mode](../README.md#setup). Run commands
from the repository root unless a guide specifies another location.

## Guides

| Task | Guide |
| --- | --- |
| Ask questions, inspect citations, or manage accounts | [Local research workspace](guides/workspace.md) |
| Reopen saved answers, citations, passages, and graphs | [Private Ask history](guides/workspace.md#private-ask-history) |
| Trace a passage from discovery to a cited paragraph | [Ask run records](guides/workspace.md#trace-a-saved-answer) |
| Save private copies of webpages and files | [My library](guides/workspace.md#my-library) |
| Download general conference talks as JSON | [Collect talks](guides/conference-talks.md) |
| Compare themes across conferences | [Topic modeling](guides/topic-modeling.md) |
| Extract entities and relationships from talks and books | [Build the knowledge graph](guides/knowledge-graph.md) |
| Load a graph snapshot or update an existing database | [Import into Neo4j](guides/neo4j.md) |
| Make passages searchable | [Index text and embeddings in Qdrant](guides/qdrant.md) |

For a new collection to appear in the workspace, publish its graph in
Neo4j and index its passages in Qdrant. The [import pipeline](operations/pipelines.md#import-files-from-the-drop-folder)
handles both steps for central uploads. Personal files in **My library** stay private.

## Operations

- [Demonstrate PONDER through Cloudflare](operations/cloudflare.md) covers the temporary link and permanent hostname.
- [Infrastructure decisions](operations/infrastructure.md) distinguish
  today's home cluster from the planned production service.
- [Start and stop pipeline jobs](operations/pipelines.md) covers workers,
  imports, transcription, graph extraction, and indexing.
- [Transcribe historical scans](operations/historical-scans.md) covers
  Docling, the multi-GPU queue, and vLLM deployment.
- [Serve embeddings](operations/embeddings.md) covers FastEmbed and fallback services.
- [Set up SSH access to a worker](operations/pluto-ssh.txt) from the coordinator.
- [Migrate the coordinator](operations/jupiter-migration.md) covers
  backup, restoration, and cutover.

For historical context, see the [December 2026 cluster snapshot](operations/cluster-status-2026-12.md)
and [coordinator vLLM diagnosis](operations/jupiter-vllm.md).

## Retrieval

The [Ask design](retrieval/agentic-retrieval.md) describes search controls,
graph traversal, worker scoring, and cited commentary. Its [five evaluation
questions](retrieval/agentic-retrieval.md#evaluation) are the inputs to the
[evaluation script](../scripts/evaluate_retrieval.py). The [pilot report](retrieval/evaluation.md)
includes results, limitations, and [reproduction commands](retrieval/evaluation.md#reproduce).

## Delve

The [Delve design](delve/design.md) describes how researchers can save
investigations, branch from evidence, and share findings. The
[user story checklist](delve/stories/README.md) tracks implementation across
nine milestones, starting with private Ask history.

- The [guided walkthroughs](guides/workspace.md#help-and-guided-walkthroughs) introduce the
  workspace through a recorded Alma 32 investigation and nineteen focused lessons.
- [Publication and export](guides/workspace.md#publication-and-export) covers selection,
  Chicago citations, Word, PDF, Markdown archives, figures, BibTeX and saved export records.
- [Sharing and peer review](guides/workspace.md#sharing-and-peer-review) covers
  reader invitations, independent forks, merging updates and reviewing contributions.
- The [research ledger](delve/research-ledger.md) records prior work and
  design decisions. Its [running bibliography](delve/research-ledger.md#running-bibliography)
  shares citation keys with the [BibTeX file](delve/delve.bib).
- The [historical provenance policy](delve/historical-provenance.md)
  covers attribution, dates, and ecclesiastical authority. The
  [implementation plan](delve/historical-provenance-plan.md) describes
  the regression scenarios. Use the [researcher guide](guides/workspace.md#historical-provenance-and-authority)
  to inspect an assessment or the [maintenance guide](operations/historical-provenance.md)
  to audit metadata, check a roster and publish a reviewed update.
- [Potential research partners](delve/research-partners.md) includes a
  draft introduction and a proposed pilot.
