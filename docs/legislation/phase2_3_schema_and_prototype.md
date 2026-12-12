# Phases 2–3: Dataset design and end-to-end prototype

## Continuation audit — 2026-12-08

### PostgreSQL continuation — Constitution only

The Constitution dataset is now imported into a local PostgreSQL database, independently of
the HTML explorer. The schema preserves source bytes and evidence, separate certification
and effective dates, amendment instructions, snapshot cutoffs, historical article versions,
parsed subarticles, transitional conditions and quality audits. Imports are atomic and
retain prior dataset revisions. SQL range constraints prevent overlapping article intervals.
See [Constitution PostgreSQL setup and schema](../../databases/legislation/README.md) for connection
details, incident-date queries and coverage limitations. Earlier design proposals below
should be read alongside this implemented extension.

### Constitution extension — whole Constitution with an FR-focused view

The user approved the whole Constitution and clearly labelled official-publisher consolidated
snapshots as historical starting points. The existing Inland Revenue chain is retained.
The dataset now contains 26 instruments, including separate original Amendments 17–22 and
five Parliament-published consolidations through Amendments 17–21. Parliament labels the
consolidations “unofficial editions”. The amendment catalogue lists 1–22, with 12 explicitly
not enacted; originals 1–11 and 13–16 remain unavailable. Earlier plans below to collect
“all 22 amendment Acts” should not be read as evidence that 22 Acts were enacted.

Constitution histories begin with the snapshot cutoff of 2001-10-03. Earlier case dates return
a coverage gap rather than extrapolating later wording backwards. Included amendments are
not applied twice; the 22nd Amendment is replayed after the 2022-10-31 snapshot. Both Article
137's wording change and Article 107(5)'s substitution have explicit application logs.
The 19th Amendment's election-dependent commencement is surfaced for affected provisions;
snapshot text alone is not used to resolve that condition. Raw PDFs, source pages, checksums,
editorial notes and OCR-recovery evidence are retained.

The local explorer defaults to FR Articles 10–17 (including 14A) and Article 126, with switches
for related articles and the whole Constitution. It shows the amendment catalogue, snapshot
cutoffs, missing originals, date-specific baseline and `CONSOLIDATES` relationships.
Snapshot comparison reports retain differences between mechanical replay and the next edition
as review candidates. This does not claim that all original instructions or all historical
constitutional states have been reconstructed correctly. See `legislation/README.md` for
commands, scope and limitations; `data/constitution/manifest.json` for collection evidence.

Validation: 99 tests passed; the final provision-list adjustment passed the 32 Constitution
and explorer tests. All 26 stored-file integrity checks passed. Browser checks covered desktop
and mobile layouts, all three article filters, amendment-date changes, gaps, relationships and
Inland Revenue without JavaScript exceptions. The Constitution export contains 275 provision
timelines and 219 extracted instructions: 217 incorporated into the latest snapshot, one later
exact wording substitution and one later paragraph substitution. Snapshot replay comparisons
still contain review differences; these are not counted as successful amendment applications.

The original report below is retained as the eight-document prototype snapshot. Its statements
that intermediate Inland Revenue amendments have not been collected and that history is not
implemented are now superseded by this audit. The prior agent had already expanded collection
and implemented a history prototype, but its documentation, validation exports and tests had
not caught up.

### Existing work found

The independent case-law pipeline remains in `pipeline/`, with cases in `dataset/` and
`LankaLawCases/`. The legislation package already supplied collection, immutable PDF storage,
OCR/text extraction, instrument metadata, structure parsing, relationship extraction,
validation, and a historical replay engine with `at` and `case` CLI commands.

There were 16 instruments and 16 files, rather than the eight in the previous validation report.
The configured history chain is Inland Revenue Act No. 10 of 2006, with eight collected amending
Acts (2007, 2008, 2009, 2011–2015) and the 2017 replacement/repealing Act. Other collected examples
include the Constitution reference edition, its 21st Amendment, an Ordinance, a Regulation and
Rules. Only this one chain is configured for history export. Existing relationships comprise
12 `AMENDS`, two `REPEALS`, and two `MADE_UNDER` records, with 729 affected-provision instructions
across the dataset.

### Work completed in this continuation

- Added 32 synthetic history regression tests; the full suite now passes **67 tests**.
- Corrected principal and amendment commencement handling: explicit unresolved or conflicting
  records no longer fall through to certification. Exact provision-specific date records and
  relationship-level effective dates/dependencies are honoured. The certification fallback is
  restricted to Acts and lowers confidence for the principal as well as amendments.
