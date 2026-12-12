FR CASE ARTICLES AND CONSTITUTION DATABASE COVERAGE

Start with fr_case_incident_years.csv for one row per case.
Open fr_case_articles.csv for one row per article/subarticle reference and its
database checks. Both files open in Excel or a VS Code CSV viewer.

Scope: only candidate FR claim/decision articles, including the headnote's primary
issues and findings. These are machine-extracted candidates for legal review,
not a verified assertion that every listed provision was applied by the court.
Some FR-selected documents may be procedural or misclassified. They remain in
the case summary even when no primary constitutional article is identified.

HOW TO READ THE MAIN COLUMNS

case_id / case_name: stable dataset identifier and case title.
incident_year / incident_date: alleged event year/date, when identifiable.
report_year: publication/report year; never substituted for the incident year.
incident_date_status:
  SOURCE_PASSAGE_CHECKED: an explicit evidence-checked date override was supplied.
  CANDIDATE_REQUIRES_REVIEW: extracted event dates agree on one year; verify them.
  MULTIPLE_YEARS_REQUIRES_REVIEW: conflicting/multiple years; year left blank.
  NOT_IDENTIFIED: no usable incident evidence; year left blank.
incident_year_candidates: all candidate event years, including conflicting ones.
article_reference: e.g. 12(1), 14(1)(g), or 126.
provision_key: database key, e.g. s12; sub_path stores the separate child path.
article_roles: evidence from the headnote, claim, or decision.
application_verification: all automatic article matches require legal review.
citation_normalization: any OCR/formatting repairs used to identify the reference.
db_article_present: whether the parent article exists in the imported revision.
db_subarticle_present_any_version: whether the exact child path exists anywhere
  in the stored versions/reference text. NOT_REQUESTED means a whole article.
  NO can reflect source OCR errors, extraction errors or a database omission.
date_check_basis:
  INCIDENT_DATE: checked the candidate/reviewed incident date.
  FULL_INCIDENT_YEAR_BOUNDARIES: checked the entire candidate year by testing
    year endpoints and all stored version start/end and certification boundaries.
  NOT_CHECKED_NO_RESOLVED_INCIDENT_YEAR: no date applicability claim is made.
strict_statuses: results from constitution.article_at.
research_statuses: results from constitution.article_research_at.
  HISTORICAL_COVERAGE_GAP means strict historical text is not established.
  PROVISIONAL_REFERENCE_TEXT means research reference wording is available.
  REFERENCE_TEXT_WITH_SUMMARIES means reference text with appended summary notes.
  SUB_PROVISION_NOT_FOUND means the requested child path was not returned.
  IN_FORCE is the database lookup status; read its confidence and caveats too.
  Blank statuses mean the incident year/date could not be resolved.
*_text_available_for_period: ALL_CHECKED_DATES, SOME_CHECKED_DATES, NONE or
  NOT_CHECKED. Availability is not proof of legal correctness or applicability.
*_confidence / database_warnings: confidence, coverage gaps and source limitations.
incident_evidence / article_evidence: passages to review against the case PDF.
evidence_pdf_pages: source PDF page numbers (not necessarily printed report pages).
database_revision / coverage_checked_on: imported dataset identity and its recorded
  coverage date. summary.json separately records when this report was generated.

The case summary counts article references, including separately cited children;
it does not count unique parent articles. A zero reference count means no primary
article could be identified automatically, not proof that none was involved.

AUDIT AND REPRODUCIBILITY

fr_case_article_evidence.jsonl retains all source passages, character offsets,
printed/PDF pages, date candidates, excluded citation counts, and individual
database date checks. summary.json records input SHA-256 hashes and totals.

From C:\Users\User\Desktop\FYP, with local PostgreSQL running:
  .\legislation\.venv\Scripts\python.exe pipeline/analysis/fr_case_articles.py

Rerunning refreshes the four generated reports. The database connection is read
only; no cases are imported and no Constitution data is changed. Add a reviewed
incident date to pipeline/analysis/fr_case_incident_overrides.csv with an exact
supporting phrase and a reason, then rerun. The phrase is checked against the case.

EXAMPLE

JANAPRIYA v. SRI JAYAWARDENAPURA GENERAL HOSPITAL AND OTHER(S)
  Case ID: SLLR-2003-V1-030
  Report year: 2003
  Challenged ministerial direction: 1992-07-27
  Claim/decision article candidate: 12(1)
  Parent article and subarticle: present in the database
  Strict historical lookup: HISTORICAL_COVERAGE_GAP
  Research lookup: PROVISIONAL_REFERENCE_TEXT

The 2003 report year is not used to select the Constitution version for this event.
The provisional reference result is not presented as established 1992 legal text.
