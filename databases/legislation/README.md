# Constitution PostgreSQL database

The portable backup is `databases/legislation/constitution_research.dump`. This folder also contains the [SQL query examples](constitution_queries.sql). The existing [versioned migrations and importer](../../legislation/src/lklegis/postgres) ship with the legislation package. See the [database directory guide](../README.md) to refresh or restore an archive.

This database imports the existing Constitution collection and history engine outputs. It does not collect new legislation or connect to the HTML explorer. Inland Revenue legislation and case datasets are excluded.

## Local connection and VS Code

The workspace setup uses PostgreSQL 18.7, downloaded from EDB with its published SHA-256 checked. It listens only on `127.0.0.1`, port **55432**. No Windows service is installed.

| Setting | Value |
|---|---|
| Host | `127.0.0.1` |
| Port | `55432` |
| Database | `constitution_research` |
| User | `constitution_admin` |
| Password | Read `password` in `legislation/.local/postgresql.json` locally |
| Schema | `constitution` |

In your PostgreSQL extension in VS Code, add a connection with those settings, expand the database's `constitution` schema, and browse Tables or Views. Start with `amendments`, `article_versions`, and `fr_article_versions`. Open `databases/legislation/constitution_queries.sql` to run the date lookups. Keep the local credential file private; `.local/` is excluded from Git and the setup restricts its credential file to the Windows user.

Run these commands from the FYP workspace root:

```powershell
# Start the local server after a restart; it is not a Windows service.
.\legislation\.venv\Scripts\python.exe legislation/scripts/local_postgres.py start

# Validate without writing to PostgreSQL.
.\legislation\.venv\Scripts\python.exe -m lklegis.postgres validate

# Install the schema if necessary and import atomically.
.\legislation\.venv\Scripts\python.exe -m lklegis.postgres import
.\legislation\.venv\Scripts\python.exe -m lklegis.postgres status

# Retrieve Article 12(1) by incident date.
.\legislation\.venv\Scripts\python.exe -m lklegis.postgres at 12 2009-03-18 --sub 1

# Stop only this workspace's server when finished.
.\legislation\.venv\Scripts\python.exe legislation/scripts/local_postgres.py stop
```

For a fresh machine, install `legislation/requirements.txt` and `legislation/requirements-postgres.txt` into its virtual environment, install this package in editable mode, then run `legislation/scripts/local_postgres.py setup`. An existing server can instead be selected with `LKLEGIS_DATABASE_URL`; do not commit a connection URL containing a password. The schema uses the `btree_gist` extension for non-overlapping date ranges.

## Stored data

| Tables | Purpose |
|---|---|
| `dataset_revision`, `active_dataset` | Immutable import revisions, fingerprints, coverage date and active selection |
| `asset`, `source_file`, `source_record`, `file_provenance` | Original PDF/pasted-text bytes, SHA-256, source URLs, authority and retrieval evidence |
| `instrument`, `instrument_file`, `instrument_date` | Constitution, original Amendment Acts and consolidated editions; certification and commencement remain separate |
| `amendment_catalog` | All 22 catalogue numbers, including number 12 marked NOT_ENACTED and missing original documents |
| `summary_source`, `amendment_summary` | The 17 supplied summaries, never eligible for amendment replay |
| `snapshot` | Five Parliament-published starting snapshots, with their actual amendment cutoffs and publisher's unofficial-edition labels |
| `source_document`, `source_provision` | Printed structure, article/schedule hierarchy, source wording, pages, extraction methods and parse flags |
| `relationship`, `amendment_instruction` | AMENDS/CONSOLIDATES relationships and 219 instructions with wording, enactment/effective dates and date-rule evidence |
| `transitional_provision`, `temporal_caution` | Extracted savings/transitional clauses and unresolved commencement conditions |
| `application_audit`, `snapshot_comparison` | Replay outcomes, incorporated instructions, and 1,047 snapshot comparisons requiring their original quality interpretation |
| `provision`, `provision_version`, `subprovision_version` | 275 article/schedule keys, 1,652 legal-date intervals, and parsed subarticle paths |
| `artifact` | Complete Constitution collection reports, manifest and other JSON evidence |

Twelve document instruments are imported: the principal reference document, original Amendments 17–22, and five consolidated editions through Amendments 17–21. The principal reference file is a revised edition, not a verified original 1978 print. Earlier catalogue entries and descriptions are not fabricated Amendment Acts. The original PDFs and pasted text are also stored in PostgreSQL, so a database backup retains those source bytes.

