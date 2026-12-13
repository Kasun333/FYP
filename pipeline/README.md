# Legal Lense – dataset pipeline

Turns the downloaded Sri Lanka Law Reports PDFs (`../LankaLawCases/`) into a dataset in `../dataset/`.
The source PDFs are never modified.

## Setup

```
pip install pymupdf pandas numpy
```

## Steps implemented

| Step | Script | Output | Runtime |
|---|---|---|---|
| 1. Case manifest | `python step1_manifest.py` | `dataset/manifest.csv` | ~3 min |
| 2. Page-level text extraction | `python step2_extract_text.py` | `dataset/pages.jsonl`, `dataset/extraction_report.csv`, `dataset/text/*.txt` | ~7 min on 8 cores |
| 3. Cleaning & normalisation | `python step3_clean_text.py` | `dataset/cases_clean.jsonl`, `dataset/clean_report.csv`, `dataset/cut_off_cases.csv`, `dataset/text_clean/*.txt` | ~6 min |

Run them in order from this folder. Each step reads the outputs of the previous one.
Step 3 also needs `pip install wordfreq` (an offline English word-frequency list; no data leaves the machine).
`python step2_extract_text.py --limit 20` processes only 20 documents (useful for testing changes).

### Step 1 – `manifest.csv`

One row per PDF and one stable **`case_id`** that every later step uses:

- `SLLR-<report year>-V<volume>-<listing no>`, e.g. `SLLR-1986-V2-024`
- `SLLR-<year>-V<volume>-P<start page>` for 2012–2014 files, e.g. `SLLR-2013-V1-P0331`
- `SLLR-<year>-V<volume>-PART<n>` for the multi-case "PARTS" bundles

**Use only rows with `include == True`** for the case-level dataset. Rows are excluded for these reasons (`exclude_reason`):

| Reason | What it means |
|---|---|
| exact duplicate | Same file bytes or same text as another row |
| near duplicate | Same case name in the same year and text similarity ≥ 0.6, i.e. the same judgment reported twice |
| multi-case part | A 30-page bundle with several cases; it needs splitting before it can be used |
| not a judgment | A volume digest/index or an annex (listed by hand in `NOT_A_JUDGMENT`) |

Same-name rows with low similarity (`same_name_group`, `name_group_similarity` < 0.6) are kept. They are different judgments in the same dispute.

`court_guess` is read from the header block (e.g. `COURT OF APPEAL.`) or the first case number (`C.A. 29/71`). It is a heuristic; Step 4 replaces it.

### Step 2 – `pages.jsonl`

One JSON line per PDF page, with the **raw, unmodified** text layer. Cleaning happens in Step 3.

```json
{"case_id": "SLLR-1986-V2-024", "page": 1, "printed_page": 285, "printed_page_inferred": 285,
 "text": "...", "n_chars": 1881, "known_word_ratio": 0.99, "single_char_ratio": 0.02,
 "ink_ratio": 0.08, "needs_ocr": false, "spaced_letters": false, "unknown_words": false,
 "layout": "law_report", "source": "pdf_text_layer"}
```

