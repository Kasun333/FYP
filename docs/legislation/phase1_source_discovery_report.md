# Phase 1: Source Discovery Report (Sri Lankan Legislation Dataset)

Research date: 2026-12-07. Every number below was observed with live requests on that date unless it is marked *estimated*. No bulk downloads were made.

---

## 1. Source availability report

| Source | Status (2026-12-07) | What it holds | Years | Observed size | Authority | Access method |
|---|---|---|---|---|---|---|
| **Parliament of Sri Lanka** (parliament.lk) | Reachable | Acts listing (incl. Constitutional amendments), Act PDFs in EN/SI/TA, Constitution PDFs | 1931–2026 (filter); PDFs mostly 1978+, patchy before | **3,739 listing entries** | Primary (official) | Server-rendered HTML: `/en/business-of-parliament/acts-listing?year=&page=&itemCount=16`. PDFs at `/uploads/acts/gbills/{english,sinhala,tamil}/{id}.pdf`. robots.txt disallows only `/api`, `/adminpanel`, `/preview` |
| **Dept. of Government Printing** (documents.gov.lk) | Reachable | Acts, Bills, Extraordinary Gazettes, weekly Gazettes | Acts 1980–2026; Extra. Gazettes 2010–2026; Gazettes 2006–2026 | **1,741 Acts**, 1,527 Bills, **39,591 Extraordinary Gazettes**, 1,068 Gazette dates | Primary (official publisher) | Next.js "server action" POST (no public REST API). The action ID is a build hash that changes on redeploy, so it must be re-detected automatically. PDFs via `/api/content-file-proxy?file=/...`. No robots.txt, no ToS page, no rate-limit headers |
| **President's Office Digital Library** (dlib.presidentsoffice.gov.lk) | **Not reachable**: TLS certificate expired, HTTP 502 | Scanned annual "Legislative Enactments" volumes 1799–1956 (originals) and revised editions | 1799–1956 | Unknown (search-engine evidence only) | Primary (official archive) | DSpace; recheck later or request access |
| **LawNet** (lawnet.gov.lk) | **Not usable**: TLS name mismatch, HTTP serves a cPanel default page | Formerly: 1956 and 1980 Revised Editions, Acts 1956–2019 | – | – | Official (formerly) | Unavailable |
| **Legal Draftsman's Dept.** (ld.gov.lk) | Reachable | No legislation of its own; it links to documents.gov.lk and parliament.lk | – | – | – | Not needed |
| **archive.org** | Reachable | Public-domain scans: Revised Ordinances 1799–1894 (3 vols), 1871 session ordinances, "Acts of Ceylon" 1872, Revised Edition 1900, some 1972 Gazettes | 1799–1972 (scattered) | ~15 relevant items found | Secondary scans of official prints | advancedsearch API, item download |
| **CommonLII** (commonlii.org/lk) | Cloudflare challenge (403). robots.txt explicitly disallows AI crawlers including ClaudeBot | 1980 Revised Edition (516 docs), Numbered Acts 1956–2006 (2,054 docs), Constitution | 1956–2006 (frozen 2009) | 2,570 (from archived index pages) | Unofficial | **Will not be crawled.** The user may consult it manually for discovery |
| **lankalaw.net** | Reachable | `/acts/` pages: 2,594 numbered Acts 1956–2026, 501 chapters of the 1980 Revised Edition, ~471 titles of the 1956 Revised Edition. Mixed originals, scans and consolidations | 1956–2026 | 3,571 sitemap URLs | Unofficial; site says it is not an official publisher | **Terms forbid bulk scraping or copying.** Discovery or cross-check only, and only with permission (see §9) |
| **srilankalaw.lk** (commercial) | Reachable | Year lists of Acts; PDFs consolidated and annotated | 1981–84, 1997–2025 | e.g. 51 Acts in 1981 | Commercial | robots.txt disallows PDFs. Title lists for manual cross-check only |
| **FAOLEX** (faolex.fao.org) | Reachable | Individual PDFs of agriculture/environment laws and regulations | 1840s–2020s | 665 Sri Lanka records | Secondary | Per-record PDFs; topic-limited gap filler |
| **WIPO Lex** | Reachable | Intellectual-property laws | – | 21 laws | Secondary | Topic-limited |
| ILO NATLEX, HathiTrust, LLMC | CAPTCHA / 403 / paywall | – | – | – | – | Not used |

