# Sharing and peer review

[Story checklist](README.md) · [Design](../design.md#sessions-and-ownership) · [Decisions](../research-ledger.md#delve-design-record)

## D044 Share a selected read-only snapshot

**Needs** [D009](sources.md#d009-grant-and-withdraw-document-access), [D037](synthesis.md#d037-attach-private-research-notes), [D043](synthesis.md#d043-permanently-delete-a-pruned-subtree) · **Decisions** Q1–5, Q29.3, Q30–30.1

As a researcher, I want to invite a named reader to specific findings while continuing my work
privately.

**Acceptance criteria**

- Select branch and synthesis versions, preview the reader’s view, and share an immutable
  snapshot. Enforce read-only access and allow withdrawal. Hide omitted branches, syntheses,
  private notes, cached material, graph paths, and links even by direct ID.
- Share A and X while withholding B and Y. The reader can follow included private quotations
  to saved excerpts, never to additional text without a document grant. Later edits remain
  private. Test a selected child with a withheld parent.

## D045 Update or revoke one invitation

**Needs** [D044](collaboration.md#d044-share-a-selected-read-only-snapshot) · **Decisions** Q28, Q30–30.1

As a researcher, I want to decide when each reader sees changes.

**Acceptance criteria**

- Publish a new selection explicitly per recipient. Distinguish omission from an explicitly
  disclosed deletion. Revoking an invitation ends access to the original and future updates
  without modifying independent document grants.
- Invite two readers. Send only a revised synthesis to one and revoke the other. Check both
  views, previously issued links, and direct API access. The new private branch remains
  hidden.

## D046 Fork a shared version

**Needs** [D043](synthesis.md#d043-permanently-delete-a-pruned-subtree), [D045](collaboration.md#d045-update-or-revoke-one-invitation) · **Decisions** Q1–5, Q28–30.1

As an invited reader, I want an editable copy of exactly what I received so I can pursue a
different interpretation.

**Acceptance criteria**

- Fork only the visible snapshot, with original author, immediate source session and version,
  and earlier lineage. Attribute subsequent work to its authors. Keep shared citations
  readable and require separate permissions for fresh source access.
- Fork twice across accounts. Edit, prune, or delete independently, then revoke the original
  invitation. Both copies keep their own work and attribution. Lineage cannot reopen
  restricted originals or omitted material. A later share never updates a fork automatically.

## D047 Compare an update against my fork

**Needs** [D046](collaboration.md#d046-fork-a-shared-version) · **Decisions** Q30.2

As a fork owner, I want to see which researcher changed what before deciding whether to merge.

**Acceptance criteria**

- Compare the shared baseline, incoming selected version, and current fork per item. Mark
  competing commentary, locally pinned evidence removed upstream, and explicitly shared
  deletions. Keep original attribution visible.
- Omit A, explicitly delete B, and revise commentary on both sides. Show no deletion for A, a
  decision for B, and both texts alongside the baseline. Preview leaves the fork and original
  untouched.

## D048 Merge selected changes into my fork

**Needs** [D047](collaboration.md#d047-compare-an-update-against-my-fork) · **Decisions** Q30.2

As a fork owner, I want to take an upstream discovery without losing work I prefer.

**Acceptance criteria**

- Accept or decline each change. Preserve local edits and pins pending explicit resolution.
  Save a new fork revision with the comparison versions, decisions, history, and attribution.
- Accept a new branch, decline a removal, and retain local commentary. Reopen the prior
  version and compare again after a subsequent update. Applied items are not duplicated. The
  original is unchanged.

## D049 Submit selected work to the original author

**Needs** [D046](collaboration.md#d046-fork-a-shared-version) · **Decisions** Q30.3

As a contributor, I want to propose selected discoveries without disclosing my entire fork.

**Acceptance criteria**

- Select branches, evidence, and synthesis revisions. Preview and submit a fixed version
  against the shared baseline to the original researcher. Apply the same selection and
  private-source protections as sharing.
- Send two branches and a synthesis while withholding a third branch and a private note. Only
  selected material reaches the reviewer. Neither account gains edit permission to the other
  session.

## D050 Accept individual contributions

**Needs** [D048](collaboration.md#d048-merge-selected-changes-into-my-fork), [D049](collaboration.md#d049-submit-selected-work-to-the-original-author) · **Decisions** Q30.3

As the original researcher, I want to incorporate only the contributions I endorse while
crediting their authors.

**Acceptance criteria**

- Compare the proposal, its shared starting point, and current original. Record per-item
  decisions, resolving conflicts explicitly. Apply accepted changes as a new original version
  with attribution and contribution history.
- Accept one branch and decline the other branch and synthesis. Verify the old original and
  contributor’s fork remain intact. Reopening the proposal shows its decisions without
  applying them twice.

## D051 Request a revision on a specific item

**Needs** [D049](collaboration.md#d049-submit-selected-work-to-the-original-author) · **Decisions** Q30.4

As a reviewer, I want my feedback tied to the exact text or claim under review.

**Acceptance criteria**

- Attach an authored, dated thread to a passage, claim, edge, or commentary paragraph in a
  proposal version. Request a revision before acceptance. Allow the contributor to respond.
- Open each target from a comment after the fork changes. Each link resolves to what the
  reviewer saw. An unrelated invitee cannot read the thread or its materials.

## D052 Resubmit with additional evidence

**Needs** [D050](collaboration.md#d050-accept-individual-contributions), [D051](collaboration.md#d051-request-a-revision-on-a-specific-item) · **Decisions** Q30.4

As a contributor, I want to address feedback and make it easy to compare my revision.

**Acceptance criteria**

- Add evidence, revise or remove a disputed item, reply, and resubmit a selected successor
  linked to the same review. Keep earlier submissions and comments accessible under their
  original permissions.
- Compare the two submissions. The new evidence is inspectable and the original thread still
  resolves to the removed item. The reviewer can accept only the revision they reviewed.
