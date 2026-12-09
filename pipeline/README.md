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

## Known limitations

- **Sinhala/Tamil passages** are missing from the publisher's text layer. Their pages are flagged `needs_ocr` in `pages.jsonl`.
- **OCR errors in names and numbers** (`DEALWIS`, `2 .6 .7 1`, `t2 N.L.R.`) are not corrected, to avoid guessing.
- **About 190 cases have no recognisable title block.** They usually start correctly anyway, but nothing is trimmed from them.
- **A few garbled header fragments** remain at the start of a case (`CA`, `(2005) 2 Sri L. a`).
