# Delve research ledger

**Opened December 13, 2026 · Entry 001 · Prior work and evidence revision**

This ledger records what the literature and product documentation establish, which
design decisions came from the researcher, and which questions remain open.
The [Delve design](DELVE.md) consolidates the completed interview.
The [running bibliography](#running-bibliography) and [BibTeX file](delve.bib)
use the same citation keys. The sources below concern research methods and
software. A future publication will need separate citations for theological claims.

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

The [design document](DELVE.md) separates the agreed behavior from
[implementation recommendations](DELVE.md#implementation-recommendations)
and [open choices](DELVE.md#open-choices). These interview decisions introduce
no new external sources. The bibliography below concerns Delve's design.
Each exported research publication will have its own bibliography.

## Entry 004

**December 13, 2026 · Religious bias, omission and scripture citation research**

The [partnership notes](DELVE-RESEARCH-PARTNERS.md) propose a reader study.
The works below inform its design. No study participants or collaborators
have been recruited.

| ID | Finding a manuscript could cite | Source and locator | Limit on interpretation |
| --- | --- | --- | --- |
| C11 | Carty and colleagues report reviewing over 12,000 papers on bias in language models and finding comparatively little attention to religious bias. | [Carty et al., 2026](#carty2026religious), repository abstract | The review concerns coverage in the literature. It gives no estimate of bias in Delve. |
| C12 | The AllFaith Religious Representation Benchmark uses 150 questions, a model judge for the presence of religious references, and a human survey of expectations. | [Wingate et al., 2026](#wingate2026omissive), abstract, version 1 | Mentioning religion in an answer to an everyday question is a different outcome from fairly selecting evidence for an explicitly religious question. |
| C13 | The Scripture Citation Index links verses to citations in general conference, the Journal of Discourses and Teachings of the Prophet Joseph Smith. | [Liddle et al.](#liddlescriptureindex), version 3.5.1, Overview and History | Known links could help test retrieval. A citation does not establish support for a particular interpretation. |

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
