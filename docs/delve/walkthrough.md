# Guided walkthroughs in PONDER

[Workspace design](design.md#guided-walkthroughs) · [Decision](research-ledger.md#entry-076) · [Implementation stories](stories/walkthrough.md)

[Try the walkthroughs](../guides/workspace.md#help-and-guided-walkthroughs) · D076–D081

The opening tour teaches one
research skill throughout the investigation. A reader should be able to follow
a claim back to the words that support it and open a new question without
losing the original.

## Invitation and controls

Offer the invitation once on first sign-in. Leave the workspace immediately
usable if the researcher declines. Keep **Help & Tutorials** available from
every workspace page for existing accounts, returning users and anyone who
dismissed the invitation.

> **Welcome to PONDER Restoration Studies**
>
> How does Alma distinguish faith from knowledge? Follow a citation, read
> the surrounding verses and try a follow-up question. This five-minute
> example uses saved results and leaves your research untouched.
>
> **Take the guided tour**  ·  **Explore on my own**

Keep **Demonstration** visible throughout. Show one instruction bubble at a
time with a short title, step count, **Back**, **Next**, **Pause** and
**Exit tour**. The researcher controls the pace. **Next** performs the
navigation, including opening dialogs, switching graph views, selecting
evidence and scrolling it into view. During a practice step, either doing
the highlighted action or choosing **Show me** reaches the same next step.

On **Pause**, offer **Resume** in Help & Tutorials. On exit or completion,
return to the original page, draft, source choices, selection, scroll and
focus. A researcher can replay any tour from the beginning. A dismissed
invitation stays dismissed. Save progress per account so another device can
resume at the same lesson and step.

## Opening tour script

The middle column tells PONDER what to display automatically. The last column
illustrates the instructions. The [lesson catalog](../../scraper/study_ui/tutorials.json)
contains the current text. The two practice steps teach actions the
reader can repeat on their own research.

| Step | Page and highlighted target | Bubble |
| --- | --- | --- |
| 1 | Ask · The PONDER research method | **Follow one question.** We’ll check a claim against Alma’s words, then follow a question the passage raises. Choose Next to begin. |
| 2 | Ask · Prefill the question field | **Pose a question.** “How does Alma distinguish faith from knowledge?” names the speaker and the distinction we want to investigate. |
| 3 | Ask · Select Book of Mormon and keep connections within the selection | **Choose the sources.** We’ll search just the Book of Mormon. Leave “Follow connections into other sources” off to keep the graph within that collection too. |
| 4 | Ask · Effort and Follow graph connections | **Set the depth.** Low follows one graph hop. Higher effort can follow more connections. Choose Next to see the saved results for this example. |
| 5 | Ask · Supporting passages, a match containing Alma 32:34 | **Observe the wording.** Read the words around “perfect in that thing.” What does “that thing” refer to? |
| 6 | Ask · Commentary, highlight the citation for that passage | **Check the interpretation.** This paragraph is model commentary. Select the highlighted citation to see the text behind it, or choose Show me. |
| 7 | Ask · Reveal the cited passage, expand Locate passage and show nearby verses | **Read in context.** The highlighted words are the cited text. Read the surrounding verses to see what Alma says the listeners have experienced. |
| 8 | History · Open the saved Ask graph and select the faith node | **Navigate the graph.** A connection gives you a lead. Read the quotation beneath the selected connection before drawing a conclusion. |
| 9 | History · Open Delve on the cited passage and prefill the follow-up | **Ask a narrower question.** “What does the listener know after the seed begins to grow?” Choose Run Delve or Show me to open the recorded branch. |
| 10 | History · Open that branch and highlight Research tree | **Keep both questions.** Leave the next follow-up blank to continue this branch’s question. Select Original Ask to return to the first question and its evidence. |
| 11 | History · Expand Delve review record and reveal an excluded passage | **Evaluate a decision.** Compare this passage with the question. The score describes relevance. Would you have included the passage? |
| 12 | History · Switch to Combined graph and select a passage reached by two branches | **Compare discovery routes.** Both branches found this passage. The links under Contributing branches show how each one reached it. |
| 13 | History · Open the demonstration history list and highlight the original question | **Return to your research.** In your own workspace, Ask saves your question and results here. Reopen an entry to read its citations and branches. |
| 14 | My library · Show the example document, Choose files and Import URL | **Bring your own sources.** You can add a file or a URL here. Choose Finish to leave the example and return to your workspace. |

At the final step replace **Next** with **Finish**. Steps 6 and 9 are the
practice steps. Bind the citation and graph selections to the recorded items
so the script works even if their displayed numbers or positions change.

## Focused lessons

Offer these alongside **Getting started with PONDER** in **Help & Tutorials**.
Each opens directly at its own starting point. Durations are planning estimates.

| Lesson | Time | What the researcher practices |
| --- | --- | --- |
| Investigating a passage | 2 min | Follow a citation, open its context and frame a follow-up. |
| Understanding the knowledge graph | 3 min | Select an entity, inspect its evidence and trace a semantic match to the excerpt that prompted it. |
| Investigating a relationship | 2 min | Check the arrow direction and compare a finding with the cited wording. |
| Managing a research tree | 2 min | Compare two branches, remove a demonstration subtree and restore it from the Recycle Bin. |
| Reviewing evidence selection | 3 min | Inspect an exclusion, include a passage and compare the recorded commentary versions. |
| Working with private collections | 3 min | Try a sample file or URL, then limit an Ask to the example document. |
| Taking private research notes | 3 min | Annotate Alma 32:34–38, edit the note and supply only the earlier draft to commentary. |
| Pinning evidence across branches | 3 min | Follow one quotation through two paths, exclude it locally, prune a branch and unpin it. |
| Synthesizing research findings | 4 min | Compare two branch versions, omit a pin for one run and inspect a citation and batch record. |
| Revisiting and preserving findings | 4 min | Review a change, generate a successor, compare findings and inspect what survives permanent deletion. |
| Sharing a private selection | 3 min | Choose a branch, inspect the reader’s view and withdraw an invitation. |
| Forking and comparing updates | 3 min | Check lineage, inspect a pinned quotation and resolve competing commentary. |
| Reviewing a contribution | 3 min | Request evidence on a paragraph, respond and compare submissions. |
| Tracing a statement | 2 min | Follow a byline to the specific wording behind a determination. |
| Researching a historical date | 2 min | Set a cutoff and check when an eyewitness recorded an account. |
| Checking for later guidance | 2 min | Read a scoped age warning and identify incomplete coverage. |
| Choosing material to publish | 2 min | Select saved versions, review excerpts and control private note inclusion. |
| Preparing a graph illustration | 2 min | Choose two directed relationships and trace the caption references. |
| Downloading and verifying exports | 2 min | Choose Word, PDF, Markdown or BibTeX and follow a saved citation. |

The sharing lessons use fictional researchers Mara and Eli. They illustrate
competing interpretations of the recorded Alma excerpts. The isolated
frame renders the same preview, comparison and comment controls as the
workspace. It creates no invitations, forks, proposals or discussions.

## Maintaining lesson coverage

Include walkthrough work in every user-facing story. Extend a focused
lesson when the task fits there, or add a lesson for a new workflow.
Keep the opening tour short. Give each new lesson a goal, estimated time,
stable step IDs and at least one action the reader can practice.

Update the [catalog](../../scraper/study_ui/tutorials.json), the example
scenes and the [workspace guide](../guides/workspace.md#help-and-guided-walkthroughs)
together. Run the browser tests on desktop and phone. Check that the
highlight matches the instruction, that **Show me** reaches the same
outcome as the practice action and that Back and Resume reconstruct
the right step. Check for unexpected requests and changes to live work.

## Demonstration and navigation

Use a reviewed recording of a real investigation made for the tutorial with
public sources. Include the original question, cited answer, exact spans,
neighboring text, graph, two branches with shared evidence, review decisions
and before-and-after commentary. Use a fictional library and a simulated
import. Remove account identifiers, credentials, private documents and worker
details before distributing the recording.

Render the example with the ordinary workspace controls. Keep demonstration
state separate from live drafts, sessions, document lists and permissions.
Even an empty account can complete every step with inference workers offline.
Replay interactions locally. Never submit a live Ask, launch a Delve, read
private material, fetch an external URL, upload a file, change grants or
modify real research on behalf of the tour. Only tutorial preferences and
progress persist. Use the saved graph available to normal accounts throughout.

Keep instructional text and step definitions separate from navigation code.
Each step names a stable ID, destination, target, required state and optional
practice action. Reconstruct that state on Back, resume or direct lesson entry.
Wait for the view and target to be ready, including graph layout. If a target
cannot be shown, offer **Retry**, **Skip step** and **Exit tour**. Never click
an unrelated control or substitute live results.

Dim the surrounding page while keeping the target legible and usable. Move
the bubble when the viewport changes. On small screens, dock it clear of the
target. Support keyboard navigation, visible focus, screen reader announcements
and reduced motion. For graph targets, select the matching text item in the
evidence selector as an alternative to pointing at the canvas.

## Recording notes

The [demonstration recording](../../scraper/study_ui/static/alma.json)
was prepared on 14 December 2026 from the public Book of Mormon collection
in a separate research database. The broad question initially missed Alma
32:34. To include it, we took the first five matches for “faith is not to
have a perfect knowledge of things” and used them for Low graph exploration
and commentary on the original question. These are curated results. A live
Ask can return different passages and commentary.

The recording includes Alma 32:34–38 with two neighboring excerpts on each
side, the relationship from the seed to faith in verse 30, and two Delve
branches. Both found Alma 32:38–42 at different ranks. The review lesson
includes Alma 12:11–14 after a relevance score of 1/5. The recorded revision
illustrates how a passage can be available to the model without being cited.
The tree lesson adds a sample child to illustrate restoring a subtree. The
library notes and their address are fictional.

The [notebook scenes](../../scraper/study_ui/static/demo-notebook.js)
reuse the recorded passages, branch identities, inclusion decisions and
discovery routes. The researcher, note drafts, pins and two example
syntheses are fictional. Both branches found Alma 32:38–42, though only
the first included it. The synthesis lesson omits the overlapping pin
for Alma 32:29–34. The successor uses the surviving branch and both
pins. The earlier synthesis still cites the unpinned passage from Alma
32:15–21 after simulated permanent deletion.

The workspace loads a fresh copy of its static markup for each replay.
The demonstration disables live startup and network requests inside the
frame. Each step rebuilds the view using recorded identities. When changing
a lesson, keep stable step IDs and increase its version for incompatible
changes. Run the [browser checks](../guides/workspace.md#verify-d081)
after editing workspace controls or refreshing the recording.