**Key finding:** parliament.lk and documents.gov.lk are the only authoritative sources that can be collected automatically. Neither is complete on its own, so the two must be **combined and cross-checked**:

| Year | documents.gov.lk | parliament.lk |
|---|---|---|
| 1990 | 46 | 49 |
| 2010 | 19 | 21 |
| 2025 | 26 | 27 |
| 2026 | 29 | 28 |

There are also gaps in Act numbers. documents.gov.lk is missing Nos. 39, 40, 46, 49 and 61 of 1980, No. 13 of 2000, and Nos. 30 and 31 of 2024.

### Text-layer findings (small samples only)

- **Born-digital PDFs** (text layer present): recent Acts on both sites, e.g. Act No. 44 of 2022 and Act No. 9 of 2015.
- **Image scans** (need OCR): Act No. 62 of 1980 on documents.gov.lk. parliament.lk 1990 files are about 2.9 MB, which suggests scans; this is not yet verified.
- **Sinhala and Tamil PDFs**: text-layer quality is not yet tested. Older Government Printer PDFs often use legacy non-Unicode Sinhala fonts. These give garbled text even when a text layer exists, so they must be detected and routed to OCR.

---

## 2. Category-by-category acquisition strategy

### 2.1 Constitution

- **Original 1978 Constitution:** parliament.lk `/files/pdf/constitution/1978ConstitutionWithoutAmendments.pdf` (EN). Search for SI/TA versions in the Prototype phase.
- **Amendment Acts:**
  - **18th–22nd:** collect as separate Acts from parliament.lk.
    - IDs: 5807, 5974, 6176, 6261, 6433.
    - Note that 6433 is the 22nd Amendment, endorsed 2026-09-25.
  - **1st–17th:** search the parliament.lk listing (1978–2001) and documents.gov.lk (1980+) by title. Any that are missing go to the manual list.
- **Consolidated versions:** store separately as `CONSOLIDATED_VERSION`, linked to the original, and never used to replace an original.
  - Consolidations up to the 17th, 18th, 19th, 20th and 21st amendments are available on parliament.lk.
  - `constitution.pdf` appears to be the same file as the 21st consolidation; the checksum will confirm this.
- **The 1972 Constitution and the Soulbury Constitution (1946/47 Order in Council):** historical and needed for older judgments. Mark them as manual acquisition.

### 2.2 Acts of Parliament, 1978–2026 (principal and amendment)

1. **Discover** from both sites by year. parliament.lk gives the number, title, endorsed (certification) date and EN/SI/TA PDFs. documents.gov.lk gives the number, date, description and per-language files.
2. **Merge** the two lists on `(act number, year)` into one legislation record. Keep each source record and each file separately.
3. **Download** every language version from every source. If two files are byte-identical (same SHA-256), they count as one file with two provenance entries. If they differ, keep both as distinct publications.
4. **Classify** principal vs amendment from the title *and* the long title in the PDF text, for example "An Act to amend the … Act, No. X of YYYY". Do not rely on the filename.
5. **Report** missing numbers per year in `missing_documents.csv`, so that gaps are visible and not silently ignored.

*Estimated volume:* about 2,000 Acts in this range (1978–2026). Each has up to 3 languages and 2 sources, giving roughly 6,000–9,000 PDFs and a few GB in total.

### 2.3 Acts, 1948–1977 (and the 1972–77 "Laws" of the National State Assembly)

- **parliament.lk lists them, but with patchy PDFs.** For example, all of the first page of 1965 had PDFs, but none of the first page of 1948 or 1975 did.
  - Collect what exists.
  - Record the rest as `UNAVAILABLE / MANUAL_ACQUISITION`, using the parliament.lk listing as discovery evidence.
- **documents.gov.lk has nothing before 1980.**

### 2.4 Ordinances (colonial, before 1948)

- **No authoritative online source holds individual original Ordinance PDFs.**
- **Originals exist only inside bound annual volumes:**
  - dlib, which is currently unreachable
  - a few archive.org scans
