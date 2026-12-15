# Historical Provenance and Ecclesiastical Authority implementation plan

[Documentation](../README.md#delve)

**December 14, 2026 · Proposed sequence · [Design](historical-provenance.md)**

The [workspace checks](../guides/workspace.md#verify-d053) cover D053–D066.
For audit results, the current coverage limits and the release procedure, see
[Maintaining historical provenance](../operations/historical-provenance.md).

## 1. Preserve and measure source metadata

Reproduce the [audit](research-ledger.md#entry-007) by collection.
Trace a sample through corpus creation, Neo4j export, Qdrant indexing,
retrieval, and the displayed citation. Preserve conference month, page,
scan checksum, and transcription version for historical reports. Carry
document dates through the graph reader and passage formatter.

**Check** that a source retains its original identifiers, text offsets,
and date precision through a round trip. Report missing fields separately
from sources awaiting publication.

## 2. Recover attribution and dates

Start with conference bylines and *Journal of Discourses* headings. Save
candidate names, titles, and dates with their exact supporting spans.
Review ambiguous matches against the source. Distinguish speakers from
compilers, editors, and people quoted. Backfill by stable ID in a staged
copy and compare existing evidence links before promoting changes.

**Check** a reviewed sample containing an incomplete byline, an incidental
date, a joint statement, and a quotation reprinted years later. Running
the same import twice should leave the same records and links.

## 3. Build the leadership registry

Document officeholders and service intervals from cited records. Record
which bodies and years have been reviewed. Retain corrections and conflicting
dates. Establish an update procedure for leadership changes and publish a
dated roster with each release.

**Regression test for HP-4.1.** Give an official Church record and a
third-party biography different dates for the same appointment. Verify
that the registry uses the official date and shows both dates, their
sources, and the reason for the choice.

**Regression test for HP-4.2.** Record a hypothetical calling extended
March 15, announced March 20, sustained April 5, with ordination and
setting apart on April 9 and service effective August 1. Verify that
each event is independently traceable. A July 31 address falls outside
the new term and an August 1 address falls within it. Repeat with a
release announced before its effective date.

**Regression test for HP-4.3.** Use a term known to begin in 1852 with
documented service throughout 1853. Verify that the registry displays
only the start year. A statement in 1851 predates this term, a June 1852
statement shows uncertain capacity, and a statement in 1853 falls within
the term. Repeat with an end date known only to the year.

**Regression test for HP-4.4.** Give two official records effective start
dates of April 1 and May 1 for the same appointment. Both confirm continued
service after May 1. Verify that researchers can inspect both dates and
citations and that the conflict is flagged for human review. A March 31
statement predates the term. Statements from April 1 through April 30 show
the office as uncertain. A May 1 statement falls within the term. Repeat
with conflicting release dates.

**Check** the roster before and after a transition, an overlapping calling,
and a month with an unresolved change of office. A gap in coverage should
produce an unknown result.

**Regression test for HP-1.1.** Use a documented dissolution and
reorganization. Check statements before, during, and after the interval.
The registry should return the First Presidency, the Twelve collectively,
and the reorganized First Presidency, respectively. An individual Apostle’s
address during the interval should retain its individual attribution unless
there is evidence he represented the quorum. Repeat with a missing roster
and no documented transition. The result should be unknown.

## 4. Connect statements to the registry

Resolve offices for the statement date. Expose the supporting records and
uncertainties in Ask and Delve. Preserve source permissions and save the
registry revision alongside each analysis. Test that a later correction
can be compared with the earlier result.

**Regression test for Question 22.2.** Record an address by a General
Authority Seventy. Add a later term as President of the Church and verify
that the original address retains its original authority. Add an explicit
reaffirmation during the presidency and verify that both statements remain
individually citable with their respective offices and dates.

**Regression test for Question 22.3.** Use the same interpretation in an
Apostle’s individual address, a jointly signed First Presidency statement,
and a joint proclamation by the First Presidency and Quorum of the Twelve.
Verify that each collective statement carries more doctrinal weight than
the individual address.

**Regression test for HP-1.2.** In the same example, verify that the First
Presidency statement and joint proclamation carry equal doctrinal weight.
Show both bodies’ concurrence on the joint proclamation. Verify that the
earlier statement retains its own date and original attribution.

**Regression test for HP-2.1.** Use an address in which an Apostle gives
personal remarks, explicitly conveys a First Presidency instruction, then
adds his own example. Verify that all three passages identify the Apostle
as speaker. Only the instruction carries First Presidency authority. Its
attribution links to the declaration even across a passage boundary.

**Regression test for HP-2.2.** An Apostle states that the First Presidency
asked him to speak about eternal marriage. Verify that Delve records the
assignment and attributes his exposition to him individually. Add evidence
of endorsement for one teaching and verify that its scope stays limited
to that teaching.

**Regression test for HP-2.4.** Use an unsigned doctrinal passage from a
manual verified as an official Church publication. Check that Delve records
institutional endorsement with the edition and passage as evidence. The
author and approving body remain unknown unless separately documented.

**Regression test for HP-2.5.** Compare that manual’s unsigned explanation
with a formal First Presidency statement. Verify that the manual retains
its institutional endorsement without automatically receiving the same
doctrinal authority as the statement.

**Regression test for HP-2.3 and HP-2.6.** Use an unsigned lesson that cites a
scripture and a dated presidential address. Verify that the lesson carries
institutional endorsement without a fixed rank. Its citations should lead
to separate assessments of the original sources. Repeat with the address
outside the selected scope and verify that its text remains unverified.

**Regression test for Question 22.4.** Use an official statement by the
sitting President of the Church. Vary the record of counselor participation
across three cases — confirmed, absent, and unknown. Verify that all three
receive the highest doctrinal authority, even when the collective authority
rule is applied.

**Regression test for Question 22.5.** Use a single presidential General
Conference address containing doctrinal instruction, a personal recollection,
and a second teaching explicitly framed as speculation. Verify that only the
first teaching receives the presumption of official status. Repeat with the
qualifying words in the preceding passage and verify that they remain visible.

**Regression test for Question 22.6.** Compare the same doctrinal instruction
at General Conference and at an officially sponsored BYU devotional where
the President speaks in his official capacity. Verify equal treatment,
including any explicit qualifications.

**Regression test for Question 22.7.** Give the same doctrinal teaching
in a conference address and a commercially published book authored during
the presidency. Omit any declaration of official intent from the book.
Verify that both receive ultimate authority and that a personal recollection
in the same chapter remains distinct. Include a reprint of a pre-presidency
address and verify that republication alone leaves its authority unchanged.

**Regression test for Question 22.8.** Give two successive Presidents
conflicting teachings on the same point without an explicit repudiation.
Reprint the earlier teaching after the later one. For a current doctrine
question, verify that the later President’s teaching governs and that
the answer cites both statements and explains the difference.

**Regression test for Question 22.9.** In a controlled example, let several
successors address unrelated subjects over a century. Verify that the
original teaching retains its authority and that Delve records no
reaffirmations from those successors.

**Regression test for Question 22.10.** For current doctrine, compare the 50th anniversary of
a teaching with the following day. Only the latter triggers a targeted
search. Verify that it runs before any age warning. Test three outcomes.
If a recent clarification uses different terminology, incorporate it.
If no later guidance is found, retain the teaching and show the dated
warning with search scope. If the search times out, report incomplete coverage.

**Regression test for Question 22.11.** Select only the Journal of Discourses
and disable cross-source exploration. Put a relevant modern clarification
in an accessible but unselected collection. Verify that a question about
current doctrine keeps all evidence lookups within the selected archive
and excludes the modern passage from commentary. Ask what was taught in
1857 and verify that no current doctrine check or age warning appears.

**Regression test for Question 22.12.** Use a historical treatise that
addresses most of a multipart question and a modern presidential excerpt
that clarifies one point. Verify that the treatise ranks first, including
when only one result is displayed. With both available for synthesis,
verify that the clarification governs only the point it addresses.

**Regression test for HP-3.1.** In a test collection, include a teaching
available in 1857 and a clarification first given in 1918. Ask what the
Church understood in 1857. Verify that the answer uses the authority and
teachings available in 1857 and draws no conclusions from the later
clarification. Repeat with a current doctrine question and verify that
the clarification is considered.

**Regression test for HP-3.2.** Use a teaching delivered and recorded
in 1843, reproduced in a 1940 compilation alongside a compiler’s note.
For a question about 1843, include the teaching and exclude the note
from the evidence for that period. Verify that the citation still identifies
the 1940 edition and traces the transcription to the earlier record.

**Regression test for HP-3.3.** Use a sermon delivered in 1843 with only
an eyewitness recollection first recorded in 1883. Verify that a search
about 1843 can surface the account. The evidence view and commentary
should identify the witness, label the account retrospective, and show
both years and the 40-year interval. The citation opens the 1883 account.

**Regression test for HP-3.4.** Add a second eyewitness’s journal entry
written the evening of the 1843 sermon. Give the witnesses comparable
credibility and make their accounts disagree on one teaching. Verify
that both accounts remain visible and cited. The commentary should
identify the disagreement and explain why the same-day record carries
greater weight on that point.

**Before enabling authority-aware evaluation**, verify that a reader can
trace each attribution, date, and office to its evidence. Test individual
remarks and collective statements separately. Verify that resolving a
disputed date updates new assessments while saved analyses retain the
registry version they used.