- Corrected `known_on` handling for principals, retrospective commencement, pending amendments,
  and missing enactment dates. Grouped Act-wide changes now respect each instruction's date;
  occurrence counts stay attached to the correct instruction after matching-order changes.
- Prevented whole-section replacement with missing wording from deleting text. Compound word
  substitutions roll back if any required match fails.
- Preserved incomplete-chain confidence and amendment evidence after repeal. Missing sections
  and sub-provisions have explicit result statuses. Case comparison detects repeal even where
  the last text is identical, and rejects requests with no case date.
- Included principal savings clauses and related amendment/repeal transition candidates even
  when an instrument did not edit the requested section. Their conditions remain uninterpreted.
- Preserved failed/no-text-change amendment boundaries in exported timelines. Open-ended
  intervals no longer expire on the execution machine's current date. Unknown commencement
  exports carry null dates rather than an invented interval.
- Extended the completeness check to flag discovered but uncollected candidates and collected
  amending instruments with no extracted instructions. Its scope is now explicit.
- Rebuilt derived history, inventories, validation reports and combined document exports from
  existing inputs. All **16 original-file integrity checks pass**. No new collection was run.

### Current measured state

| Measure | Result |
|---|---|
| Instruments / original files | 16 / 16 |
| Pages in stored files | 1,072; 83 OCR pages |
| Inland Revenue history instructions | 687 |
| Failed or unrecognised instructions | 138, unchanged; fixes do not turn failures into guessed text |
| Provision timelines, including schedules and inserted sections | 267 |
| Provisions with distinct text versions | 164 |
| Non-repeal audit intervals | 815: 652 MEDIUM, 163 LOW confidence |
| Saved transitional/savings candidates | 27 |
| General validation review items | 159 (separate from history application failures) |
| Export/query consistency check | All 1,082 saved interval starts matched live query text, including repeal rows |

The larger interval count reflects retained audit boundaries, not additional legal amendments.
The principal's unverified default commencement assumption now prevents HIGH confidence across
this chain. Confidence measures reconstruction quality; it is not legal verification.

A case lookup for section 7 with event date `2016-05-01` and filing date `2018-06-01` returns
`IN_FORCE` and `REPEALED` respectively and includes a savings alert. This validates the program's
date comparison against its stored inputs, not the applicability of a particular law to a case.

### Incomplete work and next priorities

1. Resolve the 138 history failures against the original PDFs using
   `legislation/data/history/LK-ACT-2006-10.application_log.csv`. Several source structures also
   have numbering gaps: the 2007 Act jumps from 38 to 41 and the 2011 Act from 14 to 16. A known
   document chain is not proof of complete instruction extraction.
2. Verify commencement evidence, especially the existing certification-date assumption. Gazette
   commencement Orders are not automatically collected or linked. Exact provision-date records
   are supported, but extraction of arbitrary ranges, exceptions and conditional commencement
   is incomplete.
3. Model fact-dependent savings and transitional applicability. Current output surfaces source
   clauses for review; it does not decide which version governs pending proceedings, assessment
   periods or other case facts. Enactment-order replay is a prototype policy, not a resolution of
   all conflicting or retrospective amendment dependencies.
4. Expand coverage beyond the single configured chain, after source validation. The Constitution
   base is still a revised-edition reference, and its full amendment chain is missing. General
   Ordinance and subsidiary-legislation history is not established by this Act-focused prototype.
5. Complete human accuracy evaluation and case-citation/date integration, then retrieval chunks,
   database/graph exports and broader collection. These remain future work, not delivered features.

Commands and query semantics are documented in [the legislation README](../../legislation/README.md).
The existing raw PDFs, source records, extracted text and relationship inputs were preserved.

---

Date: 2026-12-07. Scope: English versions only (user decision). Code: [legislation/](../../legislation/).

---

## 1. Decisions taken (with reasons)

