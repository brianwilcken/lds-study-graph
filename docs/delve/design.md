# Delve

[Documentation](../README.md#delve)

**Research workspace design · December 13, 2026 · Main interview complete through Question 40**

Delve is the branching feature of [PONDER Restoration Studies](../../README.md#the-ponder-research-method).
It lets a researcher select a passage, entity, or claim and investigate it
while keeping the original question in view. The researcher can follow several
lines of inquiry, change their mind about the evidence, and publish a synthesis
that readers can trace back to the sources.

This document records agreed behavior. The [implementation recommendations](#implementation-recommendations)
are proposals. The [research ledger](research-ledger.md#delve-design-record)
records the decisions and prior work. Its [BibTeX bibliography](delve.bib)
covers research methods, software, and historical provenance, separate from the sources a researcher
will cite in a Delve publication.

| Research task | Design sections |
| --- | --- |
| Learn the workspace | [Guided walkthroughs](#guided-walkthroughs), [opening tour script](walkthrough.md#opening-tour-script), [focused lessons](walkthrough.md#focused-lessons) |
| Save, share, and collaborate | [Sessions and ownership](#sessions-and-ownership), [merging updates](#merging-updates-into-a-fork), [contributions and review](#contributing-to-the-original-research), [private libraries](#private-research-libraries) |
| Investigate a source | [Navigation](#exploring-and-navigating), [starting a Delve](#starting-a-delve), [retrieval settings](#retrieval-effort), [doctrinal authority](#doctrinal-authority-over-time) |
| Review and revise | [Evidence and commentary](#evidence-review-and-commentary), [branch changes](#how-changes-travel-through-a-research-tree), [source revisions](#source-revisions) |
| Prepare findings | [Synthesis, annotations, and pins](#synthesis-annotations-and-pins), [publication and export](#publication-and-export), [portable archives](#portable-markdown-archives) |
| Plan and verify delivery | [User story checklist](stories/README.md), [suggested delivery order](#suggested-delivery-order), [acceptance scenarios](#acceptance-scenarios), [remaining work](#remaining-work) |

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

## Guided walkthroughs

[Decision record](research-ledger.md#entry-076) · [Walkthrough design and script](walkthrough.md) · [Stories](stories/walkthrough.md)

Offer an optional first-sign-in tour of a recorded Alma 32 investigation.
PONDER navigates between pages, reveals the relevant control and explains
one step in a bubble. Researchers can practice an action, ask PONDER to
show it, go back, pause or exit. **Help & Tutorials** offers the full tour
and short lessons on individual tasks.

Tutorials use the workspace with isolated demonstration data. A new
researcher needs no saved sessions, private documents or inference workers.
Only tutorial preferences and progress persist. Leaving a walkthrough
restores the researcher's workspace.

## Sessions and ownership

**Questions 1–5**

- Every Ask search automatically creates a saved, private research session,
  even when the researcher never starts a Delve. Reopening the session restores
  the results, graph, commentary, and branches.
- The owner chooses which sessions to share and whom to invite. Invitees can
  read the shared work and fork it. They cannot change the original.
- The owner can permanently delete an entire Ask session from History after
  previewing its contents. Deletion includes the Recycle Bin, pins, syntheses,
  publication records and associated sharing and review exchanges. Preserve
  independent forks, accepted contributions, attribution and library documents.
- A **branch** is a line of inquiry inside a session. A **fork** is an
  independently editable copy of shared research. Changes to either session
  leave the other intact.
- A fork records the original author, the immediate source session and version,
  and the chain of earlier forks. Preserve links to earlier work subject to
  access permissions. Attribute later contributions to their own authors.

**Question 28 · Revoking a session invitation.** Revocation ends the
recipient’s access to the original session, including later revisions.
Existing forks remain independently readable and editable. Each retains
the research inherited at the time of the fork, the recipient’s own
contributions, and permanent attribution to the original author. Links
in the attribution record confer no access to the original session.
Restricted sources remain subject to their own permissions.

**Question 30 · Sharing work in progress — No.** Each invitation grants
read-only access to the version the owner explicitly shares. Readers
continue to see that version while the owner works privately on new
branches, commentary, and syntheses. Readers see updates only when the
owner explicitly shares a newer version. Private notes and source
permissions remain protected. A fork starts from the version the reader
can see. Later updates leave the fork unchanged unless its owner chooses
to merge them.

**Question 30.1 · Selective sharing.** For the initial snapshot and each
explicit update, the owner chooses which branches and syntheses to share.
The reader can view and fork only the selected material. Withheld branches
and syntheses stay private, including in tree views, graph navigation,
and links to earlier work.

### Merging updates into a fork

**Question 30.2 · Agreed.** The fork owner can compare three versions
before accepting changes. Delve shows the shared snapshot the fork
started from, the newly shared snapshot, and the current fork. Highlight
what each researcher changed and let the fork owner accept or decline
individual updates.

If both researchers revised the same commentary, show both versions.
If the original author removed evidence the fork owner pinned, flag
the conflict and retain the pin pending a decision. An omitted branch
provides no evidence of deletion. Only an explicitly shared deletion
can prompt a removal decision. Preserve local work unless the fork owner
chooses otherwise.

Save the result as a new fork version with the prior history, source
attribution, and merge decisions intact. The original session is unchanged.

### Contributing to the original research

**Question 30.3 · Agreed.** A fork owner can submit selected branches,
evidence, and synthesis revisions to the original researcher for review.
The submission exposes only the selected contributions. Neither researcher
gains permission to edit the other’s work.

The original researcher can compare the proposed changes with the shared
starting point and their current research, then accept or decline each
change. Accepted contributions become part of a new version of the original
session with their authorship and contribution history intact. The fork
remains unchanged.

**Question 30.4 · Scholarly peer review.** Before accepting a contribution,
the reviewer can comment on a specific passage, claim, relationship, or
commentary paragraph and request revisions. The contributor can reply,
supply additional evidence, and resubmit the proposal. Keep the discussion
and earlier submissions available for comparison. Each comment stays
linked to the version and item the reviewer saw, even if a revision
changes or removes that item.

### Private research libraries

**Question 29 · Agreed.** Each researcher can import and maintain a
private library alongside the centrally managed collection. Personal
imports belong to the researcher and stay private by default. Sharing a
research session does not itself grant access to the underlying library.

Central and personal imports use one processing pipeline. The same controller
schedules text extraction, HTML review, OCR, and transcription. Ownership
determines who can read the artifacts and where each stage can publish its
results. Personal passages remain in private storage until the corresponding
search and graph stages enforce document permissions.

**Question 29.1 · Selective source sharing.** Owners can grant a named
researcher read-only access to individual private documents. The recipient
can read, search, Delve into, and cite each shared document. The rest of
the library stays private. The owner can revoke each document grant
independently of other grants and session invitations.

**Question 29.2 · Revoking document access.** The recipient retains the
excerpts, citations, commentary, and syntheses saved in their research
while the grant was active. Opening a historical citation shows the saved
excerpt and locator. Revocation prevents reopening the source document,
searching it, or retrieving additional text, including neighboring passages.

**Question 29.3 · Sharing research that quotes a private source.**
An invited reader can see the quoted excerpts, citations, and associated
commentary included in the shared research. The reader can follow a
citation to the saved excerpt. Opening the manuscript, searching it, or
retrieving any additional passage requires separate document access.

**Question 29.4 · Permanent source deletion.** When an owner permanently
deletes a private document, preserve indefinitely the excerpts and citations
researchers saved while authorized to access it. Opening a citation displays
the saved text and its original locator alongside **Original source no
longer available**. The deleted document cannot supply new passages.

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
| Pinned evidence | All session pins, including passages discovered in pruned or deleted branches | Inspect a passage and its retained provenance, omit it from one synthesis, or unpin it |
| Evidence dependencies | How evidence and earlier outputs entered specific operations | Inspect the reason for a change warning and decide whether to update |

**Remove branch** moves the branch and its descendants to the **Recycle Bin**.
Remove those branches from the active tree, cumulative graph, and future
branch selections. Keep shared items wherever another active branch still
contributes them. Session pins remain available independently. Preserve the
history of earlier commentary and syntheses so their citations remain
inspectable. Flag an affected synthesis for review.

**Restore** brings back the saved subtree without repeating retrieval or
inference. Keep pruned work recoverable until the researcher explicitly
deletes it permanently. Pruning leaves the underlying corpus and independently
created forks untouched.

## Starting a Delve

**Questions 10–14**

When the follow-up is blank, copy the immediate parent’s active question
into the new branch. At the root this is the original Ask. A new follow-up
becomes the active question for that branch and the default for its children.
Keep the original Ask visible in the research tree. Send only the active
question to the commentary model for the initial answer, continuations,
revisions and re-exploration. Graph paths retain their starting points
and an explicitly selected prior interpretation supplies its paragraphs.
Neither carries earlier questions into the writing prompt. Reopening a
branch preserves the question saved at creation.

| Starting point | Retrieval behavior |
| --- | --- |
| Search match or graph-derived passage | Show the selected span and retrieve neighboring text for the reader and commentary model. In parallel, search the originating section, search Qdrant across the selected corpus with the passage, and traverse Neo4j from its associated entities. Merge and deduplicate all three result sets. |
| Highlighted source text | Verify the exact span against the saved wording and access rights. Use the selected words as the starting excerpt, preserving the source revision and offsets. |
| Highlighted commentary or synthesis finding | Search the selected claim. List every citation of its paragraph or finding as a lead. Assess eligible passages alongside new results, without giving citations automatic inclusion or treating generated wording as evidence. |
| Entity | Start from that specific node. Fetch relationships and excerpts. Have the selected model identify the excerpts relevant to the question and research path. Use those excerpts to search Qdrant, map new matches to entities, then evaluate further graph connections. |
| Relationship | Preserve the subject, predicate, object, and supporting excerpts. Investigate that particular claim. Look for direct support, qualifications, alternative readings, and potentially conflicting evidence. Check the relationship against the original wording. |

A relationship is a lead to investigate. Its presence in the graph does not
establish the claim. A difference in wording may reflect context, speaker,
or scope. The commentary should explain the difference before describing a
contradiction.

### Retrieval effort

**Question 36 · Agreed.** Low, Medium, and High Delve searches all use
the selected language model to assess the relevance of candidate passages
and graph relationships. Effort determines how many candidates the model
can evaluate and how many graph hops the search can follow. Ordinary Ask
keeps its unscored Low-effort graph traversal.

**Question 37 · Advanced Retrieval Settings.** Researchers can use Low,
Medium, or High as supplied or open an optional panel to override individual
settings. Record the starting preset, overrides, and effective values with
each operation so researchers can inspect a past run after defaults change.

| Control | What the researcher sets |
| --- | --- |
| Semantic search depth | Number of similar passages to retrieve |
| Graph traversal depth | Maximum number of relationship hops |
| Candidate evaluation limit | Maximum number of candidates the model evaluates |
| Context window | Number of neighboring passages to retrieve on each side of the excerpt |
| Relevance threshold | Minimum score for automatic inclusion. Explicit researcher selections still take precedence. |
| Exploration time limit | Maximum time allowed for retrieval |

**Question 38 · Inheriting settings.** Each new Delve starts with a copy
of its immediate parent’s model selection, source restrictions, cross-source
setting, effort preset, and effective retrieval parameters, including custom
overrides. Researchers can change individual settings for the new branch.
Later edits to one branch leave every other existing branch unchanged.
New descendants inherit the settings of the branch they start from.
Source access is checked on each lookup.

**Question 39 · Provisional defaults and evaluation.** Start with configurable
defaults for all six controls at each effort level. Choose initial values
during implementation and verify that the controls work on the development
cluster. Extensive benchmarking can wait.

Defer formal evaluation of evidence coverage, interpretive accuracy, bias,
and diminishing returns to a future academic collaboration. Tune latency,
concurrency, timeouts, and costs on the eventual production infrastructure.
The [Ask pilot](../retrieval/evaluation.md) provides development observations
only. It does not establish optimal Delve settings.

### Search within the originating section

**Questions 23 and 23.1 · Agreed.** Starting a Delve from a passage automatically
runs a separate semantic search within the section, chapter, or speech
containing that passage. The same rule applies across collections, including
new imports. An excerpt from Alma 32 searches that chapter. A discourse
collected in a volume searches that speech. The broader search still covers
the researcher's selected collections.

This gives relevant passages far from the selected excerpt a chance to
surface even when they fall outside the broader search’s top results.
When multiple searches find the same passage, show it once and retain
each discovery path.

### Recovering document structure

**Question 23.2 · Agreed.** When conventional parsing cannot reliably
identify the structure of a source, automatically use an LLM during
ingestion to identify logical sections, chapter boundaries, titles, and
changes of subject. Run this step before embedding and graph extraction.
Save the result with the source revision so subsequent searches can reuse it.

**Question 23.3 · Agreed.** If neither method recovers reliable boundaries,
continue ingestion without manual intervention. For the local search,
use a configurable number of passages before and after the selected
excerpt in the same source revision. Stop at the document edges or any
known section boundary. Continue the broader semantic search and graph
traversal as usual.

### Default scope of inquiry

**Question 21**

By default, seek context, complementary teachings, qualifications, and
alternative interpretations within the Latter-day Saint faith tradition.
Only run a deliberate search for counterarguments or challenges to
foundational beliefs when the researcher explicitly asks for one. Apply
this rule consistently without asking a model to classify beliefs as
foundational.

For example, a question about Joseph Smith’s prophetic calling can lead to
witness accounts and teachings about prophetic authority. The question
alone does not request a search for arguments against his calling.
If ordinary retrieval uncovers relevant evidence that complicates an
interpretation, keep it available for review and explain the tension in
context.

### Doctrinal authority over time

**Question 22 · Authority requirements**

When weighing doctrinal interpretations, Delve needs to know who serves
in the First Presidency, the Quorum of the Twelve Apostles, and the other
general leadership bodies of the Church. Keep current membership and
historical terms of service so a researcher can identify who held office
on a particular date.

Within Delve’s research framework, the canon of scripture is authoritative.
Interpret scripture in light of applicable interpretations issued by the
First Presidency. Distinguish the scriptural text, the First Presidency’s
interpretation, and Delve’s analysis so readers can inspect each source.

**Question 22.1 · Agreed prerequisite.** Complete [Historical Provenance
and Ecclesiastical Authority](historical-provenance.md) before enabling
authority-aware evidence evaluation. The [implementation plan](historical-provenance-plan.md)
proposes how to recover dates, document leadership terms, and verify
attributions.

**Question 22.2 · Agreed.** Weigh each statement according to the speaker’s
office and capacity when it was made. Later callings leave that assessment
unchanged. A later reaffirmation is [separate, linked evidence](historical-provenance.md#authority-at-the-time-of-a-statement)
with its own authority.

**Question 22.3 · Agreed.** Give [collective statements](historical-provenance.md#collective-authority)
greater doctrinal weight than individual expressions of the same teaching
by members of the issuing body, subject to Question 22.4.

**Question 22.4 · Agreed.** In Delve, an [official statement by the sitting
President of the Church](historical-provenance.md#official-statements-by-the-president-of-the-church)
carries ultimate doctrinal authority regardless of his counselors’ involvement.

**Question 22.5 · Agreed.** At [General Conference](historical-provenance.md#general-conference),
presume that doctrinal instruction by the sitting President is official
prophetic teaching unless he explicitly qualifies it as personal opinion,
speculation, or uncertainty. Assess each teaching in context.

**Question 22.6 · Agreed.** Extend the same presumption and exceptions to
[other officially sponsored Church gatherings](historical-provenance.md#other-officially-sponsored-church-gatherings)
when the sitting President speaks in his official ecclesiastical capacity.

**Question 22.7 · Agreed.** The sitting President’s [doctrinal teachings
carry ultimate authority in any format](historical-provenance.md#doctrinal-teachings-in-any-format),
including personally authored commercial books. Delve requires no separate
evidence of official intent. The date of the teaching and explicit
qualifications still matter.

**Question 22.8 · Agreed.** For current doctrine, the [later President’s
teaching](historical-provenance.md#teachings-of-successive-presidents)
overrides a conflicting teaching of a deceased predecessor on the same
point, even without explicit repudiation. Cite both teachings and explain
the difference in historical context.

**Question 22.9 · Agreed.** An earlier prophetic teaching retains its
original authority indefinitely unless a later President clarifies,
modifies, or corrects it. Silence neither diminishes nor reaffirms it.

**Question 22.10 · Agreed.** For current doctrine, when the latest relevant
prophetic teaching retrieved is more than 50 years old, automatically
search within the researcher’s chosen scope for subsequent prophetic
guidance. If none is found, continue to
apply the teaching and show an [age warning](historical-provenance.md#age-warning-for-current-doctrine)
that explains the limits of the search.

**Question 22.11 · Agreed.** The researcher controls the scope of inquiry.
Respect selected collections and cross-source settings even when the
question asks about current doctrine. If the researcher selects only
historical archives, answer from those archives. Keep conclusions tied
to the sources examined. For historical questions, skip the current
doctrine check and age warning. For an explicit historical date, apply
the [historical interpretation rule](historical-provenance.md#hp-3--historical-doctrinal-interpretation).

**Question 22.12 · Agreed.** Rank evidence by how directly and fully it
addresses the researcher's question. A historical treatise that covers
most of the question ranks above a recent presidential address that
touches on just one part. Apply [doctrinal authority](historical-provenance.md#relevance-and-authority)
when interpreting the specific claims each source addresses.

## Evidence review and commentary

**Question 24 · Selected excerpt.** When a researcher starts a Delve from
a passage, include that exact excerpt in the branch’s commentary inputs
regardless of its relevance score. Keep it included on subsequent revisions
and re-explorations unless the researcher excludes it. The model may
question the excerpt’s relevance or interpretation. The researcher can
separately pin the passage for synthesis.

**Question 24.1 · Explicit discussion.** While the starting excerpt remains
included, each version of the branch commentary must explain how it bears
on the research question. If the model finds the excerpt inconclusive or
irrelevant, it must explain why. A citation alone is insufficient.

**Question 24.2 · Restored evidence.** The same inclusion and discussion
requirements apply to each passage the researcher manually restores, for
as long as it remains included. When the researcher requests a revision,
the commentary may discuss related passages together if readers can tell
how each passage bears on the question.

**Question 24.3 · Evidence coverage checklist.** For each commentary
version, list the starting excerpt and every manually selected passage
included in that version. Show how the commentary treats each passage
and link to the relevant paragraphs. Several rows may link to the same
paragraph. Flag an omission as **Unaddressed** and leave any further
inference to the researcher. The links let the reader check whether
the discussion fairly represents the evidence.

**Question 24.4 · Revision scope.** The checklist offers no targeted
paragraph rewrite. The researcher can leave the commentary as it stands
or use **Revise commentary** to generate a new full version from the
selected evidence. Preserve the previous version and its checklist.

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
| **Revise commentary** | Interpret the selected evidence again without retrieval | A new full commentary version |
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

**Question 26 · Completed syntheses.** Each completed synthesis version
preserves its original commentary, citations, and supporting evidence
independently of the branches that supplied them. Permanent branch deletion
leaves this record intact, including unpinned evidence unique to the deleted
branch. Readers can still inspect the cited passages without restoring the
branch. New syntheses draw from selected active branches and session pins.

Researchers can attach **notes** to passages, nodes, relationships, and
branches. Keep private notes out of model prompts. The researcher can
explicitly supply a note to the commentary model. Preserve the author's
identity and distinguish the note from quoted evidence and generated prose.

**Question 25 · Session-wide pins.** **Pin passage** guarantees consideration
in every subsequent synthesis in the session by default, even when the
researcher leaves the originating branch out of the selection. Include
only the pinned passage from that branch and preserve its provenance.
Researchers can exclude individual pins from one synthesis while keeping
them pinned for future syntheses. Record these choices with each version.

**Question 25.1 · Branch exclusions.** Excluding a pinned passage in a
branch removes it from that branch’s evidence only. The session pin
remains active, including when a synthesis uses that branch. To omit
the pin from one synthesis, exclude it there. To remove its session-wide
status, choose **Unpin**.

**Question 25.2 · Pruning.** When a branch moves to the Recycle Bin,
passages pinned from it or its descendants stay in **Pinned evidence**.
Preserve each pin’s original discovery path and mark the pruned branch
on that path. Future syntheses continue to consider the pin by default
without restoring the branch.

**Question 25.3 · Permanent deletion.** When the researcher permanently
deletes a branch, keep its pinned passages in the session until explicitly
unpinned. For each pin, retain the source citation, discovery date, and
an identifier for the deleted branch. Replace the deleted discovery path
with this minimal record. Permanently remove the branch’s questions,
commentary, and other branch-specific data. Preserve any independent
discovery paths through surviving branches.

The model may find a pinned passage inconclusive or irrelevant. It need not endorse the
researcher's view or cite the passage as support. Show which pins were
considered so the researcher can verify coverage.

## Source revisions

**Question 27 · Agreed.** Preserve the exact text, source revision, and
locator used in each saved research version. When a corrected edition or
transcription becomes available, notify the researcher and let them
compare the original and revised passages side by side. Historical
citations continue to open the original wording.

The researcher decides whether to adopt the correction and revisit any
conclusions. Apply accepted changes to a new version and preserve earlier
commentary, syntheses, and publications. A notification alone triggers
no new inference.

## Publication and export

**Question 31 · Manuscript editing.** Delve supports selecting, previewing,
and exporting research. Researchers draft and edit manuscripts in their
preferred external editor. An integrated manuscript editor is out of scope.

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

**Question 32 · Export formats.** Prioritize **Microsoft Word (.docx)**.
Use native, automatically numbered footnotes, a formatted bibliography,
embedded knowledge graph illustrations, hierarchical headings, and a
table of contents. Distinguish quotations, researcher annotations, and
AI-generated commentary throughout. Link to original sources where available.

Additional formats are **PDF** for distribution, **Markdown** for portable
text, and **BibTeX** for bibliography exchange.

**Question 33 · Citation style.** Default to the Notes and Bibliography
system of *The Chicago Manual of Style*. Use a full footnote for the first
citation of a work in the selected export, shortened notes for subsequent
citations, and an alphabetized bibliography. Keep bibliographic metadata
independent of formatting so other styles can use the same records.

Preserve scripture references, speaker and delivery date for historical
discourses, volume and page numbers, and book edition and publication
details. Include URLs and access dates where appropriate.

The publication bibliography should identify the actual works cited in the
selected material. Several passages from one work may share a bibliographic
record while retaining distinct verse, page, paragraph, or time locators.
A publication preview should flag missing references and any section that
depends on excluded or inaccessible material.

**Question 34 · Bibliographic corrections.** Delve has no built-in
bibliographic metadata editor. Flag incomplete references in the preview
and export the available details. Researchers can complete or correct
citations manually in their external editing workflow.

**Question 35 · Graph illustrations.** Researchers can select a subset
of nodes and relationships for a publication figure. Preserve node labels,
relationship labels and direction, and references to supporting evidence.
Embed the figure in Word or PDF, or export it independently as a
high-resolution PNG or scalable SVG.

### Portable Markdown archives

**Question 40 · Agreed.** Export Markdown as a self-contained ZIP archive.
Include the selected research in Markdown, both SVG and PNG copies of
each selected graph illustration, and a BibTeX bibliography of the works
cited in the export. Include the evidence audit trail as JSON only when
the researcher selects it.

Use relative links from the Markdown document to the figures, bibliography,
and optional audit file. After extraction, the researcher can move the
folder, read it offline, or put it under version control. Links to external
sources may still require network access. Apply the same publication
selection and privacy rules to every file in the archive.

## Implementation recommendations

These recommendations translate the decisions into a possible implementation.
They have not been adopted as additional survey answers.

### Store versions and references

| Record | Minimum useful contents |
| --- | --- |
| Session and fork | Owner, sharing grants with the version shared per recipient, original question, root branch, source session and version, lineage |
| Shared snapshot | Session version, selected branch and synthesis versions, owner, creation time |
| Fork merge | Common snapshot, incoming shared snapshot, prior fork version, per-item decisions, resulting fork version, author attribution |
| Contribution proposal | Contributor, shared starting version, selected fork revisions, target session, reviewer, per-item decisions, resulting session version if accepted |
| Review thread | Proposal version, target type and ID, comments and replies with authors and dates, revision request, linked resubmissions |
| Private document grant | Document ID, owner, recipient, read-only access, grant date, revocation date if revoked |
| Retained private excerpt | Recipient, grant ID, acquisition time, saved research version, exact source span and locator |
| Branch revision | Parent snapshot, selected starting item, follow-up, settings, local discoveries and overrides, active or pruned state |
| Source span | Stable work and passage IDs, source revision, location, exact quoted text or a durable reference to that revision |
| Operation and candidate | Retrieval or scoring step, preset, overrides, effective settings, model if used, inputs, outputs, branch revision, outcome, stated reason when available |
| Commentary or synthesis version | Selected input versions, model and question, generated text, supplied material, paragraph citations, creation time |
| Annotation and pin | Author, target, scope, model-use choice, inclusion history |
| Export | Selected versions and sections, format, citation style, reference mapping, generation time |

Use references to immutable versions to avoid copying entire research trees.
Retain direct links from each completed synthesis version to its evidence
so resolving citations never depends on a surviving branch record.
For excluded candidates, keep compact references and decision metadata.
Preserve the exact cited spans when a mutable source could otherwise change
the historical record. If a source becomes unavailable, show that condition
and never silently substitute a new edition.

### Preserve section boundaries during import

Use one representation for all formats. Extract structure once during
ingestion so retrieval can use the same filter for every source.

1. Prefer explicit structural markers such as chapter numbers, heading
   paths, and speech boundaries. For less structured files, use document
   outlines, layout, and heading patterns to identify candidate boundaries.
   Retain how each boundary was identified. A page break, timestamp, or
   change in chunk number alone does not establish a new section.
2. Ask the model to locate boundaries in unresolved spans using page and
   paragraph references. Check that its proposed boundaries exist and are
   in order. Preserve the source text and record which boundaries and titles
   the model inferred. Keep generated labels distinct from original headings
   in the reader and citations.
3. Store passage order across the whole document, including passages with
   unknown boundaries. For identified sections, assign a stable `section_id` using the
   structural path and occurrence, so repeated headings stay distinct.
   Retain the section type and label. Split text at
   reliable boundaries before chunking so a passage cannot straddle two
   sections. Keep page, verse, and time locators for citation.
4. Store the identifier in Qdrant payloads and on the corresponding Neo4j
   passages or talks. Resolve a selected graph span to its section too.
   Apply the section filter to both dense and sparse retrieval before
   ranking. Keep the broader search independent.
5. Backfill existing section metadata where boundaries are recoverable.
   Preserve IDs and vectors for unchanged text. If a passage must be split,
   retain its earlier citation target and index the revised passages separately.

### Integrate with Ask

- Reuse [Ask's retrieval workflow](../retrieval/agentic-retrieval.md), live progress,
  worker reservations, model checks, and stop behavior. Keep the research
  tree independent of the hop budget for an individual search.
- Show the inherited settings before starting a Delve. Apply collection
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
  Surface inaccessible pins and unresolved evidence conflicts before
  generation. Respect explicit exclusions for this synthesis. Never
  silently omit a pin or broaden access.
- Resolve historical citations from saved excerpts. Record the acquiring
  researcher’s authorization when saving evidence. Check an invited reader’s
  access to the shared research when displaying its quoted excerpts.
  Check the reader’s current document access for every new source lookup.
- When opening, sharing, forking, or exporting research, keep material
  outside the shared selection private, including cached passages and
  graph labels from restricted sources. Keep model-use permission separate
  from permission to share or publish a private note.

### Suggested delivery order

The [implementation backlog](stories/README.md) breaks these capabilities into
individually testable stories. It schedules synthesis and pins before sharing
and merging so that the first shared snapshot can enforce all selection rules.

1. **Durable Ask history.** Save and reopen sessions, source versions, evidence,
   and commentary. Establish ownership, private libraries, document grants,
   section boundaries, and access checks.
2. **Branching research.** Add the three starting paths, the tree and graph
   views, discovery history, pruning and restoration.
3. **Review and revision.** Add the audit interface, dependency warnings,
   selective synchronization, independent commentary, scoped reruns and
   source corrections.
4. **Guided walkthroughs.** Use the [opening tour and focused lessons](stories/walkthrough.md)
   to practice with the recorded Alma investigation.
5. **Synthesis and collaboration.** Add notes, pins, branch selection,
   synthesis history, sharing, forks, three-way merges and peer review.
6. **Provenance and publication.** Verify historical authority, then add
   publication preview and exports.

Record input and output IDs from the first phase so the later review interface
can explain earlier decisions.

## Acceptance scenarios

| Test | Observable result | Stories |
| --- | --- | --- |
| A new researcher takes the tour with workers offline | PONDER opens the right views, shows the citation and branch, and leaves personal history and library contents unchanged. | [D076](stories/walkthrough.md#d076-replay-a-demonstration-investigation), [D077](stories/walkthrough.md#d077-guide-the-reader-across-workspace-views), [D078](stories/walkthrough.md#d078-walk-through-the-alma-investigation) |
| Pause a lesson on a desktop and resume on a phone | The same account can resume at the saved step, reach the highlighted control and return to the workspace. Another account sees its own progress. | [D079](stories/walkthrough.md#d079-offer-the-tour-and-remember-progress), [D080](stories/walkthrough.md#d080-add-focused-lessons-to-help-and-tutorials), [D081](stories/walkthrough.md#d081-verify-accessible-walkthroughs-across-devices) |
| Two researchers import documents into their respective private libraries | Both can search the central collection and their own imports. Neither sees the other’s private documents or graph evidence through cross-source exploration. | [D008](stories/sources.md#d008-follow-graph-connections-without-exposing-private-material) |
| Share documents A and B, keep C private, then revoke A | The recipient can initially read, search, Delve into, and cite A and B without editing either. After revocation, new searches and graph traversal can still use B but cannot retrieve A or C. Session invitations remain unchanged. | [D009](stories/sources.md#d009-grant-and-withdraw-document-access), [D020](stories/branching.md#d020-receive-a-cited-answer-about-the-starting-excerpt) |
| Revoke access to a manuscript cited in a saved synthesis | The recipient can read the saved commentary and synthesis and follow citations to the exact saved excerpts. Opening the manuscript or fetching more context is unavailable. | [D042](stories/synthesis.md#d042-review-synthesis-changes) |
| Share a synthesis quoting a private manuscript with a reader who lacks document access | The reader sees the included quotation, citation, and commentary. Following the citation opens only the saved excerpt. Search and graph traversal reveal no additional manuscript passages. | [D044](stories/collaboration.md#d044-share-a-selected-read-only-snapshot) |
| Permanently delete a manuscript after two authorized researchers cite it | Both researchers can still open their saved excerpts and citations. Each sees that the original is unavailable. New searches cannot retrieve passages from the deleted manuscript. | [D010](stories/sources.md#d010-delete-a-private-manuscript-while-retaining-citations) |
| Compare a historical treatise covering most of the question with a modern excerpt covering one point | The treatise ranks first. Commentary can still give the modern teaching precedence on the specific point it clarifies. | [D064](stories/provenance.md#d064-compare-successive-teachings-on-a-specific-point) |
| Select only the Journal of Discourses and disable cross-source exploration | A historical question receives a historical answer without an age warning. A current doctrine question cannot cause a search of excluded collections or introduce their teachings into commentary. | [D065](stories/provenance.md#d065-check-for-later-guidance-within-my-scope) |
| Close and reopen an ordinary Ask search | Results, graph and cited text are available without repeating inference. Another uninvited account cannot open it. | [D003](stories/history.md#d003-read-my-saved-answer-with-working-citations) |
| Fork a shared session twice | The original remains read-only to recipients. Both forks show their lineage and independent edits. | [D046](stories/collaboration.md#d046-fork-a-shared-version) |
| Share version 1, then add a branch and revise a synthesis | The reader sees only version 1 until the owner shares an update. If the owner selects only the revised synthesis for the update, the new branch stays private. The existing fork stays unchanged. | [D045](stories/collaboration.md#d045-update-or-revoke-one-invitation), [D046](stories/collaboration.md#d046-fork-a-shared-version) |
| Share branch A and synthesis X while withholding branch B and synthesis Y | The reader can open and fork A and X. Neither the shared view nor its fork exposes B or Y through the tree, graph, or direct links. | [D044](stories/collaboration.md#d044-share-a-selected-read-only-snapshot), [D046](stories/collaboration.md#d046-fork-a-shared-version) |
| Merge a new branch while both authors revised the same commentary | Compare both revisions against their common version. Accept the new branch with attribution and keep the local commentary. Both prior versions remain inspectable. | [D048](stories/collaboration.md#d048-merge-selected-changes-into-my-fork) |
| Submit two branches and a revised synthesis from a fork | The original researcher accepts one branch and declines the other changes. Only the accepted branch enters the original session, with its author and history preserved. The fork stays unchanged. | [D050](stories/collaboration.md#d050-accept-individual-contributions) |
| Request evidence for a claim and review a resubmission | The reviewer can compare the original claim with the revision, read the contributor’s reply, and inspect the added evidence. The original comment still opens the version it addressed. | [D052](stories/collaboration.md#d052-resubmit-with-additional-evidence) |
| Omit A from an update and explicitly share the deletion of B | Delve offers no deletion for A. The fork owner can decline B’s removal and retain local work on both branches. | [D047](stories/collaboration.md#d047-compare-an-update-against-my-fork) |
| Revoke an invitation after the recipient edits a fork | The recipient can still read and edit the inherited research and their additions. Attribution remains visible. The original session and its later revisions are inaccessible, and source permissions are unchanged. | [D046](stories/collaboration.md#d046-fork-a-shared-version) |
| Reach a node through two branches and prune one | The cumulative graph retains the shared node and only active discovery paths. Restoring the branch returns the original paths without inference. | [D024](stories/branching.md#d024-prune-and-restore-a-subtree) |
| Start from a passage, an entity, then a relationship | The first shows surrounding text, the second uses model-selected excerpts for semantic retrieval, and the third investigates the specific claim. | [D020](stories/branching.md#d020-receive-a-cited-answer-about-the-starting-excerpt), [D021](stories/branching.md#d021-delve-from-an-entity), [D022](stories/branching.md#d022-delve-from-a-relationship) |
| Delve from an entity with many candidate relationships at all three effort levels | Each run records model-assisted relevance decisions and respects its candidate and hop limits. Ordinary Ask at Low still skips model ranking. | [D018](stories/branching.md#d018-explore-and-score-the-associated-graph), [D021](stories/branching.md#d021-delve-from-an-entity) |
| Override two Medium settings and reopen the run after the preset changes | The record shows the original preset, both overrides, and all six values used. An unchanged Medium search still works without opening the panel. | [D016](stories/branching.md#d016-choose-how-far-to-explore) |
| Start two children from a customized branch, override one child’s hop limit, then change the parent’s model | Both children keep the original model and source scope. Only the edited child and its new descendants use the revised hop limit. | [D016](stories/branching.md#d016-choose-how-far-to-explore) |
| Start from an excerpt that ranks below the cutoff | The branch commentary prompt contains the selected excerpt once. After the researcher excludes it and requests a revision, the new prompt omits it. The original version retains its evidence record. | [D020](stories/branching.md#d020-receive-a-cited-answer-about-the-starting-excerpt), [D027](stories/review.md#d027-revise-only-the-commentary) |
| The model finds the starting excerpt irrelevant | The commentary explains why the excerpt does not address the question. An answer that skips it or merely lists its citation fails this check. | [D020](stories/branching.md#d020-receive-a-cited-answer-about-the-starting-excerpt), [D028](stories/review.md#d028-check-whether-selected-passages-were-discussed) |
| Restore five passages and request a revision | The revised commentary accounts for all five. It can discuss four similar passages together, but must explain any distinct qualification in the fifth. | [D027](stories/review.md#d027-revise-only-the-commentary), [D028](stories/review.md#d028-check-whether-selected-passages-were-discussed) |
| Review a version that omits one selected passage | The checklist flags that passage as Unaddressed, links the others to their discussion, and starts no further inference. Reopening an earlier version shows its own checklist. | [D028](stories/review.md#d028-check-whether-selected-passages-were-discussed) |
| Delve from page 3 of a 40-page discourse | The section search can find page 28 but excludes the next speech in the volume. If traversal also finds page 28, both paths lead to one passage. | [D017](stories/branching.md#d017-find-passages-inside-and-beyond-the-source-section), [D018](stories/branching.md#d018-explore-and-score-the-associated-graph) |
| Import a new book with two chapters that each contain a section called “Faith” | Each section has a distinct identity. Selecting a passage confines the dedicated search to its own section without configuring the title. | [D011](stories/sources.md#d011-identify-sections-and-passage-order-at-import), [D013](stories/sources.md#d013-resolve-the-same-section-from-search-and-graph-hits) |
| Import a scan whose headings conventional parsing cannot recover | The model analyzes structure before embedding and graph extraction. Both use the same saved boundaries. Delving twice reuses the analysis. | [D012](stories/sources.md#d012-recover-unclear-structure-automatically) |
| Both methods fail to find sections in a ten-passage document | Import completes automatically. With a window of three on each side, selecting passage 2 limits the local search to passages 1–5. Broader retrieval and graph traversal still run. | [D014](stories/sources.md#d014-read-an-excerpt-in-context), [D017](stories/branching.md#d017-find-passages-inside-and-beyond-the-source-section) |
| Ask about Joseph Smith’s prophetic calling, then explicitly request counterarguments | Only the second request launches a deliberate counterargument search. Relevant qualifications remain visible in both cases. | [D019](stories/branching.md#d019-choose-whether-to-seek-counterarguments) |
| Restore excluded evidence and exclude another passage | Both original decisions remain inspectable. Commentary is flagged and no inference starts until requested. | [D026](stories/review.md#d026-decide-which-evidence-belongs-in-a-branch) |
| Exclude passage C in the worked case | Branches retain their snapshots. Warnings distinguish citations, retrieval use, possible model exposure and independently discovered evidence. | [D031](stories/review.md#d031-see-which-conclusions-a-change-may-affect) |
| Accept only part of a parent revision | The child keeps declined and local choices. Parent commentary stays out of the model input unless explicitly supplied. | [D032](stories/review.md#d032-accept-selected-parent-updates) |
| Revise, then re-explore a selected subtree | Only the latter launches retrieval. Earlier versions, evidence differences, and unaffected siblings remain available. | [D033](stories/review.md#d033-re-explore-one-branch), [D034](stories/review.md#d034-re-explore-only-affected-descendants) |
| Synthesize branches with a shared passage, a pin, and a private note | The shared source retains both paths, the pin has a recorded disposition, and the private note stays out of the prompt. | [D037](stories/synthesis.md#d037-attach-private-research-notes), [D040](stories/synthesis.md#d040-generate-a-cited-synthesis) |
| Pin a passage in A and synthesize only B and C | The synthesis considers the pin without importing the rest of A. Excluding the pin for one synthesis leaves it available by default for the next. | [D039](stories/synthesis.md#d039-choose-the-evidence-for-a-synthesis) |
| Exclude a pinned passage in B, revise B, then synthesize B and C | B’s revised commentary omits the passage. The synthesis considers it through the session pin. B’s exclusion remains in effect. | [D038](stories/synthesis.md#d038-pin-evidence-across-branches), [D040](stories/synthesis.md#d040-generate-a-cited-synthesis) |
| Pin a passage found only in a child branch, then prune its parent | Pinned evidence retains the passage and its discovery path. A new synthesis considers the pin while the subtree stays in the Recycle Bin. Restoring the subtree leaves one pin. | [D038](stories/synthesis.md#d038-pin-evidence-across-branches) |
| Permanently delete the only branch that discovered a pinned passage | The pin remains available for synthesis with its source citation, discovery date, and deleted branch identifier. The branch cannot be reopened or restored from the pin. | [D043](stories/synthesis.md#d043-permanently-delete-a-pruned-subtree) |
| Synthesize twelve branches and permanently delete three | The saved synthesis retains its text, citations, and supporting passages. A new synthesis of the nine remaining branches omits unpinned evidence unique to the deleted branches. | [D043](stories/synthesis.md#d043-permanently-delete-a-pruned-subtree) |
| Correct a transcription after a synthesis is published | The researcher receives notice and can compare both passages. The original citation still opens the original text and locator, even after the researcher adopts the correction in a new version. | [D036](stories/review.md#d036-adopt-a-source-correction-selectively), [D075](stories/publication.md#d075-verify-a-publication-after-the-research-changes) |
| Export selected sections | Each citation resolves to its source version and locator. Output identifies quotations, researcher writing and generated text. Omitted private material stays out of all formats. | [D067](stories/publication.md#d067-preview-the-material-i-want-to-publish), [D075](stories/publication.md#d075-verify-a-publication-after-the-research-changes) |
| Open the Word export and insert a footnote before the first citation | Word renumbers the existing footnotes. The table of contents reflects the heading hierarchy, illustrations are embedded, and source links and bibliography entries match the selected research. | [D071](stories/publication.md#d071-download-a-word-manuscript) |
| Select three nodes and two relationships from a larger graph | Word, PDF, PNG, and SVG show only the selection. Labels, arrow directions, and evidence references remain legible in each figure. | [D070](stories/publication.md#d070-prepare-a-graph-figure), [D071](stories/publication.md#d071-download-a-word-manuscript), [D072](stories/publication.md#d072-distribute-a-pdf) |
| Cite two pages from one book edition in different branches | The first note is full and the second shortened. Each retains its own page number. The alphabetized bibliography lists the edition once. Exporting only the second branch gives its first citation a full note. | [D069](stories/publication.md#d069-preview-chicago-notes) |
| Extract a Markdown ZIP and move the folder to another computer | Relative links resolve offline to the included bibliography and both formats of each selected graph. No Delve session is needed. | [D074](stories/publication.md#d074-take-my-research-offline) |
| Export the same selection with and without the evidence audit trail | Only the first archive includes and links to the JSON audit. Neither includes withheld passages or private notes outside the selection. | [D074](stories/publication.md#d074-take-my-research-offline) |

## Remaining work

The main design interview and the [historical provenance policy
interview](historical-provenance.md#policy-status) are complete. Authority-aware
evaluation depends on implementing and testing the [provenance rules](historical-provenance-plan.md).
Session history and branching can proceed independently.

The [prior-work review](research-ledger.md#evidence-by-claim) gives
the rationale for evaluating this design. The [Ask pilot](../retrieval/evaluation.md)
provides a baseline for retrieval. Delve still needs separate testing of
dependency warnings, evidence coverage, researcher control, and export fidelity.
