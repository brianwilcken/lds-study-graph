# PONDER

## Restoration Studies

*Platform for Organizing and Navigating Documentary Evidence of the Restoration*

PONDER Restoration Studies is an independent research workspace for
Latter-day Saint scripture, general conference talks, and Church history.
Search across collections, read passages in context, and trace a claim
back to the evidence behind it.

[About PONDER](https://ponder-research.org/about) · [Documentation](docs/README.md) · [Workspace](docs/guides/workspace.md) ·
[Operations](docs/README.md#operations) · [Delve research](docs/README.md#delve)

## The PONDER research method

| Step | Research question |
| --- | --- |
| **Pose** | What question am I trying to answer? |
| **Observe** | What does the passage say in its original context? |
| **Navigate** | Which people, texts, and ideas connect to it? |
| **Delve** | Which connection warrants a separate line of inquiry? |
| **Evaluate** | How do authorship, date, and competing readings affect what I can conclude? |
| **Record** | Which findings, citations, and open questions should I preserve? |

Start with **Ask**, follow connections in **Explore** with an elevated
account, or choose **Delve** beneath a passage. [**Run Delve**](docs/guides/workspace.md#verify-d020)
saves a branch, searches the original section and selected sources, follows
enabled graph connections, and writes cited commentary about the excerpt.
[Review the scores](docs/guides/workspace.md#verify-d018) or
[request a counterargument search](docs/guides/workspace.md#verify-d019)
when exploring a question from another perspective.

From **History**, investigate [an entity](docs/guides/workspace.md#verify-d021)
or [a directed claim](docs/guides/workspace.md#verify-d022). Follow shared
discoveries in the [combined graph](docs/guides/workspace.md#verify-d023)
and [set branches aside or restore them](docs/guides/workspace.md#verify-d024).
Researchers can [synthesize findings](docs/guides/workspace.md#notes-pins-and-synthesis),
[share a selection for review](docs/guides/workspace.md#sharing-and-peer-review)
and [trace historical authority](docs/guides/workspace.md#historical-provenance-and-authority)
on saved answers, branches and syntheses. [Publication and export](docs/guides/workspace.md#publication-and-export)
prepares Word manuscripts, PDF copies, portable Markdown archives, BibTeX references
and selected figures. The [implementation checklist](docs/delve/stories/README.md)
links each story to its verification steps.

## Setup

Clone the repository and install the Python dependencies.

```bash
git clone https://github.com/brianwilcken/lds-study-graph.git
cd lds-study-graph
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Try the workspace

Sample mode lets you explore a saved example without running the databases
or model servers. Create a local account once, choosing a password of 15 to
256 characters, then start the app.

```bash
.venv/bin/python -m scraper.study_ui.auth create your-username elevated
LDS_STUDY_MODE=sample .venv/bin/python -m uvicorn scraper.study_ui.app:app --host 127.0.0.1 --port 8080
```

Open the [local workspace](http://127.0.0.1:8080) and sign in. For live
search, follow the [workspace guide](docs/guides/workspace.md). To collect
and analyze talks from the command line, start with the
[conference guide](docs/guides/conference-talks.md).

## Structure

- `scraper/client.py` — HTTP client with rate limiting
- `scraper/models.py` — Data classes (`Talk`, `Conference`)
- `scraper/parser.py` — HTML parsing logic
- `scraper/scraper.py` — Main orchestration
- `scraper/topics.py` — LDA topic modeling (gensim)
- `scraper/knowledge_graph.py` — knowledge graph extraction with Ollama
- `scraper/__main__.py` — CLI entry point
- `scraper/study_ui/` — Study workspace and retrieval services
- `scripts/` — Cluster management and evaluation tools
- `tests/` — Unit tests
- [`docs/`](docs/README.md) — Guides, runbooks, retrieval evaluations, and research

PONDER Restoration Studies © 2026 Brian M. Wilcken. Rights to source materials remain with their respective owners.
