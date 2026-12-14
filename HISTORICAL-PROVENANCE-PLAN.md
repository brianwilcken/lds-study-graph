# Historical Provenance and Ecclesiastical Authority implementation plan

**December 13, 2026 · Proposed sequence · [Design](HISTORICAL-PROVENANCE.md)**

## 1. Preserve and measure source metadata

Reproduce the [audit](DELVE-RESEARCH-LEDGER.md#entry-007) by collection.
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

**Check** the roster before and after a transition, an overlapping calling,
and a month with an unresolved change of office. A gap in coverage should
produce an unknown result.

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
the individual address. Leave the comparison between the two collective
statements unspecified.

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

**Before enabling authority-aware evaluation**, verify that a reader can
trace each attribution, date, and office to its evidence. Test individual
remarks and collective statements separately. Agree on the outstanding
[policy decisions](HISTORICAL-PROVENANCE.md#decisions-still-needed) before
using these facts to change the weight of evidence.
