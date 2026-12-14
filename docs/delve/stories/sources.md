# Private libraries and source context

[Story checklist](README.md) · [Design](../design.md#private-research-libraries) · [Decisions](../research-ledger.md#delve-design-record)

## D006 Keep personal imports separate

**Needs** [D002](history.md#d002-reopen-the-exact-evidence-and-graph) · **Decisions** Q29

As a researcher, I want a personal library so I can study a manuscript without publishing it
to everyone.

**Acceptance criteria**

- Upload a supported file or import a public URL, see its processing status, open it, and maintain its title. Keep
  ownership through the import queue and distinguish personal documents from legacy centrally
  administered imports.
- Use one import controller for central and personal documents. Apply the same HTML
  review, OCR, audio transcription, passage preparation, worker reservations, and retry
  behavior. Keep private originals, checkpoints, and prepared passages owner-specific.
- Upload identical files under two accounts. Each account sees only its own entry. Direct file
  and status requests enforce ownership. Private content stays out of central search, graph
  publication, and shared caches until access filtering is in place.

## D007 Search my documents alongside central sources

**Needs** [D006](sources.md#d006-keep-personal-imports-separate) · **Decisions** Q29

As a researcher, I want my authorized documents included in Ask so I can cite them alongside
published works.

**Acceptance criteria**

- Make completed personal imports selectable. Filter both dense and sparse queries by
  permitted documents before ranking. Recheck access when opening results. Save authorized
  excerpts with their acquisition records.
- With two owners and a central collection, each search returns central sources and the
  selected owner’s documents only. Verify counts, titles, snippets, prompt inputs, and direct
  requests. Preserve the existing role restrictions on central imports.

## D008 Follow graph connections without exposing private material

**Needs** [D007](sources.md#d007-search-my-documents-alongside-central-sources) · **Decisions** Q29

As a researcher, I want to follow connections across my sources without revealing another
library.

**Acceptance criteria**

- Apply access to the publication and reading of graph evidence, including shared entities,
  edges, labels, counts, expansions, and the graph inspector. Keep source selection distinct
  from permission to cross collections.
- Connect a public entity to two private manuscripts. With cross-source exploration enabled,
  each account sees only its authorized paths. Turning it off also removes paths outside the
  selected collection. Repeat with a warmed cache.

## D009 Grant and withdraw document access

**Needs** [D008](sources.md#d008-follow-graph-connections-without-exposing-private-material) · **Decisions** Q29.1–29.3

As a document owner, I want to lend a specific document to a named researcher and be able to
withdraw access.

**Acceptance criteria**

- Grant read-only access to A and B, leaving C private. The recipient can open, search,
  traverse, and cite A and B without modifying them or inheriting library administration.
  Record grant and acquisition times.
- Revoke A while B remains available. Block new lookups, neighbors, and expansion from A,
  including pending results and cached links. Keep previously authorized saved excerpts,
  locators, and analysis readable. Session invitations are independent.

## D010 Delete a private manuscript while retaining citations

**Needs** [D009](sources.md#d009-grant-and-withdraw-document-access) · **Decisions** Q29.4

As a document owner, I want to remove my source permanently while preserving the research
already based on it.

**Acceptance criteria**

- Only the owner can confirm permanent deletion. Remove the original from storage and
  retrieval, including queued republication, indexes, and graph evidence. Keep unrelated
  documents and independent owners’ copies intact.
- Two researchers who cited the document can still open their own saved spans indefinitely.
  Show **Original source no longer available** with the original locator. Neither can fetch
  new text or reconstruct the source from discarded candidates.

## D011 Identify sections and passage order at import

**Needs** [D006](sources.md#d006-keep-personal-imports-separate) · **Decisions** Q23–23.1

As a researcher, I want passages tied to the correct chapter, section, or speech so a local
search has a meaningful boundary.

**Acceptance criteria**

- Preserve document revision, reading order, heading path and occurrence, original titles,
  locators, and boundary evidence before chunking. Use one representation for central and
  personal sources. Split at reliable boundaries.
- Two chapters titled “Faith” have distinct identities. Alma 32 and a speech in a collected
  volume each have their own boundary. Page breaks alone do not start a new section. Keep
  unresolved spans in order.

## D012 Recover unclear structure automatically

**Needs** [D011](sources.md#d011-identify-sections-and-passage-order-at-import) · **Decisions** Q23.2–23.3

As a researcher, I want a poorly scanned source to finish importing without hand-marking its
chapters.

**Acceptance criteria**

- For unresolved spans, attempt model-assisted recovery before embedding and extraction.
  Validate proposed references and ordering, preserve original wording, and label inferred
  headings separately. Reuse the saved analysis for that revision.
- Test a scanned speech, invented offsets, and an unavailable model. Accept only reliable
  boundaries. Ingestion completes for the rest with unknown boundaries. Reopening a source
  never reruns the analysis.

## D013 Resolve the same section from search and graph hits

**Needs** [D008](sources.md#d008-follow-graph-connections-without-exposing-private-material), [D012](sources.md#d012-recover-unclear-structure-automatically) · **Decisions** Q23–23.3, Q27

As a researcher, I want a graph excerpt and a search match to open the same place in the same
edition.

**Acceptance criteria**

- Publish section and revision IDs, order, and locators through Qdrant and Neo4j. Resolve
  graph spans back to the source. Backfill existing collections in resumable batches with a
  dry run showing affected records.
- Repeat the backfill. Unchanged text retains its IDs and vectors. A passage split between
  chapters gains separate targets while existing citations still resolve to the original text.
  Check both read paths.

## D014 Read an excerpt in context

**Needs** [D009](sources.md#d009-grant-and-withdraw-document-access), [D013](sources.md#d013-resolve-the-same-section-from-search-and-graph-hits) · **Decisions** Q10–14, Q23.3, Q29.2

As a researcher, I want to inspect neighboring passages before deciding where to investigate.

**Acceptance criteria**

- Highlight the selected span and load configurable context on either side in reading order.
  Stop at document ends, known section boundaries, or a change of revision. Distinguish the
  quotation from surrounding text.
- In an unstructured ten-passage source with three neighbors on each side, selecting passage 2
  shows 1–5. A revoked reader sees only the previously saved quotation. Repeat from a graph
  result.