- **Each volume holds dozens of Ordinances.** Collecting them means downloading the volume, splitting it into individual instruments by page range (recorded, never altering the original file) and running OCR on 19th-century print.
- **Plan:** treat this as a separate, later, semi-manual sub-project.
  - For the prototype, pick **one** Ordinance from an archive.org volume.
- **Revised-edition chapter texts (1938, 1956 and 1980 editions) are consolidations.** Store them only as `REVISED_EDITION` representations, never as originals.

### 2.5 Regulations, Rules and Orders (subsidiary legislation)

- **Main automatic source:** Extraordinary Gazettes on documents.gov.lk, 2010–2026 (39,591 gazettes).
  - Most are *not* legislation. They cover land acquisitions, appointments, co-operative notices, elections and similar.
  - Descriptions follow the pattern "Issuing body – subject" but are free text and sometimes empty.
- **Proposed two-stage approach:**
  1. **Stage A (metadata only, cheap):** download all gazette metadata. Shortlist with keywords such as "regulation", "rules", "order", "made under section", "by-law", "direction" and "notification".
  2. **Stage B:** download the English PDF of each shortlisted gazette, then classify from the text (enabling formula: "…in exercise of the powers vested in me by section X of the Y Act…"). Uncertain items go to manual review. This also gives the **parent Act**, which is a relationship we need.
- **Weekly Gazettes 2006–2026:** Part I Section (I) and the "Legal" sections hold more subsidiary legislation. Each weekly issue is one PDF per section with **no per-notice metadata**. Second priority.
- **Before 2010 (before 2006 for weekly Gazettes):** not online from official sources. Record this as a documented coverage limitation.
- **Scope decision needed:** see §9, Q1.

---

## 3. Historical coverage limitations

| Period | Original texts available? | Notes |
|---|---|---|
| 1799–1947 Ordinances | Only in bound annual volumes (dlib is unreachable; archive.org has a few) | Large OCR and splitting effort; partial at best |
| 1948–1977 Acts/Laws | Partial (parliament.lk PDFs patchy) | Many will be listed but unavailable |
| 1978–1979 Acts | parliament.lk only | documents.gov.lk starts in 1980 |
| 1980–2026 Acts | Good (two official sources) | Some numbers missing from both; to be measured |
| Constitutional amendments 1–17 | To be checked | Consolidation up to the 17th is available |
| Subsidiary legislation before 2006 | Not available online officially | Documented gap |
| Subsidiary legislation 2006/2010–2026 | Available, but needs filtering | Large volume |
| Commencement orders | Inside gazettes 2010+ | Needed for effective dates; partial before 2010 |

Two consequences for the research:

1. **Reconstructing historical versions** (point-in-time law) will be reliable only for laws whose full amendment chain falls within 1978–2026. For older chains, versions will be marked `INCOMPLETE_CHAIN`.
2. **Matching to case law:** the existing SLLR case dataset spans 1978 onward, which lines up with the best-covered period.

---

## 4. Proposed database and JSON schema

### 4.1 Core idea: separate the *law*, its *language versions*, and the *files*

One Act can exist as three languages, each possibly from two sources. So the model has three levels, following the FRBR "work / expression / manifestation" idea used in legal informatics, e.g. Akoma Ntoso:

```
LegalInstrument  (the law itself)            LK-ACT-2007-24
 ├── LanguageVersion (EN / SI / TA text)     LK-ACT-2007-24/en
 │    └── SourceFile (a specific PDF)        LK-ACT-2007-24/en/3f9a1c2b  (first 8 chars of SHA-256)
 │         └── provenance[] (each URL/site where this exact file was found)
 ├── Provisions (Parts > Sections > Subsections ..., per language version)
 ├── Relationships (amends / repeals / made under / commenced by)
 └── StatusAssertions (each with evidence and verification level)
```

### 4.2 Identifiers