| Decision | Reason |
|---|---|
| The project lives in `legislation/`, separate from the case-law pipeline | This was your choice. It also keeps the two datasets independent. They will be linked later through Act citations in judgments. |
| English only | This was your choice. The schema keeps a `language` field so that Sinhala and Tamil can be added without redesign. |
| Official sources only: parliament.lk, documents.gov.lk, archive.org scans of official prints | lankalaw.net's terms forbid bulk copying, CommonLII's robots.txt blocks AI crawlers, and LawNet is down (Phase 1). |
| Subsidiary legislation is limited to instruments linked to collected Acts or Acts cited in case law | The full set of 39,591 Extraordinary Gazettes is mostly non-legislative. A targeted set fits an FYP. |
| Raw PDFs are stored **by source**, not by category | A category is a machine judgement that can change. Moving a file would break immutability. Category views come from the inventory. |
| Files are **content-addressed** (`F-` + first 16 hex characters of SHA-256) | The same bytes found at two URLs become one file with two provenance entries. Different bytes are never merged or overwritten. |
| Rule-based extraction (regular expressions + layout geometry), not ML | Every result can be explained and traced back to the exact text. This suits an *explainable* retrieval project and avoids invented output. |
| Tesseract 5 for OCR | It was already installed and gives good English results (mean confidence 88). It also has official Sinhala and Tamil models for later. PaddleOCR's Sinhala support is uncertain. |

---

## 2. Data model (Pydantic schemas: `src/lklegis/models.py`)

The model has three levels. This follows the work / expression / manifestation idea used in
legal informatics, such as Akoma Ntoso.

```
Instrument (the law)            LK-ACT-2006-10                       processed/document_metadata/<id>.json
 └─ LanguageVersion (ENGLISH)
     └─ FileRef  -> SourceFile  F-ec7d8b731da63f00 (+ page range if inside a bound volume)
                    └─ Provenance[]  (institution, page URL, document URL, retrieved_at, HTTP status)
StructuredDocument              <id>.en.structure.json   (Parts > Chapters > Sections > Subsections > Paragraphs > Subparagraphs, Schedules)
Relationship                    relationships/*.json     (AMENDS with AffectedProvision[], REPEALS, MADE_UNDER)
```

### Controlled values

| Field | Values |
|---|---|
| `instrument_type` | `CONSTITUTION`, `PRINCIPAL_ACT`, `AMENDMENT_ACT`, `ORDINANCE`, `LAW`, `REGULATION`, `RULE`, `ORDER`, `OTHER` |
| `subtype` | `AMENDING`, `CONSTITUTIONAL_AMENDMENT`, `REPEALING` |
| `representation` | `ORIGINAL`, `CONSOLIDATED`, `REVISED_EDITION`, `CONTAINER_VOLUME`, `BILL` |
| `text_layer` | `DIGITAL`, `SCANNED`, `MIXED`, `GARBLED` |
| `provenance_level` | `SOURCE_METADATA`, `MACHINE_EXTRACTED`, `MACHINE_INFERRED`, `HUMAN_VERIFIED` |
| `verification_status` | `PENDING`, `AUTO_CHECKED`, `VERIFIED`, `REJECTED` |
| `legal status` | `IN_FORCE`, `REPEALED`, `PARTIALLY_REPEALED`, `EXPIRED`, `NOT_YET_IN_FORCE`, `UNKNOWN`, `REQUIRES_VERIFICATION`. It is always `UNKNOWN` until a person verifies it. |
| `date_type` | `CERTIFICATION`, `ENACTMENT`, `PUBLICATION`, `COMMENCEMENT`, `PROVISION_COMMENCEMENT`. Each date carries `raw_text`, `depends_on` and `evidence` (file and page). |
| `operation` | `INSERTION`, `SUBSTITUTION`, `DELETION`, `REPEAL`, `ADDITION`, `MODIFICATION`, `OTHER` |

### Identifiers

Identifiers are built only from numbers printed in the document. If a number is unknown, the
function returns `None` rather than inventing one.

| Type | Pattern | Example |
|---|---|---|
| Act (principal or amending) | `LK-ACT-<year>-<no>` | `LK-ACT-2015-09` |
| Constitution / amendment | `LK-CONST-1978` / `LK-CONST-1978-AMD-<n>` | `LK-CONST-1978-AMD-21` |
| Ordinance | `LK-ORD-<year>-<no>` | `LK-ORD-1871-10` |
| Regulation / Rule / Order | `LK-REG-<year>-G<gazette no>-<sub>` | `LK-REG-2024-G2371-13` |
| Unresolved | `LK-UNRESOLVED-<file_id>` (flagged) | none in this sample |

Subsidiary instruments rarely carry an official number, so the Gazette number serves as their
official publication reference.

### Example: one extracted amendment instruction

This is real output from `amendment_relationships.json`:

```json
{ "relationship_type": "AMENDS", "source_id": "LK-ACT-2015-09", "target_id": "LK-ACT-2006-10",
  "target_citation": "Inland Revenue Act, No. 10 of 2006", "target_in_dataset": true,
  "effective_date": "2015-04-01",
  "notes": ["commencement clause has exceptions - individual provisions may take effect on other dates: 'shall be deemed for all purposes to have come into operation on April 1, 2015 unless stated otherwise'"],
  "provenance_level": "MACHINE_INFERRED", "verification_status": "PENDING",
  "affected_provisions": [{
     "section": "7", "paragraph": "b", "subparagraph": "lxxii", "operation": "SUBSTITUTION",
     "original_wording": "Act, No. 12 of 1986; and", "new_wording": "Act, No. 12 of 1986;",
     "instruction_text": "(2) by the substitution in sub-paragraph (lxxii) of that\nparagraph for the words and figures “Act, No. 12 of\n1986; and”, of the words and figures “Act, No. 12 of\n1986;”;",
     "source_section": "2", "source_page": 2, "target_provision_found": true }] }
```

The document-level export (`<id>.en.document.json`) follows the shape you asked for: `source`,
`dates`, `legal_status`, `file_metadata`, `relationships{amends, amended_by, repeals, …}` and
`structure`.

---

## 3. Prototype: what was built and run

The pipeline is `discover → download → extract → build → parse → relate → validate`, run with
`python -m lklegis all`. All stages are restartable. Running the whole pipeline twice gave
identical counts and no new downloads, and the second run took about 17 seconds. There are 35
unit tests, all passing.

### The sample (8 documents, all located live at their official source)

| ID | Type (auto) | Source | Text | Sections parsed | Notes |
|---|---|---|---|---|---|
| LK-CONST-1978 | CONSTITUTION | parliament.lk | text layer (2 pages OCR) | 166 of 172 Articles | **The file is a 1980 Revised Edition reprint, not the original print** (see §4) |
| LK-CONST-1978-AMD-21 | AMENDMENT_ACT / constitutional | parliament.lk | digital | 32 of 32 | Quoted new Chapter VIIA kept inside s.2, not mistaken for structure |
| LK-ACT-2006-10 | PRINCIPAL_ACT | documents.gov.lk | digital, 331 pages | **218 of 218**, 5 Schedules | 12-page table of contents correctly skipped |
| LK-ACT-2015-09 | AMENDMENT_ACT | documents.gov.lk | digital | **41 of 41** | 63 affected provisions extracted |
| LK-ACT-1980-62 | AMENDMENT_ACT | documents.gov.lk | **scanned → OCR** | 2 of 2 | Publisher back cover excluded |
| LK-ORD-1871-10 | ORDINANCE | archive.org (1871 volume) | **scanned → OCR** | 3 (OCR read "3." as "8.", flagged) | Located automatically on p. 9 of a 78-page volume |
| LK-REG-2024-G2371-13 | REGULATION (amending) | documents.gov.lk | digital + legacy Sinhala font | 1 unnumbered | Made under Judicature Act No. 2 of 1978 |
| LK-RULE-2024-G2400-40 | RULE (amending) | documents.gov.lk | digital + legacy Sinhala font | 2 | Made under Tax Appeals Commission Act No. 23 of 2011 |

The "Sections parsed" counts are checked against the numbering found in the documents.

### Relationships found (13, all `MACHINE_INFERRED` / `PENDING`)

- **21st Amendment → Constitution:** 35 affected provisions (32 substitutions, 3 insertions).
- **2015 Act → 2006 Act:** 63 affected provisions. 32 are substitutions, 14 additions and 8
  insertions; 3 are recognised only as general modifications (MODIFICATION), 3 are repeals and
  3 are unrecognised (OTHER, flagged).
- **Earlier amending Acts of the 2006 Act:** found from the 2015 Act's phrase "as last amended by
  Act No. X" (Acts of 2007, 2011, 2012, 2013 and 2014). They are labelled as inferred from a
  statement in another Act.
