# Sri Lankan Legislation Dataset (original instruments + amendments)

This is the legislation component of the FYP *explainable legal precedent retrieval*. It collects
**original** legal instruments and **every amendment as a separate document**, extracts their text
and legal structure, and records the relationships between them (amends, repeals, made under).

Each original PDF is stored unchanged, together with a SHA-256 checksum and its source URL.
Every extracted fact is labelled with how it was obtained:

* `SOURCE_METADATA`: copied from the publisher's listing.
* `MACHINE_EXTRACTED`: read directly from the document text.
* `MACHINE_INFERRED`: derived by a rule.
* `HUMAN_VERIFIED`: checked by a person.

Nothing is marked as legally verified automatically. Legal status is always `UNKNOWN` until a
person verifies it.

Reports:

* Phase 1 (source discovery): [../docs/legislation/phase1_source_discovery_report.md](../docs/legislation/phase1_source_discovery_report.md)
* Phases 2–3 (schema and prototype): [../docs/legislation/phase2_3_schema_and_prototype.md](../docs/legislation/phase2_3_schema_and_prototype.md)

Current continuation status (2026-12-08): 16 instruments and 16 original files are collected.
The Inland Revenue Act 2006 history prototype has 267 provision timelines and 687 amendment
instructions. **138 instructions still fail or are unrecognised**; reconstructed text is not a
verified consolidation. See the continuation audit at the start of the Phases 2–3 report.

## Setup

```bash
cd legislation
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pip install -e .
```

OCR needs **Tesseract 5**, which is a separate program. Its path is set in
`config/extraction.yaml`. English (`eng`) is the only language model needed for now.

## Running

```bash
.venv/Scripts/python -m lklegis all          # every stage, in order
.venv/Scripts/python -m lklegis <stage>      # discover | download | extract | build | parse | relate | history | validate
.venv/Scripts/python -m pytest               # unit tests
```

Every stage can be restarted and is idempotent:

* Verified downloads are never repeated.
* OCR results are cached per page.
* Outputs are rebuilt only when their inputs, configuration or code version change.
* Running the pipeline twice creates no duplicate records.

| Stage | What it does | Main output |
|---|---|---|
| discover | Queries the official sources for the sample in `config/prototype_sample.yaml` | `data/registry/source_records.jsonl` |
| download | Stores originals as write-once, read-only files named by checksum | `data/raw/<source>/`, `data/registry/files/` |
| extract | Uses the PDF text layer where it is good; OCRs only scanned or garbled pages | `data/processed/extracted_text/` |
| build | Extracts metadata, classifies, assigns IDs, locates Ordinances inside bound volumes | `data/processed/document_metadata/` |
| parse | Extracts Parts, Chapters, Sections/Articles, Subsections, Paragraphs and Schedules, with headings from marginal notes | `data/processed/structured_json/*.structure.json` |
| relate | Extracts AMENDS (with affected provisions), REPEALS and MADE_UNDER | `data/relationships/*.json` |
| history | Replays collected amendment instructions and preserves effective-date audit boundaries | `data/history/*.versions.json`, `*.application_log.csv`, `history_summary.json` |
| validate | Runs integrity, metadata, structure and relationship checks; writes inventories and reports | `data/indexes/`, `data/validation/`, `*.document.json` |

## Historical provision lookup

### Simple HTML explorer

From the repository root in PowerShell:

```powershell
.\legislation\.venv\Scripts\python.exe -m lklegis serve
```

Open **http://127.0.0.1:8765** in your browser. Use `--port 8766` if that port is occupied.
Stop the server with Ctrl+C. No new packages or frontend build are needed.

The interface uses the existing JSON datasets and calls the same Python `provision_at` function
as the CLI. It provides:

- A searchable library of all collected instruments, with type filters and source PDF links.
- A provision selector and collected text for Acts, amendments, Articles, Rules and other instruments.
- A case-date lookup, optional `known_on` date, commencement evidence, confidence and review notes.
- Saved historical intervals, source amendment instructions and the instruction application log.
- Extracted `AMENDS`, `REPEALS` and `MADE_UNDER` relationships with their source evidence.
- Retrospective text comparisons and savings/transitional clauses when returned by the engine.