| Type | Pattern | Example |
|---|---|---|
| Constitution | `LK-CONST-<year>` | `LK-CONST-1978` |
| Act (principal or amendment) | `LK-ACT-<year>-<no>` | `LK-ACT-2007-24` |
| Constitutional amendment | Act ID, plus `alias: LK-CONST-1978-AMD-<n>` | `LK-ACT-2022-00-AMD21`* |
| Law (1972–77 NSA) | `LK-LAW-<year>-<no>` | `LK-LAW-1973-10` |
| Ordinance | `LK-ORD-<year>-<no>` | `LK-ORD-1883-02` |
| Regulation / Rule / Order | `LK-{REG,RULE,ORDER}-<year>-G<gazette no>-<seq>` | `LK-REG-2024-G2371-15-1` |
| Revised-edition chapter | `LK-REVED-<edition year>-CAP-<n>` | `LK-REVED-1980-CAP-24` |
| Consolidated version | `<base id>-CONSOL-<as-at>` | `LK-CONST-1978-CONSOL-AMD21` |

\* Some constitutional amendments carry no Act number on parliament.lk ("0"). These IDs are decided case by case from the text of the document and never invented.

Subsidiary legislation usually has **no official number**. It is therefore identified by the **Gazette number** it was published in, which is the official citation. This follows the project's rule of not fabricating numbers.

### 4.3 Relational tables (PostgreSQL-ready; JSON mirrors these)

- `legal_instrument`
  - `legislation_id`, `instrument_type`, `official_number`, `year`, `short_title`, `long_title`, `jurisdiction`
  - `parent_instrument_id` (for subsidiary legislation, the enabling Act)
  - `classification_confidence`, `needs_review`
- `language_version`
  - `version_id`, `legislation_id`, `language`, `title_in_language`, `is_authoritative_text`
  - Note: Article 23 of the Constitution sets text-precedence rules between languages. These are recorded, not interpreted.
- `source_file`
  - `file_id`, `version_id`, `sha256`, `size_bytes`, `page_count`, `stored_path`, `original_filename`
  - `text_layer` (`DIGITAL`, `SCANNED`, `MIXED`, `LEGACY_FONT`)
  - `representation` (`ORIGINAL`, `CONSOLIDATED`, `REVISED_EDITION`, `BILL`)
- `provenance`
  - `file_id`, `institution`, `source_page_url`, `document_url`, `retrieved_at`, `http_status`, `source_record_json` (the raw listing record, kept verbatim)
- `dates`
  - `legislation_id`, `date_type` (`CERTIFICATION`, `PUBLICATION`, `GAZETTE`, `COMMENCEMENT`, `PROVISION_COMMENCEMENT`), `date`, `provision_ref`, `depends_on_instrument_id`, `evidence_file_id`, `evidence_page`
- `provision`
  - `provision_id`, `version_id`
  - `kind` (`PREAMBLE`, `PART`, `CHAPTER`, `SECTION`, `SUBSECTION`, `PARAGRAPH`, `SUBPARAGRAPH`, `SCHEDULE`), `number_label`, `heading`, `text`
  - `parent_provision_id`, `page_start`, `page_end`, `extraction_method`, `ocr_confidence`
- `relationship`
  - `rel_id`, `source_id`, `target_id`
  - `rel_type` (`AMENDS`, `REPEALS`, `PARTIALLY_REPEALS`, `MADE_UNDER`, `COMMENCES`, `TRANSLATION_OF`, `CONSOLIDATES`)
  - `evidence_file_id`, `evidence_page`, `evidence_text`
- `affected_provision`
  - `rel_id`, `target_provision_label`
  - `operation` (`INSERTION`, `SUBSTITUTION`, `DELETION`, `REPEAL`, `ADDITION`, `MODIFICATION`, `OTHER`)
  - `old_text`, `new_text`, `effective_date`
- `status_assertion`
  - `legislation_id`, `provision_ref` (null means the whole instrument), `status` (controlled values), `as_of_date`, `evidence`
- **`provenance_level` on every extracted or inferred row:**
  - `MACHINE_EXTRACTED`
  - `MACHINE_INFERRED`
  - `HUMAN_VERIFIED`
  - plus `verified_by` and `verified_at`
- `processing_run`
  - `run_id`, `tool_versions`, `config_hash`, `started_at`
  - Every output row references a run, which makes processing reproducible.

### 4.4 Document JSON (per language version, abbreviated)