## How date selection works

```sql
SELECT constitution.article_at('12', DATE '2009-03-18', ARRAY['1']);
```

The function selects the active dataset revision and the article interval containing the **incident date**. Dates are stored as `[valid_from, valid_until)`: the lower date is included and the upper date is excluded. The existing JSON export's inclusive `valid_to` is converted by adding one day, preserving boundary dates. PostgreSQL rejects overlapping intervals for the same article and revision.

The text was reconstructed by the existing engine using the eligible consolidated snapshot and subsequent amendment instructions. Amendments already incorporated in a snapshot are not applied twice. The SQL function selects that materialized result; it does not reimplement amendment replay. A parsed subarticle path such as `ARRAY['1','a']` selects Article 14(1)(a) using the existing text parser's output. The complete article remains available if paragraph parsing is incomplete.

Results include status, text, confidence, source snapshot/file/page, applied and pending amendment evidence, commencement evidence, temporal cautions, dataset revision and coverage-check date. Transitional references in the result can be resolved to full text in `transitional_provision`. All imported interpretations remain `MACHINE_INFERRED` / `PENDING`; neither SQL storage nor a snapshot makes them legally verified.

Before `2001-10-03`, reconstructed article text returns `HISTORICAL_COVERAGE_GAP`. For example, Article 12(1) on `1992-07-27` cannot be supplied from the collected snapshots. Dates before the Constitution's recorded commencement return `NOT_YET_IN_FORCE`. Missing extraction remains distinct from repeal. Some 19th Amendment commencement conditions remain unresolved and return `APPLICABILITY_REVIEW_REQUIRED`. Dates after the recorded source-coverage check carry `coverage_current=false` and LOW confidence.

An open-ended interval means no later change is known **in this dataset**, not that the wording is guaranteed indefinitely. The system selects text for the date supplied; it does not decide whether incident, filing, or judgment date legally governs a particular issue.

## Early chain from the supplied summaries (migration 2)

The supplied Amendments 1–16 now form a separate research chronology alongside the existing
snapshot history. All 16 catalogue entries are retained; Amendment 12 is not enacted and
never enters the dated enactment sequence. The chain stores 46 change descriptions and 75
article/schedule references, including expanded ranges such as Articles 154A–154T.
References are conservative mentions and can include cross-references rather than targets.

```sql
SELECT * FROM constitution.early_amendment_chain
ORDER BY amendment_number, change_ordinal;
SELECT * FROM constitution.early_chain_periods ORDER BY assumed_from;

SELECT result->>'text' AS reference_wording,
       result->>'status' AS status,
       result->'summary_changes_mentioning_article' AS reported_changes,
       result->'unresolved_scope' AS missing_evidence,
       result->'assumptions' AS assumptions
FROM (SELECT constitution.article_research_at('109', DATE '1998-01-01') AS result) q;
```

For early dates, `article_research_at` uses the collected principal reference text and the
supplied summary chronology. A reference article with no change mentioned by that date can
return `PROVISIONAL_REFERENCE_TEXT`. This is **not a finding that it was legally unchanged**:
`applicability_established` is false, confidence is LOW, and no legal validity interval is
asserted. Where an article is mentioned in a dated change, migration 4 preserves the entire
existing `reference_text` at the beginning of `text`, then appends a clearly labelled
**Amendment summaries** section. Each note includes the amendment number, certification date,
and supplied description. Status and representation are `REFERENCE_TEXT_WITH_SUMMARIES`.
The article wording is not rewritten or replaced, and repeated queries do not accumulate notes.

If no reference wording exists (for example Article 157A), `text` contains only the supplied
description, with status `SUMMARY_TEXT_ONLY` and `text_representation=AMENDMENT_SUMMARY`.
Both forms retain `exact_article_wording=false` and `applicability_established=false`.
`text_sources` identifies the summary sources. For combined results, `source_reference.reference`
identifies the PDF and `source_reference.summary_sources` identifies the appended summaries.
The original reference wording and its source remain available separately in
`reference_text` / `reference_source`, and `summary_text` holds only the descriptions.

For example, Article 33 on `1985-01-01` returns its reference wording followed by the supplied
8th Amendment description. This is reference text with annotations, not a consolidated legal
version with amended words applied.

