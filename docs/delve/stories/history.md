# Saved Ask history

[Story checklist](README.md) · [Design](../design.md#sessions-and-ownership) · [Decisions](../research-ledger.md#delve-design-record)

Begin with the existing [Ask routes](../../../scraper/study_ui/app.py),
[account checks](../../../scraper/study_ui/auth.py), and
[workspace](../../../scraper/study_ui/static/workspace.js). Both the standard and streaming
routes need the same session ownership rules. Use a durable research ID independently
of the temporary ID that stops an active exploration.

## D001 Save my Ask question privately

**Needs** None · **Decisions** Q1–5

As a researcher, I want every Ask question saved automatically so I can find it after leaving
the workspace.

**Acceptance criteria**

- For an authenticated live Ask submission, create one private session and root revision.
  Return the same session identifier throughout the response. Record owner, original question,
  time, selected sources, graph options, effort, and actual model when used.
- Show my questions and run status in a history list after signing in again. Two intentional
  submissions of the same question have distinct IDs. A second account cannot list or fetch
  mine, even with elevated privileges.
- Exercise both search endpoints with success, zero hits, and an unavailable service. A
  rejected request creates no research. An accepted run that fails shows its status.

## D002 Reopen the exact evidence and graph

**Needs** [D001](history.md#d001-save-my-ask-question-privately) · **Decisions** Q1–5, Q17.1, Q27

As a researcher, I want to reopen a saved search so I can inspect the sources behind it even
when the index has changed.

**Acceptance criteria**

- Save matches in order, the resulting nodes and edges, supporting spans, discovery paths, and
  stable identifiers for each revision. Keep exact text, source identity, locator, and the
  basis for access at acquisition.
- Select a history row after restart with Qdrant and Neo4j disconnected. The original graph
  and excerpts open without a lookup. Reindexing a changed passage cannot alter the saved
  quotation.

## D003 Read my saved answer with working citations

**Needs** [D002](history.md#d002-reopen-the-exact-evidence-and-graph) · **Decisions** Q1–5, Q15–17

As a researcher, I want to return to an answer and follow any citation to the words I saw.

**Acceptance criteria**

- Save completed commentary paragraphs in order with their model, question, supplied evidence
  IDs and stable citation targets. Save a notice when commentary is unavailable.
  Retrieval-only responses still reopen.
- With inference disabled, reopen a streamed answer and follow two numbered citations. They
  resolve to the original passages even if the current search order has reversed. A missing
  target is visibly unresolved.

## D004 Recover interrupted work

**Needs** [D003](history.md#d003-read-my-saved-answer-with-working-citations) · **Decisions** Q1–5, Q17

As a researcher, I want completed work kept if I stop exploring or lose my connection.

**Acceptance criteria**

- Checkpoint completed batches and validated paragraphs against the initiating revision. Stop
  keeps the exploration completed so far and lets Ask write its answer. A disconnect, timeout,
  or restart leaves recoverable progress with an accurate status.
- Reopen during and after a simulated interruption. No duplicated paragraphs, phantom running
  job, or automatic retry appears. Stopping another account’s run fails. Worker reservations
  are released.

## D005 Trace how a result was produced

**Needs** [D004](history.md#d004-recover-interrupted-work) · **Decisions** Q15–17, Q37

As a researcher, I want a run record so I can distinguish discoveries, model inputs, and
citations.

**Acceptance criteria**

- From a saved result inspect operation IDs, actual settings, model when used, input and
  output versions, search paths, outcomes, and times. Capture candidate decisions where
  available, including incomplete batches. Store compact references for unselected candidates.
- Follow one excerpt from a query through graph expansion to a prompt and a cited paragraph.
  An uncited prompt input records exposure only. A run without model scoring has no fabricated
  scores.
