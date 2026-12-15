# Evidence review and revision

[Story checklist](README.md) · [Design](../design.md#evidence-review-and-commentary) · [Decisions](../research-ledger.md#delve-design-record)

## D025 Inspect excluded candidates

**Needs** [D020](branching.md#d020-receive-a-cited-answer-about-the-starting-excerpt) · **Decisions** Q15–16

As a researcher, I want to see what the system considered so I can judge what it missed.

**Acceptance criteria**

- Open **Review excluded evidence** for a saved run. Show the source, discovery routes, model
  and score if evaluated, and any recorded reason. Allow context inspection within current
  permissions.
- Distinguish explicit rejection, unselected without explanation, duplicate, threshold,
  candidate cap, and timeout before evaluation. Only attribute a judgment to a model that made
  it. Unavailable candidates do not expose additional source text.

## D026 Decide which evidence belongs in a branch

**Needs** [D025](review.md#d025-inspect-excluded-candidates) · **Decisions** Q15–16, Q24–24.2

As a researcher, I want to restore and exclude passages in a batch so I control what the next
answer considers.

**Acceptance criteria**

- Apply multiple changes together on a root or child, keep the original decisions and
  subsequent overrides, and update graph support. Allow exclusion of the starting excerpt.
  Highlight manual selections independently of score.
- Change the evidence twice. Mark the answer **Evidence changed**, keep it readable, and start
  no model call or retrieval. A concurrent edit cannot silently overwrite my decisions.

## D027 Revise only the commentary

**Needs** [D026](review.md#d026-decide-which-evidence-belongs-in-a-branch) · **Decisions** Q15–17, Q24.1–24.4

As a researcher, I want a fresh interpretation of my chosen sources without repeating search.

**Acceptance criteria**

- **Revise commentary** creates a new full answer using the chosen model, exact question,
  retained context, and selected evidence. Honor all explicit inclusions and exclusions.
  Preserve previous text and citations. Offer no paragraph rewrite.
- Restore five passages and exclude the original seed. Verify all five are supplied and
  discussed, possibly together, and the seed is absent. No semantic, graph, or scoring work
  runs. A failed revision keeps the prior answer.

## D028 Check whether selected passages were discussed

**Needs** [D027](review.md#d027-revise-only-the-commentary) · **Decisions** Q24.1–24.4

As a researcher, I want to verify the model engaged with each passage I chose.

**Acceptance criteria**

- Persist a checklist for each answer version listing the included seed, manual selections,
  direct scripture matches and included 5/5 passages, with treatments and paragraph links.
  Allow several passages to share a paragraph.
- Test a bare citation, an omission, and an explicit explanation of irrelevance. Mark the
  first two **Unaddressed**. A new draft can request more analysis once for missed priority
  passages or insufficient depth. Reopening the original checklist after a revision never
  triggers inference.

## D029 Compare and restore commentary

**Needs** [D028](review.md#d028-check-whether-selected-passages-were-discussed) · **Decisions** Q15–16

As a researcher, I want to compare model interpretations and recover an earlier one.

**Acceptance criteria**

- Compare two versions side by side with questions, evidence differences, models, coverage,
  and citations. Restore a chosen version without deleting intervening history or calling a
  model.
- Run two models on the same evidence, change the evidence order, and restore the first
  answer. Citation numbers still open its original passages. Show any difference from the
  current selection.

## D030 Choose whether to supply prior analysis

**Needs** [D027](review.md#d027-revise-only-the-commentary) · **Decisions** Q17.4

As a researcher, I want to inspect a parent’s reasoning before deciding whether it should
influence a child.

**Acceptance criteria**

- Preview the selected parent commentary version and explicitly opt into supplying it for an
  operation. Record it as prior interpretation with its version and dependencies, separately
  from source text.
- Compare prompts with the option off and on. The default contains no parent text. A parent
  update or synchronization never opts a researcher in automatically.

## D031 See which conclusions a change may affect

**Needs** [D024](branching.md#d024-prune-and-restore-a-subtree), [D029](review.md#d029-compare-and-restore-commentary), [D030](review.md#d030-choose-whether-to-supply-prior-analysis) · **Decisions** Q17.1–17.2

As a researcher, I want to know why a descendant needs review before changing it.

**Acceptance criteria**

- Trace actual uses through revision and operation IDs independently of tree edges and corpus
  relationships. Link warnings to paragraphs, supplied summaries, semantic seeds, expansions
  and their discoveries. Show inherited-only differences without implying a rerun.
- Replay the [passage C case](../research-ledger.md#worked-case-for-question-17). Distinguish
  direct citation, uncited exposure, indirect use via a summary, and local rediscovery. Flag
  possible influence honestly. Siblings with no dependency stay unaffected. All snapshots
  remain unchanged.

## D032 Accept selected parent updates

**Needs** [D031](review.md#d031-see-which-conclusions-a-change-may-affect) · **Decisions** Q17.3–17.4

As a researcher, I want to bring selected changes into a child while keeping its independent
findings.

**Acceptance criteria**

- **Review changes** shows inherited, proposed, and local state. Accept or decline each
  addition, exclusion, and commentary revision independently. Save the decisions and resulting
  child revision. Allow keeping the entire previous snapshot.
- Accept two additions, decline removal of an independently found passage, and retain the
  previous parent answer. Preserve overrides. No search, prompt inclusion, inference, or
  descendant rewrite follows.

## D033 Re-explore one branch

**Needs** [D032](review.md#d032-accept-selected-parent-updates) · **Decisions** Q17.5, Q24, Q38

As a researcher, I want to repeat the investigation under revised inputs and compare the
discoveries.

**Acceptance criteria**

- Rerun the selected starting path, retrieval, scoring, and commentary under the revised state
  and current permissions. Carry forward explicit choices including the starting excerpt
  unless excluded. Compare added, retained, and lost evidence with the prior run.
- Change an override while a run is active. Its result remains tied to the initiating snapshot
  and indicates the difference. Earlier versions remain usable. A stopped run reports partial
  results.

## D034 Re-explore only affected descendants

**Needs** [D033](review.md#d033-re-explore-one-branch) · **Decisions** Q17.5

As a researcher, I want to preview downstream work so I can decide how much to repeat.

**Acceptance criteria**

- Show a choice between the current branch alone and including affected active descendants,
  identifying each dependency before launching. Respect each branch’s model, accepted inputs,
  local decisions, and access.
- Run on a tree containing an affected grandchild, an unaffected sibling, and a pruned child.
  Check the actual work against the preview. Show failures per branch without losing prior
  results or silently accepting a parent change.

## D035 Compare a corrected source

**Needs** [D013](sources.md#d013-resolve-the-same-section-from-search-and-graph-hits), [D031](review.md#d031-see-which-conclusions-a-change-may-affect) · **Decisions** Q27

As a researcher, I want notice of a new transcription so I can check its effect on my
findings.

**Acceptance criteria**

- Link a new edition or transcription to affected saved evidence. Show exact old and
  authorized new spans with locators side by side. Identify unresolved matches explicitly.
  Never substitute text in a historical citation.
- Correct a quotation and split another across passages. Notify only entitled researchers,
  retain original citations, and perform no inference. Losing access prevents fetching the new
  text.

## D036 Adopt a source correction selectively

**Needs** [D032](review.md#d032-accept-selected-parent-updates), [D035](review.md#d035-compare-a-corrected-source) · **Decisions** Q27

As a researcher, I want to use corrected wording where I choose while keeping the record of
prior conclusions.

**Acceptance criteria**

- Accept a correction into a new revision or keep the old one. Record the mapping, edition,
  and choice. Recompute affected-use warnings, leaving the decision to revise or re-explore
  with the researcher.
- Accept in one branch and decline in another. Both original versions still open the original
  wording. Confirm no automatic generation and no changed sibling.