The display prefers descriptions whose first named article/range or schedule is the requested
provision. Other mentions remain in `summary_changes_mentioning_article`. If no such subject
match exists, related descriptions are returned with `text_scope=RELATED_SUMMARY_MENTIONS`.
Multiple descriptions retain chronological order; they are not merged into invented legal text.
Summary text is article-level: requesting a subparagraph does not establish that subparagraph's
wording, and `summary_note` says so explicitly. The strict `article_at` function is unchanged.

For example, `constitution.article_research_at('157A', DATE '1985-01-01')` now returns the
supplied insertion description from Amendment 6, labelled `SUMMARY_TEXT_ONLY`. It does not
substitute the summaries about Articles 101 or 161 that merely mention Article 157A.

Two source limitations apply throughout this early chain. Amendment 2's supplied description
is blank, so its scope is unknown. The reference PDF is a revised edition whose opening page
mentions Amendments 1 and 2; its precise incorporation cutoff is not established. Its parsed
wording also has extraction flags. It cannot establish a pristine 1978 baseline. Certification
dates order the research chronology, but do not establish commencement, retrospective effects,
or transitional exceptions. The intervals in `early_chain_periods` are labelled assumptions;
Amendments 15 and 16 share one certification boundary and both remain in the chain.

The original `article_at` function retains its historical coverage gaps. Use
`article_research_at` explicitly to inspect the early evidence and provisional reference
wording. For dates covered by snapshots, it returns the existing snapshot result. Older
database revisions remain available and do not receive early evidence retroactively.
The CLI equivalent is:

```powershell
.\legislation\.venv\Scripts\python.exe -m lklegis.postgres at 109 1998-01-01 --research
```

The reference layout was corrected in parser version `0.3.1`: margin headings are separated
using the PDF's font spans and column coordinates before merging body lines. The principal
reference now has 171 recognised articles and six schedules. Thirteen missed boundaries were
recovered, including the undotted Article 31. Quoted terms no longer suppress constitutional
article boundaries. Article 52 and Article 109 now exclude the adjacent margin headings.

One real source anomaly remains: PDF page 41 prints **117** between Articles 126 and 128.
That passage is retained in `source_document.structure.editorial_notes` with reason
`UNRESOLVED_ARTICLE_LABEL`, printed label 117 and expected label 127. It is not silently
renumbered, not attached to Article 126, and not supplied as an established Article 127
reference. The remaining document warning reports this anomaly. `parse_warnings_scope`
clarifies that such warnings concern the source document rather than necessarily the queried
article. Earlier database revisions and exported result files retain their old contents;
rerun a query without an explicit old revision to retrieve corrected data.

The new tables are `early_amendment_event`, `early_summary_change`, `early_change_reference`,
`early_base_provision`, and `early_base_subprovision`. The original summaries, PDFs and
materialized legal-date versions are preserved.

## Revisions, verification and backups

Each import hashes its source inputs and processing code. Identical re-imports are no-ops. Changed input creates a new revision and atomically activates it after all rows and foreign keys succeed. Failed imports roll back completely. Earlier revisions remain queryable with the fourth `article_at` argument; re-importing an old revision does not reactivate it. Import time records when this database stored the result, separately from legal effective dates.

This is legal-date versioning plus recorded dataset revisions. The SQL API does **not** implement the Python engine's separate legal `known_on` cutoff; do not interpret an import timestamp as an enactment/publication date. The first migration is checksum-checked; future schema changes require a new migration rather than silently rewriting an existing database.

Use PostgreSQL `pg_dump` with custom format to back up `constitution_research`; retain `.local/postgresql.json` separately if you need to reconnect with the same local role. Copying a running cluster directory is not a substitute for a database backup.

Integration checks can run against this local database, with all test mutations rolled back:

```powershell
$env:LKLEGIS_TEST_POSTGRES = '1'
.\legislation\.venv\Scripts\python.exe -m pytest legislation/tests/test_postgres.py -q
Remove-Item Env:LKLEGIS_TEST_POSTGRES
```

The tests compare SQL selections with the existing engine at every exported interval start and end, check amendment/subarticle boundaries, ensure historical gaps and deferred conditions remain visible, verify source hashes and SQL constraints, and test idempotency, retained revisions and atomic rollback.

Technical references: [PostgreSQL range types and exclusion constraints](https://www.postgresql.org/docs/current/rangetypes.html), [Psycopg installation](https://www.psycopg.org/psycopg3/docs/basic/install.html), [official Windows distribution page](https://www.postgresql.org/download/windows/).
