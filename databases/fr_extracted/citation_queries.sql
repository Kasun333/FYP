-- Connect to fr_research. The published citation and internal ID refer to the same case.
SELECT source_case_id, ordinal, case_name, citation, treatment,
       cited_case_id, resolution_status, resolution_method
FROM fr.resolved_case_citation
WHERE source_case_id = 'SLLR-1995-V1-028'
ORDER BY ordinal;

-- Find a case by its published citation (year, volume, starting page).
SELECT a.*, j.has_extraction, j.pdf_path
FROM fr.case_identifier_alias a
JOIN fr.case_identity j USING (case_id)
WHERE identifier_key = 'SriLR:1993:1:163';

-- Every linked occurrence of Elasinghe, regardless of citation/name spelling.
SELECT source_case_id, case_name, citation, treatment
FROM fr.resolved_case_citation
WHERE cited_case_id = 'SLLR-1993-V1-017' AND source_current
ORDER BY source_case_id, ordinal;

-- Uncertain/missing links remain visible for review.
SELECT source_case_id, ordinal, case_name, citation, reason, candidate_case_ids
FROM fr.resolved_case_citation
WHERE resolution_status IN ('needs_review', 'unresolved')
ORDER BY source_case_id, ordinal;

SELECT resolution_status, count(*) AS citation_occurrences
FROM fr.resolved_case_citation
GROUP BY resolution_status
ORDER BY resolution_status;

-- PDF-only targets copied into FR/pdfs/new; these are not embedded cases.
SELECT case_id, case_name, pdf_path, source_pdf_path
FROM fr.case_identity
WHERE NOT has_extraction AND pdf_path LIKE '%/pdfs/new/%'
ORDER BY case_id;
