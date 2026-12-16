# PONDER Restoration Studies workspace

[Documentation](../README.md#guides)

On the **Ask** page, open **The PONDER research method** for six prompts
to guide your inquiry. You can revisit any step as the evidence changes.
The existing `lds-study-graph` checkout, service names and account database
remain in use.

## Help and guided walkthroughs

Choose **Help & Tutorials** in the workspace header. Start **Getting started
with PONDER** for a five-minute investigation of Alma 32. New accounts also
get a one-time invitation. **Explore on my own** dismisses it. You can come
back through Help whenever you like.

While **Demonstration** is visible, the example uses saved public passages
and fictional library notes. Follow the highlighted citation and try **Run
Delve**. Neither action submits research. PONDER saves your invitation
choice and lesson progress to your account. It leaves your own draft,
history, source selections and library alone.

- **Next** opens the next view. **Back** reconstructs the previous step.
  On a practice step, try the highlighted action or choose **Show me**.
- **Pause** returns you to work. Open Help on any device signed into the
  same account and choose **Resume**. Your live draft stays on its device.
- **Exit tour** or Escape ends the lesson. **Restart** begins at step one.
  **Finish** marks it complete and makes **Replay** available.
- If a step fails to load, choose **Retry**, **Skip step** or **Exit tour**.
  If a saved step has changed, Help offers a restart.
- Use Tab and Shift+Tab to move between the example and the controls.
  Use Enter to activate a button. The graph has a keyboard-accessible
  **Explore the saved evidence** list. Long passages scroll within their highlight.

Each shorter lesson has its own progress. You can start any of them first.
Choose **Jump to notes, pins, and synthesis** at the top of Help to go
directly to the four notebook lessons. They use sample notes and findings.
You can practice permanent deletion here without affecting your research.

| Lesson | Time | Try it |
| --- | --- | --- |
| Investigating a passage | 2 min | Follow a citation into context and open a branch. |
| Understanding the knowledge graph | 3 min | Select faith and trace a shared passage to its starting excerpt. |
| Investigating a relationship | 2 min | Check an arrow against the words of verse 30. |
| Managing a research tree | 2 min | Remove a branch and restore its subtree. |
| Reviewing evidence selection | 3 min | Include an excluded excerpt and compare two answers. |
| Working with private collections | 3 min | Simulate an import and limit a question to the example notes. |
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

### Verify D076

Start from an empty account, then try with a saved investigation open.
The same Alma example should play without inference. Check the network
requests during practice. Only static assets and `/api/tutorials` are needed.
Check that History and My library are unchanged after replay.

### Verify D077

Advance past the graph to the Delve dialog, go back, and resize the
window. The highlight should follow each target. Block the recording
request in browser developer tools and restart. Unblock it and choose
**Retry**. Also try **Skip step** and exiting while the example loads.

### Verify D078

Type a draft and change a source before starting. Use **Show me** on
steps 6 and 9. Replay using the citation and **Run Delve**. Both routes
should reveal Alma 32:34 in context and the same follow-up branch.
Inspect the exclusion and both contributing branches, then finish at
My library. Check the original draft and sources.

### Verify D079

Dismiss the invitation on a new account. Sign in again and start from Help.
Pause on step 7 and resume on a second device. Check the same step opens
without the draft. Sign in as a different researcher and check that the
first account's progress is absent.

### Verify D080

Start each short lesson from Help. Pause, resume and restart independently.
Try removing and restoring the example subtree, revising commentary and
importing the example URL. In the notebook lessons, supply draft-01,
trace both paths to Alma 32:38–42, check the omitted pin, then compare
study-02 with study-01. After simulated deletion, the original synthesis
still opens citation [4] for Alma 32:15–21. On exit, verify the original
page, selection, unsaved note draft and scroll position. Replay to see
the original example each time.

### Verify D081

Use the keyboard alone with a screen reader. Check the step number,
title and instructions, then Tab to the highlighted control. Test the graph
list and the Delve dialog. Verify Escape restores focus. Try reduced motion,
a narrow screen, rotation and browser zoom. Check that the controls and
target remain reachable.

Chromium kept the citation and Run Delve targets clear of the bubble
when zooming from 100% to 250% and back during steps 6 and 9. The
browser suite also covers phone widths down to 320 CSS pixels and a
landscape viewport of 760 by 360. On 15 December 2026, all four
notebook lessons, three sharing lessons, three provenance lessons and three publication lessons passed the direct-action and **Show me** checks. The
browser verified focus, accessible step names and descriptions. These
new lessons still need a manual screen reader check.

The Chromium and Orca 46.1 check on 14 December 2026 used Orca's speech
output log. It confirmed spoken step numbers, headings and instructions,
the Delve dialog and **Run Delve** button, and the graph selector with its
selected passage. This check covered generated announcements only. Audio
playback and other screen readers remain unverified.

For repeatable checks with isolated accounts, install Playwright and
Chromium in the development environment. Set `PONDER_CHROMIUM` if using
a separate Chromium executable.

```bash
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
PONDER_BROWSER_TESTS=1 .venv/bin/python -m pytest -q tests/test_tutorials.py tests/test_tutorial_browser.py
```

## Start live search

### Hosted workspace

The coordinator runs the workspace as a user service. After updating Python code,
wait for active Ask and Delve searches to finish, then restart the existing web service.
The browser can load new controls while the server still runs older code.

```bash
systemctl --user restart lds-study-graph-web.service
systemctl --user is-active lds-study-graph-web.service
~/.local/bin/lds-study-compose ps
```

The last command checks the dedicated Docker engine. Refresh the
browser after the restart. If History reports **Not Found**, check that
the web service has restarted since the update. Searches handled before
the server loaded D001 cannot appear in history retroactively.

### Other local installations

Complete the [Python setup](../../README.md#setup). For a first local
deployment, [create the Neo4j password file](neo4j.md) before starting
Docker Compose. Check the [service addresses](#service-configuration) and
[commentary models](#commentary-workers) for your deployment.

If you already created an account for [sample mode](../../README.md#try-the-workspace),
you can use it here with the same account database. Otherwise, create the
first account with a password of 15 to 256 characters.

```bash
.venv/bin/python -m scraper.study_ui.auth create your-username elevated
```

Stop the sample server if it is still running, then start the live workspace.

```bash
docker compose up -d --wait neo4j qdrant
.venv/bin/python -m uvicorn scraper.study_ui.app:app --host 127.0.0.1 --port 8080
```

## Search and follow connections

Open [the study workspace](http://127.0.0.1:8080), sign in, choose your sources,
and ask a question. The workspace uses [embedding services](../operations/embeddings.md)
for dense BGE-M3 and sparse SPLADE++ embeddings. If the primary service
fails, a fallback can supply dense embeddings when its model digest
matches the Qdrant index. Qdrant combines the two
rankings with reciprocal rank fusion. The workspace displays those matches
before looking up connections in Neo4j.

Choose **+ New Ask** from any workspace page to clear the question, highlighted
text link, commentary, passages and graph. Your selected sources, graph options,
effort and model stay in place. If you have an unsent draft, PONDER asks before
discarding it. Choose **Ask** in the navigation to return to your draft.

Earlier questions stay in **History**. If an Ask is still running when you
start a new one, keep the tab open so it can finish saving its answer.

For a specific scripture passage, use the book and chapter, for example
**Zechariah chapter 8**, **3 Nephi 11:1–8** or **D&C 107:22–24**. Ask and
Delve look up references in the current question within your checked sources.
Ask puts the matching passages first and fills any remaining space in the
usual eight results by similarity. A long reference can return up to 24
passages. Delve records the direct matches under **Scripture reference**.

Under **Search sources**, select individual searchable documents from
**My library** or **Shared with me** to include them alongside central sources.
Both groups start unchecked. To search only your own documents, clear the
other groups and select the documents under **My library**. A single ranking covers all selected sources. A selected
document can fall outside the top eight matches. Private documents can
contribute graph connections once **My library** shows **Graph ready**.

With **Follow graph connections** enabled, choose **Effort** independently
of **Model**. Low follows one relationship using the fast path. Medium scores
up to three hops in 45 seconds and High scores up to five in 120 seconds.
These limits cover graph exploration after Qdrant. The search may finish
early. With **Follow connections into other sources** off, graph paths
stay within the checked collections and documents. Turning it on lets the
graph bring in evidence from other published collections available to your
account and other graph-ready documents you own or have been granted access
to, even when unchecked. The initial search always uses just the checked
sources. An elevated account can also explore central **Imported files**.
The same document permissions apply to both account roles.

Ask shows the current hop, completed and active batches, and new evidence.
With an elevated account, choose **Explore** in the sidebar or on the
**Connections** card. Select a connection to inspect its supporting passages.
**Stop exploration** keeps the results so far, including completed batches in
the current hop, and starts the cited answer. The same Gemma model ranks the
connections and writes commentary. Each paragraph appears after its citation
numbers resolve to displayed passages. Hover over a citation number in Ask,
History, or Delve to see the passage title. Select the number to read the
excerpt and check the claim. If commentary fails, the passages and graph
remain available.

See the [design and evaluation questions](../retrieval/agentic-retrieval.md) and the
[pilot results and reproduction commands](../retrieval/evaluation.md).

## Research highlighted text

In live research, select words within one commentary paragraph or one supporting
passage. This works in Ask, History, Delve, the context reader, saved versions
and final synthesis findings. Press **Tab** to focus the menu or **Escape**
to dismiss it. Selecting text alone makes no request.

- **Ask** copies the selection into an editable question. Review the sources
  and effort, then submit to start a separate session. History retains a link
  back to the original research unless you choose **Remove link** first.
- **Delve** opens a preview. For a passage, check the exact quotation. For a
  commentary claim, check the citation leads from the entire paragraph.
  Delve searches the selected wording and evaluates eligible leads alongside
  new results. A blank follow-up continues the parent question. A new follow-up
  becomes the only question the commentary model receives, including when you
  revise commentary. The original Ask stays visible in History.
- **Add note** saves your private observation with the selected words.
- **Pin selection** saves just the selected source wording as evidence.
  This option is unavailable on generated commentary and synthesis findings.

On an invitation, confirm the private fork before continuing. The author's
version stays unchanged. Access to a shared quotation alone does not grant
access to additional source text.

## Private Ask history

Every accepted live Ask submission saves a new private research session.
Open **History** to see your questions, newest first. Expand a row to check
the time, selected sources, graph settings, effort, model used, and session ID.
Use **Refresh** to check an ongoing search or **Show older questions** to page
back. A dash in the model field means no model use was recorded.

### Delete a question permanently

In **History**, choose **Delete** next to the question. Check the wording
and the counts in the confirmation dialog. **Cancel** or **Escape** leaves
the session unchanged. **Delete permanently** removes the entire session,
including its evidence, answers, run records, active and recycled branches,
notes, pins, syntheses, authority assessments and publication records.
There is no restore option. If the session changes while the dialog is
open, review a fresh preview before confirming.

This closes the session’s invitations and removes associated shared versions,
proposals and review discussions. Independent forks, accepted work in other
sessions, downloaded files and library documents remain. To remove just one
Delve branch, use **Remove branch** in the research tree instead.

### Open saved research

Choose **Open answer** to read the saved commentary alongside its evidence.
The card shows the model that wrote the answer and any notice that accompanied
it. Select a numbered citation to jump to the original passage. Use **Back to
commentary** to return to the citation. A missing target appears as **Unresolved
citation**. The other citations keep their original numbers.

**Open evidence** appears for searches with saved results and no answer.
If commentary was unavailable, the saved notice explains what happened.
Searches completed before D003 retain the evidence saved at the time, without
any reconstructed commentary.

Passages keep their original order and wording. **Source details** shows the
saved reference, identifiers, and a fingerprint of the quoted text. The
publication link may open a newer edition. Select a saved connection to see
its supporting text and follow **Go to passage** to the matching excerpt.

Ask saves the initial passages, the strongest evidence from completed batches
in each hop, and each paragraph whose citations have been validated. While a
hop is in progress, later batches can change which connections rank highest.
Open the entry in another tab and choose **Refresh progress** to see the
latest saved results. The original Ask tab continues working.

**Stop exploration** ends graph traversal and lets Ask write commentary
from the evidence collected. Wait for the answer to finish before closing
the tab. The entry shows **Exploration stopped**. If the connection closes
early or the server restarts during the search, the entry shows
**Interrupted** and keeps the last saved results. Incomplete paragraphs
are discarded. A search interrupted before any passages arrive may have
only its question and settings.

Reopening a saved revision requires no new search or model call.
You can bookmark its private link and reopen it after signing in. Searches
from before D002 show **No saved evidence**. If a new search fails before
saving any passages, **Open run record** shows the failed operation.
A completed search with zero matches has an empty snapshot.

Sample searches and rejected submissions stay out of history. An accepted
search can show **No matches** or **Failed**. **Partial results** indicates
that passages were found but graph exploration or commentary reported a
limitation, such as a time limit. Check the saved notice for details.

The server stores sessions, revisions, evidence, and commentary in the SQLite database selected
by `LDS_STUDY_AUTH_DB`. Keep that file and its backups private. Signing out
does not remove history. Removing an account detaches its history, so creating
another account with the same username cannot recover it.

### Trace a saved answer

Open **Run record** above the saved results. Choose **Trace a passage**
or use **Trace passage** on a saved excerpt. The trace shows where the
passage appeared in the initial search, the graph paths it helped uncover
or that led to it, and its use in ranking and commentary. Arrows follow
the direction of the saved relationships. Select **Cited in paragraph**
to jump to the corresponding text.

**Exposure only** means the model received an excerpt for commentary and
no saved paragraph cites it. The model may have received only part of a
long passage. A prompt record cannot establish the influence of an input.
For an interrupted answer, the trace covers only the saved paragraphs.

Expand an entry under **Operations** for timestamps, settings,
attempts, identifiers and outcomes. SHA-256 fingerprints identify the
versions of inputs and outputs. A graph hop takes the previous evidence
snapshot as input. Its ranking batches have separate fingerprints for
their candidate inputs and validated selections. The commentary operation
links the final evidence to the prompt and saved answer. Expand
**Commentary** to see input and output token counts and the stop
reason for each attempt, when reported. A continuation has its own counts
because the model receives the evidence again. The workspace omits
machine identifiers when displaying earlier records.

For Medium and High, expand a graph hop and a batch to see which
relationships and supporting spans the model selected. A score belongs
to a relationship. A scored selection can still fall outside the branch
limit. **Unselected** means a completed batch had no valid selection for
that candidate. Ask records no inferred reason. Unsent and incomplete
batches have no model decision. Low skips model ranking.

Records store compact references for unselected candidates. They do not
store additional copies of the excluded text or raw prompts. Searches
from before D005 have no run record. Opening an older result does not
repeat the search or reconstruct missing decisions.

### Verify D001

1. Start or restart the live workspace using the [startup instructions](#start-live-search).
   Sign in and select a published collection. Submit the same question twice,
   first with graph connections off, then with them on.
2. Open **History** and expand both rows. Check that the question appears twice
   with different session IDs, the correct settings, and a status for each run.
3. Sign out and back in. Check that both rows remain. Try a whitespace-only
   question and verify the rejected submission adds no row.
4. Sign in as a different user, including an elevated user if available.
   The first account’s entries should be absent. In the same browser, visit
   `/api/research/<session_id>` using the first account’s ID. Expect HTTP 404.

For a repeatable check without a running cluster, the following tests use
temporary accounts and controlled service responses. They cover both search
routes, including zero matches and outages.

```bash
.venv/bin/python -m pytest -q tests/test_study_auth.py tests/test_agentic_retrieval.py -k 'history or user_recreation'
```

### Verify D002

1. In **Ask**, select **Book of Mormon**, enable graph connections, and
   use Low effort. Ask “What does Alma 32 teach about faith?” Note the first
   two passages and the node and relationship counts.
2. Open **History** and choose **Open answer** or **Open evidence** for the new question.
   Compare the wording, order, and graph counts. The layout may reposition
   the nodes. Choose a relationship and follow **Go to passage**.
3. Copy the saved page URL. Sign out, sign back in, and open that URL.
   Confirm the same evidence appears and History still has one entry for
   this submission. An unrelated account cannot open the same URL.
4. To verify recovery after a restart with live lookups disabled, run the
   isolated tests below. They also change the source text and result order
   after saving. The running databases can stay online.

```bash
.venv/bin/python -m pytest -q tests/test_research_evidence.py
```

### Verify D003

1. In **Ask**, select **Book of Mormon**, enable graph connections, and use
   Low effort. Ask “Compare Nephi going to get the brass plates with the
   brother of Jared building barges. What did each do when the Lord gave a
   difficult command? Give a separate cited paragraph for each example.”
   Wait for commentary to finish.
2. Note the model, paragraph order, and two citation numbers. Hover over
   each number, then open it and check that the tooltip matches the passage title.
3. Sign out and back in. Choose **History** and **Open answer** for the
   question. Compare the commentary and model with the original.
4. Select each numbered citation in **Saved commentary**. Confirm that
   each focuses its original passage. Use **Back to commentary** to return
   to the same number. Reload the page and check that the answer persists
   without creating another history entry.
5. Run the isolated tests to check unavailable commentary, partial answers,
   changed result order, and missing citation targets without modifying
   the live database.

```bash
.venv/bin/python -m pytest -q tests/test_research_evidence.py
```

### Verify D004

1. Open two workspace tabs with the same account. In the first tab, select
   **Book of Mormon**, enable **Follow graph connections**, and choose
   **High** effort. Ask “Compare Nephi going to get the brass plates with
   the brother of Jared building barges. Give a separate cited paragraph
   for each example, then discuss similarities and differences.”
2. After the first batch completes, select **Stop exploration**. Leave the
   tab open while Ask writes. In the other tab, open **History** and the
   new entry. Use **Refresh progress** if the search is still running.
   Expect **Exploration stopped** when writing finishes. Check the passages,
   answer and citations.
3. In the first tab, turn off graph connections and submit the question
   again. Close that tab after the first cited paragraph appears, while
   Ask is still writing. In the second tab, refresh **History** and open
   the newer entry. Expect **Interrupted** with the completed paragraph
   and its working citations. If the answer finished first, expect
   **Complete**.
4. Reload the saved answer. Check that no paragraph is duplicated, no
   additional search appears, and the answer does not resume automatically.
5. Run these isolated checks for timeouts, a simulated server restart,
   disconnects, cross-account stop attempts, and worker release. They use
   temporary databases and leave the live service running.

```bash
.venv/bin/python -m pytest -q tests/test_agentic_retrieval.py tests/test_study_auth.py -k 'recover or first_send'
```

### Verify D005

1. In **Ask**, select **Book of Mormon**, enable **Follow graph connections**
   and choose **Medium**. Ask “What does Alma 32 teach about faith? Include
   an example from a related passage outside that chapter. Cite the relevant
   passages in two separate paragraphs.”
2. After commentary finishes, choose **History → Open answer → Run record**.
   In **Trace a passage**, pick a cited passage. Follow **Cited in paragraph**
   and check that the citation returns to the correct passage. Choose
   **Trace passage** on a graph result to inspect its discovery path.
3. Pick a passage supplied to commentary that has no citation. Expect
   **Exposure only**. Expand **Passage search**, a **Graph hop** and
   **Commentary**. Check the model, timestamps and version fingerprints.
   Inspect a batch and compare retained and omitted candidates.
4. Reload and verify the revision and operation IDs are unchanged. Repeat
   with **Low** to check that the graph hop has no model scores.
5. Run the isolated tests for a known cited graph passage, an uncited input,
   an offline replay, candidate limits, incomplete batches, and access checks.

```bash
.venv/bin/python -m pytest -q tests/test_research_evidence.py tests/test_agentic_retrieval.py tests/test_study_auth.py -k 'trace or run_record or recover'
```

## My library

In the live workspace, open **My library** and drop files or select **Choose
files**. Each account has its own library, including elevated accounts. Use
plain text, Markdown, HTML, PDF, or audio files up to 512 MiB each. Uploading
identical content in the same format twice keeps your existing entry and title.

To save a public webpage or file, paste an HTTP or HTTPS address and select
**Import URL**. The server fetches a single resource up to 12 MiB, without
your browser cookies or JavaScript. For larger files or pages that require a
login, save a local copy and upload it. The website receives a request from
the server. The saved copy and its title are private by default.

Select the title to open the saved copy. HTML downloads as an attachment.
**Open original** visits the final address after redirects. Reimporting
unchanged content at that address keeps your existing entry. A changed page
or a different final address creates a separate snapshot. Webpages use the
page title when available.
**Rename** accepts one line of up to 200 characters. Clear the title and save
to display the filename again.

| Status | What it means |
| --- | --- |
| Queued | Waiting for the import controller or an available worker. Pausing the pipeline also pauses dispatch for personal files. |
| Preparing | The controller is extracting text, reviewing HTML, transcribing audio, or running OCR. The list refreshes automatically. |
| Indexing | The private copy has passages and is waiting for or undergoing search indexing. HTML entries also show how many passages passed review. |
| Searchable | Ask can search the document when you select it. |
| Failed | Check the message, open the saved original, or select **Retry** to resume from saved work. |

Graph extraction starts after indexing. You can search while **My library**
shows extraction progress. **Graph ready** means the complete graph is
available in Ask. If extraction is incomplete or publication fails, select
**Retry graph** to continue from saved work. Passage search stays available.

Personal and central files use [one import pipeline](../operations/pipelines.md#import-files-from-the-drop-folder).
Cluster workers receive the content needed for HTML review, OCR, audio
transcription, embeddings, graph extraction and commentary. Originals and checkpoints stay
in private storage. Qdrant holds the passages and vectors. Ask checks ownership
and active grants before searching, and opening a citation checks access to the saved copy again.
Personal and central documents use one Neo4j database. Personal documents
stay out of central **Imports**.

Back up the account database (`LDS_STUDY_AUTH_DB`) and the
adjacent directory with `.library` appended to its name, by default
`data/study-auth.sqlite3.library/`. The database holds titles, ownership and grants.
The directory holds originals, progress, and prepared passages. The import
controller resumes interrupted preparation at startup. Removing a user detaches
their documents without erasing them. Recreating that username starts an empty
library.

### Share a document

In **My library**, select **Share** beside a document, enter an existing
username and select **Grant read-only access**. Open **Share** again to see
who has access and when it began. Each grant covers just that document.
Research sessions and History remain private.

The recipient can open or download the copy in **My library**. The row
shows the owner's username and the date access began. Only the owner can
rename, retry or share the document. In **Ask**, the recipient can select
indexed copies under **Shared with me**. Refresh the page to see new grants.

Select **Revoke** beside a username to end access. This stops new searches,
graph lookups and access through earlier links. A search that includes the
withdrawn grant in its search or graph scope stops and discards pending
results. The recipient can run a fresh search with the remaining sources.
In **History**, citations still lead to the saved text, source details and
commentary. The excerpt is marked **Access withdrawn**. Revocation cannot
recall files already downloaded or restrict access to a public website.

### Permanently delete a document

Use **Delete** beside a document you own. Check the title in the dialog.
**Cancel** leaves everything in place. **Delete permanently** immediately
ends access for everyone, including you. Searches using this copy stop.
New searches and older links cannot retrieve it. An independently uploaded
copy has its own document ID and remains available.

The workspace removes the original, processing files and retries, Qdrant
points and Neo4j evidence. **My library** shows a pending notice while an
active worker finishes or a service is unavailable. The workspace retries
cleanup automatically, including after a restart. No pipeline restart or
manual index rebuild is needed.

In **History**, saved quotations keep their original locators and display
**Original source no longer available**. Citations, commentary and the saved
graph remain readable. Uploading the same file again creates a new document
and leaves those historical citations unchanged. Deletion cannot recall
previous downloads or erase separate backups.

### Verify D006

1. Sign in as a normal user. In **My library**, upload a small `.txt` file
   containing a few sentences. Wait for **Searchable** and a passage count.
2. Select **Rename**, save a distinctive title, and reload. Open the title,
   check the text, and copy the original's URL. Upload the same file again
   and check that you still have one entry with your saved title.
3. Sign in as an elevated user in a separate browser profile. Check that
   the first user's file is absent from **My library** and **Imports**.
   Open the copied URL. Expect HTTP 404. Remove the trailing `/source`
   from the URL to check the status endpoint. Expect another 404.
4. Upload the same file to the second user's **My library**. Expect a new
   entry with the original filename and a different URL. Rename it and
   confirm that the first user's title is unchanged after a refresh.
5. In **My library**, paste
   `https://www.churchofjesuschrist.org/study/scriptures/bofm/alma/32?lang=eng`
   and select **Import URL**. Check the title, **Searchable** status, and HTML
   review counts. Select the title to download the saved HTML. Select **Open original**
   to visit the chapter. Verify the other account cannot access the saved copy.
6. Upload a short recording of speech and a scanned PDF with legible text.
   With the corresponding workers online, expect transcription and OCR to
   finish with a passage count. Check that neither appears in central **Imports**.
7. Run the isolated tests for ownership, validation, shared scheduling,
   pause, retry, and recovery after an interrupted import.

```bash
.venv/bin/python -m pytest -q tests/test_library.py tests/test_web_import.py tests/test_import_dropbox.py
```

### Verify D007

1. In **My library**, upload a text file called `Journal.txt` with a distinctive
   sentence, such as “At Cedarbrook I followed Nephi’s example of going and
   doing by helping a neighbor.” Wait for **Searchable**.
2. Return to **Ask**. Check that **My library** lists the journal unchecked.
   Select it, clear the central sources, then select **Book of Mormon**.
   Ask “How did the Cedarbrook journal writer apply 1 Nephi 3:7? Cite both
   sources.” Check the supporting passages, including the **My library** label.
3. Open the journal title to verify the saved original. In **History**, reopen
   the result and check the excerpt and **Source details**. Rename the document.
   New searches should use the new title. The saved result keeps the old one.
4. In another browser profile, use a second account and upload a different
   journal. Confirm each account sees only its own library in Ask, even when
   one has elevated access. Searching only that journal should return only
   its passages. The other account's saved copy and history links should
   return HTTP 404 from the API.

### Verify D008

1. In separate browser profiles, sign in with one normal and one elevated
   account. Upload a short, clearly fictional test manuscript to **My library**
   in each. Use “Paanchi taught Elmworth the art of negotiation.” in one
   and substitute “Riversedge” for “Elmworth” in the other. Wait for
   **Graph ready** on both.
2. In **Ask**, select just **Book of Mormon**. Enable **Follow graph connections**,
   set **Low** effort, and leave **Follow connections into other sources** off.
   Ask “What did Paanchi want in Helaman 1:7–12 and whom did he teach?”
   Check that the graph and supporting passages use only the Book of Mormon.
3. Turn on exploration into other sources and repeat. Look for the graph
   connection to your own manuscript. The other account's name, manuscript
   and quotations must stay absent. Extraction and the bounded result list
   can affect which connections appear.
4. Select just your manuscript. Repeat with exploration into other sources
   off, then on. Only the second search can bring in scripture. In the
   elevated account's **Explore** view, check the labels, counts and
   evidence links. Reopen the saved graph in **History**.
5. Alternate between the two accounts and repeat to check isolation when
   the central catalog is cached. An earlier graph keeps the evidence
   saved at the time of that search.

### Verify D009

1. Use two accounts in separate browser profiles. As the owner, upload three
   short fictional manuscripts named A, B and C. Give each a distinct name
   in the text, for example “Paanchi taught Elmworth the art of negotiation.”
   Substitute Riversedge and Greyton in B and C. Wait for **Graph ready**.
2. Use **Share** on A and B to grant the other account read-only access.
   As the recipient, refresh **My library**. Open both titles and keep A's
   address. Check that C is absent and there are no Rename, Retry or Share
   buttons on either shared row.
3. In **Ask**, clear **Central sources** and select both **Shared with me**
   documents. Enable **Follow graph connections** and ask “Whom did Paanchi
   teach?” Check the passages, connections and citations. In **History**,
   expand **Source details** to see the grant and excerpt times. The owner
   should have no entry for this search.
4. As the owner, select **Share** on A and **Revoke** for the recipient.
   As the recipient, reopen A's address in a new tab. Expect a missing
   document. Refresh and search B with exploration into other sources on.
   A and C should supply no passages or paths. B should still open.
5. Reopen the original **History** entry. Check A's saved text, locator
   and commentary. A should be marked **Access withdrawn** with no link
   to the copy. B's link still works.
6. Run the automated tests for withdrawal during retrieval, graph expansion
   and commentary, including immediate re-grants.

```bash
.venv/bin/python -m pytest -q tests/test_library.py
```

### Verify D010

1. Use two browser profiles and a disposable text file. For example, put
   “Paanchi taught Elmworth the art of negotiation. Paanchi wrote a letter
   to Elmworth about the judgment seat.” in `Test letters.txt`. Upload it
   separately in both accounts and wait for **Graph ready**.
2. In the first account, share its copy with the second. In each account,
   select only the first account's copy in **Ask**. The recipient finds it
   under **Shared with me**. Enable graph connections, leave exploration
   into other sources off and ask “Whom did Paanchi teach?” Verify that
   each account has a saved result and copy the address of the shared file.
3. Check that the recipient can delete only their independent copy. As
   the owner, select **Delete**, then **Cancel**. Confirm that the file
   still opens. Repeat and choose **Delete permanently**.
4. Refresh both libraries and try the old address. Expect a missing file.
   Search the recipient's independent copy and check that it still opens
   and supplies evidence.
5. Open the earlier **History** entry in both accounts. Follow a citation
   to the saved excerpt. Look for **Original source no longer available**,
   the original locator, the quotation and the saved commentary.
6. Run the automated checks for ownership, queued work, cleanup retries,
   in-flight searches and saved evidence after restart.

```bash
.venv/bin/python -m pytest -q tests/test_library.py tests/test_import_dropbox.py tests/test_corpus_queue.py
```

### Verify D011

1. Save the following as `Letters.md` and upload it in **My library**. Use
   a new file so the workspace prepares it with section metadata.

   ```markdown
   Collected notes.

   # Faith
   Paanchi wrote a letter to Elmworth about the judgment seat.

   # Faith
   Paanchi wrote a letter to Riversedge about faith and hope.
   ```

2. Once the document is **Searchable**, open **Ask**, clear **Central
   sources** and select only `Letters.md`. Ask “Who received letters from
   Paanchi?” Open the resulting entry in **History**.
3. Expand **Source details** under each search match. The introduction has
   passage order 1 and an unknown section. The next two passages show
   **Faith** and **Faith (2)** with different section IDs and the same
   source revision. Reading order stays fixed even when relevance ranking
   puts the passages in a different order.
4. Rename the document in **My library** and ask again. Check that the
   original title, revision and section IDs are unchanged. Existing imports
   prepared before D011 can gain this information through the
   [D013 backfill](../operations/pipelines.md#backfill-section-metadata).

For automatic checks of chapters, speeches, repeated headings, PDFs,
unstructured passages and the central and personal import paths, run

```bash
.venv/bin/python -m pytest -q tests/test_sections.py tests/test_build_corpus.py
```

### Verify D012

1. Save this fictional test document as `Minutes.txt`. Keep the line
   breaks and upload it through **My library** while a model worker is
   available.

   ```text
   Minutes of the gathering.
   REMARKS BY ELDER PAANCHI
   My dear friends, I wrote to Elmworth about the judgment seat. Faith gives us the courage to serve each other.

   ADDRESS BY SISTER RIVERSEDGE
   Brothers and sisters, Paanchi wrote to me about faith and hope. Today I wish to speak about the importance of charity.
   ```

2. When the document is **Searchable**, clear **Central sources** in
   **Ask** and select only `Minutes.txt`. Ask “What did Paanchi and
   Riversedge say about faith and hope?”
3. Look for **Inferred heading** above each speech. The wording of the
   labels can vary. The quotes should keep the original uppercase lines
   and each speaker’s words separate. The opening note stays unclassified.
4. In **History**, open **Source details**. Look for two distinct section
   IDs, the same source revision, boundary paragraphs 2 and 4, and the
   recovery model. Reload the entry. The headings and IDs should stay
   the same. If recovery was unavailable or uncertain, the source will
   still be searchable and the affected section type will be **unknown**.

For repeatable checks with simulated OCR and model responses, including
invented offsets, reversed boundaries, outages and reuse after restart, run

```bash
.venv/bin/python -m pytest -q tests/test_section_recovery.py
```

### Verify D013

1. In **Ask**, select only **Book of Mormon**, enable **Follow graph
   connections** and leave following connections into other sources off.
   Ask “What does Alma 32 teach about
   faith and planting a seed?” Open **Locate passage** under a result.
   Check the highlighted wording, chapter, passage order and source revision.
2. Open the same entry in **History** and select a graph connection with
   supporting evidence. Expand **Locate graph excerpt**. The highlighted
   words should match the quotation above it, even when those words occur
   more than once in the passage.
3. Select **Go to passage** and expand **Locate passage**.
   Compare its section ID, source revision and passage order with the graph
   excerpt. All three should match. Try the same steps with **General
   Conference** and a question about exercising faith in Jesus Christ.
4. If you have a saved citation to a passage that was split during the
   [backfill](../operations/pipelines.md#backfill-section-metadata), open it
   in **History**. **Original passage before splitting** shows the complete
   original wording. New searches return each section separately.

To test a chapter split, interruption, repeat run and old citation without
modifying your indexes, run

```bash
.venv/bin/python -m pytest -q tests/test_section_backfill.py tests/test_research_evidence.py
```

### Verify D014

1. In **Ask**, select **Book of Mormon** and enable **Follow graph
   connections**. Ask “What does Alma 32 teach about planting a seed?”
   Expand **Locate passage** on a match in Alma 32.
2. The reader opens at the highlighted quotation. Scroll up and down
   inside the reader. By default it shows up to three passages on each
   side, in reading order. Change **Passages on each side** to **0** to
   see just the selected passage, then to **10** to check that the reader
   stays within Alma 32. Results near the ends of a chapter can have fewer
   neighbors. The reader removes overlapping verses and conference text
   from the surrounding passages so the selected quotation stays intact.
3. Open the entry in **History**, select a graph connection and expand
   **Locate graph excerpt**. Only the quoted words should be highlighted.
   Choose **Go to passage**, expand **Locate passage** and compare the
   neighboring passages at the same setting.
4. Try an unstructured document. With the setting at **3**, passage 2
   of a ten-passage document shows passages 1–5. The reader stops at a
   known section boundary, a missing passage, a revision change or the
   end of the document. An archived passage from before a split opens
   by itself.

The setting applies to the open reader. Surrounding text is fetched
on demand and stays out of saved evidence and commentary. After a grant
is withdrawn, reopening the entry preserves the saved quotation and
removes access to the reader for that document.

For repeatable checks of the ten-passage example, conference overlap,
boundaries and revocation during a lookup, run

```bash
.venv/bin/python -m pytest -q tests/test_research_evidence.py tests/test_library.py -k 'context or overlap'
```

### Verify D015

1. In **Ask**, enable **Follow graph connections** and ask “What does
   Alma 32 teach about faith and planting a seed?” Open **Locate passage**
   under a search match and change **Passages on each side** to **2**.
2. Choose **Delve** under that match. Confirm the quotation, original
   question, model, effort and source scope. Enter “What counts as evidence
   that the seed is good?” and choose **Save branch**.
3. Expect **Retrieval pending**, the narrower question, the original Ask
   question and the exact starting quotation. Open **Branch settings
   and inherited evidence** to check the parent revision, evidence counts, commentary
   version and context window. The commentary, run record, passages and
   graph below come from the snapshot taken when you saved the branch.
4. In **Research tree**, choose **Original Ask**. Select a saved graph
   connection. Choose **Delve** directly beneath a supporting excerpt.
   Check that the preview matches the graph quotation. Save a second
   branch with “What role does patience play?” Both children should
   appear under the original question in creation order.
5. Return to the first child and choose **Delve** under an inherited
   passage. Leave the follow-up blank. The grandchild should continue
   the first child’s question. Check **Branch settings and inherited
   evidence** for the original Ask and the parent question. Reload the
   page and verify that the grandchild still shows the inherited question.
   Select **Original Ask** to start another branch from the root.

Branches live inside the original **History** entry. Saving or reopening
a branch makes no search or inference request. The reader saves the
context window size and checks access again when you request nearby text.
Choose [Run Delve](#verify-d020) for a cited answer or
[Find passages only](#verify-d017) for a passage search.

For automated checks of snapshots, graph decisions, ownership and
revocation, run

```bash
.venv/bin/python -m pytest -q tests/test_research_evidence.py tests/test_library.py -k 'delve or trace_query'
```

### Verify D016

1. Open a saved Ask in **History**. Choose **Delve** under a passage.
   Confirm that the model, effort, sources and graph restrictions match
   the original Ask. You can save without opening the advanced panel.
2. Choose **Medium** and **Gemma 4 12B**. Open **Advanced retrieval
   settings**, set **Similar passages** to **25** and **Passages on each
   side** to **0**. Try **11** graph hops. Saving should stop at the
   invalid field. Restore **3** hops, enter a follow-up and save the branch.
3. From this branch, create a child without changing the settings. Return
   to the parent in **Research tree** and create another child. In this one
   set **Graph hops** to **2** and **Candidates to evaluate** to **52**.
4. On the parent, choose **Edit retrieval settings**, switch to **Gemma 4
   26B**, and save. Reload the page. Under **Branch settings and inherited
   evidence**, both children should still show 12B, the same sources, 25
   similar passages and zero neighbors. Only the second should show 2 hops
   and 52 candidates. A new child of that second branch should inherit
   those exact values. A new child of the edited parent should show 26B.

Each pending branch keeps the preset values in effect when selected, its
overrides, and the resulting six limits. Changing effort or choosing **Use
current preset defaults** replaces all six values. **Undo changes** restores
the model and limits from when you opened the dialog. Changing the window
under **Locate passage** before opening **Delve** supplies a context override
for that child. Existing D015 branches keep their saved windows and receive
the other five limits once during upgrade.

These initial Delve presets are provisional. Passage search uses the
semantic depth, time limit and, when needed, context window. Graph hops,
candidate limits and relevance thresholds apply to the
[graph and scoring step](../delve/stories/branching.md#d018-explore-and-score-the-associated-graph).
Ordinary Ask keeps its own budgets.

| Control | Low | Medium | High | Allowed integers |
| --- | ---: | ---: | ---: | ---: |
| Similar passages | 8 | 16 | 32 | 1–200 |
| Graph hops | 1 | 3 | 5 | 1–10 |
| Candidates to evaluate | 12 | 36 | 96 | 1–500 |
| Passages on each side | 2 | 3 | 5 | 0–10 |
| Minimum relevance | 3 | 3 | 3 | 1–5 |
| Time limit in seconds | 30 | 90 | 240 | 1–1800 |

Operators can set `LDS_DELVE_PRESETS` to a JSON object in the web service
environment and restart the service. For example,
`{"medium":{"graph_hops":4,"time_limit_seconds":120}}` changes only two
Medium defaults. The supported keys are `semantic_depth`, `graph_hops`,
`candidate_limit`, `context_window`, `relevance_threshold` and
`time_limit_seconds` under `low`, `medium` or `high`. Invalid configuration
prevents startup. To test a defaults change, migration, stale edits and
inheritance in isolation, run

```bash
.venv/bin/python -m pytest -q tests/test_research_evidence.py -k delve
```

### Verify D017

1. In **Ask**, select only **Book of Mormon** and ask “What does Alma 32
   teach about faith and planting a seed?” You can also open a saved Ask
   with those sources in **History**.
2. Choose **Delve** beneath an Alma 32 passage. Set **Similar passages**
   to **5** in **Advanced retrieval settings**. Enter a follow-up and
   choose **Save branch**. Check the starting quotation and settings.
3. Choose **Find passages only**. Expect **Passage matches** with two counts.
   **Same section** searches all of Alma 32. **Selected sources** searches
   the Book of Mormon. Each can return up to five matches. The selected
   excerpt supplies the query, even when your follow-up uses different
   wording. The starting passage is excluded from both lists.
4. Check a match with two rank labels. A single card shows where each
   search ranked it. The citation number stays stable when a match already
   appeared in the inherited evidence. Choose **Locate passage** to check
   the text and **Source details** to compare section IDs and revisions.
5. Choose **Delve** on a new match to start a child. Return to the parent
   in the tree and reload. The saved matches and routes should reappear
   without a new search. **Original Ask** still shows the original answer.

For a graph excerpt the search uses the exact selected span. The local
search follows that span's section, chapter or speech, including when
the graph led outside the original selection. **Selected sources** stays
within the original search scope and current permissions. A withdrawn
grant cannot supply new text. When the section is unknown, **Nearby
passages** uses the branch's window on each side, stopping at document
edges, gaps and known boundaries. Zero neighbors leaves only the broader
search in this case.

If one search times out, **Partial results** identifies the failed route
and preserves the other route's matches. If both fail or the service
restarts mid-search, choose **Find passages only** again. This option keeps
the inherited commentary and graph. To investigate a result further, choose
**Delve** under that passage.

For repeatable tests of the 40-page speech, overlapping routes, unknown
boundaries, timeouts, and revoked grants, run

```bash
.venv/bin/python -m pytest -q tests/test_research_evidence.py tests/test_library.py -k delve
```

### Following a running Delve

**Run Delve** and **Find passages only** start work on the server. You
can leave the page or reload it. To return, open the original Ask in
**History** and select the same branch in **Research tree**. PONDER
resumes progress updates and opens the saved result when the run ends.
A brief connection failure can show **Reconnecting** while the work
continues. Check the existing branch before starting another one.

**Stop** ends a full Delve early and preserves completed work. A server
restart can interrupt a running branch. Reopen it to see any saved results.

### Verify D018

1. Ask “What does Alma 32 teach about faith and planting a seed?” with
   **Book of Mormon** selected and **Follow graph connections** enabled.
   Choose **Delve** on Alma 32:29–34 or another match with connections.
2. Select **Low** and choose **Run Delve**. Watch the hop and batch counts.
   In **Delve review record**, look for scores from 1 to 5 for passages
   and relationships. Check **Delve connections** against the quoted
   support. When several searches find one passage, its card lists the
   routes together. Ordinary Low Ask still skips model ranking.
3. Return to **Original Ask** and repeat on the same passage at **Medium**
   and **High**. Compare **Branch settings** and **Delve review record**.
   The candidate limit covers the starting excerpt, other passages and
   relationships together. The search may finish early when it runs out
   of connections. Each hop follows relationships with selected support.
4. On a fresh High branch choose **Stop** after the first batch. Reopen
   from **History**. Completed scores remain and unfinished candidates
   show why they received no score. On another branch set **Time limit
   (seconds)** to **1**. A timeout preserves completed work. This limit
   covers retrieval and scoring. Commentary can take additional time.

A model score below the threshold differs from a missing score, a time
limit or a full candidate budget. The review record distinguishes these
outcomes and keeps source references for graph leads beyond the budget.
Turning off **Follow graph connections** on the original Ask restricts
descendants to passage searches and passage review.

### Verify D019

1. Ask “Was Joseph Smith a true prophet of God?” Select a source with
   relevant material and choose **Delve**. Leave **Seek counterarguments**
   unchecked and run the branch. Check **Branch settings** and the route
   counts above **Passage matches**. Expect no counterargument search.
2. Return to **Original Ask**, choose the same passage, check **Seek
   counterarguments**, and choose **Run Delve**. Expect a separate
   **Counterarguments** count, even if the search finds no new passage.
   Check that the selected sources stayed the same.
3. Open **Delve** on a result of the second branch. Each new branch starts
   with this option off. A pending branch keeps its own choice.

The checkbox explicitly requests the extra search. PONDER does not classify
a question as foundational or infer that request from its wording. Ordinary
retrieval can surface qualifications, tensions and alternative readings.

### Verify D020

1. Choose **Delve** on a passage or the quotation supporting a graph
   connection. Compare the preview with the source. Enter a follow-up,
   set **Minimum relevance** to **5**, then choose **Run Delve**.
2. Check the original Ask and follow-up. The exact starting excerpt stays
   included even if it scores below 5. Use **Locate passage** to read its
   context. The model receives the questions, excerpt, surrounding text
   when available, and selected evidence. Earlier commentary stays out
   of the prompt.
3. Read **Delve commentary**. The opening assessment should explain how
   the starting text bears on the question or why it cannot settle it.
   Follow its citation to the excerpt, then choose **Back to commentary**.
   A citation alone leaves the starting excerpt marked **unaddressed**.
   The check identifies a missing explanation. Researchers judge whether
   the explanation is fair.
4. Reload the page and compare the commentary, graph, scores and citations.
   Open the original question and return to the child. Reopening either
   branch incurs no inference. If commentary fails, the saved discoveries
   and review record remain readable.

The following checks exercise dense graphs, scope changes, cancellation,
low-scoring and inconclusive excerpts, missing discussion, inference
failures and offline replay.

```bash
.venv/bin/python -m pytest -q tests/test_research_evidence.py tests/test_library.py -k delve
```

### Verify D021

1. Enable **Follow graph connections** and ask “What does Alma 32 teach
   about faith and planting a seed?” with **Book of Mormon** selected.
   Open the result in **History** and jump to the saved connections.
2. Select the **faith** entity. Check the displayed type and identifier,
   especially when two nodes have the same name. Choose **Delve from
   entity**. Enter “What role does faith play in developing knowledge?”
   and choose **Run Delve**.
3. Check **Delve review record** for scores on the first relationships and
   their evidence. In **Passage matches**, choose **via passage** on a
   semantic match to return to the excerpt that prompted the search.
   Select a new passage node to inspect the entities it mentions.
4. Return to the original Ask and repeat at **Medium** or **High** to allow
   more hops. Try **Candidates to evaluate** set to **1**. When no excerpt
   qualifies or the review budget runs out, check the explanation above
   the matches. Delve never falls back to a search for a similar name.

The graph starts at the exact selected ID. The model reviews the original
question, follow-up and research path when choosing excerpts. Each search
uses the branch's authorized sources. Delve interleaves the resulting
passages by rank and keeps the routes that found them. A single review
budget covers the initial selection, new passages and further connections.

### Verify D022

1. In the saved graph choose a directed relationship between two entities.
   Choose **Investigate relationship**. Check the subject, direction,
   predicate, object and original wording in the preview. A **mentions**
   link leads to an excerpt and uses the passage workflow.
2. Ask “How closely does the wording support this particular claim?” and
   choose **Run Delve**. Check the starting claim and each cited finding.
   Expand **Compare cited wording** and follow the citations to inspect
   speaker details and **Locate passage**.
3. Compare a similar teaching or a reversed relationship when available.
   Each branch keeps the selected direction and its own supporting spans.
   Look for the context behind a qualification or possible conflict.
   A relationship without recorded support remains an investigative lead.

The **Seek counterarguments** checkbox adds a separate search only when
selected. The model may identify relevant tensions in either case. Check
the wording yourself before relying on the model's interpretation.

### Verify D023

1. From the same original Ask, run two branches from **faith** with
   different follow-ups. Open the **Branch graph** selector above the
   graph and switch to **Combined graph**.
2. Select **faith**. Under **Contributing branches**, choose one of the
   links. Expect its question, branch graph and selected entity. Choose
   **Parent branch**, switch back to **Combined graph**, then follow the
   other branch's link.
3. Select a relationship and choose **View passage**. You can also choose
   a passage directly in the evidence selector. Check the saved quotation,
   source revision and discovery routes. Follow a contributor link to
   focus that passage in its own branch.

The combined view reads saved discoveries in the original Ask and active
branches. It merges entities by identity and relationships by subject,
predicate and object. Different source revisions retain separate passage
entries. Simply inheriting a snapshot does not count as a discovery.
Switching views and following links require no retrieval or inference.

### Verify D024

1. Save a child beneath one of the branches from D023. Go back to its
   parent, choose **Remove branch** and confirm the move. If a descendant
   is running, finish or stop it first.
2. Check the active tree and **Combined graph**. Both removed branches
   should be absent. The surviving sibling still contributes its own
   evidence and connections.
3. Open **Recycle Bin** beneath the tree. Follow a removed branch's link
   to read its saved answer and citations. New investigations from that
   branch are disabled. Reload and choose **Restore subtree**. Verify the
   original order, parent links, answers and graph contributors.
4. Remove a child separately, then remove and restore its parent. The
   separately removed child stays in the bin until restored on its own.

The original Ask stays in place. Removing branches never edits the corpus.
The bin has no timed purge. These checks also exercise offline restoration
after restart, identical names, reversed claims and multiple source versions.

```bash
.venv/bin/python -m pytest -q tests/test_delve_graph.py
```

## Evidence review and revision

Open a saved question or completed Delve from **History**. The evidence review
panel belongs to that branch. An edit creates a revision in the workspace
database. It leaves the original corpus, other branches and earlier versions
intact. Open **Compare versions → Revision record** for revision IDs, saved
decisions, launch versions and result differences.

### Verify D025

1. Run a Delve with a high relevance threshold and a small candidate limit.
   Open **Choose evidence → Review excluded evidence**.
2. Check the source, routes, recorded score, model and reason. A candidate cap,
   duplicate or timeout can explain missing scores. An omission without a
   reason is not a negative judgment.
3. Choose **Inspect** and **Context**. A compact reference must resolve to the
   original edition, offsets and text fingerprint before it can be included.
   An older record with only an ID may be unavailable. Withdrawing a document
   grant prevents new reads.

### Verify D026

1. Open the same saved question in two tabs. Clear several checkboxes in
   **Choose evidence**, restore an excluded passage and choose **Apply evidence changes**.
   Try a second edit on a Delve, including clearing its starting excerpt.
2. Check the manual labels, changed connections and **Evidence changed** on a
   previously answered branch. Read the original commentary and open its
   citations. No search or generation should start.
3. Apply a change from the stale tab. Reopen to see the newer decisions before
   trying again.

### Verify D027

1. On a branch with at least five exclusions, restore five, clear the seed and
   apply. Choose a model and **Revise commentary**.
2. Check the resulting citations, coverage and the previous answer under
   **Compare versions**. This operation uses the exact question, saved excerpts
   and available retained context. Earlier runs that stored only context IDs
   cannot supply the missing words without re-exploration.
3. A model failure or a selection too large to fit leaves the earlier answer
   available. The controlled tests below check the actual prompt and verify
   that retrieval and ranking did not run.

### Verify D028

1. Open **Commentary coverage** and follow its paragraph links. Check whether
   each discussion supports the reported treatment, especially grouped sources.
   A recorded explanation of irrelevance counts as discussion.
2. Review any **Unaddressed** rows. A citation alone or an omission leaves
   that item open for your judgment. The checklist records explicit model
   assessments and cannot establish that the explanation is correct.
3. Revise and reopen the first version's checklist. Opening an existing
   version never triggers generation. While drafting a new answer, PONDER
   can ask once for further analysis if a substantial question received only
   a short treatment or if direct scripture matches or selected 5/5 passages
   went unexplained. The model uses the same evidence. When only coverage
   is incomplete, PONDER asks about the outstanding excerpts. Each added
   paragraph must cite and discuss at least one of them that is still
   outstanding. Any gaps left after that attempt remain visible. An explicit
   request for a brief answer bypasses the length check.

### Verify D029

1. Request answers from two available models on the same selection. Move a
   passage up in **Choose evidence**, apply and revise again.
2. Under **Compare versions**, select the first and latest answers and choose
   **Compare**. Check both questions, models, coverage, selections and citation
   buttons. Each citation opens that version's wording.
3. **Restore this commentary** on the first answer. Check the current evidence
   order, the difference notice and the intervening versions.

### Verify D030

1. Save a pending child of an answered question. Open **Prior interpretation**,
   choose a parent version and preview its paragraphs. Run without opting in.
2. Preview again and check **Supply this interpretation to the next operation
   only** before revising. Compare the answers and the prior version reference.
   The next operation starts unchecked, including after synchronization.

### Verify D031

1. Create a child using passage C, another using a different excerpt, and a
   grandchild using a parent interpretation that discusses C.
2. Exclude C on the original question. Inspect **Re-explore** on that question
   and **Review changes** on each child. Follow paragraph, interpretation and
   discovery links. Compare the operation and revision IDs.
3. An inherited-only difference requires no rerun. Exposure without citation
   indicates possible influence. A local discovery can remain relevant even
   after the parent excludes it.

### Verify D032

1. Add two sources to the parent, remove a locally rediscovered passage and
   revise the parent answer. In the child, open **Review changes**.
2. Check only the two additions and **Save decisions**. Confirm the independent
   discovery, manual choices and earlier parent interpretation remain available.
   Inspect the revision record. No inference or descendant edit follows.
3. Try **Keep previous snapshot**. Declined updates remain available to reconsider.

### Verify D033

1. Expand **Re-explore**. Adjust effort or a Delve limit and choose
   **Re-explore this branch**. Check added, retained and lost passages, the
   manual decisions and the prior version.
2. While another run is active, edit evidence in a second tab. The result of
   the earlier launch is listed separately in **Compare versions**. The newer
   selection remains current.
3. Start another run and choose **Stop re-exploration**. Check the stopped
   result and any evidence already found. An absent new answer leaves the last
   commentary readable.

### Verify D034

1. With an affected grandchild, unrelated sibling and removed branch, inspect
   the affected list and the reasons for each entry.
2. Check **Also re-explore the affected branches below** and launch. Compare
   each reported outcome to the preview. Each descendant uses its own saved
   inputs and model. Removed and unaffected branches keep their versions.
3. Use the controlled failure test below to verify a failed branch leaves its
   history intact and work continues on the next one.

### Verify D035

1. After a corrected source is indexed, an operator can register the exact
   correspondence using the [edition mapping procedure](#register-a-corrected-edition).
2. Reopen an affected investigation. Choose **Source corrections → Compare
   wording**. Verify the locators, old text and each new span in order. An
   unresolved match offers no adoption. Recheck access with a withdrawn grant
   using the isolated test below.
3. Follow a historical citation. It must show its original wording.

### Verify D036

1. In one branch choose **Adopt correction**. In a sibling choose **Keep
   original**. Check each revision record for the edition and decision.
2. Compare the two branches and their earlier versions. Check **Uses of
   removed evidence** on an answered branch and downstream dependency notices.
   The existing commentary and citations are unchanged. Choose whether to
   revise or repeat retrieval.

Run the isolated scenarios for these twelve stories from the project root.

```bash
.venv/bin/python -m pytest -q tests/test_evidence_review.py
```

### Register a corrected edition

Use the same workspace database as the web service. Index the corrected
edition through the normal source pipeline first. Record a JSON array of
verified mappings. The following example uses illustrative identifiers.

```json
[
  {
    "collection": "book-of-mormon",
    "old_revision": "original-source-revision",
    "old": {"chunk_id": "old-chunk", "start": 0, "end": 40},
    "edition": "Corrected transcription",
    "new_revision": "new-source-revision",
    "replacements": [
      {"chunk_id": "new-chunk-a", "start": 0, "end": 15},
      {"chunk_id": "new-chunk-b", "start": 0, "end": 28}
    ]
  }
]
```

```bash
.venv/bin/python -m scraper.study_ui.corrections edition-mappings.json
```

Use the indexed collection, source revisions and chunk IDs. Offsets are
zero-based with an exclusive end, absolute within conference talks and
relative to the chunk elsewhere. Whole replacement chunks can omit both
offsets. An optional `text_sha256` checks the exact span. Give a precise old
span or digest for graph quotations. Use an empty replacement list to mark
an unresolved public match. For personal sources specify `document_id` on
the old span and every replacement. The workspace checks access to both.
The command registers metadata only. It neither imports documents nor calls
a model. Repeat publication of the same mapping is idempotent.

## Notes, pins, and synthesis

For hands-on practice, open **Help & Tutorials** and choose **Jump to
notes, pins, and synthesis**. The [four notebook lessons](#help-and-guided-walkthroughs)
use a demonstration workspace.

Open a saved question in **History**. Its notebook belongs to that research
session. You can reach the same notebook from each branch. **Private notes**
and **Pinned evidence** follow you between branches. A synthesis has its
own saved versions.

### Verify D037

1. Choose **Add note** on a passage. Select an entity or relationship in
   the saved connections and add another note. Use **Private notes** →
   **Add branch note** to annotate the branch itself.
2. Reopen the session. Expand a note and choose **Edit note**. Save a
   revision. Check the author, target, and both dated versions.
3. Select **Supply this version once** on the older version. Run Delve
   or choose **Revise commentary**. Check the supplied author and version
   in **Evidence review**. A re-exploration uses selected notes only on
   the starting branch. Navigation clears unused choices.
4. Reopen the note. Its checkbox should be clear. A note remains private
   when you use it for commentary. The prompt test below checks the exact
   text sent with and without permission.

### Verify D038

1. Choose **Pin passage** on a saved quotation. Find the same source
   revision and span through a second branch. In **Pinned evidence**,
   check for a single quotation with both dated paths.
2. Exclude the passage in one branch. Move the other to the Recycle Bin.
   The pin should remain with its pruned path marked. Restore the branch
   and check that the quotation appears once.
3. Choose **Unpin** and check that both local evidence selections are
   unchanged. Pin it again for the next check.

### Verify D039

1. Open **Synthesize findings**. Enter a research question, select the
   model and choose a saved version of each branch to combine. Leave one
   branch unselected with a unique pin.
2. Choose **Preview evidence**. Inspect the numbered quotations, source
   revisions and paths. Only the pin should come from the unselected
   branch. A shared quotation gets one number.
3. Clear a pin and preview again. This omits the quotation everywhere
   for that run. **Reset pin choices** restores all pins. A new synthesis
   always starts with all session pins selected.
4. Check any conflicts before confirming. For withdrawn material, omit
   the pin or change the selected evidence. Saved quotations remain
   readable, but new inference requires current source access.

### Verify D040

1. In the preview choose **Generate synthesis**. You can leave the page
   and return to **Saved syntheses** while the request runs.
2. Open a numbered citation. Compare the exact saved quotation with the
   labeled finding. Inspect the selected versions, model, and pin decisions.
   An inconclusive pin can be considered without supporting a finding.
3. Reload the page and reopen the result. Opening or comparing saved
   versions does not request another model answer.

### Verify D041

Expand **Batch record** to follow each batch back to numbered passages
and character ranges. For a split quotation, check each part under **Pin
review**. A failed batch leaves affected pins outstanding. An inconsistent
assessment or failed final combination marks the synthesis incomplete.

Run the controlled small-window test to force a failure between successful
batches without changing the inference service.

```bash
.venv/bin/python -m pytest -q tests/test_synthesis.py -k small_context
```

### Verify D042

1. Change a contributing branch, accept a source correction or unpin a
   contributing passage. Reopen **Saved syntheses** and inspect **Review
   changes**. Check that the previous wording and citations remain intact
   and unrelated syntheses have no new warning.
2. Choose **Prepare successor**. Review the current versions of surviving
   branches, adjust the choices, preview and generate. Choose **Compare
   with predecessor** and check both sets of findings, citations and pins.
   Changes made during a run appear against the inputs frozen at launch.

### Verify D043

Use disposable branches in a test session. Permanent deletion cannot be
undone.

1. Save a synthesis that includes several branches. Pin one quotation
   and leave another unique quotation unpinned.
2. Move their branch to the Recycle Bin. Choose **Delete permanently**.
   Check the full list of descendants, including separately pruned ones.
   Cancel first and verify that restoration is still available.
3. Confirm deletion. Verify the branch and its notes are gone. Its pin
   retains the citation, discovery date and deleted branch ID. Check that
   independent discovery paths remain.
4. Open the old synthesis. Both quotations should still be readable.
   Preview a new synthesis of the surviving branches. Only the pin should
   remain from the deleted work.

Run the isolated tests for D037 through D043, including the twelve-branch
deletion case and the authorization checks, from the repository root.

```bash
.venv/bin/python -m pytest -q tests/test_synthesis.py
PONDER_BROWSER_TESTS=1 .venv/bin/python -m pytest -q tests/test_synthesis_browser.py
```

## Sharing and peer review

In **Help & Tutorials**, choose **Jump to sharing and peer review** to
practice with Mara and Eli’s example study. The lessons use fictional
accounts. They cannot send invitations or change your research.

Open saved work from **History**. The **Sharing and peer review** panel
applies to the whole session, even when you open it from a child branch.
Use a registered PONDER username. Invitations and review requests appear
in **History** inside PONDER. Refresh History to see new arrivals.

### What leaves the session

**Preview selection** shows the recipient’s questions, authors, cited
commentary, supported relationships and saved quotations. Check the wording
for sensitive details before publishing. Each synthesis includes its own
saved evidence, even when you leave out the branch that supplied it.
Clearing a passage under **Choose excerpts** also withholds commentary
paragraphs and relationships that cite it.

Private notes, model run records, search candidates, surrounding text,
graph paths and document permissions stay separate. A reader can retain
saved quotations in a fork. If they need to consult a private document,
its owner can grant access through **My library** separately. A grant
active when they fork lets them start a new investigation from that
quotation. If the grant ends, the saved wording remains.

**Withdraw invitation** closes access to the original share and stops
updates and new submissions through it. Forks, previously submitted
proposals and their discussions remain available to their participants.
Deleting a private branch also leaves independently shared copies intact.
To remove the branch from a reader’s current view, publish a replacement
selection or withdraw the invitation.

### Verify D044

Use two test accounts in separate browser profiles. As the author, open
saved research with two branches, two syntheses and a private note. Choose
**Invite a reader**, enter the other username, select one child without
its parent and one synthesis, and inspect **Preview selection**. Choose
**Publish selection**. As the reader, open **History → Shared research**.
Follow a numbered citation. Verify that the omitted material is absent and
that the author’s private History URL cannot open the session. Edit the
original privately and check that the reader’s view stays fixed.

### Verify D045

Invite a second reader. Save both read-only links. For the first reader,
choose **Update selection** and publish just a revised synthesis. For the
second, choose **Withdraw invitation**. Both old links should stop working.
Only the first reader should have the new link. Verify that separate
document grants are unchanged. To test a removal, move a previously shared
branch to the Recycle Bin and use **Disclose deletion** on an update.
Leaving the box clear simply omits it.

### Verify D046

As a reader, choose **Fork this version**. Expand **Research lineage** in
the new session. Its tree contains the selected work under a new heading.
Revise one branch. Share it with a third account and fork again. Check
both authors and both generations of lineage. Withdraw the original
invitation. Both forks should still open and accept independent edits.

### Verify D047

Before withdrawing an invitation, pin a quotation in the fork. Change
commentary in both sessions and omit the pinned passage from the author’s
update. Omit another branch and explicitly disclose a different deletion.
In the fork choose **Compare shared update**. Look for the shared
baseline, incoming work, local work, competing interpretations, pin warning
and explicit removal. The omitted branch should have no removal decision.
Close the comparison without saving and verify neither session changed.

### Verify D048

Publish an update containing a new branch. Accept the new branch, keep a
local interpretation and decline a deletion. **Keep both as separate
copies** preserves a local version alongside an incoming version. Accepting
a deletion moves the indicated subtree to the Recycle Bin, including local
descendants. Review the affected list first. Pins stay in the notebook.
Choose **Save decisions**, open **Decision history** and compare **Before**
and **After**. Publish the same branch again and verify it is not duplicated.

### Verify D049

In an active fork choose **Propose selected work**. Select two branches
and a synthesis, leave out a third branch and use **Choose excerpts** to
narrow one branch. Review the preview and choose **Submit for review**.
Open **History → Contribution reviews** as the original author and verify
the selection. Changes made later to the fork should stay private.

### Verify D050

As the author, choose **Compare with my research**. Check the proposal
against the shared starting point and your current work. Accept one
branch, decline the other branch and synthesis, then **Save decisions**.
Reopen the review and verify the recorded choices and credit. Reopening
should never apply changes a second time. Inspect your **Decision history**
and verify that the contributor’s fork remains unchanged.

### Verify D051

Use an undecided proposal. Expand **Discuss** under a passage, synthesis
claim, relationship or paragraph. Choose **New comment**, enter feedback,
check **Request revision before acceptance** and choose **Post comment**.
Check the author and date. Acceptance waits for a successor. As the
contributor choose **Reply** and **Send reply**. A different invitee
should have no access to this discussion even with its URL.

### Verify D052

Revise the fork, add evidence and remove the disputed passage. Return to
the latest submission, choose **Prepare revision**, select the updated
work and submit it. As reviewer, choose **Compare submissions**. Use the
earlier submission link and **Show passage** to find the original wording
and discussion. Return to the latest submission to accept the revision.

Run the isolated API, browser and walkthrough checks from the repository
root with Chromium installed.

```bash
.venv/bin/python -m pytest -q tests/test_peer.py
PONDER_BROWSER_TESTS=1 .venv/bin/python -m pytest -q tests/test_peer_browser.py tests/test_tutorial_browser.py
```

## Historical provenance and authority

Choose **Help & Tutorials → Jump to historical provenance and authority** to practice with fictional historical examples. To examine your own evidence, open **History**, choose a saved Ask answer or Delve branch, then expand **Historical provenance and authority**. A completed or partial synthesis has its own panel inside the saved version. You can also follow **Inspect sources in History** from a live Ask result.

| Approach | What happens when you choose **Save assessment** |
| --- | --- |
| Inspect sources | Check the source trail, attribution, exact wording, recorded dates, office evidence and gaps without calling a commentary model. |
| As of a historical date | Enter a year, month or day such as `1843`, `1843-02` or `1843-02-28`. Include evidence available through the end of that period. A later eyewitness account is identified separately. |
| Current guidance | Compare verified claims about the same point. A presidential teaching older than 50 years triggers a scoped search for later guidance when it is the latest on that point. |

The default **Evidence only** option shows the determinations and citations. Choose an available model for a separate generated analysis in either interpretation mode. A model needs at least one eligible statement. A source can be highly relevant while its speaker, date or claimed authority remains unverified. The policy reflects this project's research decisions. Review each inference against the original evidence.

Expand a **Source trail** entry and follow its numbered references. Under **Statements**, open a quotation to inspect the office, presiding body, original record, and evidence of authorization where available. **Leadership registry** lists dated terms, milestones, snapshots and disputes. A byline or later promotion alone cannot establish collective authority. The initial review covers selected statements and dated service records. See [coverage and limitations](../operations/historical-provenance.md).

Each assessment is private and saved independently. Reopen **Saved assessments** to check earlier results, including their original registry version. To reassess, select an approach and save again. A new assessment leaves the answer, branch, pins and search order unchanged. Permanent branch deletion removes that branch's assessments.

### Verify D053

Inspect **Source details** on a newly retrieved Historical Conference Reports passage. Look for the conference month, page range, scan checksum, transcription revision and passage ID. Check the [collection report](../delve/provenance-audit.json) for missing or pending data.

### Verify D054

Look for John Taylor’s mission to Europe in *Journal of Discourses*, volume 1, entry 5. Use **Inspect sources** and expand its source trail. Check the original heading and date candidate. An ambiguous byline should remain unconfirmed.

### Verify D055

Search **Leadership registry** for John Taylor. Open the dated office and follow its official citation. Compare the service interval with the individual milestones. Check the last verification date and the period covered.

### Verify D056

Run the [policy checks](../operations/historical-provenance.md#review-and-publish-a-registry). The conflicting appointment and release examples flag only April for April 1 versus May 1 boundaries. A later release can record a resolution and retain both dates.

### Verify D057

For the Taylor example, inspect the August 22, 1852 report heading. Check the office at delivery and presiding body against the dated sources. Confirm the result treats the report as individual. The succession tests check the interval between presidencies and a gap in the roster.

### Verify D058

Find *The Family: A Proclamation to the World* in General Conference. Under **Current guidance**, open the passage on parents’ duties. Follow the authorization reference. Compare the named reader, the joint issuing bodies and the precise statement covered.

### Verify D059

Choose *Come, Follow Me* and look for the February 19–25, 2024 lesson on the infinite Atonement. With cross-source lookup off, check that a Book of Mormon citation outside scope stays unverified. Include the Book of Mormon in a new search to inspect the verse separately. The unsigned explanation carries institutional endorsement.

### Verify D060

Find the reviewed passage on resurrection in *Alive in Christ*. Inspect the delivery period, office and wording. The policy tests repeat the same teaching in different venues, then add a preceding qualification and a personal anecdote.

### Verify D061

Look up Doctrine and Covenants 107:22–24 and inspect the canonical wording. In the proclamation example, include the Old Testament in scope and follow the quotation to Psalm 127:3. A quotation alone supplies no formal interpretation. The delegation test checks an explicit interpretation and a bare citation side by side.

### Verify D062

With *Teachings of the Prophet Joseph Smith* selected, search for the 1843 letter about the Bridegroom on page 280. When that passage is included, compare **As of a historical date** for `1843-02-27` and `1843`. Only the latter includes the February 28 letter. Compare its original record with the 1940 edition. Neither assessment runs an age check.

### Verify D063

Use the **Researching a historical date** lesson. The example describes an event in 1843 and an eyewitness account recorded in 1883. Check the 40-year interval. The regression fixture adds a same-day journal and explains the weight given to each account.

### Verify D064

The precedence test keeps a historical treatise with greater coverage first. Inspect its two citations in teaching-date order and verify that a later President's conflicting statement affects only the disputed point. The original relevance order remains unchanged.

### Verify D065

Include the passage on peace in *Counsel to the Saints and to the World* from April 1972. Choose **Current guidance**. Review the date, collections and search status. Unverified leads require further review. Repeat with a historical cutoff and check that neither the warning nor the search appears. The automated checks cover the anniversary, following day and timeout.

### Verify D066

Save an evidence-only assessment. Repeat with a model on an eligible passage and follow its citations to the statements. Reopen the first result from **Saved assessments**. Repeat on a completed Delve branch and a saved synthesis. The original work stays intact. The release tests change a registry date and confirm that earlier assessments retain their cited determination.

## Publication and export

From **History**, open a saved session and expand **Publication and export** below the provenance panel. For a practice run, select **Help & Tutorials → Jump to publication and export**. The three lessons simulate selection, illustration and verification without generating files or changing research.

1. Under **Saved research**, choose the original answer, an active branch, a saved synthesis or a provenance assessment. Choose the exact **Version** and select **Add version**. Repeat for additional material. Use **Move up** and **Move down** to set the reading order within sections.
2. Expand **Choose excerpts** to read or withhold individual passages. An unchecked passage also withholds paragraphs that cite it. Check the resulting warnings. A fork can publish only the material it acquired or independently researched.
3. Choose **Publication sections**. The title defaults to the first selected question. The abstract uses the first supported paragraph from each selection. Methodology summarizes the recorded research method. Generated findings, commentary, differing interpretations and open questions appear where those kinds of text exist. Evidence review and model history are optional. Edit prose and references in your own editor after download.
4. To publish your own writing, select **Researcher notes**, check the exact notes and choose a version of each. Supplying a note to a model is a separate choice. Check generated text for personal details or paraphrases before distributing a file.
5. For an illustration, choose **Add graph figure** on a version with supported relationships. Select a directed relationship to check its endpoints. Review the evidence numbers against **Choose excerpts**. Keep exactly the endpoints and all supporting excerpts selected. Use several smaller figures for long labels or more than eight relationships.
6. Select **Preview publication**. Follow the numbered references to inspect the first full Chicago note and later short notes. Check the bibliography, missing metadata, dependencies and retained quotations. Changing a selection clears the preview. If the source or its permissions change during generation, review a new preview.

| Download | Contents |
| --- | --- |
| Word manuscript | Editable DOCX with native footnotes when citation notes are enabled, hierarchical headings, a contents field and selected illustrations. Refresh the contents after editing. |
| PDF | Fixed pages with heading bookmarks, embedded fonts, figures and links from citations to the selected notes. |
| Markdown ZIP | A portable folder with `manuscript.md`, `references.bib`, and both PNG and SVG for each illustration. Only selecting **Evidence audit** adds `audit.json` and its link. |
| BibTeX | The works cited in this publication. Import into a reference manager and complete any missing details there. |
| Figure PNG or SVG | One selected illustration with arrows and evidence numbers. The PNG is 2,400 pixels wide at 300 dpi. The SVG scales. Keep the original citation mapping when using the figure elsewhere. |

The figure itself is static. If later editing in Word changes footnote numbering, check the evidence numbers inside the image against the original mapping. A link to an external source may need an internet connection. Private library storage addresses are omitted.

**Export history** records each successfully generated file under the session owner's account. Select an entry to view its time, format, file checksum, selected versions, sections, credit and style. Expand **Versions and citation mapping**, then open a numbered entry to see the retained text, locator, revision and checksum. A record preserves the selection made at export time, including any explicitly published private notes. It survives branch deletion and source corrections. New downloads require a fresh preview and access check. A revoked grant leaves the saved quotation and citation readable. It grants no access to surrounding text or graph expansion.

### Verify D067

Choose a branch and a synthesis in one session. Move one above the other. Select only one of two note versions and uncheck an excerpt cited by a paragraph. Verify the preview shows the intended note, omits the dependent paragraph and warns about the missing support. Check that a note used only for commentary remains unchecked.

### Verify D068

Choose passages from two pages of the same edition and a passage from a different edition. Inspect **Versions and citation mapping**. Expect three locators and two bibliography entries. Check that missing author, publisher or date details generate warnings where applicable.

### Verify D069

Keep citation notes and bibliography enabled. Put two branches citing the same work in sequence. Check the full note and shortened note. Remove the first version, preview again and verify the remaining note becomes full. Compare a scripture reference with a dated historical address.

### Verify D070

Select two supported arrows connecting three nodes. Preview and download the PNG and SVG. Check that direction, labels and evidence numbers agree and that an unrelated node is absent. Withhold one supporting excerpt and try to preview again.

### Verify D071

Download the Word manuscript. Open the document, insert a footnote before the first source citation and update the entire table of contents. Check that Word renumbers the old first note, includes both heading levels and opens the source link. Compare each figure with the preview.

### Verify D072

Download a multipage PDF from the same preview. Use bookmarks and citation links. Check page breaks, accents, directional arrows and the placement of captions. Verify that the selected research credit and bibliography match the Word file.

### Verify D073

Import the BibTeX file into a reference manager. Verify unique keys, two editions, accented names and special characters. Check that the references belong to the selected works and that private notes and project documentation are absent.

### Verify D074

Download Markdown ZIP twice, with **Evidence audit** off and on. Extract both archives and move the folders. Open the Markdown offline. Follow the local references, image and audit links. Only the second archive should contain the audit.

### Verify D075

Use a test session with a fork and an accepted contribution. Export a synthesis. Save the file and reopen its entry in **Export history**. After correcting a transcription, withdrawing a test grant or permanently deleting a disposable branch, verify the original quotations still open there. A new preview must reflect current access. Never delete real research for this check.

On December 15, 2026, Word 16 opened a generated test manuscript with a figure and five native footnotes. Inserting a note shifted the first citation to number two. Refreshing the contents populated both heading levels. Automated tests also cover a grant revoked during rendering, a failed PDF render, a reviewed contribution, a corrected source and permanent deletion. The browser exercises use temporary accounts. The new walkthroughs still need a manual screen reader check.

## Load sources

The source picker lists central collections once all their passages are
indexed in Qdrant and a complete or partial graph has been published in
Neo4j. **Partial graph** shows how many passages have graph data. Every
passage remains searchable and citable in Ask and Delve, including those
without graph connections. History preserves the coverage at search time.

For a partial extraction, choose **Publish saved graph** in **Imports**.
Once publication finishes, return to **Ask**. Prepared collections such
as Historical Conference Reports appear under **Central sources**. With
elevated access, look for individual uploads by title under **Imported
files**. Retrying missing graph passages is optional.

To check a single book, choose **Clear** for Central sources and Imported
files. Leave any personal or shared documents unchecked, select the book
and keep **Follow connections into other sources** off. Check the passage
links and the source list in History. Changing a title in Imports updates
the picker when you return to Ask. Saved searches retain the titles they
had when you submitted them.

For a new installation, use the [indexing command](qdrant.md)
to populate Qdrant and the [graph import](neo4j.md) to load Neo4j.
Live results display source text, relationship evidence, and links to the
original publications. The live graph inspector is read-only.

Use the workspace’s **Imports** page with an elevated account to drop files and track text
preparation, graph extraction, Qdrant, and Neo4j. The desktop drop folder
feeds the same pipeline. See the [import runbook](../operations/pipelines.md#import-files-from-the-drop-folder).
On the coordinator, use the [worker launcher](../operations/pipelines.md#import-files-from-the-drop-folder)
with the dedicated Docker engine. The web service runs separately.
The historical conference reports resume through this queue.

## Accounts and roles

| Role | Access |
| --- | --- |
| `normal` | Ask, including graph-assisted answers and Connections within Ask, personal History, and My library. |
| `elevated` | All normal features, the Graph inspector, central Imports, and Ask access to the Imported files collection. Personal History and My library remain account-specific. |

### Requesting demo access

Choose **Request demo access** on the sign-in page or open `/register`.
Enter your full name, email address, username, password (15–256 characters),
and a justification of up to 250 characters. A pending request gives no access
to the workspace. Reusing a username or email address leaves the existing
record unchanged. Contact the administrator to check on your request.

### Reviewing demo accounts

Only the designated elevated account can open **Access requests**. The badge
shows the pending count at sign-in. Select **Refresh** to check for new requests.
Email addresses are self-reported. Confirm the applicant’s identity as needed
and communicate your decision directly. PONDER sends no automatic email.

* Under **Pending**, choose **Approve access** to grant normal research access.
  The applicant can then sign in using the password they chose. **Decline**
  deletes the request and allows the person to reapply.
* Under **Approved**, **Pause access** revokes all sessions and preserves saved research.
* Under **Paused**, **Resume access** allows a fresh sign-in.

PONDER keeps the application details with approved and paused accounts until
the account is removed. The reviewer cannot see passwords.

### Local account administration

Manage accounts on the machine hosting the workspace. Run these commands as
the same OS user as the web service. Use the same `LDS_STUDY_AUTH_DB` path if
the service overrides the default `data/study-auth.sqlite3`.

```bash
.venv/bin/python -m scraper.study_ui.auth create reader normal
.venv/bin/python -m scraper.study_ui.auth list
.venv/bin/python -m scraper.study_ui.auth set-password reader
.venv/bin/python -m scraper.study_ui.auth set-role reader elevated
.venv/bin/python -m scraper.study_ui.auth remove reader
```

The first elevated account on a new installation, or the sole elevated account
when upgrading, becomes the reviewer. If the upgrade finds several elevated
accounts, explicitly select one. To assign or transfer review access, substitute
the desired elevated username for `reviewer` below.

```bash
.venv/bin/python -m scraper.study_ui.auth set-reviewer reviewer
```

Sessions last up to 24 hours.
Changing a password or role, or removing an account, revokes its sessions.
Restart Uvicorn after updating the checkout so the API and browser UI use the same version.
For the hosted workspace, keep Uvicorn bound to `127.0.0.1` and use HTTPS at Cloudflare.
Create the first elevated account on the coordinator using the command above.

## Service configuration

| Environment variable | Default |
| --- | --- |
| `LDS_STUDY_OLLAMA_URL` | `http://192.168.68.59:11434` |
| `LDS_STUDY_OLLAMA_FALLBACK_URL` | Cluster fallback order |
| `LDS_STUDY_FASTEMBED_URL` | `http://192.168.68.59:8001` |
| `LDS_STUDY_COMMENTARY_URL` | `http://192.168.68.70:11434` |
| `LDS_STUDY_COMMENTARY_MODEL` | `gemma4:e4b` |
| `LDS_STUDY_ASK_WAIT_SECONDS` | `180` |
| `LDS_STUDY_QDRANT_URL` | `http://127.0.0.1:6333` |
| `LDS_STUDY_QDRANT_COLLECTION` | `lds_passages` |
| `LDS_STUDY_NEO4J_URL` | `http://127.0.0.1:7474` |
| `LDS_STUDY_NEO4J_DATABASE` | `neo4j` |
| `LDS_STUDY_NEO4J_AUTH_FILE` | `data/neo4j/auth.txt` in the repository |
| `LDS_STUDY_AUTH_DB` | `data/study-auth.sqlite3` in the repository |

Dense and sparse query encoding try the primary embedding services
before the fallback pool. Set `LDS_STUDY_OLLAMA_FALLBACK_URL` to override the dense
fallback or to an empty value to use only the primary Ollama endpoint.
To open the sample session with its removal preview without connecting to any
services, start Uvicorn with `LDS_STUDY_MODE=sample`.

## Commentary workers

Install the models offered by Ask on each [LLM worker](../../scripts/cluster_hosts.py) with `ollama pull gemma4:e4b`,
`ollama pull gemma4:12b`, and `ollama pull gemma4:26b`. Ask sizes each
commentary request against the model and worker. The inference pool
is configured for up to 32,768 tokens on all three models.
Small requests start at 16,384 tokens on E4B and 12B and
8,192 on 26B. Unmeasured endpoints retain those smaller ceilings. Graph
ranking has its own budget.

Commentary can use up to 48,000 characters of retrieved text, with a
maximum of 6,000 per excerpt. The planner estimates the size of the
question, evidence, source details and graph connections together. It
reserves space for up to 4,096 output tokens per attempt. On a smaller
worker a large graph can reduce the amount of detail, excerpt length
and ultimately the response allowance. Reading neighboring text in the
workspace does not add that text to the prompt.

The answer can contain up to 16 cited paragraphs of 2,500 characters each.
The model chooses the depth based on the question. If it reaches the token
limit or returns a paragraph that appears to end mid-sentence, Ask tries
one continuation using the same evidence and citation numbers. Complete
paragraphs stay visible. If recovery fails, check the notice and the run
record. To exercise this path in tests, run

```bash
.venv/bin/python -m pytest -q tests/test_study_ui.py tests/test_research_evidence.py -k 'commentary or continuation'
```

To check loaded models, run `ollama ps` on each inference host.
[Ollama model loading](https://docs.ollama.com/faq#how-does-ollama-handle-concurrent-requests)