- `page` is the PDF page. `printed_page` is the page number printed in the law report, which is what citations such as `[1986] 2 Sri LR 285` refer to.
- `needs_ocr` means the rendered page has far more ink than the text layer explains. This catches scans with no text layer and **Sinhala/Tamil passages** (the publisher's OCR captured English only). OCR these pages locally later (Tesseract `sin`/`tam` or PaddleOCR).
- `spaced_letters` marks OCR that split words (`C O U R T`, `recom m endation`). Step 3 repairs these.
- `layout = web_retyped` marks files that are retyped web versions (`2014/V1-SRI-LR-128`). Their own page numbers are not law-report pages, so `printed_page` is null.

`extraction_report.csv` summarises the same information per document. `dataset/text/<case_id>.txt` is a readable copy with page markers, for checking and annotation.

### Step 3 – `cases_clean.jsonl`

One JSON line per included case, with the cleaned text plus a page map for provenance:

```json
{"case_id": "SLLR-1986-V2-024", "case_name": "ARON FERNANDO v. BUDDHADASA", "court_guess": "Court of Appeal",
 "text": "ARON FERNANDO\nv.\nBUDDHADASA\nCOURT OF APPEAL.\n...",
 "pages": [{"page": 1, "printed_page": 285, "start": 0}, {"page": 2, "printed_page": 286, "start": 1544}, ...],
 "boundary": {"start_page": 1, "end_page": 3, "chars_cut_before": 0, "chars_cut_after": 0,
              "method": "title_block", "cut_off_case_titles": []},
 "stats": {"header_lines_removed": 9, "word_pieces_rejoined": 31, ...}}
```

`pages[i].start` is the character offset in `text` where PDF page `pages[i].page` begins. To find the page of any extracted span, take the last entry with `start <= span_start`. This is how later steps record where a fact or issue came from.

The cleaning steps, in order:

1. **Running headers removed:** `285 / Sri Lanka Law Reports / (1986) 2 Sri L.R.`, `CA Aron Fernando v. Buddhadasa (De Alwis, J.) 287`, `2014/V1-SRI-LR-128`, page numbers, and the website line `To access the original judgement, visit: LankaLaw`.
2. **Case boundaries:** every case starts with a title block (`PARTY / v. / PARTY / COURT OF APPEAL / judges`).
   - Text before this case's title block is cut. This is the end of the previous case, common in 2012 files.
   - The case is also cut at the next case's title block, but only when the lines just before it end a judgment (`Appeal dismissed.`, `I agree.`).
   - `boundary.method` records what happened:

   | method | meaning |
   |---|---|
   | `title_block` | Own title found by party names |
   | `title_block_near_start` | Title found at the top of the file, names garbled by OCR |
   | `own_title_not_found` | Only a following case's title was found; the start was not trimmed |
   | `no_title_block_found` | Nothing trimmed |

   Cases cut off the end of a PDF are listed in `cut_off_cases.csv`. `matched_case_id` shows whether the case also exists as its own file; an empty value means it is only available inside the host PDF.
3. **OCR repairs:**
   - Split words are rejoined (`adm inistered` → `administered`, `C O U R T O F A P P E A L` → `COURT OF APPEAL`, `S election C o m m itte e` → `Selection Committee`). The joiner chooses the most probable grouping using `wordfreq` English frequencies, with corpus counts for legal words such as `functus`. It never merges real two-word names (`DE SILVA` stays as is) or ordinary words (`a part`, `in to`).
   - Spaced digits are joined (`3 7 1/76` → `371/76`).
   - Soft hyphens are removed, `„` becomes `,`, and `■` is deleted.
4. **Paragraphs:** PDF line breaks inside a paragraph are removed and end-of-line hyphenation is undone. Short lines (title block, judge names, `Held:`, numbered points, `Cases referred to:`) keep their own line. Step 4 relies on that.

Nothing legally meaningful is deleted: names, dates, case numbers, statute sections and citations are left as printed, OCR errors included. The raw text is still in `pages.jsonl`.

## Fundamental Rights subset

`python pipeline/analysis/export_fr_cases.py` (from the project root) copies the
existing selection in `dataset/fr_cases.csv` into `dataset/fundamental_rights/`.
Run `python pipeline/analysis/fr_cases.py` first if the classification CSV does not
yet exist or needs refreshing after the cleaned dataset changes.

The export includes tiers 1–5 and excludes `not_fr_mention`. These are heuristic
classifications, with their evidence retained in the export manifest.

- `pdfs/<case_id>.pdf`: original PDFs, renamed by stable case ID, with unchanged bytes.
- `text_clean/<case_id>.txt`: matching cleaned text files.
- `cases_clean.jsonl`: selected full records, including page maps and cleaning metadata.
- `manifest.csv`: case names, classification evidence, relative export paths, original
  source paths/URLs, and SHA-256 hashes.
- `summary.json`: counts, classification tiers, and selection notes.

All sources are checked before copying, and every copy is verified by SHA-256.
Source files remain in place. The script refuses to overwrite an existing export.

### FR claim/decision articles and Constitution coverage

From the project root, with the local Constitution PostgreSQL server running:

```powershell
.\legislation\.venv\Scripts\python.exe pipeline/analysis/fr_case_articles.py
```

This reads the existing FR export and queries the active Constitution revision in
a read-only, repeatable-read transaction. It writes the following files under
`dataset/fundamental_rights/article_coverage/`:

- `fr_case_articles.csv`: one row per case/article/subarticle candidate, with
  claim/decision evidence, incident year/date, database presence, strict historical
  lookup status, research lookup status, confidence and database caveats.
- `fr_case_incident_years.csv`: one row for every selected case, including cases
  with no primary article identified; article lists and coverage counts are included.
- `fr_case_article_evidence.jsonl`: all extracted evidence, source offsets and PDF
  pages, date candidates and individual date-specific database results.
- `summary.json`: counts, source hashes and the database revision used.

These are **candidates for review, not a legally verified applied-article dataset**.
Extraction selects headnote issues/findings and explicit claim/decision language;
general discussion, identifiable precedent quotations and foreign constitutional
references are filtered out. OCR and incomplete case boundaries can still cause
omissions or false matches. Normalizations retain their original citation evidence.

The report year is never used as the incident year. A single inferred incident year
is marked `CANDIDATE_REQUIRES_REVIEW`; conflicting years or missing evidence leave
the incident year blank. Evidence-checked dates can be recorded in
`analysis/fr_case_incident_overrides.csv`; the script rejects an override whose
supporting phrase is absent from the case. The supplied Janapriya override records
the challenged ministerial direction of 27 July 1992, separate from report year 2003.

Database presence means the provision exists in the imported dataset, not that its
text is established for the incident date. Subarticle presence is checked separately.
For year-only dates, the lookup checks both ends of the year and all stored version
start/end and early certification boundaries. Mixed statuses stay visible. Research
reference text and appended summaries remain distinct from strict historical text;
source caveats and confidence are retained. An unverified incident date also makes
its associated coverage result conditional.

Rerunning replaces only these generated reports. It does not import cases or change
the Constitution database. `--output <directory>` selects a different report folder.
Local connection settings are loaded by the existing PostgreSQL connector and are
never included in the reports.

Extraction and temporal-check regression tests:

```powershell
.\legislation\.venv\Scripts\python.exe -m unittest discover -s pipeline/tests -v
```

## Non-Constitution references in FR cases

From the project root:

```powershell
.\legislation\.venv\Scripts\python.exe pipeline/analysis/fr_other_laws.py
```

This reads all records in the existing FR selection and writes
`dataset/fundamental_rights/other_laws/`:

- `other_laws_inventory.csv`: recognized title groups ranked by distinct cases
  mentioning them, with case IDs and example passages.
- `other_law_mentions.csv`: every recognized occurrence, its original wording,
  text offsets, PDF/printed page, and context flags.
- `case_other_laws.csv`: all selected cases, including zero-match cases.
- `unresolved_law_references.csv`: additional title-shaped and numbered references
  requiring identification and review.
- `summary.json`: counts, source hashes and extraction limitations.

These references may occur in claims, headnotes, legal discussion or quotations
from other cases. A mention is not a finding that an instrument applied, was valid,
or had a particular historical wording. Foreign context is flagged heuristically;
an unflagged match does not establish jurisdiction. International instruments are
labelled separately. Titles are detected using observed aliases; unfamiliar titles
remain in the review file, and OCR/abbreviations may cause omissions.

Title groups are not unique instrument/version identifiers. In particular,
Emergency Regulations, Supreme Court Rules and circular families can contain
several different instruments and years. Keep their original reference and context
when resolving individual documents. Bare section numbers, implicit references
and common-law doctrines are not exhaustively extracted. The report year is not
an incident date. This command neither reads nor modifies PostgreSQL.

Run its regression checks with:

```powershell
.\legislation\.venv\Scripts\python.exe -m unittest discover -s pipeline/tests -p test_fr_other_laws.py -v
```

## Known limitations

### Ten-judgment FR extraction pilot

The ten per-case JSON records in `dataset/fundamental_rights/structured_samples` use format 2.0. The combined `random_10_fr_judgments.json` contains the same records in the original seed-42 draw order. The sample unit is one judgment PDF, including a judgment that resolves two applications.

Reviewers read the original PDF and classify passages into authority, material facts, petitioners' allegations, respondents' contentions, admitted facts, legal issues, laws applied, court reasoning, decision/holding, and citations. Secondary sources are recorded separately. An admission requires express acknowledgment or a statement that the fact was undisputed. Counsel's concessions on law belong with submissions. Judicial inferences belong with reasons. An empty array indicates that the review did not identify material for that category. Law entries record the role of each provision; cited cases retain the available citation and the court's treatment.

The pipeline reads one physical PDF page at a time and records boundaries for the report headnote, reasons, separate opinions or orders as applicable. Each item can cite several pages and sections. Evidence offsets index Unicode characters in PyMuPDF page text after whitespace is collapsed to single spaces. End offsets are exclusive. Quotations preserve text-layer OCR, including errors. Numbered reasons carry the printed paragraph number where the cited passage is within one paragraph. Party numbers, numbered headnote propositions and footnote numbers have different meanings.

From the project root, inspect one judgment's source chunks or validate all ten extractions and regenerate the combined JSON:

```powershell
python pipeline/analysis/export_fr_cases.py --pilot-chunks SLLR-1983-V2-020
python pipeline/analysis/export_fr_cases.py --pilot-export
```

For a fresh review, `--pilot-annotations PATH` takes a JSON array of the ten categorized records with reviewed evidence spans (`pdf_page`, `start`, `end`). It extracts quotations from the PDFs, resolves section and paragraph references, validates the records and writes individual and combined JSON files. Each existing record also works as a complete annotation when included in that array. This is a source-assisted editorial extraction workflow. The code checks source identity, selection, record structure, duplicate entries within categories and evidence locations. Assessing whether a passage supports the legal characterization requires reading the judgment.

### Incremental import of the 2015-2025 standalone judgments

These files are not listed in the older `LankaLawCases/cases.csv`. Use the
incremental importer rather than rebuilding the historical manifest from that
old index. The original PDFs and historical cleaned records are preserved.
The batch directory must be new for `--prepare`:

```powershell
.\legislation\.venv\Scripts\python.exe pipeline/import_local_cases.py --prepare --batch dataset/imports/2015_2025_2026-12-11
.\legislation\.venv\Scripts\python.exe pipeline/step2_extract_text.py --manifest dataset/imports/2015_2025_2026-12-11/manifest.csv --output-dir dataset/imports/2015_2025_2026-12-11 --workers 1 --tessdata "C:/Program Files/Tesseract-OCR/tessdata"
.\legislation\.venv\Scripts\python.exe pipeline/import_local_cases.py --accept-ocr --batch dataset/imports/2015_2025_2026-12-11
python pipeline/step3_clean_text.py --dataset-dir dataset/imports/2015_2025_2026-12-11
# Review extraction_report.csv, source_quality.csv and cleaned cases in the batch.
.\legislation\.venv\Scripts\python.exe pipeline/import_local_cases.py --merge --batch dataset/imports/2015_2025_2026-12-11
.\legislation\.venv\Scripts\python.exe pipeline/analysis/fr_cases.py
.\legislation\.venv\Scripts\python.exe pipeline/analysis/export_fr_cases.py --update
```

The import detects byte-identical and normalized-text duplicates. Each retained
document counts once, including judgments deciding multiple joined petitions.
The new `year` is the supplied folder year; it is not the incident year or a
verified judgment date. Filename labels are used for `case_name` where a source
listing is absent; unavailable source URLs are left blank.

The system Python currently has the cleaner's `wordfreq` dependency; the
legislation virtual environment does not. Use an interpreter containing pandas,
PyMuPDF and wordfreq for cleaning. `--workers 1` also works in environments
where Windows process-pool pipes are restricted.

Two partially scanned title pages were visually reviewed and repaired with
`repair_batch_ocr.py --batch <batch> --plan <batch>/ocr_repair_plan.json --tessdata
"C:/Program Files/Tesseract-OCR/tessdata"` before merging. This command uses the
existing cleaner to regenerate only affected staged records. Explicit FR
classification exceptions live in `analysis/fr_classification_overrides.csv`;
their quoted evidence must occur in the cleaned document or classification fails.

Standalone judgments keep all pages. English OCR is attempted on image-only or
very short text-layer pages with ink, and generated page records retain the
original text layer and identify the OCR source. This is not multilingual OCR
or a guarantee of perfect transcription. `source_quality.csv` records the
initial text-layer scan; the extraction report and `ocr_recovered` field in the
import summary describe the subsequent OCR result.

The `--update` export verifies existing PDF/text hashes and refuses to remove
existing FR cases or overwrite changed content. It retains the `article_coverage`,
`other_laws`, and `structured_samples` directories. Those derived reports are
separate analyses and are not automatically refreshed by a case import.

### Historical extraction limitations

- **Sinhala/Tamil passages** are missing from the publisher's text layer. Their pages are flagged `needs_ocr` in `pages.jsonl`.
- **OCR errors in names and numbers** (`DEALWIS`, `2 .6 .7 1`, `t2 N.L.R.`) are not corrected, to avoid guessing.
- **About 190 cases have no recognisable title block.** They usually start correctly anyway, but nothing is trimmed from them.
- **A few garbled header fragments** remain at the start of a case (`CA`, `(2005) 2 Sri L. a`).
