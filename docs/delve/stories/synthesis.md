# Notes, pins, and synthesis

[Story checklist](README.md) · [Design](../design.md#synthesis-annotations-and-pins) · [Decisions](../research-ledger.md#delve-design-record)

## D037 Attach private research notes

**Needs** [D023](branching.md#d023-navigate-the-combined-research-graph), [D030](review.md#d030-choose-whether-to-supply-prior-analysis) · **Decisions** Q18–19

As a researcher, I want to annotate passages, entities, relationships, and branches without
mixing my words into the evidence.

**Acceptance criteria**

- Create, edit, and reopen notes with author and target identity. Keep them private by
  default. Offer a separate choice to supply a specific note to commentary as researcher
  writing.
- Inspect prompts before and after opting in. Only the specified note version appears. Its
  model use never grants permission to share or publish it.

## D038 Pin evidence across branches

**Needs** [D024](branching.md#d024-prune-and-restore-a-subtree), [D026](review.md#d026-decide-which-evidence-belongs-in-a-branch) · **Decisions** Q25–25.2

As a researcher, I want to keep a key passage available regardless of which branches remain
active.

**Acceptance criteria**

- Pin and unpin from any branch. List session pins with exact text, source revision, citation,
  discovery time, and paths. Keep one pin when several branches discover the same passage.
- Exclude the passage in one branch and prune another branch containing it. The pin stays
  visible with the pruned path marked. Restoring the branch adds no duplicate. Unpinning
  leaves branch selections alone.

## D039 Choose the evidence for a synthesis

**Needs** [D037](synthesis.md#d037-attach-private-research-notes), [D038](synthesis.md#d038-pin-evidence-across-branches) · **Decisions** Q18–19, Q25–25.2

As a researcher, I want to combine specific branch versions and make exceptions for individual
pins.

**Acceptance criteria**

- Preview selected active versions and their underlying evidence. Count a shared passage once
  and keep each path. Include all session pins by default, even from excluded or pruned
  branches. Bring in only the pin from an unselected branch.
- Select B and C, omit a pin from A for this run, and preview again. The pin returns by
  default. A branch exclusion remains local. Surface unresolved conflicts or inaccessible
  material before generation.

## D040 Generate a cited synthesis

**Needs** [D039](synthesis.md#d039-choose-the-evidence-for-a-synthesis) · **Decisions** Q18–19, Q25–26

As a researcher, I want to see where branches agree, differ, or leave open questions.

**Acceptance criteria**

- Generate from the reviewed evidence. Distinguish source statements, interpretations,
  qualifications, and unresolved questions. Preserve exact inputs, selected versions,
  citations, model, pin choices and disposition, and dependencies directly on a completed
  version.
- Synthesize two branches sharing a passage and a third branch’s pin. Trace both paths and the
  pin’s consideration even if the model finds it inconclusive. Private notes and unrelated
  material stay out. Reopen the result independently of branch state.

## D041 Account for pins beyond one model window

**Needs** [D040](synthesis.md#d040-generate-a-cited-synthesis) · **Decisions** Q25

As a researcher, I want to know every selected pin was considered even when the evidence is
too large for one prompt.

**Acceptance criteria**

- Batch oversized inputs with traceable links to original evidence and include the relevant
  batch findings in synthesis. Expose the status of each pin and any incomplete batch.
- Force a small model window and a failed middle batch. Every pin is accounted for or visibly
  outstanding. A partial run cannot claim complete consideration. Explicitly omitted pins stay
  omitted.

## D042 Review synthesis changes

**Needs** [D036](review.md#d036-adopt-a-source-correction-selectively), [D040](synthesis.md#d040-generate-a-cited-synthesis) · **Decisions** Q18–19, Q26–27

As a researcher, I want to compare earlier and later findings when their inputs change.

**Acceptance criteria**

- Flag a synthesis for review when a contributing branch, pin, or accepted source revision
  changes or is pruned. Explain which inputs changed. Generate a successor only on request.
- Compare and reopen both versions, including the exact evidence, commentary, citations, and
  pin decisions. A corrected or withdrawn manuscript still opens the saved quotation for an
  authorized version. Unrelated syntheses stay unflagged.

## D043 Permanently delete a pruned subtree

**Needs** [D010](sources.md#d010-delete-a-private-manuscript-while-retaining-citations), [D038](synthesis.md#d038-pin-evidence-across-branches), [D042](synthesis.md#d042-review-synthesis-changes) · **Decisions** Q6–9, Q25.3, Q26

As a researcher, I want to remove discarded work permanently while preserving the evidence
behind saved findings.

**Acceptance criteria**

- After explicit confirmation, remove the subtree’s questions, commentary, and branch-specific
  records. Prevent restoration. Keep pins with only the citation, discovery date, and deleted
  branch ID for that route. Retain independent surviving paths and evidence owned by completed
  syntheses.
- Synthesize twelve branches and delete three. The old synthesis and citations still open,
  including unique unpinned evidence. A fresh synthesis of nine branches sees only their
  evidence and active pins. Neither pins nor dependency links can reconstruct the deleted
  branch.
