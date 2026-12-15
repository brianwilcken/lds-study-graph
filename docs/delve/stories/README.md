# Delve user stories

[Documentation](../../README.md#delve) · [Design](../design.md) · [Decision record](../research-ledger.md#delve-design-record) · [Acceptance scenarios](../design.md#acceptance-scenarios)

Each checkbox represents one implementation and review. Follow checklist order
for the suggested sequence. **Needs** lists direct prerequisites. IDs stay
stable as the plan changes. The guided walkthroughs, D076–D081, follow D036
and precede D037 in this sequence.

| Stories | Milestone | What a researcher can verify |
| --- | --- | --- |
| D001–D005 | [Saved Ask history](history.md) | Reopen an investigation after a restart. |
| D006–D014 | [Private libraries and source context](sources.md) | Search an authorized collection and read the surrounding passage. |
| D015–D024 | [Starting a Delve](branching.md) | Investigate passages, entities, and claims without losing the original question. |
| D025–D036 | [Evidence review and revision](review.md) | Change evidence and decide what to revisit downstream. |
| D076–D081 | [Guided walkthroughs](walkthrough.md) | Practice in a recorded investigation, pause and resume without changing personal research. |
| D037–D043 | [Notes, pins, and synthesis](synthesis.md) | Combine selected evidence into findings that survive later edits. |
| D044–D052 | [Sharing and peer review](collaboration.md) | Share selected work and exchange changes without giving up ownership. |
| D053–D066 | [Historical provenance and authority](provenance.md) | Verify attributions before using them to interpret a doctrinal claim. |
| D067–D075 | [Publication and export](publication.md) | Produce a selective, citable publication that opens outside Delve. |

## How to implement one story

1. Open the first unchecked story whose prerequisites are complete. Read its
   decision references and the linked design section. The scope and ordering
   here are implementation proposals. The design governs behavior.
2. Deliver the smallest working change that meets the listed criteria, including
   storage, access checks, API, and workspace controls where needed. Keep
   unfinished operations distinguishable from completed findings.
3. Add a repeatable test for each outcome, including the specified failure or
   permission case. For saved data, test reopening after restart. For model
   operations, inspect actual inputs and calls using controlled responses.
4. For every user-facing change, add or update the relevant [guided
   walkthrough](../walkthrough.md#maintaining-lesson-coverage) in **Help &
   Tutorials**. Verify the practice actions on desktop and phone, including
   the return to the researcher's original workspace.
5. Run applicable regression tests, exercise the user workflow, and update the
   relevant guide. Check the box here only after verification. Record any
   remaining manual checks with the implementation.

Question numbers refer to the [Delve interview](../research-ledger.md#delve-design-record).
HP references use the [historical provenance policy](../historical-provenance.md).
The [provenance plan](../historical-provenance-plan.md) supplies additional test cases.

## Implementation boundaries

- **First usable increments.** [D003](history.md#d003-read-my-saved-answer-with-working-citations) restores a complete Ask answer.
  [D020](branching.md#d020-receive-a-cited-answer-about-the-starting-excerpt) delivers the first end-to-end passage investigation.
  [D024](branching.md#d024-prune-and-restore-a-subtree) completes all three starting paths and reversible pruning.
- **Ownership.** Enforce permissions on the server for every read, write, and
  new source lookup. Exercise normal and elevated accounts. A retained excerpt,
  a session invitation, and permission to open a document are distinct.
- **History.** Save stable input and output references from the first story
  that creates them. Keep the branch tree, evidence dependencies, and corpus
  graph distinct. Protect original citations during migrations and retries.
- **Guided walkthroughs.** The [tutorials](../walkthrough.md) replay demonstration
  data in the workspace. Keep live research and processing isolated from tutorial
  actions. A user-facing story is complete when its controls and outcomes are
  covered by a verified walkthrough and the workspace guide.
- **Historical provenance.** The metadata audit can begin after [D013](sources.md#d013-resolve-the-same-section-from-search-and-graph-hits). Keep authority-based
  interpretation disabled until [D066](provenance.md#d066-enable-verified-interpretation-in-delve). Branching, synthesis, and publication
  can proceed without that interpretation.
- **Publication.** Word is the first manuscript format. Manuscript editing and
  bibliographic corrections stay in external tools. Production tuning and
  formal academic evaluation remain outside this delivery sequence.

## Implementation checklist

### Saved Ask history

- [x] [D001 Save my Ask question privately](history.md#d001-save-my-ask-question-privately) · [Test it](../../guides/workspace.md#verify-d001)
- [x] [D002 Reopen the exact evidence and graph](history.md#d002-reopen-the-exact-evidence-and-graph) · [Test it](../../guides/workspace.md#verify-d002)
- [x] [D003 Read my saved answer with working citations](history.md#d003-read-my-saved-answer-with-working-citations) · [Test it](../../guides/workspace.md#verify-d003)
- [x] [D004 Recover interrupted work](history.md#d004-recover-interrupted-work) · [Test it](../../guides/workspace.md#verify-d004)
- [x] [D005 Trace how a result was produced](history.md#d005-trace-how-a-result-was-produced) · [Test it](../../guides/workspace.md#verify-d005)

### Private libraries and source context

- [x] [D006 Keep personal imports separate](sources.md#d006-keep-personal-imports-separate) · [Test it](../../guides/workspace.md#verify-d006)
- [x] [D007 Search my documents alongside central sources](sources.md#d007-search-my-documents-alongside-central-sources) · [Test it](../../guides/workspace.md#verify-d007)
- [x] [D008 Follow graph connections without exposing private material](sources.md#d008-follow-graph-connections-without-exposing-private-material) · [Test it](../../guides/workspace.md#verify-d008)
- [x] [D009 Grant and withdraw document access](sources.md#d009-grant-and-withdraw-document-access) · [Test it](../../guides/workspace.md#verify-d009)
- [x] [D010 Delete a private manuscript while retaining citations](sources.md#d010-delete-a-private-manuscript-while-retaining-citations) · [Test it](../../guides/workspace.md#verify-d010)
- [x] [D011 Identify sections and passage order at import](sources.md#d011-identify-sections-and-passage-order-at-import) · [Test it](../../guides/workspace.md#verify-d011)
- [x] [D012 Recover unclear structure automatically](sources.md#d012-recover-unclear-structure-automatically) · [Test it](../../guides/workspace.md#verify-d012)
- [x] [D013 Resolve the same section from search and graph hits](sources.md#d013-resolve-the-same-section-from-search-and-graph-hits) · [Test it](../../guides/workspace.md#verify-d013)
- [x] [D014 Read an excerpt in context](sources.md#d014-read-an-excerpt-in-context) · [Test it](../../guides/workspace.md#verify-d014)

### Starting a Delve

- [x] [D015 Start a child investigation from a passage](branching.md#d015-start-a-child-investigation-from-a-passage) · [Test it](../../guides/workspace.md#verify-d015)
- [x] [D016 Choose how far to explore](branching.md#d016-choose-how-far-to-explore) · [Test it](../../guides/workspace.md#verify-d016)
- [x] [D017 Find passages inside and beyond the source section](branching.md#d017-find-passages-inside-and-beyond-the-source-section) · [Test it](../../guides/workspace.md#verify-d017)
- [x] [D018 Explore and score the associated graph](branching.md#d018-explore-and-score-the-associated-graph) · [Test it](../../guides/workspace.md#verify-d018)
- [x] [D019 Choose whether to seek counterarguments](branching.md#d019-choose-whether-to-seek-counterarguments) · [Test it](../../guides/workspace.md#verify-d019)
- [x] [D020 Receive a cited answer about the starting excerpt](branching.md#d020-receive-a-cited-answer-about-the-starting-excerpt) · [Test it](../../guides/workspace.md#verify-d020)
- [x] [D021 Delve from an entity](branching.md#d021-delve-from-an-entity) · [Test it](../../guides/workspace.md#verify-d021)
- [x] [D022 Delve from a relationship](branching.md#d022-delve-from-a-relationship) · [Test it](../../guides/workspace.md#verify-d022)
- [x] [D023 Navigate the combined research graph](branching.md#d023-navigate-the-combined-research-graph) · [Test it](../../guides/workspace.md#verify-d023)
- [x] [D024 Prune and restore a subtree](branching.md#d024-prune-and-restore-a-subtree) · [Test it](../../guides/workspace.md#verify-d024)

### Evidence review and revision

- [x] [D025 Inspect excluded candidates](review.md#d025-inspect-excluded-candidates) · [Test it](../../guides/workspace.md#verify-d025)
- [x] [D026 Decide which evidence belongs in a branch](review.md#d026-decide-which-evidence-belongs-in-a-branch) · [Test it](../../guides/workspace.md#verify-d026)
- [x] [D027 Revise only the commentary](review.md#d027-revise-only-the-commentary) · [Test it](../../guides/workspace.md#verify-d027)
- [x] [D028 Check whether selected passages were discussed](review.md#d028-check-whether-selected-passages-were-discussed) · [Test it](../../guides/workspace.md#verify-d028)
- [x] [D029 Compare and restore commentary](review.md#d029-compare-and-restore-commentary) · [Test it](../../guides/workspace.md#verify-d029)
- [x] [D030 Choose whether to supply prior analysis](review.md#d030-choose-whether-to-supply-prior-analysis) · [Test it](../../guides/workspace.md#verify-d030)
- [x] [D031 See which conclusions a change may affect](review.md#d031-see-which-conclusions-a-change-may-affect) · [Test it](../../guides/workspace.md#verify-d031)
- [x] [D032 Accept selected parent updates](review.md#d032-accept-selected-parent-updates) · [Test it](../../guides/workspace.md#verify-d032)
- [x] [D033 Re-explore one branch](review.md#d033-re-explore-one-branch) · [Test it](../../guides/workspace.md#verify-d033)
- [x] [D034 Re-explore only affected descendants](review.md#d034-re-explore-only-affected-descendants) · [Test it](../../guides/workspace.md#verify-d034)
- [x] [D035 Compare a corrected source](review.md#d035-compare-a-corrected-source) · [Test it](../../guides/workspace.md#verify-d035)
- [x] [D036 Adopt a source correction selectively](review.md#d036-adopt-a-source-correction-selectively) · [Test it](../../guides/workspace.md#verify-d036)

### Guided walkthroughs

- [x] [D076 Replay a demonstration investigation](walkthrough.md#d076-replay-a-demonstration-investigation) · [Test it](../../guides/workspace.md#verify-d076)
- [x] [D077 Guide the reader across workspace views](walkthrough.md#d077-guide-the-reader-across-workspace-views) · [Test it](../../guides/workspace.md#verify-d077)
- [x] [D078 Walk through the Alma investigation](walkthrough.md#d078-walk-through-the-alma-investigation) · [Test it](../../guides/workspace.md#verify-d078)
- [x] [D079 Offer the tour and remember progress](walkthrough.md#d079-offer-the-tour-and-remember-progress) · [Test it](../../guides/workspace.md#verify-d079)
- [x] [D080 Add focused lessons to Help and Tutorials](walkthrough.md#d080-add-focused-lessons-to-help-and-tutorials) · [Test it](../../guides/workspace.md#verify-d080)
- [x] [D081 Verify accessible walkthroughs across devices](walkthrough.md#d081-verify-accessible-walkthroughs-across-devices) · [Test it](../../guides/workspace.md#verify-d081)

### Notes, pins, and synthesis

- [x] [D037 Attach private research notes](synthesis.md#d037-attach-private-research-notes) · [Test it](../../guides/workspace.md#verify-d037)
- [x] [D038 Pin evidence across branches](synthesis.md#d038-pin-evidence-across-branches) · [Test it](../../guides/workspace.md#verify-d038)
- [x] [D039 Choose the evidence for a synthesis](synthesis.md#d039-choose-the-evidence-for-a-synthesis) · [Test it](../../guides/workspace.md#verify-d039)
- [x] [D040 Generate a cited synthesis](synthesis.md#d040-generate-a-cited-synthesis) · [Test it](../../guides/workspace.md#verify-d040)
- [x] [D041 Account for pins beyond one model window](synthesis.md#d041-account-for-pins-beyond-one-model-window) · [Test it](../../guides/workspace.md#verify-d041)
- [x] [D042 Review synthesis changes](synthesis.md#d042-review-synthesis-changes) · [Test it](../../guides/workspace.md#verify-d042)
- [x] [D043 Permanently delete a pruned subtree](synthesis.md#d043-permanently-delete-a-pruned-subtree) · [Test it](../../guides/workspace.md#verify-d043)

### Sharing and peer review

- [x] [D044 Share a selected read-only snapshot](collaboration.md#d044-share-a-selected-read-only-snapshot) · [Test it](../../guides/workspace.md#verify-d044)
- [x] [D045 Update or revoke one invitation](collaboration.md#d045-update-or-revoke-one-invitation) · [Test it](../../guides/workspace.md#verify-d045)
- [x] [D046 Fork a shared version](collaboration.md#d046-fork-a-shared-version) · [Test it](../../guides/workspace.md#verify-d046)
- [x] [D047 Compare an update against my fork](collaboration.md#d047-compare-an-update-against-my-fork) · [Test it](../../guides/workspace.md#verify-d047)
- [x] [D048 Merge selected changes into my fork](collaboration.md#d048-merge-selected-changes-into-my-fork) · [Test it](../../guides/workspace.md#verify-d048)
- [x] [D049 Submit selected work to the original author](collaboration.md#d049-submit-selected-work-to-the-original-author) · [Test it](../../guides/workspace.md#verify-d049)
- [x] [D050 Accept individual contributions](collaboration.md#d050-accept-individual-contributions) · [Test it](../../guides/workspace.md#verify-d050)
- [x] [D051 Request a revision on a specific item](collaboration.md#d051-request-a-revision-on-a-specific-item) · [Test it](../../guides/workspace.md#verify-d051)
- [x] [D052 Resubmit with additional evidence](collaboration.md#d052-resubmit-with-additional-evidence) · [Test it](../../guides/workspace.md#verify-d052)

### Historical provenance and authority

- [x] [D053 Audit what survives ingestion](provenance.md#d053-audit-what-survives-ingestion) · [Test it](../../guides/workspace.md#verify-d053)
- [x] [D054 Trace the speaker and source of a statement](provenance.md#d054-trace-the-speaker-and-source-of-a-statement) · [Test it](../../guides/workspace.md#verify-d054)
- [x] [D055 Maintain a cited leadership registry](provenance.md#d055-maintain-a-cited-leadership-registry) · [Test it](../../guides/workspace.md#verify-d055)
- [x] [D056 Resolve incomplete and conflicting service dates](provenance.md#d056-resolve-incomplete-and-conflicting-service-dates) · [Test it](../../guides/workspace.md#verify-d056)
- [x] [D057 Inspect office and presiding authority at delivery](provenance.md#d057-inspect-office-and-presiding-authority-at-delivery) · [Test it](../../guides/workspace.md#verify-d057)
- [x] [D058 Distinguish collective and delegated statements](provenance.md#d058-distinguish-collective-and-delegated-statements) · [Test it](../../guides/workspace.md#verify-d058)
- [x] [D059 Recognize institutional endorsement](provenance.md#d059-recognize-institutional-endorsement) · [Test it](../../guides/workspace.md#verify-d059)
- [x] [D060 Identify presidential teachings in context](provenance.md#d060-identify-presidential-teachings-in-context) · [Test it](../../guides/workspace.md#verify-d060)
- [x] [D061 Trace scriptural interpretations](provenance.md#d061-trace-scriptural-interpretations) · [Test it](../../guides/workspace.md#verify-d061)
- [x] [D062 Answer a question as of a historical date](provenance.md#d062-answer-a-question-as-of-a-historical-date) · [Test it](../../guides/workspace.md#verify-d062)
- [x] [D063 Compare contemporary and retrospective accounts](provenance.md#d063-compare-contemporary-and-retrospective-accounts) · [Test it](../../guides/workspace.md#verify-d063)
- [x] [D064 Compare successive teachings on a specific point](provenance.md#d064-compare-successive-teachings-on-a-specific-point) · [Test it](../../guides/workspace.md#verify-d064)
- [x] [D065 Check for later guidance within my scope](provenance.md#d065-check-for-later-guidance-within-my-scope) · [Test it](../../guides/workspace.md#verify-d065)
- [x] [D066 Enable verified interpretation in Delve](provenance.md#d066-enable-verified-interpretation-in-delve) · [Test it](../../guides/workspace.md#verify-d066)

### Publication and export

- [x] [D067 Preview the material I want to publish](publication.md#d067-preview-the-material-i-want-to-publish) · [Test it](../../guides/workspace.md#verify-d067)
- [x] [D068 Build a bibliography from selected citations](publication.md#d068-build-a-bibliography-from-selected-citations) · [Test it](../../guides/workspace.md#verify-d068)
- [x] [D069 Preview Chicago notes](publication.md#d069-preview-chicago-notes) · [Test it](../../guides/workspace.md#verify-d069)
- [x] [D070 Prepare a graph figure](publication.md#d070-prepare-a-graph-figure) · [Test it](../../guides/workspace.md#verify-d070)
- [x] [D071 Download a Word manuscript](publication.md#d071-download-a-word-manuscript) · [Test it](../../guides/workspace.md#verify-d071)
- [x] [D072 Distribute a PDF](publication.md#d072-distribute-a-pdf) · [Test it](../../guides/workspace.md#verify-d072)
- [x] [D073 Exchange references with a citation manager](publication.md#d073-exchange-references-with-a-citation-manager) · [Test it](../../guides/workspace.md#verify-d073)
- [x] [D074 Take my research offline](publication.md#d074-take-my-research-offline) · [Test it](../../guides/workspace.md#verify-d074)
- [x] [D075 Verify a publication after the research changes](publication.md#d075-verify-a-publication-after-the-research-changes) · [Test it](../../guides/workspace.md#verify-d075)
