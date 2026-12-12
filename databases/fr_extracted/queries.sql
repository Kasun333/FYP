-- Run these in fr_research.
SELECT case_id, case_name, judgment_date, court, outcome
FROM fr.judgment
WHERE case_id = 'SLLR-2017-X-sc-fr-63-2013-b5f0a772';

SELECT ordinal, issue, holding
FROM fr.legal_issue
WHERE case_id = 'SLLR-1983-V2-020'
ORDER BY ordinal;

-- Exact provision labels, with the statute and application supplied by the extractor.
SELECT j.case_id, j.case_name, l.statute, p.provision, l.application
FROM fr.law_provision AS p
JOIN fr.law AS l ON (l.case_id, l.ordinal) = (p.case_id, p.law_ordinal)
JOIN fr.judgment AS j ON j.case_id = p.case_id
WHERE p.provision = 'Article 12(1)'
ORDER BY j.case_id, l.ordinal, p.ordinal;

SELECT case_name, citation, treatment
FROM fr.case_citation
WHERE case_id = 'SLLR-1983-V2-020'
ORDER BY ordinal;


SELECT ordinal AS fact_number, fact
FROM fr.fact
WHERE case_id = 'SLLR-2017-X-sc-fr-63-2013-b5f0a772'
ORDER BY ordinal;