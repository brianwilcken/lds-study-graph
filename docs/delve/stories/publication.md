# Publication and export

[Story checklist](README.md) · [Design](../design.md#publication-and-export) · [Decisions](../research-ledger.md#delve-design-record)

## D067 Preview the material I want to publish

**Needs** [D037](synthesis.md#d037-attach-private-research-notes), [D042](synthesis.md#d042-review-synthesis-changes) · **Decisions** Q20, Q31–32

As a researcher, I want to select the versions and sections of my publication before
downloading it.

**Acceptance criteria**

- Choose a session and exact branch or synthesis versions. Offer title and question, abstract,
  methodology, findings, commentary, interpretations, open questions, notes, quotations,
  citations, figures, bibliography, evidence audit, and model history individually as
  available.
- Preview in order, distinguishing quotations, named researcher contributions, and generated
  analysis. Flag dependencies on excluded or inaccessible material. No private note is
  published by model-use consent alone. Editing stays in the external manuscript workflow.

## D068 Build a bibliography from selected citations

**Needs** [D067](publication.md#d067-preview-the-material-i-want-to-publish) · **Decisions** Q33–34

As a researcher, I want references drawn only from the material I selected so I can verify
them before export.

**Acceptance criteria**

- Store work and edition metadata separately from style. Keep verse, page, paragraph, volume,
  or time locators for each citation alongside speaker, dates, edition, publisher, URL and
  access date where applicable.
- Two pages in one edition share a record. Distinct editions remain distinct. Flag incomplete
  references in preview and export available details for external correction. A saved citation
  after source deletion still resolves to its retained text.

## D069 Preview Chicago notes

**Needs** [D068](publication.md#d068-build-a-bibliography-from-selected-citations) · **Decisions** Q33

As a researcher, I want citations formatted for the selected publication so I can avoid
renumbering or rewriting notes by hand.

**Acceptance criteria**

- Default to Chicago Notes and Bibliography. Compute first full and subsequent shortened notes
  in selection order. Alphabetize the bibliography and link each note to its original locator.
- Cite two pages of one edition across branches. Omit the first branch and verify that the
  remaining note becomes full. Check scripture, a historical address, and a partial reference.

## D070 Prepare a graph figure

**Needs** [D023](branching.md#d023-navigate-the-combined-research-graph), [D067](publication.md#d067-preview-the-material-i-want-to-publish) · **Decisions** Q35

As a researcher, I want to select part of the graph so my figure illustrates only the argument
I am making.

**Acceptance criteria**

- Select nodes and directed relationships from the permitted material. Preview their labels,
  direction, and supporting references. Export a standalone high-resolution PNG and scalable
  SVG from the same selection.
- Select three nodes and two relationships. Inspect both files for legibility and absence of
  other labels, metadata, or hidden source content. Evidence references resolve to the
  permitted selection.

## D071 Download a Word manuscript

**Needs** [D069](publication.md#d069-preview-chicago-notes), [D070](publication.md#d070-prepare-a-graph-figure) · **Decisions** Q20, Q31–35

As a researcher, I want a Word document with working footnotes so I can continue writing in my
editor.

**Acceptance criteria**

- Create a DOCX from the preview with hierarchical headings, table of contents, native
  numbered footnotes, bibliography, source links, embedded figures and distinct treatment of
  quotes, analysis and notes. Record selected versions and citation mapping.
- Check the document package and open it in Word. Insert a footnote before the first citation
  and refresh the contents. Numbers adjust, headings appear, and selected figures and
  references match the preview. Inspect omitted material in document parts as well as visible
  text.

## D072 Distribute a PDF

**Needs** [D071](publication.md#d071-download-a-word-manuscript) · **Decisions** Q32, Q35

As a researcher, I want a fixed publication I can share with readers who will not edit it.

**Acceptance criteria**

- Render the selected preview as PDF with citations, heading structure, figures, and
  identifiable authorship. Keep the same permissions, reference mapping, and optional sections
  as the Word export.
- Open a multipage example. Check for clipped figures, misplaced notes, missing characters,
  and leaked excluded content. A failed render leaves the saved research untouched.

## D073 Exchange references with a citation manager

**Needs** [D071](publication.md#d071-download-a-word-manuscript) · **Decisions** Q32–34

As a researcher, I want a standalone BibTeX file so I can maintain my publication bibliography
externally.

**Acceptance criteria**

- Generate unique keys for works cited in the chosen selection, preserving editions and
  available details. Use the researcher’s sources independently of the project’s own research
  bibliography.
- Parse the file with a BibTeX reader. Check duplicate citations, accented names, special
  characters, missing fields, and two editions. Omitted works and private research metadata do
  not appear.

## D074 Take my research offline

**Needs** [D070](publication.md#d070-prepare-a-graph-figure), [D073](publication.md#d073-exchange-references-with-a-citation-manager) · **Decisions** Q20, Q32, Q40

As a researcher, I want a portable Markdown archive so I can move it or track changes outside
Delve.

**Acceptance criteria**

- Package selected Markdown, PNG and SVG copies of every chosen figure, and the export’s
  BibTeX file. Add linked audit JSON only on explicit selection. Use relative paths for all
  included files.
- Extract and move the folder, then open offline with no Delve session. Verify all internal
  links with the audit on and off. Inspect every archive entry for withheld passages,
  unselected graph data, and private notes.

## D075 Verify a publication after the research changes

**Needs** [D043](synthesis.md#d043-permanently-delete-a-pruned-subtree), [D046](collaboration.md#d046-fork-a-shared-version), [D052](collaboration.md#d052-resubmit-with-additional-evidence), [D066](provenance.md#d066-enable-verified-interpretation-in-delve), [D072](publication.md#d072-distribute-a-pdf), [D074](publication.md#d074-take-my-research-offline) · **Decisions** Q20, Q26–30.4, Q32–35, Q40

As a publishing researcher, I want to verify the sources behind a completed publication after
branches, permissions, and editions change.

**Acceptance criteria**

- Reopen the export record with format, time, selected versions, sections, style, and citation
  mapping. Follow its retained citations. A new export checks present access while preserving
  historical quotations the researcher remains entitled to use.
- Exercise the John Taylor investigation from the [worked
  example](../design.md#a-research-session-in-practice) through a fork, reviewed contribution,
  synthesis, and export. Correct a transcription, revoke a grant, and delete a branch. Verify
  the original findings and locators remain traceable and every format respects the same
  selection.