```json
{
  "legislation_id": "LK-ACT-2015-09",
  "version_id": "LK-ACT-2015-09/en",
  "instrument_type": "AMENDMENT_ACT",
  "official_number": "9", "year": 2015,
  "title": "Inland Revenue (Amendment) Act, No. 9 of 2015",
  "language": "en",
  "classification": {"value": "AMENDMENT_ACT", "method": "long_title_rule", "provenance_level": "MACHINE_INFERRED", "needs_review": false},
  "files": [{
    "file_id": "LK-ACT-2015-09/en/<sha8>", "sha256": "<full>", "page_count": 44, "text_layer": "DIGITAL",
    "representation": "ORIGINAL",
    "provenance": [{"institution": "Department of Government Printing",
                    "document_url": "https://documents.gov.lk/api/content-file-proxy?file=/act-content/09-2015_E_1784552870.pdf",
                    "retrieved_at": "…"}]
  }],
  "dates": [{"date_type": "CERTIFICATION", "date": null, "evidence_page": null, "provenance_level": "MACHINE_EXTRACTED"}],
  "legal_status": {"status": "UNKNOWN", "provenance_level": null},
  "relationships": {"amends": [{"target": "LK-ACT-2006-10", "provenance_level": "MACHINE_INFERRED", "verification_status": "PENDING"}]},
  "structure": {"preamble": null, "parts": [], "sections": [], "schedules": []}
}
```

*(Values marked null or `<…>` are placeholders for the schema illustration. The amendment target shown above is illustrative only and has not been extracted.)*

---

## 5. Can be collected automatically

1. parliament.lk Acts listing metadata: all 3,739 entries.
2. parliament.lk Act PDFs where linked, in EN/SI/TA. Mostly 1978–2026, partly 1948–1977.
3. parliament.lk Constitution PDFs: original 1978 text, amendments 18–22, and the consolidations as separate representations.
4. documents.gov.lk Acts 1980–2026: metadata and PDFs, all languages.
5. documents.gov.lk Extraordinary Gazettes 2010–2026: metadata (all), plus PDFs for the shortlisted candidates.
6. documents.gov.lk weekly Gazettes 2006–2026: section-level PDFs (second priority).
7. documents.gov.lk Bills: optional context, not legislation, stored as `BILL` only if wanted.
8. archive.org historical volumes (individual items, polite).
9. FAOLEX and WIPO Lex per-record PDFs, as topic-specific gap fillers, marked secondary.

## 6. Requires manual acquisition or verification

1. 1948–1977 Acts without PDFs on parliament.lk.
2. Constitutional amendments 1–17, if not found as separate Acts.
3. The 1972 Constitution and the Soulbury Constitution / Ceylon (Constitution) Order in Council.
4. Colonial Ordinances: dlib (when its certificate is fixed), National Archives, university or law libraries.
5. Acts whose numbers are missing from both official sources.
6. Subsidiary legislation published before 2006/2010.
7. Sinhala and Tamil versions missing from both sites.
8. Items blocked to automated access (CommonLII, NATLEX, HathiTrust): the user may consult these manually.
9. All legal-status assertions (`IN_FORCE`, `REPEALED`, …): machine output stays `UNKNOWN` or `REQUIRES_VERIFICATION` until a human checks it.

---

## 7. Duplication and classification problems found

- **Same Act on two sites:** the same law can be byte-identical or a different file (a scan vs a digital file). Deduplicate files by SHA-256 and instruments by (number, year), keeping every provenance entry.
- **Same file at two URLs:** for example, `constitution.pdf` and `constitution-upto-21st.pdf`.
- **Language versions:** these are separate files of one law and must not be merged. The documents.gov.lk Sinhala and Tamil *descriptions* are just copies of the English, so they cannot serve as language titles.
- **Bad metadata on parliament.lk:**
  - Act number "0" or "N/A" for constitutional amendments
  - missing year ("28 : Trusts (Amendment)")
  - empty titles
  - typos ("Ruubber")
  - Revised-edition "Chap" entries with placeholder dates of 1900 or 1893
