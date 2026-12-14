# Delve

**Research workspace design · December 13, 2026 · All 20 questions answered**

Delve lets a researcher select a passage, entity, or claim and investigate it
while keeping the original question in view. The researcher can follow several
lines of inquiry, change their mind about the evidence, and publish a synthesis
that readers can trace back to the sources.

This document records agreed behavior. The [implementation recommendations](#implementation-recommendations)
and [open choices](#open-choices) are proposals. The [research ledger](DELVE-RESEARCH-LEDGER.md)
records the decisions and prior work. Its [BibTeX bibliography](delve.bib)
covers research methods and software, separate from the sources a researcher
will cite in a Delve publication.

## A research session in practice

A researcher asks how divine sovereignty relates to eternal law. Ask saves the
question, matches, graph, and cited answer. The researcher opens a passage
from a John Taylor discourse, reads the surrounding paragraphs, and chooses
**Delve**. They enter a narrower question about what Taylor meant by law.

Back at the original answer, the researcher starts a second branch from the
entity *Intelligence* and a third from the relationship *God operates according
to eternal laws*. A common passage appears in two branches. Selecting it in
the combined graph reveals both routes to it.

Later, the researcher decides the Taylor passage is too narrow to support the
original answer. They exclude it there and revise that commentary. The branch
specifically about Taylor still has a good reason to use it. Delve shows
where the passage was used and lets the researcher decide what to change.

Finally, the researcher chooses two branches, pins an especially important
excerpt, and asks for a synthesis. They review the citations and export a
document that distinguishes quotations, their own notes, and model analysis.

## Sessions and ownership

**Questions 1–5**

- Every Ask search automatically creates a saved, private research session,
  even when the researcher never starts a Delve. Reopening the session restores
  the results, graph, commentary, and branches.
- The owner chooses which sessions to share and whom to invite. Invitees can
  read the shared work and fork it. They cannot change the original.
- A **branch** is a line of inquiry inside a session. A **fork** is an
  independently editable copy of shared research. Changes to either session
  leave the other intact.
- A fork records the original author, the immediate source session and version,
  and the chain of earlier forks. Preserve links to earlier work subject to
  access permissions. Attribute later contributions to their own authors.

## Exploring and navigating

**Questions 6–9**

Each Delve creates a child of the selected branch. The original Ask is the
root. Researchers can return to a parent, open a sibling, or continue deeper
without replacing earlier results.

| View | What it shows | What the researcher can do |
| --- | --- | --- |
| Research tree | Questions and follow-ups in the order they branched | Revisit a branch, start another, prune a subtree, or restore it |
| Branch graph | The selected branch's discoveries and supporting evidence | Inspect a passage, node, or relationship and Delve from it |
| Cumulative graph | The union of active branches, with shared nodes and relationships merged | See every branch that discovered a selected item and jump to any of them |
| Evidence dependencies | How evidence and earlier outputs entered specific operations | Inspect the reason for a change warning and decide whether to update |

**Remove branch** moves the branch and its descendants to the **Recycle Bin**.
Remove their contributions from active views and future synthesis. Keep shared
items wherever another active branch still contributes them. Preserve the
history of earlier commentary and syntheses so their citations remain
inspectable. Flag an affected synthesis for review.

**Restore** brings back the saved subtree without repeating retrieval or
inference. Keep pruned work recoverable until the researcher explicitly
deletes it permanently. Pruning leaves the underlying corpus and independently
created forks untouched.

## Starting a Delve

**Questions 10–14**

The original Ask question remains the default at every depth. An optional
follow-up takes priority within the new branch. Retain the original question
as context and show both questions to the researcher.

| Starting point | Retrieval behavior |
| --- | --- |
| Search match or graph-derived passage | Show the selected span in its original document. Automatically retrieve neighboring text for the reader and commentary model. In parallel, search Qdrant with the passage and traverse Neo4j from its associated entities. Merge and deduplicate both result sets. |
| Entity | Start from that specific node. Fetch relationships and excerpts. Have the selected model identify the excerpts relevant to the question and research path. Use those excerpts to search Qdrant, map new matches to entities, then evaluate further graph connections. |
| Relationship | Preserve the subject, predicate, object, and supporting excerpts. Investigate that particular claim. Look for direct support, qualifications, alternative readings, and potentially conflicting evidence. Check the relationship against the original wording. |

A relationship is a lead to investigate. Its presence in the graph does not
establish the claim. A difference in wording may reflect context, speaker,
or scope. The commentary should explain the difference before describing a
contradiction. The interview left automatic counterargument generation across
all searches undecided.

## Evidence review and commentary

**Questions 15–16**

**Review excluded evidence** exposes the candidates considered by the scoring
model. A researcher can inspect source context, select several passages,
include them together, or exclude previously included material. Preserve the
original selection and subsequent researcher decisions in the audit trail.
Show researcher selections distinctly in the evidence list and update affected
graph connections.

The audit trail must distinguish a model decision from a system limit. An
unselected candidate may have no stated reason. Show that fact. A duplicate,
a result below a cutoff, or a batch that timed out before evaluation should
never be described as a model judgment about relevance.

Editing evidence marks affected commentary **Evidence changed**. Keep the
existing text readable and wait for an explicit revision request. A researcher
can finish several edits before spending another inference call.

Each commentary version preserves its question, evidence set, model, text,
and citation links. Researchers can compare versions, assess the same evidence
with another model, and restore an earlier version. Opening an old citation
must identify the passage used at that time, even if the current evidence
list has different numbering.

## How changes travel through a research tree

**Question 17 · Five decisions**

### 17.1 · Take a snapshot

When creating a branch, retain the parent version, questions, included and
excluded evidence, graph, researcher overrides, and applicable commentary
version. A later parent edit leaves that state intact. The child can continue
using it while the researcher reviews proposed changes.

### 17.2 · Track actual uses of evidence

Keep an evidence dependency graph distinct from the research tree and the
corpus graph. Record the evidence and versions used at each operation.
Following a change to passage C, show the researcher why each branch may
need attention.

| Recorded use of C | What to show | Possible response |
| --- | --- | --- |
| A paragraph cited C | Link to that paragraph and the source version | Review support and revise the commentary |
| C supplied a semantic query or led to an expansion | Show the search and the passages it uncovered | Compare the discoveries after re-exploration |
| The model received C without citing it | Identify the model operation and mark influence as uncertain | Reassess without C if desired |
| A supplied parent summary relied on C | Show the path through that summary and its version | Review the indirect dependency |
| The branch inherited C but never used it | Show the inherited change in the comparison | No recorded use requires a rerun |
| The branch independently rediscovered C | Show both the inherited and local discovery paths | Keep the local copy if relevant |

Several rows can apply to one passage. A record of model input establishes
exposure. It cannot establish how strongly that input influenced the answer.

### 17.3 · Synchronize selectively

Notify researchers of affected branches. **Review changes** compares the
inherited snapshot with the proposed parent revision and identifies local
decisions. Let the researcher accept or decline each addition, exclusion,
and revised parent commentary separately. They may keep the existing snapshot.
Preserve local discoveries and manual overrides unless explicitly changed.

For example, a child can accept two newly discovered passages, decline the
removal of a third that it found independently, and keep its original parent
commentary version. Applying these choices updates the branch's research
state. It does not launch a new search.

### 17.4 · Generate independent commentary by default

The default commentary inputs are the research questions and selected source
evidence, including relevant surrounding text. The researcher can inspect
parent commentary and explicitly opt to include it. Even after synchronizing
a parent commentary version, including that text in a prompt remains a
separate decision. Record any supplied prior interpretations as such.

### 17.5 · Choose what to repeat

| Action | Work performed | Result |
| --- | --- | --- |
| **Revise commentary** | Interpret the selected evidence again without retrieval | A new commentary version |
| **Re-explore** | Repeat semantic search, graph traversal, and scoring under the revised state, then generate commentary | A new research version with a comparison of added, retained, and lost evidence |

For re-exploration, choose the current branch alone or also its affected
descendants. Preserve the earlier versions. A researcher should be able to
see the proposed scope before starting the work.

## Synthesis, annotations, and pins

**Questions 18–19**

**Synthesize findings** combines any researcher-selected set of active
branches. Use the underlying evidence from the selected versions. Preserve
the paths to a shared passage while counting it once. Show where branches
converge, where sources or interpretations differ, what qualifications matter,
and which questions remain unresolved. Distinguish direct source statements
from inferences.

A synthesis has its own versions, citations, and evidence dependencies.
A change to an input can flag the synthesis for review without overwriting
the published or previously reviewed text.

Researchers can attach **notes** to passages, nodes, relationships, and
branches. Keep private notes out of model prompts. The researcher can
explicitly supply a note to the commentary model. Preserve the author's
identity and distinguish the note from quoted evidence and generated prose.

**Pin passage** guarantees consideration in synthesis. The model may find
a pinned passage inconclusive or irrelevant. It need not endorse the
researcher's view or cite the passage as support. Show which pins were
considered so the researcher can verify coverage.

## Publication and export

**Question 20**

The researcher chooses the session, branch or synthesis versions and the
components to include. The publication preview should keep quotations,
researcher contributions, and AI-generated analysis identifiable throughout.

| Component group | Individually selectable content |
| --- | --- |
| Opening material | Research title and original question, abstract, methodology |
| Findings | Synthesized findings, selected branch commentary, competing interpretations, unresolved questions |
| Supporting material | Researcher annotations, quotations and citations, knowledge graph illustrations, bibliography |
| Research record | Evidence audit trail, AI model and inference history |

The proposed formats are **Word (.docx)** for editing, **PDF** for distribution,
**Markdown** for portable text, and **BibTeX** for bibliography exchange.
The publication bibliography should identify the actual works cited in the
selected material. Several passages from one work may share a bibliographic
record while retaining distinct verse, page, paragraph, or time locators.
A publication preview should flag missing references and any section that
depends on excluded or inaccessible material.

## Implementation recommendations

These recommendations translate the decisions into a possible implementation.
They have not been adopted as additional survey answers.

### Store versions and references

| Record | Minimum useful contents |
| --- | --- |
| Session and fork | Owner, sharing grants, original question, root branch, source session and version, lineage |
| Branch revision | Parent snapshot, selected starting item, follow-up, settings, local discoveries and overrides, active or pruned state |
| Source span | Stable work and passage IDs, source revision, location, exact quoted text or a durable reference to that revision |
| Operation and candidate | Retrieval or scoring step, model if used, inputs, outputs, branch revision, outcome, stated reason when available |
| Commentary or synthesis version | Selected input versions, model and question, supplied material, paragraph citations, creation time |
| Annotation and pin | Author, target, scope, model-use choice, inclusion history |
| Export | Selected versions and sections, format, reference mapping, generation time |

Use references to immutable versions to avoid copying entire research trees.
For excluded candidates, keep compact references and decision metadata.
Preserve the exact cited spans when a mutable source could otherwise change
the historical record. If a source becomes unavailable, show that condition
and never silently substitute a new edition.

### Integrate with Ask

- Reuse [Ask's retrieval workflow](AGENTIC-RETRIEVAL.md), live progress,
  worker reservations, model checks, and stop behavior. Keep the research
  tree independent of the hop budget for an individual search.
- Start with the parent's source and model settings visible. Apply collection
  restrictions to each lookup and preserve the distinction between semantic
  search scope and optional cross-source graph expansion. Record the actual
  settings used for each run.
- Save incremental results against the version that launched the operation.
  If the researcher changes evidence mid-run, retain the completed result
  against its original inputs and flag the difference.
- Record whether the model explicitly rejected an excerpt, omitted it from
  its selections, or never received it. Store concise decision metadata.
  Avoid inventing explanations for scores.
- For an oversized synthesis, process pinned evidence in traceable batches.
  If a pin is inaccessible, excluded, or outside the chosen branches, surface
  the conflict before generation. Never silently omit a pin or broaden access.
- Check source permissions when opening, sharing, forking, or exporting
  research. A session invitation must not grant access to restricted imports.
  Check derivative material such as notes, summaries, labels, and cached
  quotations for the same exposure. Keep model-use permission separate
  from permission to share or publish a private note.

### Suggested delivery order

1. **Durable Ask history.** Save and reopen sessions, source versions, evidence,
   and commentary. Establish ownership and access checks.
2. **Branching research.** Add the three starting paths, the tree and graph
   views, discovery history, pruning, restoration, sharing, and forks.
3. **Review and revision.** Add the audit interface, dependency warnings,
   selective synchronization, independent commentary, and scoped reruns.
4. **Synthesis and publication.** Add notes, pins, branch selection, synthesis
   history, publication preview, and exports.

Record input and output IDs from the first phase so the later review interface
can explain earlier decisions.

## Acceptance scenarios

| Test | Observable result |
| --- | --- |
| Close and reopen an ordinary Ask search | Results, graph and cited text are available without repeating inference. Another uninvited account cannot open it. |
| Fork a shared session twice | The original remains read-only to recipients. Both forks show their lineage and independent edits. |
| Reach a node through two branches and prune one | The cumulative graph retains the shared node and only active discovery paths. Restoring the branch returns the original paths without inference. |
| Start from a passage, an entity, then a relationship | The first shows surrounding text, the second uses model-selected excerpts for semantic retrieval, and the third investigates the specific claim. |
| Restore excluded evidence and exclude another passage | Both original decisions remain inspectable. Commentary is flagged and no inference starts until requested. |
| Exclude passage C in the worked case | Branches retain their snapshots. Warnings distinguish citations, retrieval use, possible model exposure and independently discovered evidence. |
| Accept only part of a parent revision | The child keeps declined and local choices. Parent commentary stays out of the model input unless explicitly supplied. |
| Revise, then re-explore a selected subtree | Only the latter launches retrieval. Earlier versions, evidence differences, and unaffected siblings remain available. |
| Synthesize branches with a shared passage, a pin, and a private note | The shared source retains both paths, the pin has a recorded disposition, and the private note stays out of the prompt. |
| Export selected sections | Each citation resolves to its source version and locator. Output identifies quotations, researcher writing and generated text. Omitted private material stays out of all formats. |

## Open choices

- How much neighboring text to retrieve for different document types, how
  many similar passages to fetch, and how node scoring should work at Low
  effort when ordinary Ask uses an unscored traversal.
- How to handle restricted sources, historical citations and attribution
  after access revocation, corpus replacement or permanent deletion.
- Whether pins apply across a whole session or to selected syntheses, and
  how to resolve conflicts between a pin and a subsequent exclusion.
- Which export formats to deliver first, which citation styles to support,
  and how to preserve graph illustrations in portable text.

The [prior-work review](DELVE-RESEARCH-LEDGER.md#evidence-by-claim) gives
the rationale for evaluating this design. The [Ask pilot](RETRIEVAL-EVALUATION.md)
provides a baseline for retrieval. Delve still needs separate testing of
dependency warnings, evidence coverage, researcher control, and export fidelity.
