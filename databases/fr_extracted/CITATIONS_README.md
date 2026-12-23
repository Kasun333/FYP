# Canonical Sri Lanka Law Reports citation IDs

The resolver processes citations in **all extracted FR cases**, using the entire
local `dataset/manifest.csv` / `LankaLawCases` catalogue and reviewed supplemental
PDFs. It handles Sri LR, SLR and SLLR spellings. NLR, foreign reports and unreported
court-number references are outside this run. Foreign references are preserved
without an added ID; explicit Singapore references are excluded even if they use SLR.

The original published citation is preserved. An offline annotation supplies the
shared catalogue ID inside each local-report citation in the extracted JSON:

```json
{
  "cited_case_id": "SLLR-1986-V1-030",
  "case_name": "C.W. Mackie and Co. Ltd v. Hugh Molagoda, Commissioner General of Inland Revenue and Others",
  "citation": "(1986) 1 SLR 300",
  "treatment": "applied"
}
```

Unresolved local-report references receive `"cited_case_id": null`. A null does
not establish that the case is absent: incomplete/wrong citations, conflicting
names, multiple judgments and poor source metadata can all prevent resolution.

## Files and database

Missing target PDFs are **copied**, using their catalogue IDs, into
`dataset/fundamental_rights/pdfs/new/`. Originals remain in `LankaLawCases` or at
their user-supplied location. Existing FR PDFs remain where they are. No facts,
issues, holdings or extraction JSONs are generated for PDF-only targets.

`fr.case_identity` is the shared identity registry. It includes PDF-only targets
without inserting them into `fr.judgment`, so the embedding corpus remains the
extracted FR cases. `fr.case_identifier_alias` maps report coordinates to these
IDs. `fr.case_citation_resolution` records each link and its evidence/status.
Read `fr.resolved_case_citation` for the original reference plus its resolved ID.
See [citation_queries.sql](schemas/fr/citation_queries.sql).

Existing catalogue IDs are reused. For a reviewed PDF absent from that catalogue,
a report-page ID is assigned: the supplied Elmore Perera judgment is
`SLLR-1985-V1-P0285`. The supplied Nanayakkara PDF matches the existing
`SLLR-1985-V2-038`, so no second identity is created.

## Run

From the repository root:

```powershell
# Preview resolution and write review exports; no JSON/PDF/database mutation.
python databases/fr_extracted/resolve_citations.py build

# Copy confirmed targets, annotate JSONs, synchronize the database, export results.
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe databases/fr_extracted/resolve_citations.py apply

# Verify annotations, copied PDFs, original extraction projection, all mapping rows.
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe databases/fr_extracted/resolve_citations.py verify

python -m unittest databases.fr_extracted.tests.test_citation_resolution -v
```

`import` synchronizes only an already-applied set; use `apply` for source JSON/PDF
changes. Repeating `apply` is idempotent. A timestamped JSON backup is made under
ignored `legislation/.local/` before changes. Database writes are transactional;
JSON edits are restored if pre-commit validation/import fails. Successfully copied
PDFs may remain after a failed run, and are checked/reused on the next run.

## Matching and review

Report identities come from each target's own catalogue and printed-page metadata,
with a confirmed title boundary. A matching opening title can repair a missed
boundary; explicit reviewed PDF evidence can supply missing identifiers. Listing
numbers in filenames are never treated as report page numbers. Recognised
punctuation, Roman volumes, combined-year reports and explicit reordered forms
are normalized without guessing missing coordinates.

An automatic link requires report coordinates and compatible party names. Name
comparison handles company suffixes, initials, abbreviated surnames, spelling/OCR
variants and omitted official titles. Both parties must agree when a `v.` separator
is present. Multiple compatible judgments remain ambiguous. Exact coordinates
are preferred; a cited page within the target's recorded printed pages can resolve
a pinpoint reference with stronger name agreement. Self-links and targets with
known later judgment dates are not accepted automatically. These are conservative
heuristics, not a claim that every link was manually adjudicated.

Name-only suggestions never become automatic links. They search shared
three-letter petitioner prefixes, returning up to three candidates; this is not
an exhaustive name search. Generic abbreviations and malformed references can
remain unresolved. Only catalogue entries included as individual judgments enter
the automatic target registry; excluded bundles need separate manual treatment.

Two versioned review files support explicit corrections:

* `citation_supplemental_cases.csv`: verified PDF identities/report citations and
  name variants, with source evidence. Existing catalogue IDs must be reused.
* `citation_overrides.csv`: source ID, citation ordinal, original citation hash,
  target ID and review evidence. Overrides apply to the exact original citation;
  changed inputs, unknown targets and out-of-scope references fail validation.

The reviewed notes in `dataset/missing.md` revealed genuine citation errors.
Wijesinghe's target starts at page 102 although a source prints 65; Nallanayagam's
page 297 is inside the judgment starting at 293. These are recorded as reviewed
corrections or pinpoint matches, without rewriting published citation text.

## Exports

Files under `dataset/fundamental_rights/citation_resolution/`:

| File | Contents |
|---|---|
| `case_identifiers.csv` | Catalogue report aliases and provenance |
| `case_citations.csv` | All citation occurrences, scope, status and target ID |
| `review_queue_sllr_remaining.csv` | Current uncertain/unresolved Sri LR references after applied reviews |
| `review_import_decisions.csv` | Which user selections were applied or left pending |
| `reviews/` | Byte-preserved snapshots of user-reviewed CSVs |
| `case_identity_review.csv` | Reported cases still lacking verified coordinates |
| `new_pdf_manifest.csv` | Copied targets, original paths and SHA-256 hashes |
| `resolution.json` | Complete mapping, identity registry and source fingerprints |
| `summary.json` | Current counts |

The older `review_queue.csv` is the historical FR-only review list.
`review_queue_sllr.csv` and `review_queue_sllr_pending.csv` contain the user's
review annotations. These are retained unchanged; the resolver publishes remaining
work to `review_queue_sllr_remaining.csv`. Archive any edited review sheet before
regenerating that same output filename.

## Apply confirmed review selections

`import_citation_review.py` validates each reviewed row against the original
citation hash and text, resolves selected catalogue filenames to IDs, and stages
explicit confirmations in `citation_overrides.csv`. Use it only after the user
confirms the single-candidate selections. Extra spreadsheet columns are preserved
as review notes. No candidate is automatically chosen from a multiple-ID list.

```powershell
python databases/fr_extracted/import_citation_review.py <archived-review.csv> --confirmed-single-candidates
# Optional: --alias verified-filename=canonical-case-id
# Optional: --defer source-case-id:ordinal
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe databases/fr_extracted/resolve_citations.py apply
```

The first December 18 reviewed sheet confirmed 104 single selections; its 33
multiple-ID rows were deferred for the user to choose. The supplied `v1-sri-lr-134.pdf` is
registered as `SLLR-1991-V1-P0134` (Re Garumunige Tilakaratne), without generating
an extraction JSON. The supplied `50-nlr-313.pdf` is a different 1949 land-transfer
judgment; the user requested that its proposed 1989 de Silva link remain
unresolved. The NLR PDF is retained as supplied but is not registered as that target.

The subsequent pending-sheet review confirms another 27 selections. Its 82 empty
candidate rows are left unchanged, and the de Silva row remains unresolved as
explicitly requested again. The supplied Hakmana PDF reuses the existing
`SLLR-1985-V2-033` identity (catalogued with the misspelling HAJMANA). The supplied
Channa Pieris and Suranganie Marapana PDFs reuse
existing IDs `SLLR-1994-V1-001` and `SLLR-1997-V3-017`. No extraction is generated
for Hakmana's PDF-only identity.

## Extraction and retrieval fingerprints

`extraction/citation_annotations.py` adds IDs without reformatting the original
JSON. Removing the derived `cited_case_id` members reconstructs the exact original
extraction bytes. `manage.py` fingerprints this extraction payload, excluding only
the offline citation IDs. Existing embedding and BM25 source identities therefore
stay valid when only links change; real changes to facts/issues still change the
payload fingerprint. The complete annotated file has a separate
`source_file_sha256` in the identity registry and build manifest, checked by
`verify`. This distinction is deliberate: `extraction_sha256` is the extraction
payload hash, not the full annotated-file hash.

The database view checks source/target identities against stored extraction rows;
file changes and PDF replacements are detected by the verification command.
PDF-only targets remain unavailable for vector retrieval until separately
extracted and indexed. Citation-based evaluation must restrict labels to indexed
targets or report missing target coverage explicitly.
