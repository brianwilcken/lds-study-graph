# Historical provenance and authority

[Story checklist](README.md) · [Design](../design.md#doctrinal-authority-over-time) · [Decisions](../research-ledger.md#delve-design-record)

Use the [approved policy](../historical-provenance.md) and run each corresponding
[regression scenario](../historical-provenance-plan.md). Build and verify the rules
before enabling them in D066. Capture evidence for each determination and keep
uncertainty visible.

## D053 Audit what survives ingestion

**Needs** [D013](sources.md#d013-resolve-the-same-section-from-search-and-graph-hits) · **Decisions** Q22.1

As a corpus maintainer, I want a coverage report so I know where historical attribution is
reliable.

**Acceptance criteria**

- Reproduce the [metadata audit](../research-ledger.md#entry-007) by collection. Trace
  representative passages through corpus, graph, index, retrieval, and display. Separate
  missing data from material awaiting publication.
- Verify IDs, exact offsets, conference month, dates and precision, page, scan checksum, and
  transcription revision where available. Detect a deliberately dropped field at its first
  missing stage.

## D054 Trace the speaker and source of a statement

**Needs** [D053](provenance.md#d053-audit-what-survives-ingestion) · **Decisions** Q22.1–22.2

As a researcher, I want to distinguish the original speaker from someone quoting or editing
the text.

**Acceptance criteria**

- Start with conference bylines and discourse headings. Preserve name variants, original
  spans, event, audience, place, delivery, recording and publication dates, compiler and
  edition separately. Record method, confidence, review state, locator, and revision.
- Review a partial byline, incidental date, joint issue, and reprinted quotation. Flag
  ambiguous identities instead of guessing. Stage and repeat the backfill without duplicating
  identities or breaking links.

## D055 Maintain a cited leadership registry

**Needs** [D053](provenance.md#d053-audit-what-survives-ingestion) · **Decisions** Q22, HP-4.1–HP-4.2

As a maintainer, I want dated leadership records so readers can check who held office at a
given time.

**Acceptance criteria**

- Publish a versioned roster with historical names, overlapping offices, reviewed years, last
  verification, and sources for the First Presidency, Twelve, and other general bodies. Record
  each appointment, membership, and release milestone separately from effective dates and
  registry entry time.
- Prioritize official Church records over third-party accounts while preserving both. Test an
  announcement months before effective service and an early release announcement. Document how
  to review and publish updates.

## D056 Resolve incomplete and conflicting service dates

**Needs** [D055](provenance.md#d055-maintain-a-cited-leadership-registry) · **Decisions** HP-4.3–HP-4.4

As a researcher, I want to see exactly where a disputed date affects an office determination.

**Acceptance criteria**

- Preserve year or month precision and show uncertainty only when possible dates change the
  determination. Keep both official citations for an unresolved conflict, queue human review,
  and record the resolution in a successor roster.
- Compare April 1 and May 1 start dates. Only April is uncertain. Repeat for releases and
  year-only dates. A gap in records yields unknown. Earlier assessments retain the registry
  they used.

## D057 Inspect office and presiding authority at delivery

**Needs** [D054](provenance.md#d054-trace-the-speaker-and-source-of-a-statement), [D056](provenance.md#d056-resolve-incomplete-and-conflicting-service-dates) · **Decisions** Q22.2, HP-1.1

As a researcher, I want to check the speaker’s capacity when a statement was made.

**Acceptance criteria**

- Expose cited determinations and uncertainties in Ask and Delve. Resolve documented
  dissolution and reorganization intervals, when the Twelve preside collectively. Individual
  membership alone cannot authorize a statement. Save the registry version with the analysis.
- Check before, during, and after a transition and with a missing roster. A later promotion
  leaves earlier authority unchanged. A reaffirmation becomes separately dated and linked
  evidence.

## D058 Distinguish collective and delegated statements

**Needs** [D057](provenance.md#d057-inspect-office-and-presiding-authority-at-delivery) · **Decisions** Q22.3, HP-1.2, HP-2.1–HP-2.2

As a researcher, I want to see precisely which teachings an issuing body endorsed.

**Acceptance criteria**

- Record evidence of authorization at the scope of the teaching, across passage boundaries.
  Distinguish an assigned subject, a delegated instruction, and a speaker’s own exposition.
  Keep the actual speaker and represented body separate.
- Verify the policy gives collective statements precedence over individual members on the same
  point, subject to [D060](provenance.md#d060-identify-presidential-teachings-in-context). A
  joint proclamation and matching First Presidency statement carry equal weight. Show the
  joint concurrence.

## D059 Recognize institutional endorsement

**Needs** [D058](provenance.md#d058-distinguish-collective-and-delegated-statements) · **Decisions** HP-2.3–HP-2.6

As a researcher, I want to distinguish an official manual’s explanation from the original
teaching it cites.

**Acceptance criteria**

- Identify institutional endorsement from verified official publication with its edition and
  passage. Leave undocumented authors and approving bodies unknown. Evaluate identifiable
  cited sources separately within selected scope.
- An unsigned lesson has no fixed ecclesiastical rank and does not automatically equal a
  formal First Presidency statement. A cited address outside scope stays unverified. Show the
  passage supporting each attribution.

## D060 Identify presidential teachings in context

**Needs** [D057](provenance.md#d057-inspect-office-and-presiding-authority-at-delivery) · **Decisions** Q22.4–22.7

As a researcher, I want the agreed presidential teaching rule applied to each teaching in its
original setting.

**Acceptance criteria**

- Give official statements and doctrinal teachings by a sitting President ultimate authority
  under the research policy, regardless of counselor involvement, format, venue, or separate
  declaration of intent. Preserve explicit personal qualifications, uncertainty, speculation,
  and recollection in context.
- Compare General Conference, a sponsored devotional, and a commercial book. Check a
  qualification in a preceding passage, a personal anecdote, and a pre-presidency address
  reprinted during the presidency. Keep each determination inspectable.

## D061 Trace scriptural interpretations

**Needs** [D058](provenance.md#d058-distinguish-collective-and-delegated-statements), [D059](provenance.md#d059-recognize-institutional-endorsement), [D060](provenance.md#d060-identify-presidential-teachings-in-context) · **Decisions** Q22

As a researcher, I want to distinguish canonical wording, authoritative interpretation, and
generated analysis.

**Acceptance criteria**

- Link a documented First Presidency interpretation to the specific scripture and wording it
  addresses. Preserve issuing evidence and distinguish quotation, endorsement, and commentary
  in presentation and model inputs.
- Compare a bare citation with an explicit interpretation of one verse. Only the latter
  supports attributing that interpretation, and its effect stays limited to the relevant text.
  Each source opens independently.

## D062 Answer a question as of a historical date

**Needs** [D057](provenance.md#d057-inspect-office-and-presiding-authority-at-delivery) · **Decisions** Q22.11, HP-3.1–HP-3.2

As a historian, I want to examine what was understood at a chosen date without importing
subsequent developments.

**Acceptance criteria**

- Use teachings available then and the applicable historical authority. Recognize
  contemporaneous records reproduced later. Date editorial additions separately and preserve
  the source trail.
- For an 1843 question, include an 1843 record in a 1940 compilation, exclude the compiler’s
  later interpretation and subsequent teachings, and cite both the record and edition. Skip
  all current-doctrine age checks.

## D063 Compare contemporary and retrospective accounts

**Needs** [D062](provenance.md#d062-answer-a-question-as-of-a-historical-date) · **Decisions** HP-3.3–HP-3.4

As a historian, I want later eyewitness testimony available with enough context to judge its
weight.

**Acceptance criteria**

- Identify the witness and distinguish the event from the first recording. Keep the
  retrospective account eligible, label it in evidence and commentary, and show the interval
  with documented precision.
- Compare an 1883 recollection of 1843 with an equally credible same-day journal. Cite both
  and explain why the contemporary record carries more weight on the disputed point. The later
  account remains available even when it stands alone.

## D064 Compare successive teachings on a specific point

**Needs** [D060](provenance.md#d060-identify-presidential-teachings-in-context), [D063](provenance.md#d063-compare-contemporary-and-retrospective-accounts) · **Decisions** Q22.8–22.9, Q22.12

As a researcher, I want present-day interpretation to reflect later clarifications without
burying the most relevant sources.

**Acceptance criteria**

- Rank by relevance and coverage first. For current doctrine use a later President’s
  conflicting teaching over a deceased predecessor’s on the same point even without explicit
  repudiation. Cite both in context, ordered by teaching date.
- A broad historical treatise still ranks first even at a limit of one. A later clarification
  governs only the point it addresses. Reprinting, elapsed time, and silence alone do not
  reverse precedence, weaken, or reaffirm a teaching.

## D065 Check for later guidance within my scope

**Needs** [D019](branching.md#d019-choose-whether-to-seek-counterarguments), [D064](provenance.md#d064-compare-successive-teachings-on-a-specific-point) · **Decisions** Q22.10–22.11

As a researcher, I want to know the limits of a current-doctrine finding based on an older
teaching.

**Acceptance criteria**

- Only when the latest relevant prophetic teaching is over 50 years old, search subsequent
  teachings on that point, allowing changed terminology. Respect collections, permissions, and
  cross-source settings. Use a clarification if found. Otherwise retain the teaching with a
  dated, scoped warning.
- Test the anniversary and next day, an archive-only selection, a later clarification outside
  scope, and a timeout. Distinguish incomplete coverage from no matches. Historical inquiries
  trigger neither search nor warning.

## D066 Enable verified interpretation in Delve

**Needs** [D041](synthesis.md#d041-account-for-pins-beyond-one-model-window), [D042](synthesis.md#d042-review-synthesis-changes), [D061](provenance.md#d061-trace-scriptural-interpretations), [D065](provenance.md#d065-check-for-later-guidance-within-my-scope) · **Decisions** Q22–22.12

As a researcher, I want to audit every authority-based conclusion in an answer or synthesis.

**Acceptance criteria**

- Enable authority-aware evaluation only after the [provenance
  checks](../historical-provenance-plan.md) pass and a dated, reviewed roster and supporting
  records are available. Run the prior policy stories against fixtures before activation.
  Leave relevance-based research available independently.
- Trace a teaching through the original quotation, attributed speaker, dated office,
  authorization, and registry revision. Show uncertainty for missing evidence. Reassess after
  a correction and verify saved versions, source restrictions, and original relevance order
  remain intact.
