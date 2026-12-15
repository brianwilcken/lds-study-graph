# Guided walkthroughs

[Story checklist](README.md#guided-walkthroughs) · [Tour script and behavior](../walkthrough.md) · [Decision](../research-ledger.md#entry-076)

## D076 Replay a demonstration investigation

**Needs** [D024](branching.md#d024-prune-and-restore-a-subtree), [D034](review.md#d034-re-explore-only-affected-descendants), [D036](review.md#d036-adopt-a-source-correction-selectively)

As a new researcher, I want to try a complete investigation before I have any history of my own.

**Acceptance criteria**

- Prepare the [demonstration](../walkthrough.md#demonstration-and-navigation) from a reviewed
  public-source investigation. Render it with the actual workspace views, including saved
  context, both branches, graph evidence, review decisions and revisions.
- Clearly label the demonstration. Simulate actions in isolated state and reset on replay.
  Verify that citations, graph paths and branch references resolve with workers offline.
- Compare an empty account and one with existing private work. Capture requests and verify
  that the demo reads no private research, starts no live processing and creates no personal
  history, imports, grants or inference charges.

## D077 Guide the reader across workspace views

**Needs** [D076](walkthrough.md#d076-replay-a-demonstration-investigation)

As a reader, I want the tour to take me to the right control and explain one action at a time.

**Acceptance criteria**

- Load ordered step definitions and copy independently of navigation code. Highlight the
  target, dim its surroundings and show a numbered bubble with the [tour controls](../walkthrough.md#invitation-and-controls).
- Exercise a page change, an offscreen target, a dialog and a graph selection. Navigate,
  open, scroll and wait for the target automatically in both directions. Reposition on resize.
- For a practice step, accept the highlighted action or **Show me** exactly once. Test a
  delayed view, a missing target and exiting during navigation. Offer recovery and cancel
  pending actions so later callbacks cannot move the researcher elsewhere.

## D078 Walk through the Alma investigation

**Needs** [D077](walkthrough.md#d077-guide-the-reader-across-workspace-views)

As a researcher, I want to follow a question from Ask to its evidence and my first branch.

**Acceptance criteria**

- Implement the [14-step script](../walkthrough.md#opening-tour-script) in the demonstration.
  Bind the highlighted passage, citation, node and branch to their recorded identities.
- Run the whole tour once using **Next** and **Show me**, then again by following the
  citation and choosing **Run Delve**. Both paths must reach the same text and branch.
- Verify both discovery routes, the excluded passage and the library example. On Finish or
  early exit restore the original view, draft, source choices, selection, focus and scroll.

## D079 Offer the tour and remember progress

**Needs** [D078](walkthrough.md#d078-walk-through-the-alma-investigation)

As a researcher, I want to decline, pause, resume or replay the tour on my own schedule.

**Acceptance criteria**

- Offer the [optional first-sign-in invitation](../walkthrough.md#invitation-and-controls).
  **Explore on my own** goes directly to the workspace. Keep **Help & Tutorials** available
  to existing users and anyone who dismissed or finished the tour.
- Save the invitation choice, lesson version, step and completion state per account.
  Test pause, reload, sign-out, restart, another device and a second account on the same
  device. Resume reconstructs the demonstration without transferring personal drafts.
- Test a changed lesson whose saved step is gone. Offer a restart without losing the
  researcher's place in the live workspace. Completing or dismissing never forces a replay.

## D080 Add focused lessons to Help and Tutorials

**Needs** [D079](walkthrough.md#d079-offer-the-tour-and-remember-progress)

As a returning researcher, I want to practice one task without repeating the introductory tour.

**Acceptance criteria**

- List the introduction and [focused lessons](../walkthrough.md#focused-lessons) with
  their learning goals and estimated durations. Each has its own starting state and progress.
- Start each lesson directly from a different page. Verify its practice task, pause, resume,
  restart and return to the original page. Changes made in one example cannot affect another.
- Exercise a simulated URL import, a subtree removal and a commentary revision. Confirm no
  live requests for those actions and no changes to the account's library or research.
- Practice annotating a quotation, supplying one note version, pinning and unpinning,
  selecting synthesis inputs, checking citations, comparing versions and permanently
  deleting a demonstration subtree. Verify the saved example and private workspace
  remain independent, including any unsaved note draft.

## D081 Verify accessible walkthroughs across devices

**Needs** [D080](walkthrough.md#d080-add-focused-lessons-to-help-and-tutorials)

As a researcher, I want to follow the lessons with a keyboard, screen reader or small screen.

**Acceptance criteria**

- Run the introduction and each focused lesson on a desktop and a narrow phone viewport.
  Resize, rotate and zoom during a step. Keep the target and controls visible and reachable.
- Verify keyboard-only completion, meaningful focus order, step announcements, accessible
  dialog controls, a text alternative to graph selection, reduced motion and focus restoration.
- Exercise normal and elevated accounts with empty and populated workspaces. Automate checks
  for broken targets, invalid step links, accidental live requests and lost workspace state.
  Record manual screen reader checks and add the verified instructions to the workspace guide.
