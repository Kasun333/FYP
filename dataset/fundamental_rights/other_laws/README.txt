NON-CONSTITUTION REFERENCES IN THE FUNDAMENTAL RIGHTS CASE DATASET

Coverage follows all cases in dataset/fundamental_rights/cases_clean.jsonl and
manifest.csv, including cases that do not yet have extracted JSONs. The analysis
scans full case texts, not only the laws or facts fields in the extracted JSONs.
See summary.json for the current case count and source fingerprints.

Open other_laws_inventory.csv for a ranked list of recognized titles and families.
The cases_mentioning column counts distinct cases, not repeated mentions.

Open case_other_laws.csv to see the references found for each of the selected cases.
All cases are included, even when the extractor finds no recognized title.

Open other_law_mentions.csv for original reference wording, supporting passages,
PDF/printed pages, character offsets, and source file paths for each occurrence.

Open unresolved_law_references.csv for additional titles and numbered references
that need manual identification. These candidates can contain extraction noise.
For example, a Gazette number identifies a publication; it does not by itself
identify every legal instrument published in that Gazette.

Interpretation:
- These are mentions anywhere in the case text, including headnotes and discussion
  of earlier judgments. They are not a verified list of laws applied by the court.
- Constitutional articles are outside this inventory. International instruments
  have their own types. Foreign-context and precedent-context flags are heuristic.
- An unflagged occurrence does not prove that the instrument is Sri Lankan or
  that the reference concerns the current dispute.
- A law_group is a title group, not a unique enactment or historical version.
  Acts with the same title but different years may be grouped together. Emergency
  regulations, rules and circulars may refer to several instruments or issuers.
- The old Criminal Procedure Code and the Code of Criminal Procedure Act have
  separate title groups; the extractor does not assume they are the same instrument.
- Numbered circulars without an issuer need context review. In Janapriya,
  Circular No. 1389 is identified in the judgment as the Ministry of Health's
  circular concerning the PGIM, dated 20 September 1979.
- OCR errors, abbreviations and unnamed references can be missed. No-match cases
  must not be treated as proof that only the Constitution was relevant.
- Bare provision numbers and common-law doctrines are not exhaustively extracted.
- report_year is the dataset report year, not the incident year.
- No database existence or historical applicability checks were performed.
  These files do not import non-Constitution legislation into PostgreSQL.

Reproduce from the project root:
  .\legislation\.venv\Scripts\python.exe pipeline/analysis/fr_other_laws.py

This refreshes the generated CSV files and summary.json. The summary records
source hashes, extraction time, counts and limitations. Original cases are unchanged.