- **Inconsistent filenames** on documents.gov.lk, including double-encoded Sinhala names. Filenames must never drive classification.
- **Consolidated vs original:** parliament.lk Constitution consolidations, lankalaw.net pre-1978 HTML texts, and revised-edition chapters are all consolidations. These must be stored with `representation` set to something other than `ORIGINAL`.
- **Amendment detection:** titles with "(Amendment)" catch most cases. But some amending Acts have other titles ("… (Special Provisions)", "Miscellaneous Provisions", and Appropriation-type Acts), and one Act may amend several laws. The long title and section text must be used, with manual review where uncertain.
- **Subsidiary legislation classification:**
  - The labels "Order", "Rules", "Regulations", "Notification", "Direction" and "By-laws" overlap.
  - A single gazette can contain several instruments.
  - Corrigenda and re-publications duplicate content.
- **Bills vs Acts:** Bill PDFs have similar titles and must never be classified as Acts.
- **Legacy Sinhala fonts:** a text layer is present but unreadable. Detect this by script range, not by character count.
- **Website changes:** the documents.gov.lk server-action ID will change, so the collector must re-detect it and fail loudly if it cannot.

---

## 8. Implementation roadmap

| Phase | Work | Output |
|---|---|---|
| **2. Design** | Folder structure, ID rules, Pydantic models (§4), validation rules, config files | `schemas/`, schema docs, sample JSON |
| **3. Prototype** | 6–8 documents end to end (see below): discover, download, checksum, text/OCR, structure, relationships, validation | Working pipeline and reports |
| **4. Validation** | Manual comparison of the prototype with the PDFs; fix parsers | Validation report |
| **5a. Acts 1978–2026** | Both official sites, all languages | Inventory, missing-number report |
| **5b. Constitution and amendments** | Including the manual list | – |
| **5c. Subsidiary legislation 2010+** | Stage A metadata, then Stage B shortlist PDFs | – |
| **5d. Acts 1948–1977, Ordinances** | Semi-manual; historical volumes | – |
| **6. Integration** | JSON/CSV export, PostgreSQL DDL, embedding-ready provision chunks, links to the SLLR case dataset (Act citations in judgments) | Final dataset and docs |

**Proposed prototype sample:**

| # | Category | Document | Source | Why chosen |
|---|---|---|---|---|
| 1 | Constitution | 1978 original | parliament.lk | Original text |
| 2 | Constitution | 21st Amendment Act | parliament.lk ID 6261 | Constitutional amendment |
| 3 | Principal Act | A 2000s Act with a text layer | Chosen at prototype time from the listings | Born-digital principal Act |
| 4 | Amendment Act | Inland Revenue (Amendment) No. 9 of 2015 | documents.gov.lk, EN/SI/TA | Tests the language versions |
| 5 | Scanned Act | Act No. 62 of 1980 | documents.gov.lk | Tests OCR |
| 6 | Ordinance | One from an archive.org volume | archive.org | Tests page-range splitting and old print |
| 7 | Regulation / Order | One from a 2024 Extraordinary Gazette | documents.gov.lk | e.g. an order made under a named Act |

**Tooling notes:**

- PyMuPDF is installed. Tesseract and PaddleOCR are not.
  - Tesseract has official Sinhala (`sin`) and Tamil (`tam`) models.
  - PaddleOCR's Sinhala support is uncertain.
  - Recommendation: Tesseract for SI/TA, with English via Tesseract or PaddleOCR. This will be compared on the prototype.
- Use a dedicated virtual environment. Python's isolated mode currently cannot see the user-site PyMuPDF.

---

## 9. Decisions needed before Phase 2 and Phase 3

1. **Subsidiary-legislation scope:**
   - (a) All candidates from the full 39,591 Extraordinary Gazettes, or
   - (b) only instruments made under Acts that appear in the SLLR case dataset or in the collected Acts (recommended for an FYP).
2. **lankalaw.net:** its terms forbid bulk scraping or copying. The recommendation is to *not* crawl it for legislation, and to use only official sources plus manual look-ups. *Note that the existing case-law dataset was collected from the same site; the user may wish to review that against these terms or seek permission.*
3. **Project location:** proposed `legislation/` inside this repo, alongside `pipeline/` and `dataset/`. Raw PDFs would be git-ignored because they are large, with checksums and manifests committed.
4. **Language priority:** collect all three languages but parse structure for English first? (Recommended.)