Historical lookup is enabled only for chains in `config/chains.yaml`; currently that is the
Inland Revenue Act No. 10 of 2006. Other instruments remain browsable as collected source text.
The explorer opens the Constitution with an FR-focused article list. Choose “Whole Constitution”
to browse all articles and schedules, or “FR + related articles” for a wider research view.
Selecting Inland Revenue opens section 7 on `2015-06-15`. Try `2018-06-01` to inspect the recorded repeal
and earlier text, or set `known_on` to `2015-06-15` to exclude later-certified amendments.

The server listens only on this computer and exposes read-only routes. It never downloads,
rebuilds or modifies the dataset. Restart it after running pipeline stages to refresh the loaded
data. Open the server address rather than double-clicking the HTML file, because date queries
need the Python engine.

Implementation: `src/lklegis/explorer.py` and `src/lklegis/web/` (plain HTML, CSS and JavaScript).
API checks are in `tests/test_explorer.py`; Constitution safety and source regressions are in
`tests/test_constitution.py`. Run `python -m pytest tests -q` to verify the installed dataset.
The completed Constitution extension passes 99 tests. Desktop/mobile browser checks cover the
FR/related/all filters, amendment-date boundaries, coverage gaps, timelines, relationships and
the retained Inland Revenue view, with no JavaScript exceptions.

### Constitution chain (collected 2026-12-08)

The whole 1978 Constitution is configured alongside Inland Revenue. Five separate, dated
consolidations published by Parliament are starting snapshots, through Amendments 17, 18, 19,
20 and 21. Their amendment cutoffs are **2001-10-03, 2010-09-09, 2015-05-15, 2020-10-29 and
2022-10-31**. The publisher calls these **unofficial editions**; publication/revision years
are not substituted for amendment cutoffs. The existing original-form revised reference is
preserved separately and is not used to fabricate earlier historical versions.

