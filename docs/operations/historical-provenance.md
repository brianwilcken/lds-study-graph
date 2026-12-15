# Maintaining historical provenance

[Workspace guide](../guides/workspace.md#historical-provenance-and-authority) · [Research policy](../delve/historical-provenance.md) · [Regression scenarios](../delve/historical-provenance-plan.md)

## Coverage on December 15, 2026

The [collection report](../delve/provenance-audit.json) records 21 collection groups. It compares the two publication routes independently. The report checks a representative passage per group through the retrieval and display fields. Its graph counts cover 505,281 evidence spans. All had links and matching offsets. The conference check compares each span with the actual talk body. A missing document count is separate from an index point awaiting publication. A document that exists in the graph may still have unfinished extraction work.

| Source | What the audit found |
| --- | --- |
| General Conference | 4,305 talks with months and URLs, 373 missing authors, 4,305 missing session labels, 59,760 exact evidence spans. Conference month has month precision. |
| Journal of Discourses | 1,452 discourse openings, 1,427 speakers, 1,183 openings containing a date and 1,131 possible delivery dates. Incidental dates require review. |
| Historical Conference Reports | 147 source documents, 21,232 page-linked passages. Restored conference, scan and transcription fields to the graph and index. |
| Teachings of the Prophet Joseph Smith and Mormon Doctrine | The index first lost edition information and the former also lost its compiler. Restored fields on 3,731 active points, including section splits. |

Repeat checks reported zero outstanding patches. The metadata repairs preserved embeddings, source revisions and IDs. The sample comparison found no further lost fields. Saved research retains the fields captured when the researcher acquired it. Reopen the original source or run a new search for later metadata.

## Audit and stage

From the repository root with the same database settings as the web service, run these commands.

```sh
.venv/bin/python -m scraper.provenance_audit > /tmp/coverage.json
.venv/bin/python -m scraper.provenance_audit --reports
.venv/bin/python -m scraper.provenance_audit --editions
```

The first command writes a candidate file under `data/provenance` keyed by the printed digest. Review the report, the extracted spans and their original coordinates. Only conference bylines and discourse headings are eligible for this candidate file. A full name match can suggest an identity. Ambiguous bylines, inferred dates and quotations remain separate from verified assertions. Preserve existing candidates when reviewing a changed heading or revision. The promotion check rejects missing keys or replaced spans.

Use the next commands only for reviewed changes. The two patch commands acquire the existing pipeline locks. They reject conflicting values, changed identities or mismatched text. Repeat their dry runs to check for missing points. Promotion rechecks the digest and switches the active file atomically. To roll back candidates, restore the previous digest in `data/provenance/active` with an atomic rename. Keep the matching JSON file.

```sh
.venv/bin/python -m scraper.provenance_audit --reports --apply
.venv/bin/python -m scraper.provenance_audit --editions --apply
.venv/bin/python -m scraper.provenance_audit --promote "$(jq -r .candidate_version /tmp/coverage.json)"
```

## Review and publish a registry

The [first release](../../scraper/study_ui/provenance/registry.json) contains 59 people, 73 dated service or presiding intervals, nine roster snapshots and 13 reviewed statement spans. The review used automated comparisons and cited records. It has no independent scholarly sign-off. Service coverage ends in October 2026 and varies by office. A chart is a dated observation. Never extrapolate membership beyond the cited period. The [First Presidency timeline](https://history.churchofjesuschrist.org/chd/organization/first-presidency-1832?lang=eng) and the [October 2026 chart](https://assets.churchofjesuschrist.org/4z/1n/4z1n4itmbtql12gpwun03z5n8164i8elopv4sk25/2026_11_november_liahona_magazine.pdf#page=66) are starting points. Each record links its own supporting sources.

1. Preserve the previous release in version control. Increment `version`, set `entered`, `verified`, `reviewer` and describe the actual coverage. Add stable person IDs, original name variants, and source keys with titles, HTTPS locators and official status. Resolve duplicate names manually.
2. Record each office separately. Use `begin` and `end` arrays of dated source references. Service includes the start and excludes the release boundary. Supply `through` for every reviewed interval. An undated gap yields unknown. Use a term without a person for a documented presiding interval. Keep announcements, sustainings, ordinations, settings apart and releases as separate milestones. A milestone by itself cannot establish the effective interval.
3. Enter dates at their documented precision, using YYYY, YYYY-MM or YYYY-MM-DD. Preserve contradictory dates. Official evidence takes priority. Unresolved official conflicts appear under **Leadership registry** and in the verification output. Investigate both citations before adding a successor term's `resolutions.begin` or `resolutions.end` with a supported `date` and a `reason`. Keep the original references.
4. Record one assertion per reviewed span. Check the collection, active chunk ID, revision, original start and exclusive end character offsets and SHA-256 of that exact UTF-8 substring. Preserve the original locator, method, review state, event, reader, actual speaker, audience and place when documented. For reprints, distinguish delivery or event `date`, first `recorded` date, `publication`, compiler and edition. Supply an `original` link when available. The [1843 letter](https://www.josephsmithpapers.org/paper-summary/letter-to-editor-28-february-1843/1) and the [1940 edition](https://archive.org/details/teachingsofproph00smit/page/280/mode/1up) illustrate the distinction.
5. Use a common `point` only for the same proposition and stable `stance` values for distinct readings. Add search synonyms in `aliases`. Represent a personal qualification with its own statement and a `qualification` link. Record an assignment separately. Collective attribution needs both `represented` and a linked `authorization` or issuance record whose `bodies` and `covers` support that exact claim. Distinguish `quotes`, `cites`, `reaffirms` and `interprets` links. For an eyewitness account, preserve witness, event identity, first recording, and evidence for any comparable credibility assessment.
6. Run the release checks below against the deployed corpus. Review the pending disputes and test the workspace guide. Deploy the versioned files and receipt together. Restart the web service after code changes once active work is idle. Reopen a saved assessment and create another on the same research revision to compare the two.

```sh
.venv/bin/python -m scraper.study_ui.provenance.verify
```

The command checks the registry, validates all published spans against the index and runs the policy tests. Only a successful run replaces `verified.json`. Changes to the registry, policy, evidence lookup, API, verification code, source metadata, model integration or local regression file invalidate the receipt. Rerun verification after republishing corpus sections. Revert code, registry and receipt together if rolling back. Relevance searches remain independent.

## Scope and retention

Assessments are private to the session owner. They store the research revision, dated registry identity and digest, relevant office records with citations, statements, evidence gaps, search scope, comparison rules and optional model output. Earlier assessments remain readable after a registry change. Permanent deletion of a branch removes its assessments. A saved synthesis retains its independent version.

Supporting lookups use selected public collections, plus permitted graph collections when cross-source expansion was selected. A synthesis uses the union of its chosen branches' public scopes. Legacy syntheses fall back to the represented public collections. Private uploads and imports supply no new authority records. The targeted check uses point identifiers and synonyms, inspects up to 24 hybrid matches and displays up to five unverified leads. A timeout or unresolved matches leave coverage incomplete. An unverified lead cannot change precedence or enter generated analysis.
