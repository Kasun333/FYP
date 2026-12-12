-- Run in VS Code's PostgreSQL SQL editor connected to constitution_research.

-- Browse the Constitution-only dataset and its coverage.
SELECT r.imported_at, r.coverage_checked_on, r.earliest_snapshot, r.counts, r.completeness
FROM constitution.dataset_revision r JOIN constitution.active_dataset USING (revision_id);
SELECT * FROM constitution.amendments ORDER BY amendment_number;
SELECT * FROM constitution.fr_article_versions ORDER BY article, valid_from;

-- Janapriya incident date: returns HISTORICAL_COVERAGE_GAP with null text.
-- No projection of a 2001/2022 snapshot back into 1992.
SELECT constitution.article_at('12', DATE '1992-07-27', ARRAY['1']);

-- Display a result as an ordinary row instead of a single JSON cell.
SELECT r->>'status' AS status, r->>'text' AS article_text,
       r->>'valid_from' AS valid_from, r->>'valid_until' AS valid_until,
       r->'baseline' AS source_snapshot, r->>'confidence' AS confidence,
       r->'temporal_cautions' AS conditions_to_review
FROM (SELECT constitution.article_at('12', DATE '2009-03-18', ARRAY['1']) AS r) q;

-- Nested paragraph and deferred commencement examples.
SELECT constitution.article_at('14', DATE '2023-01-01', ARRAY['1','a']);
SELECT constitution.article_at('46', DATE '2015-05-15', ARRAY['1']);

-- Amendment boundary: the two dates select different Article 137 wordings.
SELECT d, constitution.article_at('137', d)->>'text' AS wording
FROM (VALUES (DATE '2026-09-24'), (DATE '2026-09-25')) AS dates(d);

-- Entire Constitution on an incident date; keep statuses alongside the wording.
SELECT p.label, p.kind, constitution.article_at(p.provision_key, DATE '2023-01-01') AS result
FROM constitution.provision p JOIN constitution.active_dataset USING(revision_id)
ORDER BY p.kind, p.label;

-- Inspect original evidence for dates, dependencies and amendment application.
SELECT i.instrument_id, i.provision_key, i.enacted_on, i.effective_from,
       i.default_date_rule, i.effective_basis, a.status, a.detail
FROM constitution.amendment_instruction i
JOIN constitution.application_audit a USING(revision_id,event_id)
JOIN constitution.active_dataset d USING(revision_id)
ORDER BY i.enacted_on, i.sequence;
SELECT t.* FROM constitution.transitional_provision t JOIN constitution.active_dataset USING(revision_id);
SELECT c.* FROM constitution.temporal_caution c JOIN constitution.active_dataset USING(revision_id);
SELECT c.from_snapshot, c.to_snapshot, c.comparison, count(*)
FROM constitution.snapshot_comparison c JOIN constitution.active_dataset USING(revision_id)
GROUP BY c.from_snapshot, c.to_snapshot, c.comparison ORDER BY c.from_snapshot, c.comparison;

-- Reproducibility: pass the full revision_id as the fourth argument.
-- SELECT constitution.article_at('12', DATE '2009-03-18', ARRAY['1'], '<revision_id>');

SELECT
    result->>'text' AS article_11,
    result->>'status' AS status,
    result->>'confidence' AS confidence,
    result->'baseline' AS source_snapshot
FROM (
    SELECT constitution.article_at('109', DATE '1998-01-01') AS result
) q;

SELECT
    amendment_number,
    certified_on,
    EXTRACT(YEAR FROM certified_on)::integer AS amendment_year
FROM constitution.amendments
WHERE amendment_number = 17;

-- Early research chain using the supplied summaries (1–16) and principal reference PDF.
-- PROVISIONAL_REFERENCE_TEXT does not establish the wording's legal applicability.
SELECT
    result->>'text' AS article_109_reference_wording,
    result->>'status' AS status,
    result->>'confidence' AS confidence,
    result->'summary_changes_mentioning_article' AS reported_changes,
    result->'unresolved_scope' AS missing_evidence,
    result->'assumptions' AS assumptions,
    result->'source_reference' AS source_reference
FROM (
    SELECT constitution.article_research_at('109', DATE '1998-01-01') AS result
) q;

SELECT * FROM constitution.early_amendment_chain ORDER BY amendment_number, change_ordinal;
SELECT * FROM constitution.early_chain_periods ORDER BY assumed_from;

-- Article 18 has a reported change: exact replacement wording is not supplied by summaries.
SELECT constitution.article_research_at('18', DATE '1998-01-01');

-- Supplied summary returned as display text when exact article wording is unavailable.
SELECT result->>'text' AS article_157a_summary,
       result->>'status' AS status,
       result->>'text_representation' AS text_representation,
       result->'text_sources' AS summary_sources
FROM (SELECT constitution.article_research_at('157A', DATE '1985-01-01') AS result) q;

-- Keep Article 33's reference text, then append dated amendment summary notes.
SELECT result->>'text' AS article_33_with_summary_notes,
       result->>'status' AS status,
       result->'source_reference' AS sources
FROM (SELECT constitution.article_research_at('33', DATE '1985-01-01') AS result) q;

SELECT
    result->>'text' AS article_109,
    result->>'status' AS status,
    result->'source_reference' AS source
FROM (
    SELECT constitution.article_research_at(
        '33', DATE '1985-01-01'
    ) AS result
) q;

SELECT constitution.article_research_at(
    '12', DATE '1979-01-01', ARRAY['1']
);