- **Ordinance 10 of 1871 REPEALS Ordinance 2 of 1842.** The savings clause ("save and except as to
  any offence committed before…") is kept.
- **Regulation 2371/13:** MADE_UNDER the Judicature Act 1978, and AMENDS the regulations in
  Gazette 2360/22 (2023).
- **Rules 2400/40:** MADE_UNDER the Tax Appeals Commission Act 2011, and AMENDS the rules in
  Gazette 1760/04 (2012), inserting into Rule 12.
- **1980 Act:** repeals s.44 of "the Monetary Law Act". The text gives no number or year, so the
  target is left **unresolved**, not guessed.

### Quality figures (`data/validation/validation_summary.json`)

| Measure | Result |
|---|---|
| File integrity (checksum, opens, page count) | 8/8 pass |
| Pages | 574 total, of which 83 were OCR'd. Mean OCR confidence 88.3; 4 pages flagged as low. |
| Born-digital pages sent to OCR unnecessarily | 0 |
| Metadata completeness | Title 8/8, year 7/8, long title 7/8, certification/publication date 6/8, commencement 3/8. Nothing was filled in where the document has no value. |
| Classification | 8/8 match the expected type; none below the review threshold |
| Affected provisions whose section exists in the parsed target | 96 found, 22 not found (see §4) |
| Manual-review items generated | 50 (`data/validation/manual_review.csv`) |

---

## 4. Findings and known limitations (honest list)

1. **The "1978 Constitution without amendments" PDF on parliament.lk is not an original print.**
   - It has "[Cap. 1]" Revised Legislative Enactments page headers.
   - It has editorial footnotes, for example "Repealed by Law No. 19 of 1977 and Acts Nos. 2 of 1978…".
   - Its text layer was produced by OCR, with errors such as "Ads" for "Acts".
   - It is therefore labelled `REVISED_EDITION`, flagged, and listed in `missing_documents.csv` as
     **MANUAL_ACQUISITION**. The original Gazette publication of 1978 is needed.
   - Six Article numbers are missing from its text layer, and each gap is flagged.
2. **Amended provisions missing from the original text.** 22 provisions targeted by amendments do
   not exist in the parsed target. Examples are Article 41A, which the 21st Amendment amends, and
   s.16A of the 2006 Act. These were **inserted by intermediate amendments** (17th–20th
   Amendments; Acts of 2007–2014) that are not yet in the dataset. Historical versions can be
   reconstructed only after the full amendment chain is collected. This is why no reconstructions
   are produced yet.
3. **OCR can misread section numbers.** In the 1871 Ordinance, "3." was read as "8.". The parser
   keeps the printed value and flags the gap. It does not "correct" it.
4. **Legacy Sinhala fonts.** Text in FM-family fonts on Gazette pages is tagged and excluded from
   English text. One Gazette encodes closing quotes as "ZZ" in such a font. That regulation's
   instruction is therefore left as `OTHER` and flagged.
5. **Marginal-note headings.** All sections of the born-digital Acts got headings except 4 of 218
   in the 2006 Act. On the two-column Constitution reprint, some notes are fused into body lines
   by the publisher's OCR (59 Articles have no heading).
6. **Ordinance boundaries inside volumes.** These are found automatically from "No. N.—1871" +
   "An Ordinance…" and are always flagged for human confirmation.
7. **Commencement.** Effective dates are taken only from commencement provisions, never from the
   certification date. Exceptions such as "unless stated otherwise" are carried with the date.
   Commencement Orders published separately in the Gazette are recorded as dependencies but not
   yet collected.

---

## 5. Phase 4 (validation): what you should check by hand

Open each original PDF next to `data/processed/extracted_text/<file_id>.txt` and
`<id>.en.document.json`. Work through `data/validation/manual_review.csv`:

- [ ] **Metadata:** title, number, year, certification and publication dates on page 1–2 of each Act.
- [ ] **Section boundaries:** for 10 random sections per Act, check that the start and end, the
      heading and the page range match the PDF.
- [ ] **Amendment instructions:** for 15 random affected provisions of the 2015 Act and 10 of the
      21st Amendment, check the operation, target location, and old and new wording.
- [ ] **Ordinance 10 of 1871:** confirm the page range (p. 9) and that section "8" is really section 3.
- [ ] **Constitution reprint:** decide whether to keep it as a `REVISED_EDITION` reference copy
      while the original is sought.
- [ ] **Record each check:** set `verification_status` to `VERIFIED` or `REJECTED` and note who
      checked it and when. Only then are fields `HUMAN_VERIFIED`.

From these checks we will measure structural accuracy (precision and recall of section
boundaries) and relationship accuracy for your report.

## 6. Next steps (need your approval before any bulk download)

- **Phase 5a, Acts 1978–2026.** Run both official listings for every year, download English PDFs,
  and produce the missing-numbers report. This is about 2,000 Acts and an estimated 1–3 GB.
- **Phase 5b, Constitution.** Collect all 22 amendment Acts and look for the original 1978 print.
- **Phase 5c, subsidiary legislation.** Collect Gazette instruments made under Acts cited in the
  SLLR case dataset.
- **Phase 6, integration.** Link SLLR judgments to these Acts via citation parsing (already in
  `ids.parse_citation`), then build PostgreSQL tables, embedding-ready provision chunks and
  knowledge-graph export.
