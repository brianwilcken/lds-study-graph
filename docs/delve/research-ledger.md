# Delve research ledger

[Documentation](../README.md#delve)

**Opened December 13, 2026 · Entry 001 · Prior work and evidence revision**

This ledger records what the literature and product documentation establish, which
design decisions came from the researcher, and which questions remain open.
The [Delve design](design.md) consolidates the original interview and follow-up decisions.
The [running bibliography](#running-bibliography) and [BibTeX file](delve.bib)
use the same citation keys. The sources cover research methods, software,
and the historical provenance design. Each publication needs its own
citations for the claims it makes.

## Research question

When a researcher excludes a passage from a parent investigation, which
descendants should be reviewed, and who should decide whether to revise them?

**Finding.** Several systems address parts of this problem. ReTree describes
how an agent can retrace the introduction of a disputed claim. FOREST describes
how recorded dependencies can identify work affected by a change. VisTrails
lets researchers inspect earlier states. marimo lets them defer expensive
recomputation. The researcher chose Delve's policy in [Entry 002](#entry-002).
This was a targeted review of systems from the
design discussion. It cannot establish that a combination of features is novel.

## Evidence by claim

| ID | Finding a manuscript could cite | Source and locator | Limit on interpretation |
| --- | --- | --- | --- |
| C01 | A reasoning system can retain the justifications for its beliefs and use them during revision. | [Doyle, 1979](#doyle1979tms), abstract | This predates the 1986 assumption-based approach. It does not demonstrate that a language model can fully account for its own reasoning. |
| C02 | A conclusion can have different sets of supporting assumptions in different contexts. | [de Kleer, 1986](#dekleer1986atms), p. 129 | The system operates on supplied justifications. Inferring a reliable dependency from prose is a separate problem. |
| C03 | A literature exploration tool can organize excerpts into research threads and recommend further reading from those threads. | [Kang et al., 2022](#kang2022threddy), abstract and introduction | The study concerned scientific reading. It did not test theological interpretation or synchronization across branches. |
| C04 | A search agent can trace a conflict to an earlier claim, update the evidence, regenerate a summary, and prune dependent states before continuing. | [Yang et al., 2026](#yang2026retree), §§4.3–4.5 | The authors warn that an incorrect conflict judgment can remove useful evidence. A researcher excluding a passage for relevance has not necessarily refuted it. |
| C05 | A research graph can distinguish the inputs used by a task from the evidence supporting a claim, then use declared dependencies to target reruns. | [FOREST](#forest2026), README lines 323, 479 and 580 | The repository describes the design. We did not independently test its implementation or reliability. |
| C06 | A reader can start a branch from a claim or citation and open further branches for follow-up questions. | [LearnFork](#learnforkresearchers), literature review walkthrough and tips | The interface illustrates navigation. The page does not document how changes propagate to descendants. |
| C07 | A reviewer can override a screening decision and record a reason for exclusion. Elicit also documents an audit trail for dual review. | [Elicit](#elicit2026reviews), Screening and Dual review | The documented dual-review audit trail is an Enterprise feature. The unit screened is a paper, whereas Delve may evaluate a passage or relationship. |
| C08 | Researchers can navigate earlier workflow versions and compare two versions visually. | [VisTrails](#vistrailsversiontree), Navigating Versions and Comparing Versions | A difference between workflows does not determine whether an interpretation changed. |
| C09 | A system can mark dependent outputs as stale and wait to recompute them until needed. | [marimo](#marimoruntime), On cell change, lazy execution | Notebook variables make dependencies explicit. The analogy is strongest when Delve has recorded the inputs to a particular operation. |
| C10 | A workflow can fork from a saved checkpoint with changed inputs while keeping the earlier execution history. | [LangGraph](#langgraphtimetravel), Fork | Checkpoints alone do not define access permissions, evidence inheritance, or synchronization policy. |

### Quantitative result to cite carefully

[Yang et al., Table 1 and §§5.1–5.5](https://arxiv.org/html/2608.10676v1#S5)
compare ReTree against Full-Trajectory ReAct using Qwen3-8B. GPT-5 judged
answer accuracy. Exact match was measured separately.

| Measure | Full-Trajectory ReAct | ReTree | Absolute difference |
| --- | ---: | ---: | ---: |
| Bamboogle judge accuracy, 125 questions | 36.0% | 61.6% | +25.6 percentage points |
| Pooled judge accuracy, 2,149 questions across four benchmarks | 30.1% | 44.0% | +13.9 percentage points |
| Pooled exact match, same 2,149 questions | 20.6% | 28.0% | +7.4 percentage points |

The **25.6-point** figure is the largest single-benchmark gain. These are
author-reported preprint results. They provide no estimate of Delve's accuracy,
the quality of a theological interpretation, or the effect of human review.

## Delve design record

The following decisions come from the December 13 design conversation. They
describe the researcher's preferences and have not been evaluated in a user study.

| Questions | Recorded direction |
| --- | --- |
| 1–5 | Save every Ask session automatically. Keep it private by default. Invitees can read and fork a session. Preserve authorship and fork lineage. |
| 6–9 | Give each Delve a branch. Allow pruning and restoration of subtrees. Preserve shared evidence, branch and cumulative graph views, and navigation to the branches that discovered an item. |
| 10–14 | Start from a passage, entity or relationship. Retrieve surrounding context for passages. Combine semantic search with graph traversal. Use model-assisted excerpt selection for nodes and allow a branch-specific question. |
| 15–16 | Keep a lightweight candidate audit trail. Allow manual inclusion and exclusion. Flag affected commentary for explicit revision. Keep each version's evidence set, question and model. |
| 17 | **Resolved in [Entry 002](#entry-002).** Preserve branch snapshots and let the researcher choose which changes to apply. |
| 18–20 | **Resolved in [Entry 003](#entry-003).** Synthesize selected branches, annotate and pin evidence, and choose what to publish. |
| 21 | **Resolved in [Entry 005](#entry-005).** Explore context and interpretations within the faith tradition by default. Require an explicit request for a deliberate counterargument search. |
| 22 | **Requirements in [Entry 006](#entry-006).** Account for leadership membership over time and the First Presidency’s interpretation of scripture. The [provenance project](historical-provenance.md#policy-status) records the follow-up decisions. |
| 22.1 | **Resolved in [Entry 008](#entry-008).** Establish a separate provenance and authority project before authority-aware evaluation. |
| 22.2 | **Resolved in [Entry 009](#entry-009).** Use the office and speaking capacity at the time of each statement. |
| 22.3 | **Resolved in [Entry 010](#entry-010).** Give collective statements greater doctrinal weight than individual expressions, subject to Question 22.4. |
| 22.4 | **Resolved in [Entry 011](#entry-011).** Official statements by the sitting President of the Church carry ultimate doctrinal authority regardless of counselor involvement. |
| 22.5 | **Resolved in [Entry 012](#entry-012).** Presume official status for the sitting President’s doctrinal instruction at General Conference unless expressly qualified. |
| 22.6 | **Resolved in [Entry 013](#entry-013).** Extend that presumption to other officially sponsored Church gatherings when the President speaks in his official capacity. |
| 22.7 | **Resolved in [Entry 014](#entry-014).** Apply the same authority to the sitting President’s doctrinal teachings across formats, including commercial books. |
| 22.8 | **Resolved in [Entry 015](#entry-015).** For current doctrine, the later President’s teaching takes precedence where it conflicts with a predecessor’s teaching. |
| 22.9 | **Resolved in [Entry 016](#entry-016).** Silence by later Presidents leaves an earlier teaching’s authority unchanged. |
| 22.10 | **Resolved in [Entry 018](#entry-018).** Automatically search for later prophetic guidance before warning about a teaching more than 50 years old. |
| 22.11 | **Resolved in [Entry 019](#entry-019).** Keep follow-up searches within the researcher’s chosen scope. |
| 22.12 | **Resolved in [Entry 020](#entry-020).** Rank evidence by relevance and apply authority when interpreting individual claims. |
| 23 | **Resolved in [Entry 021](#entry-021).** Search the originating work alongside the broader corpus and graph, within the boundary defined in Question 23.1. |
| 23.1 | **Resolved in [Entry 022](#entry-022).** Use the containing section, chapter, or speech across all sources. |
| 23.2 | **Resolved in [Entry 023](#entry-023).** Automatically use an LLM during ingestion when conventional parsing cannot reliably recover document structure. |
| 23.3 | **Resolved in [Entry 024](#entry-024).** Search a configurable range of neighboring passages when section boundaries remain unclear. |
| 24 | **Resolved in [Entry 025](#entry-025).** Include the excerpt selected to start a branch in its commentary inputs unless the researcher excludes it. |
| 24.1 | **Resolved in [Entry 026](#entry-026).** Explain the starting excerpt’s relevance or limitations in the branch commentary. |
| 24.2 | **Resolved in [Entry 027](#entry-027).** Extend the same discussion requirement to every manually restored passage. |
| 24.3 | **Resolved in [Entry 028](#entry-028).** Link each selected passage to its discussion and flag omissions without automatic inference. |
| 24.4 | **Resolved in [Entry 029](#entry-029).** Keep full commentary revision and omit targeted paragraph rewrites. |
| 25 | **Resolved in [Entry 030](#entry-030).** Include session pins by default across syntheses, with individual exclusions for a single synthesis. |
| 25.1 | **Resolved in [Entry 031](#entry-031).** A branch exclusion leaves the session pin intact. |
| 25.2 | **Resolved in [Entry 032](#entry-032).** Pruning preserves session pins and their discovery paths. |
| 25.3 | **Resolved in [Entry 033](#entry-033).** Permanent branch deletion preserves session pins with citations and minimal discovery records. |
| 26 | **Resolved in [Entry 034](#entry-034).** Completed syntheses retain their commentary, citations, and supporting evidence after branch deletion. |
| 27 | **Resolved in [Entry 035](#entry-035).** Preserve original text and notify researchers when they can compare it with an updated source. |
| 28 | **Resolved in [Entry 036](#entry-036).** Revoking a session invitation preserves existing forks and attribution. |
| 29 | **Resolved in [Entry 037](#entry-037).** Support researcher-owned private libraries alongside the central collection. |
| 29.1 | **Resolved in [Entry 038](#entry-038).** Grant and revoke read-only access to individual private documents independently. |
| 29.2 | **Resolved in [Entry 039](#entry-039).** Revocation preserves previously acquired research and ends further access to the source. |
| 29.3 | **Resolved in [Entry 040](#entry-040).** Readers can see quoted excerpts, citations, and commentary in shared research without gaining access to the source. |
| 29.4 | **Resolved in [Entry 041](#entry-041).** Preserve previously authorized excerpts and citations indefinitely after permanent source deletion. |
| 30 | **No, corrected in [Entry 043](#entry-043).** Readers see updates only when the owner explicitly shares a newer version. Forks remain independent. |
| 30.1 | **Resolved in [Entry 044](#entry-044).** Owners select branches and syntheses for each shared snapshot. |
| 30.2 | **Resolved in [Entry 045](#entry-045).** Let fork owners selectively merge updates using a three-way comparison. |
| 30.3 | **Resolved in [Entry 046](#entry-046).** Let fork owners propose contributions for selective review by the original researcher. |
| 30.4 | **Resolved in [Entry 047](#entry-047).** Support comments on specific contributions, requests for revision, replies, and resubmission with review history. |
| 31 | **Resolved in [Entry 048](#entry-048).** Keep publication preview and export. Leave manuscript editing to external tools. |
| 32 | **Resolved in [Entry 049](#entry-049).** Prioritize Word, with PDF, Markdown, and BibTeX as additional formats. |
| 33 | **Resolved in [Entry 050](#entry-050).** Default to Chicago Notes and Bibliography and store citation metadata independently of style. |
| 34 | **Resolved in [Entry 051](#entry-051).** Leave manual bibliographic corrections to researchers outside Delve. |
| 35 | **Resolved in [Entry 052](#entry-052).** Export selected graph elements as embedded figures or standalone PNG and SVG files. |
| 36 | **Resolved in [Entry 053](#entry-053).** Use model-assisted relevance scoring at all three Delve effort levels. |
| 37 | **Resolved in [Entry 054](#entry-054).** Allow optional retrieval overrides and preserve each operation’s effective settings. |
| 38 | **Resolved in [Entry 055](#entry-055).** Copy the parent’s retrieval settings into each new branch and keep subsequent edits local. |
| 39 | **Resolved in [Entry 056](#entry-056).** Use provisional defaults and defer formal evaluation and production tuning. |
| 40 | **Resolved in [Entry 057](#entry-057).** Package Markdown, both graph formats, BibTeX, and optional audit JSON in a portable ZIP archive. |

### Worked case for Question 17

Suppose a researcher removes passage C from the parent because it is peripheral
to the original question. Three descendants have different relationships to C.

| What the record shows | What the researcher needs to know |
| --- | --- |
| A branch cited inherited passage C. | Which paragraph cited it, which version supplied it, and whether other evidence supports that paragraph. |
| Another branch found C independently. | The local discovery may still be relevant to the narrower question. A parent exclusion need not erase that discovery. |
| A third branch used a parent summary containing C but never cited C directly. | The summary was an input. The degree of influence on the later answer is unknown. |

**Design rationale.** Keep the research tree, the corpus knowledge
graph and the record of evidence use distinct. Record which passages were
available to the model, which it cited, and which earlier summaries it received.
This would let a researcher see why Delve flagged a branch. A citation alone
cannot establish every influence on an answer.

**Proposed evaluation.** Compare automatic revision, unchanged snapshots and
researcher-controlled synchronization on the same saved investigations.
Record missed dependencies, unnecessary alerts, lost local evidence,
reviewer time and repeat inference calls. Preserve the original states for
comparison. This comparison remains a proposed study.

## Entry 002

**December 13, 2026 · Question 17 · Branch revision and inheritance**

The researcher answered Yes to all five decisions. The goal is to preserve
earlier investigations while making the consequences of an edit visible.

| Decision | Agreed behavior |
| --- | --- |
| 17.1 · Inheritance | Each new branch takes a versioned snapshot of its parent's questions, included and excluded evidence, graph, researcher overrides and commentary version. Later edits leave that snapshot intact until the researcher synchronizes it. |
| 17.2 · Dependencies | Track evidence use by operation in a separate dependency graph. Distinguish direct citations, retrieval inputs, material supplied to a model without citation, and unused inherited material. Show the basis for a warning without claiming to know how much a passage influenced the model. |
| 17.3 · Synchronization | Let the researcher review and individually accept or reject inherited additions, exclusions and commentary revisions. Preserve independent discoveries and local overrides unless the researcher explicitly changes them. |
| 17.4 · Commentary | By default, give the commentary model the research questions and selected source evidence. The researcher can inspect earlier commentary and explicitly opt to supply it to the model. Inheriting a commentary version does not automatically include it in a prompt. |
| 17.5 · Revision and re-exploration | **Revise commentary** uses the currently selected evidence without new retrieval. **Re-explore** repeats semantic search, graph traversal and scoring under the revised research state, then writes new commentary. The researcher chooses a single branch or also its affected descendants. Preserve previous versions for comparison of new, retained and lost evidence. |

## Entry 003

**December 13, 2026 · Questions 18–20 · Synthesis and publication**

The researcher answered Yes to all three questions, completing the interview.
These decisions concern how a researcher turns several investigations into a
reviewable publication while retaining control over sources and authorship.

| Question | Agreed behavior |
| --- | --- |
| 18 · Synthesis | Select any combination of branches for a unified, cited answer based on their underlying evidence. Identify common findings, conflicting readings, qualifications, inferences and gaps. Give each synthesis its own version history, citations and dependencies. |
| 19 · Researcher contributions | Attach notes to passages, nodes, relationships and branches. Keep private notes out of model prompts unless explicitly supplied. Preserve attribution. Guarantee consideration of pinned passages in synthesis without requiring agreement with the researcher's interpretation. |
| 20 · Export | Let the researcher select opening material, findings, quotations, citations, annotations, graph illustrations, competing interpretations, unresolved questions, bibliography and optional audit or inference history. Distinguish source material, human contributions and AI analysis. Proposed formats are Word, PDF, Markdown and BibTeX. |

The [design document](design.md) separates the agreed behavior from
[implementation recommendations](design.md#implementation-recommendations)
and [remaining work](design.md#remaining-work). These interview decisions introduce
no new external sources. The bibliography below concerns Delve's design.
Each exported research publication will have its own bibliography.

## Entry 004

**December 13, 2026 · Religious bias, omission and scripture citation research**

The [partnership notes](research-partners.md) propose a reader study.
The works below inform its design. No study participants or collaborators
have been recruited.

| ID | Finding a manuscript could cite | Source and locator | Limit on interpretation |
| --- | --- | --- | --- |
| C11 | Carty and colleagues report reviewing over 12,000 papers on bias in language models and finding comparatively little attention to religious bias. | [Carty et al., 2026](#carty2026religious), repository abstract | The review concerns coverage in the literature. It gives no estimate of bias in Delve. |
| C12 | The AllFaith Religious Representation Benchmark uses 150 questions, a model judge for the presence of religious references, and a human survey of expectations. | [Wingate et al., 2026](#wingate2026omissive), abstract, version 1 | Mentioning religion in an answer to an everyday question is a different outcome from fairly selecting evidence for an explicitly religious question. |
| C13 | The Scripture Citation Index links verses to citations in general conference, the Journal of Discourses and Teachings of the Prophet Joseph Smith. | [Liddle et al.](#liddlescriptureindex), version 3.5.1, Overview and History | Known links could help test retrieval. A citation does not establish support for a particular interpretation. |

## Entry 005

**December 13, 2026 · Question 21 · Default scope of inquiry**

The researcher answered Yes to the revised question. Delve should seek
context, complementary teachings, qualifications, and alternative readings
within the faith tradition. A deliberate search for counterarguments or
challenges to foundational beliefs requires an explicit request. Relevant
evidence encountered during ordinary retrieval remains available for review.
This [design decision](design.md#default-scope-of-inquiry) reflects the
researcher’s preference. Its effect on trust and bias remains untested.

## Entry 006

**December 13, 2026 · Question 22 · Doctrinal authority over time**

The researcher specified that Delve needs current and historical leadership
information to weigh doctrinal interpretations. The researcher also identified
the authority of canonized scripture under interpretation by the First
Presidency. These are [design requirements](design.md#doctrinal-authority-over-time).
The interview has yet to establish how changes in office affect prior
statements or how to weigh individual and collective statements.

## Entry 007

**December 13, 2026 · Question 22.1 · Source metadata audit**

Read-only checks of the local Neo4j graph and source files. These are
observations of the current collection. They do not establish historical
accuracy, complete coverage of any period, or a rule for weighing authority.

| ID | Observation | What was checked |
| --- | --- | --- |
| C14 | All 59,760 conference evidence records linked to a talk. All 244,494 corpus evidence records linked through a passage to a document. Both groups had start and end offsets. | Counted evidence nodes and matched paths via `FROM_CONFERENCE_TALK` or `FROM_CORPUS_CHUNK` and `HAS_CHUNK`. This checks linkage, not the accuracy of attribution. |
| C15 | All 4,305 conference talks had a URL and conference month from April 1971 through October 2026. Of these, 373 lacked an author and all lacked a populated session field. | Counted nonblank properties on `ConferenceTalk`. A conference month cannot resolve a change of office within that month. |
| C16 | Excluding the imported collection, 15 of 144 corpus documents had structured dates. Fourteen were McConkie speeches and one was a book edition. | Checked `CorpusDocument.date` by collection. A book date cannot date individual quotations. Documents vary in size from a speech to a whole volume. |
| C17 | Of 1,452 Journal of Discourses entries, 1,427 had speaker text. No passage had a date field. A full English month, day, and 1800s year appeared in the first 300 characters of 1,183 opening passages. | Grouped by volume and discourse. Scanned `part = 1` for date candidates. An incidental date can match and an abbreviated date can be missed. Volume 1, entry 5 gives an example of a delivery date in the text. |
| C18 | The local historical conference file contained 147 reports spanning April 1880 to October 1970 and 21,232 page-linked passages. The graph had no documents in this collection. | Inspected `data/retrieval/historical-conference-reports.json`. The [builder](../../scraper/build_conference_corpus.py) records conference month and scan provenance. The [Neo4j exporter](../../scraper/export_neo4j.py) omits the corpus fields `conference`, `scan_sha1`, and `transcription` from its field lists. |

**Design implication.** Keep the date of a statement separate from its
publication, compilation, and later quotation. Record date precision and
supporting sources. The graph has no dedicated record of dated leadership
terms or of the capacity in which someone spoke. A byline alone cannot
establish that a statement was issued on behalf of a governing body.
The [graph reader](../../scraper/study_ui/graph.py) and [passage formatter](../../scraper/study_ui/retrieval.py)
also omit the corpus document date from the evidence displayed by Ask.

## Entry 008

**December 13, 2026 · Question 22.1 · Prerequisite project**

The researcher approved establishing Historical Provenance and Ecclesiastical
Authority as a separate project before Delve evaluates evidence by authority.
The [design](historical-provenance.md) and [implementation plan](historical-provenance-plan.md)
are drafts. The earlier question about changes in a speaker’s office remains
open as Question 22.2.

## Entry 009

**December 13, 2026 · Question 22.2 · Authority at the time of a statement**

The researcher answered Yes. A later calling leaves the original statement’s
authority unchanged. Treat a subsequent reaffirmation as separate evidence
with its own authority. The [agreed rule](historical-provenance.md#authority-at-the-time-of-a-statement)
settles the question left open in Entry 008.

## Entry 010

**December 13, 2026 · Question 22.3 · Collective authority**

The researcher answered Yes. Under [Delve’s design](historical-provenance.md#collective-authority),
both collective statements in the example carry greater doctrinal weight
than the Apostle’s individual address. The decision leaves their relative
weight and the President of the Church’s individual authority open.

## Entry 011

**December 13, 2026 · Question 22.4 · Official presidential statements**

The researcher specified that Delve should assign ultimate doctrinal
authority to an official statement by the sitting President of the Church,
regardless of his counselors’ involvement. This [design rule](historical-provenance.md#official-statements-by-the-president-of-the-church)
takes precedence over the general preference for collective statements.
How to identify an official statement remains open.

## Entry 012

**December 13, 2026 · Question 22.5 · Presidential teaching at General Conference**

The researcher approved a [presumption of official prophetic teaching](historical-provenance.md#general-conference)
for doctrinal instruction by the sitting President at General Conference.
Explicit qualifications of personal opinion, speculation, or uncertainty
remove that presumption for the affected teaching. The decision leaves
other settings open.

## Entry 013

**December 13, 2026 · Question 22.6 · Presidential teaching at other gatherings**

The researcher approved extending the General Conference presumption and
its exceptions to [other officially sponsored Church gatherings](historical-provenance.md#other-officially-sponsored-church-gatherings)
when the sitting President acts in his official ecclesiastical capacity.
The decision covers spoken instruction. Written works remain open.

## Entry 014

**December 13, 2026 · Question 22.7 · Personally authored books**

The researcher answered No to requiring additional evidence of official
prophetic intent. The [agreed rule](historical-provenance.md#doctrinal-teachings-in-any-format)
extends to doctrinal teachings by the sitting President in any format.
This resolves the written works question left open in Entry 013.

## Entry 015

**December 13, 2026 · Question 22.8 · Teachings of successive Presidents**

The researcher specified that [the later prophet’s teaching takes precedence](historical-provenance.md#teachings-of-successive-presidents)
when answering a current doctrinal question where the teachings conflict.
Delve preserves the earlier teaching and explains the difference even if
the later President did not explicitly repudiate it. This decision leaves
open how to treat a teaching that successors have not addressed.

## Entry 016

**December 13, 2026 · Question 22.9 · Silence of subsequent Presidents**

The researcher answered Yes. Under [Delve’s rule](historical-provenance.md#teachings-of-successive-presidents),
the earlier teaching retains its original authority indefinitely unless
a successor clarifies, modifies, or corrects it. Silence supplies no
reaffirmation. How to report incomplete search coverage remains open.

## Entry 017

**December 13, 2026 · Question 22.10 · Age and search coverage**

The researcher would continue to apply an earlier teaching when semantic
search finds no later prophetic guidance and proposed [a warning after
50 years](historical-provenance.md#age-warning-for-current-doctrine).
This threshold is a design preference. We have no measured estimate of
how often later teachings supersede earlier ones. Whether Delve should
automatically run a separate targeted search remains open.

## Entry 018

**December 13, 2026 · Question 22.10 · Targeted search before an age warning**

The researcher answered Yes to the revised question in [Entry 017](#entry-017).
When the most recent relevant prophetic teaching retrieved is more than
50 years old, Delve [automatically searches for later guidance](historical-provenance.md#age-warning-for-current-doctrine)
before issuing a warning. If no later guidance is found, the teaching
retains its authority. The scope of that search remains open.

## Entry 019

**December 13, 2026 · Question 22.11 · Researcher control of source selection**

The researcher rejected automatic expansion into excluded collections.
Experienced researchers may deliberately limit an inquiry to historical
archives. The [scope rule](historical-provenance.md#researcher-control-of-source-selection)
applies even when the question asks about current doctrine. It limits
the automatic search agreed in Entry 018.

## Entry 020

**December 13, 2026 · Question 22.12 · Relevance and authority**

The researcher prioritized a historical treatise covering 90% of the
intended question over a modern excerpt covering 25%. These percentages
illustrate relative coverage. The [ranking decision](historical-provenance.md#relevance-and-authority)
sets no numeric scoring formula. A modern clarification can still govern
the specific point it addresses in an answer about current doctrine.

## Entry 021

**December 13, 2026 · Question 23 · Search within the originating document**

The researcher approved an automatic [semantic search within the originating
document](design.md#search-within-the-originating-section) when starting
from a passage. Keep adjacent context, broader retrieval, and graph traversal.
The [corpus builder](../../scraper/build_corpus.py) stores each Journal of Discourses
volume as one document and identifies individual discourses on its passages.
The boundary for the dedicated search remains open.

## Entry 022

**December 13, 2026 · Question 23.1 · Boundaries across collections**

The researcher defined the [dedicated search scope](design.md#search-within-the-originating-section)
as the section, chapter, or speech containing the selected passage. This
refines Entry 021. The rule must work across hundreds of new sources
without configuring each title.

**C19 · Local observation.** A read-only scroll of all 95,783 points in
the local Qdrant passage index found 23,741 with a document and discourse,
12,237 with a talk ID, and 7,497 with a document and chapter. No point had
a `section_id`. The remaining 52,308 points may have boundaries recoverable
from other metadata or source files. Counts include all indexed points,
regardless of publication status. Field presence does not verify accuracy.

The [indexer](../../scraper/index_qdrant.py) embeds passage text and carries
metadata separately. The [importer](../../scraper/import_media.py) uses HTML
headings, PDF pages, plain text chunks, or timed media segments. The
[retriever](../../scraper/study_ui/retrieval.py) filters by collection. The
[proposed ingestion design](design.md#preserve-section-boundaries-during-import)
would make section identities available to retrieval across formats.

## Entry 023

**December 13, 2026 · Question 23.2 · Recovering document structure**

The researcher approved [model-assisted structure recovery](design.md#recovering-document-structure)
before embedding and graph extraction when conventional parsing falls short.
The resulting structure is reusable across searches. The fallback for
passages whose boundaries remain uncertain is still open.

## Entry 024

**December 13, 2026 · Question 23.3 · Unresolved section boundaries**

The researcher approved a [configurable passage window](design.md#recovering-document-structure)
when both conventional parsing and model-assisted recovery fail. Ingestion
continues without manual intervention. Only the local search uses the
window. The default number of passages remains open.

## Entry 025

**December 13, 2026 · Question 24 · Researcher-selected excerpt**

The researcher approved [guaranteed inclusion in branch commentary](design.md#evidence-review-and-commentary)
for the passage that starts a Delve, regardless of its relevance score.
The model remains free to question its applicability or interpretation.
The researcher may later exclude the passage.

## Entry 026

**December 13, 2026 · Question 24.1 · Explicit discussion of the starting excerpt**

The researcher approved [explicit discussion](design.md#evidence-review-and-commentary)
of the starting excerpt while it remains included. If the model finds no
connection to the research question, it must explain that judgment.

## Entry 027

**December 13, 2026 · Question 24.2 · Manually restored evidence**

The researcher approved [explicit discussion of every restored passage](design.md#evidence-review-and-commentary)
while it remains included. Commentary may group related passages when it
accounts for each selection. Restoration still waits for the researcher
to request a revision before generating new commentary.

## Entry 028

**December 13, 2026 · Question 24.3 · Evidence coverage checklist**

The researcher approved an [evidence coverage checklist](design.md#evidence-review-and-commentary)
showing how the commentary treated each selected passage and where readers
can inspect that discussion. Missing coverage is flagged for review.
The researcher decides whether to request further inference.

## Entry 029

**December 13, 2026 · Question 24.4 · Revision scope**

The researcher declined targeted rewrites to address overlooked evidence.
The [coverage checklist](design.md#evidence-review-and-commentary) still
flags omissions. The researcher can request a full commentary revision
under Question 17.5.

## Entry 030

**December 13, 2026 · Question 25 · Session-wide pins**

The researcher approved [session-wide pins](design.md#synthesis-annotations-and-pins).
Each synthesis considers pinned passages by default even when the
originating branch is unselected. A researcher may omit a pin from one
synthesis without unpinning it for the session.

## Entry 031

**December 13, 2026 · Question 25.1 · Branch exclusions and session pins**

The researcher confirmed that [excluding a pinned passage in a branch](design.md#synthesis-annotations-and-pins)
affects only that branch. Future syntheses continue to consider the pin
by default. Removing its session-wide status requires an explicit **Unpin**.

## Entry 032

**December 13, 2026 · Question 25.2 · Pins from pruned branches**

The researcher confirmed that [pinned evidence](design.md#synthesis-annotations-and-pins)
remains available in a dedicated session collection when its originating
branch moves to the Recycle Bin. Preserve the original discovery path.
This decision covers recoverable pruning. Permanent deletion remains open.

## Entry 033

**December 13, 2026 · Question 25.3 · Pins after permanent branch deletion**

The researcher approved keeping [pinned passages](design.md#synthesis-annotations-and-pins)
in the session after permanently deleting their originating branch. Keep
the citation and a minimal record of when and where the passage was found.
The pin does not retain the deleted branch’s questions, commentary, or
other branch-specific research data.

## Entry 034

**December 13, 2026 · Question 26 · Completed syntheses after branch deletion**

The researcher confirmed that [completed synthesis versions](design.md#synthesis-annotations-and-pins)
survive permanent deletion of their originating branches. Each version
keeps its commentary, citations, and supporting evidence, including unpinned
passages. New syntheses use selected active branches and session pins.

## Entry 035

**December 13, 2026 · Question 27 · Source revisions**

The researcher approved [preserving the exact source text used in research](design.md#source-revisions).
When a newer revision is available, Delve notifies the researcher and
offers a comparison. The researcher decides whether to revisit conclusions.
Earlier citations retain their original targets.

## Entry 036

**December 13, 2026 · Question 28 · Revoked invitations and existing forks**

The researcher confirmed that [existing forks](design.md#sessions-and-ownership)
remain independently accessible and editable after the owner revokes a
session invitation. Forks retain inherited research and permanent attribution.
The recipient loses access to the original session and subsequent changes.
Source permissions remain independent.

## Entry 037

**December 13, 2026 · Question 29 · Private research libraries**

The researcher answered Yes to the revised question. Individual researchers
will be able to import and maintain [private libraries](design.md#private-research-libraries)
separate from the central collection. This decision leaves individual
source grants and revocation rules open.

## Entry 038

**December 13, 2026 · Question 29.1 · Selective source sharing**

The researcher approved [individual document grants](design.md#private-research-libraries).
Recipients can read, search, Delve into, and cite shared documents. Each
grant can be revoked separately. How revocation affects previously saved
evidence remains open.

## Entry 039

**December 13, 2026 · Question 29.2 · Retaining evidence after revocation**

The researcher approved [retaining excerpts, citations, commentary, and
syntheses](design.md#private-research-libraries) acquired under an active
document grant. Once revoked, the recipient cannot reopen the source,
search it, or retrieve more passages. Sharing saved excerpts with third
parties remains open.

## Entry 040

**December 13, 2026 · Question 29.3 · Sharing research that quotes private sources**

The researcher approved [sharing quoted excerpts, citations, and associated
commentary](design.md#private-research-libraries) with readers who lack
access to the underlying document. The invitation gives those readers
access only to the material included in the shared research. Retrieving
additional passages requires a separate document grant.

## Entry 041

**December 13, 2026 · Question 29.4 · Permanent source deletion**

The researcher confirmed that [permanent deletion of a private source](design.md#private-research-libraries)
leaves excerpts and citations saved under authorized access available
indefinitely. Delve marks the original document as unavailable.

## Entry 042

**December 13, 2026 · Question 30 · Sharing work in progress**

**Superseded by [Entry 043](#entry-043).**

The researcher confirmed that [invited readers](design.md#sessions-and-ownership)
automatically see later changes in the original session while access
remains active. Each fork preserves the version visible when it was
created and evolves independently.

## Entry 043

**December 13, 2026 · Question 30 · Correction to Entry 042**

The researcher changed the answer to **No**. [Session invitations](design.md#sessions-and-ownership)
grant read-only access to the explicitly shared version. Subsequent work
remains private until the owner shares an update. Existing forks remain
independent.

## Entry 044

**December 13, 2026 · Question 30.1 · Selective sharing**

The researcher approved [selecting branches and syntheses](design.md#sessions-and-ownership)
for both the first shared snapshot and subsequent updates. Readers can
view and fork the selected material. Withheld work stays private.

## Entry 045

**December 13, 2026 · Question 30.2 · Merging updates into a fork**

The researcher approved [three-way comparison and selective merging](design.md#merging-updates-into-a-fork).
The fork owner compares the original shared snapshot, a newly shared
version, and their current fork. They resolve conflicts and choose which
changes to accept. Preserve attribution and prior versions. An omitted
branch never implies deletion.

## Entry 046

**December 13, 2026 · Question 30.3 · Contributing to the original research**

The researcher approved [contribution proposals](design.md#contributing-to-the-original-research)
from forks. The original researcher can accept or decline individual
changes. Accepted contributions retain their authorship and history.
Both researchers retain exclusive control over edits to their own work.

## Entry 047

**December 13, 2026 · Question 30.4 · Scholarly peer review**

The researcher approved [review comments and revision requests](design.md#contributing-to-the-original-research)
on individual passages, claims, relationships, and commentary paragraphs.
Contributors can respond with additional evidence and submit revisions.
Delve preserves prior submissions and the discussion around them.

## Entry 048

**December 13, 2026 · Question 31 · Manuscript editing**

The researcher declined an integrated manuscript editor. The [publication
workflow](design.md#publication-and-export) retains the selection, preview,
and export capabilities agreed in Question 20.

## Entry 049

**December 13, 2026 · Question 32 · Primary export format**

The researcher selected [Microsoft Word (.docx)](design.md#publication-and-export)
as the primary export. Include native numbered footnotes, formatted
bibliographies, embedded graph illustrations, hierarchical headings, a
table of contents, and source links where available. Keep quotations,
researcher annotations, and AI commentary distinguishable. Retain PDF,
Markdown, and BibTeX as additional options.

## Entry 050

**December 13, 2026 · Question 33 · Academic citation standards**

The researcher selected [Chicago Notes and Bibliography](design.md#publication-and-export)
as the default for scholarly exports. Use full first notes, shortened
subsequent notes, and an alphabetized bibliography. Preserve source-specific
locators and publication details independently of the formatting style.

## Entry 051

**December 13, 2026 · Question 34 · Bibliographic corrections**

The researcher declined an integrated metadata correction feature.
Consistent with Question 31, the [export workflow](design.md#publication-and-export)
leaves manual citation corrections to the researcher after export.

## Entry 052

**December 13, 2026 · Question 35 · Graph illustrations**

The researcher approved [publication figures](design.md#publication-and-export)
made from selected nodes and relationships. Preserve labels, relationships,
and supporting evidence references in Word and PDF figures and standalone
high-resolution PNG and scalable SVG exports.

## Entry 053

**December 13, 2026 · Question 36 · Delve retrieval effort**

The researcher approved [model-assisted relevance scoring](design.md#retrieval-effort)
at Low, Medium, and High effort. Candidate limits and graph depth vary by
effort. This decision applies to Delve and leaves ordinary Ask unchanged.

## Entry 054

**December 13, 2026 · Question 37 · Advanced retrieval controls**

The researcher approved [optional overrides](design.md#retrieval-effort)
for semantic search depth, graph hops, candidate count, neighboring
context, relevance threshold, and exploration time. Keep the three
standard presets and record the values used for each operation.

## Entry 055

**December 13, 2026 · Question 38 · Inheriting retrieval settings**

The researcher approved [automatic inheritance](design.md#retrieval-effort)
of the immediate parent’s model, source scope, effort preset, and custom
retrieval settings. Each branch retains its own configuration. Overrides
apply to that branch and become defaults for its future children.

## Entry 056

**December 13, 2026 · Question 39 · Timing of retrieval evaluation**

The researcher approved [provisional, configurable defaults](design.md#retrieval-effort).
Development includes functional verification. Reserve formal evaluation of
research quality for a future academic collaboration and calibrate performance
on the eventual production infrastructure. The [existing Ask pilot](../retrieval/evaluation.md)
covered five questions on the local cluster. It cannot establish production
performance or optimal settings for Delve.

## Entry 057

**December 13, 2026 · Question 40 · Portable Markdown archives**

The researcher approved a [self-contained ZIP export](design.md#portable-markdown-archives)
with a Markdown document, selected figures in both SVG and PNG, a BibTeX
bibliography, and an optional JSON evidence audit. Relative links keep the
included files connected after extraction. This completes the main Delve
interview. The [historical provenance project](historical-provenance.md#policy-status)
tracks its policy decisions separately.

## Entry 058

**December 13, 2026 · HP-1 · Presiding authority and joint statements**

The researcher identified section 107 as a starting point for
[HP-1](historical-provenance.md#hp-1--presiding-authority-and-joint-statements).
No decision on the relative weight of joint statements has been recorded.

| ID | Finding | Source and locator | Limit on interpretation |
| --- | --- | --- | --- |
| C20 | Section 107 compares the authority of the Twelve as a quorum with the Presidency and describes the Twelve acting under the Presidency’s direction. | [Doctrine and Covenants 107](#dc107), verses 22–24 and 33 | The comparison concerns quorums. It does not assign a weight to a publication based on its signatories. |
| C21 | President Hinckley cites President Joseph F. Smith to explain the distinction between an organized First Presidency and periods when the Twelve preside. | [Hinckley, 2005](#hinckley2005quorum), “Set Forth by Revelation” | The 1906 statement is cited through Hinckley. The original publication was not independently checked. |

## Entry 059

**December 13, 2026 · HP-1.1 · Presiding authority between presidencies**

The researcher approved the [succession rule](historical-provenance.md#hp-1--presiding-authority-and-joint-statements)
informed by [C20 and C21](#entry-058). Delve recognizes the Twelve acting
collectively as the highest presiding body during the interval between
dissolution and reorganization of the First Presidency. The First Presidency
resumes presiding upon reorganization. The relative weight of a joint
proclamation remains a separate decision.

## Entry 060

**December 13, 2026 · HP-1.2 · Joint proclamations**

The researcher approved [equal doctrinal weight](historical-provenance.md#hp-1--presiding-authority-and-joint-statements)
for a First Presidency statement and a joint proclamation with the Quorum
of the Twelve affirming the same teaching. Delve records the broader
concurrence as evidence of institutional unanimity. This resolves the
design question left open in [Entry 059](#entry-059).

## Entry 061

**December 13, 2026 · HP-2.1 · Explicitly delegated instruction**

The researcher approved [attributing a specific instruction to the First
Presidency](historical-provenance.md#hp-2--institutional-authorization)
when an Apostle explicitly states that the Presidency asked him to convey
it. Preserve the Apostle’s identity as speaker. The delegation covers
only the identified instruction.

## Entry 062

**December 13, 2026 · HP-2.2 · Assignment of a subject**

The researcher confirmed that [assigning a speaking topic](historical-provenance.md#hp-2--institutional-authorization)
leaves the Apostle’s teachings under his individual authority. Attribution
to the First Presidency requires additional evidence covering the specific
teaching.

## Entry 063

**December 13, 2026 · HP-2.3 · Official Church publications**

The researcher answered No to the [proposed intermediate rank](historical-provenance.md#hp-2--institutional-authorization)
for official Church publications. The answer leaves open whether publication
alone establishes institutional endorsement of an unsigned teaching.

## Entry 064

**December 13, 2026 · HP-2.4 · Institutional endorsement through publication**

The researcher approved [official publication through an authorized Church
channel](historical-provenance.md#hp-2--institutional-authorization) as
sufficient evidence of institutional endorsement of doctrinal instruction,
even when the author and approving authorities are unidentified. The
decision establishes no particular doctrinal rank.

## Entry 065

**December 13, 2026 · HP-2.5 · Doctrinal weight of unsigned instruction**

The researcher declined to give an unsigned teaching in a current Church
manual the same authority as a formal First Presidency statement on the
basis of publication alone. The [institutional endorsement](historical-provenance.md#hp-2--institutional-authorization)
recorded under HP-2.4 still applies. No alternative rank was selected.

## Entry 066

**December 14, 2026 · HP-2.6 · Supporting evidence in official publications**

The researcher approved treating [unsigned doctrinal instruction](historical-provenance.md#hp-2--institutional-authorization)
in official Church publications as institutionally endorsed supporting
evidence without a fixed ecclesiastical rank. Trace cited scripture and
identifiable prophetic teachings to their original sources and evaluate
their authority separately from the publication’s interpretation.

## Entry 067

**December 14, 2026 · HP-3.1 · Historical boundaries**

The researcher approved [evaluating historical questions in their own
time](historical-provenance.md#hp-3--historical-doctrinal-interpretation).
Delve uses teachings, revelations, and ecclesiastical authority available
at the requested date. Subsequent doctrinal developments do not govern
the interpretation of that period.

## Entry 068

**December 14, 2026 · HP-3.2 · Historical teachings in later publications**

The researcher confirmed that [a contemporaneously recorded teaching](historical-provenance.md#hp-3--historical-doctrinal-interpretation)
retains its original date for historical eligibility when republished.
Preserve the publication date, compiler, edition, and transcription history.
Editorial commentary retains its own date and attribution.

## Entry 069

**December 14, 2026 · HP-3.3 · Retrospective eyewitness accounts**

The researcher approved [including later eyewitness recollections](historical-provenance.md#hp-3--historical-doctrinal-interpretation)
as evidence about an earlier event even when no contemporary record survives.
Delve identifies the account as retrospective and shows the event date,
the first recording date, and the elapsed time. Relative weight remains open.

## Entry 070

**December 14, 2026 · HP-3.4 · Conflicting eyewitness accounts**

The researcher approved [giving greater weight to a contemporaneous account](historical-provenance.md#hp-3--historical-doctrinal-interpretation)
when conflicting eyewitness accounts are otherwise comparably credible.
Delve preserves both accounts and explains the specific discrepancies.

## Entry 071

**December 14, 2026 · HP-4.1 · Leadership records**

The researcher approved [giving official Church-maintained records
precedence](historical-provenance.md#hp-4--historical-leadership-verification)
for appointments and terms of service when third-party accounts conflict.
Keep the conflicting records available for scholarly review.

## Entry 072

**December 14, 2026 · HP-4.2 · Effective dates of service**

The researcher approved [recording appointment milestones separately](historical-provenance.md#hp-4--historical-leadership-verification).
Use the officially established effective dates to resolve offices and
memberships at the time of a statement. This includes releases and
reassignments.

## Entry 073

**December 14, 2026 · HP-4.3 · Incomplete service dates**

The researcher approved [preserving documented date precision](historical-provenance.md#hp-4--historical-leadership-verification).
When the available dates leave the speaker’s office uncertain at the
time of a statement, Delve identifies the uncertainty and its cause.

## Entry 074

**December 14, 2026 · HP-4.4 · Conflicting official records**

The researcher approved [preserving both official records](historical-provenance.md#hp-4--historical-leadership-verification)
and flagging unresolved conflicts over effective dates for human review.
Only statements for which the disputed date could change the speaker’s
office receive an uncertainty warning about that conflict. This concludes
the Historical Provenance policy interview.

## Entry 075

**December 14, 2026 · Project identity and research method**

The researcher adopted **PONDER Restoration Studies** as the working
name of the independent project. PONDER stands for *Platform for Organizing
and Navigating Documentary Evidence of the Restoration*. Use the full name
on first reference in publications. Trademark clearance remains open
before public release.

The [six-step research method](../../README.md#the-ponder-research-method)
is a proposal for the methods section of the eventual paper. For example,
a researcher might **Pose** a question about eternal law, **Observe** the
wording of a John Taylor passage, **Navigate** to related discourses,
**Delve** into what Taylor meant by law, **Evaluate** whether the text
supports a claim about who established that law, and **Record** the
citations and any uncertainty. The [Ask pilot](../retrieval/evaluation.md)
motivates this example. The method's effectiveness remains to be tested.

Use **Ask** for initiating an inquiry, **Explore** for navigating the
graph, **Delve** for branching from evidence, **Synthesize** for combining
findings, and **Publish** for preparing scholarly work. The
[story checklist](stories/README.md) tracks which features are available.

## Entry 076

**December 14, 2026 · Optional guided walkthroughs**

The researcher requested instructional bubbles that explain each control
and navigate automatically between workspace pages. They accepted a first-use
invitation, a recorded example using Alma 32, and replayable task-specific
lessons under **Help & Tutorials**. Replaying saved results lets someone
with an empty account practice without waiting for inference or adding
demonstration results to their research.

Schedule the [walkthrough stories](stories/README.md#guided-walkthroughs)
after evidence review and revision. The [script and lesson durations](walkthrough.md)
are design proposals. Their clarity and timing still need user testing.

## Running bibliography

All online sources were consulted on **December 13, 2026**. Claims C01–C10
cover the original discussion and Doyle’s historical contribution.
Entry 004 adds two research papers and a scripture index.
Dates for undated guides are left open. Version and access information identify
the material reviewed.

### Scholarly publications

#### doyle1979tms

Doyle, Jon. 1979. [A truth maintenance system](https://doi.org/10.1016/0004-3702%2879%2990008-0).
*Artificial Intelligence* 12(3), 231–272.
[Related MIT AI Memo 521 and public abstract](https://dspace.mit.edu/entities/publication/5377b306-4ecc-4687-b1f5-78cbb4a0543a).

#### dekleer1986atms

de Kleer, Johan. 1986. [An assumption-based TMS](https://doi.org/10.1016/0004-3702%2886%2990080-9).
*Artificial Intelligence* 28(2), 127–162.
[Author-hosted text, p. 129](https://www.dekleer.org/Publications/An%20Assumption-Based%20TMS.pdf#page=3).

#### kang2022threddy

Kang, Hyeonsu, Joseph Chee Chang, Yongsung Kim, and Aniket Kittur. 2022.
[Threddy: An Interactive System for Personalized Thread-based Exploration and Organization of Scientific Literature](https://doi.org/10.1145/3526113.3545660).
*Proceedings of the 35th Annual ACM Symposium on User Interface Software and Technology*
(UIST ’22), article 94, 1–15. ACM.
[Open manuscript, version 2](https://arxiv.org/abs/2208.03455v2).
Use the proceedings DOI for publication. The preprint lists the first author as Hyeonsu B. Kang.
The proceedings metadata was checked against [Crossref](https://api.crossref.org/works/10.1145/3526113.3545660)
and [DBLP](https://dblp.org/rec/conf/uist/KangCKK22). The open manuscript was used for the content review.

### Preprints and repository manuscripts

#### yang2026retree

Yang, Aijun, Qianxue Guo, Ziyi Huang, Yuxuan Chen, Shiyou Qian, and Jian Cao.
2026. [Self-Correcting Long-Horizon Search Agents via Tree-Structured Memory](https://doi.org/10.48550/arXiv.2608.10676).
arXiv:2608.10676v1, August 11. [Version reviewed](https://arxiv.org/html/2608.10676v1).
Check for a revised or peer-reviewed edition before submission.

#### carty2026religious

Carty, Sheryl, Nancy Fulda, and Walter Reade. 2026.
[Religious Bias in LLMs is Significantly Understudied](https://scholarsarchive.byu.edu/facpub/9613/).
BYU ScholarsArchive, Faculty Publications 9613. Repository abstract consulted.

#### wingate2026omissive

Wingate, David, Sheryl Carty, Joshua Coates, Daniel Feldman, Nancy Fulda,
Larry Howell, Brett Israelson, Dallin Jacobs, Jonathan Karr, John Paul Kimes,
Elisabeth Kincaid, Paul Martens, Gavin Mobley, Suzana Pinheiro, Lindsay Slemboski,
and Peter Whiting. 2026.
[Omissive Bias in Religious Representation: Benchmarking LLM Answers to Everyday Ethical Decision-making](https://arxiv.org/abs/2605.24319v1).
arXiv:2605.24319, version 1, May 23. Abstract consulted.

### Software and documentation

#### liddlescriptureindex

Liddle, Stephen W., Steven C. Harper, and Richard C. Galbraith.
[Scripture Citation Index](https://scriptures.byu.edu/content/talks_ajax/).
Version 3.5.1. Overview and History.

#### forest2026

mikamikasuki. 2026. [FOREST](https://github.com/mikamikasuki/forest).
GitHub repository. README revision of October 17, commit
[`d0353815`](https://github.com/mikamikasuki/forest/blob/d0353815faa94e998e8ac7db47bdc8ce7ba82af4/README.md#L479).
The account name identifies the repository owner.

#### learnforkresearchers

LearnFork. n.d. [LearnFork for Researchers](https://learnfork.com/docs/use-case-researchers).
LearnFork documentation.

#### elicit2026reviews

Elicit. 2026. [Systematic Reviews in Elicit](https://support.elicit.com/en/articles/14759154-systematic-reviews-in-elicit).
Elicit Help Center, November 6.

#### vistrailsversiontree

VisTrails. n.d. [Interacting with the Version Tree](https://www.vistrails.org/usersguide/v2.0/html/version_tree.html).
VisTrails documentation, version 2.0.3.

#### marimoruntime

marimo. 2026. [Runtime configuration](https://docs.marimo.io/guides/configuration/runtime_configuration/).
marimo documentation. Page dated December 11.

#### langgraphtimetravel

LangChain. n.d. [Use time-travel](https://docs.langchain.com/oss/python/langgraph/use-time-travel).
LangGraph Python documentation.

### Sources for historical provenance

#### dc107

The Church of Jesus Christ of Latter-day Saints. [Doctrine and Covenants, section 107](https://www.churchofjesuschrist.org/study/scriptures/dc-testament/dc/107?lang=eng).
English online edition, verses 22–24 and 33.

#### hinckley2005quorum

Hinckley, Gordon B. 2005. [The Quorum of the First Presidency](https://www.churchofjesuschrist.org/study/ensign/2005/12/the-quorum-of-the-first-presidency?lang=eng).
*Ensign*, December, 46–50.

## Maintaining the record

1. Append a dated entry for each new investigation. Give each new claim the next
   unused C-number. Keep earlier claims and record corrections against their IDs.
2. Give each work one stable key in this bibliography and in [delve.bib](delve.bib).
   Reuse the key across claims. Record a page, table, section, or commit for each claim.
3. Separate reported findings, our own tests, and design proposals. Record any
   change to a design decision with its date and reason.
4. Before submission, verify editions and links. If a published version supersedes
   a preprint, check that its claims and numbers still match before changing the
   citation. Preserve the original version locator here.