Original Amendment Acts **17–22** were collected from official publishers, including the
[22nd Amendment certified 2026-09-25](https://www.parliament.lk/uploads/acts/gbills/english/6433.pdf).
The catalogue records **1–22**, including Parliament's explicit statement that
[the 12th Amendment was not enacted](https://www.parliament.lk/en/constitution/amendments-upto-the-seventeenth-amendment).
Original PDFs for enacted amendments **1–11 and 13–16 remain missing** after checking Parliament
and Government Printing listings. The latest collected consolidation is through 21; the 22nd
is applied separately. This is snapshot-based historical coverage, not a complete original
amendment reconstruction back to 1978.

The engine selects the latest eligible snapshot at or before the case date (and `known_on`,
if supplied), skips amendments already incorporated, and replays later instructions. Each
result identifies its baseline, source file/page, normalization and confidence. A date before
the first eligible snapshot returns `HISTORICAL_COVERAGE_GAP`, with no invented text. A missing
article extraction returns `PROVISION_EXTRACTION_GAP`; absence alone is not treated as repeal.
`known_on` restricts amendment/cutoff dates; it does not claim the later-printed edition was
physically available on that date.

The 19th Amendment's section 1(3) defers specified changes until conclusion of the following
General Election. That event date is unresolved here: affected Articles 46, 62, 111D, 111E,
122 and 123 return `APPLICABILITY_REVIEW_REQUIRED` when using the 19th-Amendment snapshot.
The returned wording is a review candidate, not an assertion that the conditional change had
commenced. Other savings and transitional conditions remain source clauses for review.
Default certification-date commencement assumptions remain labelled as such.

The consolidated parser separates small-print notes and appended amendment material, retains
all nine schedule boundaries, and keeps editorial markers in source text. Replay removes
editorial footnote markers and bracket wrappers with that normalization disclosed. Damaged
digital rows are compared with OCR from the same PDF page; recovered wording and confidence
are recorded in `editorial_notes`, without altering the raw PDF or original extraction.
Undecoded glyphs, remaining parse gaps and OCR results still need source review.

`data/constitution/manifest.json` contains the source catalogue, collected files, snapshots,
missing originals and temporal cautions. `snapshot_comparison.json` independently compares
replay from each earlier snapshot against the next: mismatches are retained for review,
never used to silently repair law. An `INCORPORATED_IN_SNAPSHOT` application-log entry does
not claim that the underlying instruction was replayed successfully.

Rebuild from `legislation/`:

```powershell
.venv/Scripts/python -m lklegis.constitution discover
.venv/Scripts/python -m lklegis.constitution supplement
.venv/Scripts/python -m lklegis.constitution download
.venv/Scripts/python -m lklegis.constitution build
.venv/Scripts/python -m lklegis relate
.venv/Scripts/python -m lklegis history
.venv/Scripts/python -m lklegis.constitution audit
.venv/Scripts/python -m lklegis validate
.venv/Scripts/python -m lklegis at LK-CONST-1978 12 2009-03-18
.venv/Scripts/python -m lklegis at LK-CONST-1978 137 2026-09-25
.venv/Scripts/python -m lklegis at LK-CONST-1978 46 2015-06-01
```

The ordinary instrument builder preserves these separately managed Constitution instruments.
Re-run the targeted builder when changing the Constitution parser, then refresh history and
validation exports. Restart the explorer after rebuilding.

The user subsequently nominated the [LankaLaw Constitution page](https://lankalaw.net/legislations/constitution-of-sri-lanka/).
`python -m lklegis.constitution lankalaw` collects its direct PDF links using the same immutable
storage and checksum deduplication. On 2026-12-08 all six linked PDFs were downloaded: Amendments
18–21, the consolidation through 21, and the original-form Constitution reference. All six
matched existing files byte-for-byte; their secondary-host provenance was added, with no new
legal instruments or historical coverage inferred. The early amendments on that page are
summaries without separate PDF links. The 12th is expressly listed as not enacted.
Details, checksums and matches are in `data/constitution/lankalaw_collection.json`; the source
page is retained separately. Missing original Acts 1–11 and 13–16 remain missing, so this
collection does not resolve the 1992 date needed for the Janapriya case.

User-pasted descriptions can be imported with `python -m lklegis.constitution import-summary
--input "path/to/Pasted text.txt"`. The supplied 1–17 list was imported as 17 summary records
and 52 change descriptions, with original attachment bytes, SHA-256 and source lines retained
under `data/constitution/user_supplied/`. The latest structured import is
`data/constitution/user_supplied_amendment_summaries.json`. Catalogue entries link to these
summaries and the explorer displays them in an expandable summary panel. The 2nd Amendment
has no description in the supplied text; the 12th is marked not enacted. Existing original
collection flags and dates are preserved, disagreements are reported, and summary descriptions
never enter executable amendment replay or establish unchanged provisions by omission.

### Command-line queries

Run from `legislation/` using the existing virtual environment:

```powershell
.venv/Scripts/python -m lklegis at LK-ACT-2006-10 7 2015-06-15
.venv/Scripts/python -m lklegis at LK-ACT-2006-10 7 2015-06-15 --known-on 2015-06-15
.venv/Scripts/python -m lklegis case LK-ACT-2006-10 7 --event-date 2016-05-01 --filing-date 2018-06-01
.venv/Scripts/python -m lklegis history
.venv/Scripts/python -m lklegis validate
```

`at` reconstructs text for the effective date, including later retrospective amendments.
`--known-on` restricts the instruments to those certified by that separate date. `--sub 1 b`
selects a subsection/paragraph. `case` compares supplied event, filing and decision dates and
flags crossings of a repeal; it does not choose the legally relevant date.

Unresolved commencement produces `COMMENCEMENT_UNKNOWN` for the principal, or pending amendment
entries with low confidence. Exact provision-specific commencement records override general
dates. The existing certification-date fallback applies only to Acts without commencement
records and remains an unverified assumption, including for the principal Act.

Check `confidence_reasons`, `pending_amendments`, `amendments_applied`, and
`transitional_provisions` before using a result. Savings clauses are supplied as review
candidates; the engine does not interpret their conditions. Query statuses such as `IN_FORCE`
describe machine reconstruction and do not replace the instrument's unverified legal status.

Export intervals use inclusive `valid_from`/`valid_to` dates; null `valid_to` means no known end.
Failed instructions retain their date boundary even when the text is unchanged. `complete`
means no gaps among known references and recorded discovery candidates, not proof that every
amendment has been discovered or parsed. Configuration is in `config/chains.yaml` and
`config/history.yaml`.

## Constitution PostgreSQL database

The Constitution collection now has a separate PostgreSQL database. It stores original source
bytes and provenance, amendment catalogue and summaries, snapshots, instructions, historical
article/subarticle versions, commencement conditions and quality audits. The HTML explorer
continues to use its existing JSON/history implementation.

From the FYP workspace root:

```powershell
.\legislation\.venv\Scripts\python.exe legislation/scripts/local_postgres.py start
.\legislation\.venv\Scripts\python.exe -m lklegis.postgres import
.\legislation\.venv\Scripts\python.exe -m lklegis.postgres at 12 2009-03-18 --sub 1
```

For initial setup use `local_postgres.py setup` after installing `requirements-postgres.txt`.
The local database is `constitution_research` at `127.0.0.1:55432`. Connection credentials
are in the Git-ignored `.local/postgresql.json`; do not share that file. Import revisions are
retained, intervals cannot overlap, and dates before the earliest usable snapshot still return
a historical coverage gap. Database `valid_until` dates are **exclusive**, unlike the JSON
export's inclusive `valid_to`.

See [setup, VS Code browsing, schema and limitations](../databases/legislation/README.md)
and [ready-to-run SQL queries](../databases/legislation/constitution_queries.sql).

The supplied Amendments 1–16 also form an early research chain. Use
`constitution.article_research_at('109', DATE '1998-01-01')` or CLI `at 109 1998-01-01 --research`
to inspect provisional reference text, dated summary changes and missing evidence. The reference
PDF is a revised edition mentioning Amendments 1 and 2, and Amendment 2's supplied description
is blank. This research lookup does not establish legal applicability or invent amended wording;
the original `article_at` query retains its stricter coverage gaps.

## Layout

```text
legislation/
  config/            sources.yaml, categories.yaml, extraction.yaml, prototype_sample.yaml
  src/lklegis/
    collectors/      parliament.lk (HTML), documents.gov.lk (Next.js server action), archive.org
    downloaders/     immutable storage, checkpointing
    extractors/      text layer / OCR, metadata, volume segmentation, instrument builder
    classifiers/     rule-based classification from document text
    parsers/         layout analysis (columns, margins, furniture), structure parser
    relationship_extraction/
    history/         amendment replay, date queries, savings clauses, timeline exports
    postgres/        Constitution-only SQL schema, validated import and date-query CLI
    validators/      checks, inventories, reports, combined export
    models.py        Pydantic schemas (the data contract)
    ids.py           identifier rules and citation parsing
  data/
    raw/<source>/                    original files, never modified (not in git)
    registry/                        source records, file records, checkpoints
    processed/extracted_text/        per-page text (+ .txt with page markers for checking)
    processed/document_metadata/     one JSON per legal instrument
    processed/structured_json/       <id>.en.structure.json and combined <id>.en.document.json
    relationships/                   amendment_ / repeal_ / legislation_relationships.json
    history/                         per-principal versions, instruction application logs, summary
    indexes/                         document_inventory.csv, section_inventory.csv
    validation/                      validation_summary.json, manual_review.csv, missing_documents.csv,
                                     duplicate_documents.csv, extraction_reports/
  tests/
```

**Why raw files are organised by source, not by category.** A document's category is a machine
judgement that can change after review. Moving a file when that happens would break the
"originals are immutable" rule. Category views come from `document_inventory.csv` instead.

## Sources used

The main collectors use parliament.lk, documents.gov.lk and archive.org scans of official prints.
The user-requested LankaLaw Constitution-page collection is labelled as secondary provenance.
Some sites are excluded from general bulk discovery:

* lankalaw.net: no general bulk crawl; only the explicitly requested Constitution page and its direct PDFs.
* CommonLII: its robots.txt blocks AI crawlers.
* srilankalaw.lk: its robots.txt disallows PDFs.

See `config/sources.yaml`.
