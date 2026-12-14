-- Run in fr_research. These queries work with real[] and pgvector.
SELECT * FROM retrieval.legalbert_build_health ORDER BY active DESC, build_id;

SELECT (SELECT count(*) FROM retrieval.active_legalbert_fact_case) AS cases,
       (SELECT count(*) FROM retrieval.active_legalbert_fact_chunk) AS chunks,
       (SELECT count(*) FROM retrieval.active_legalbert_issue) AS questions;

SELECT b.build_id, m.model_name, m.revision, m.dimensions, v.storage, b.corpus_sha256
FROM retrieval.active_legalbert a
JOIN retrieval.legalbert_build b USING (build_id)
JOIN retrieval.embedding_model m USING (model_version_id)
CROSS JOIN retrieval.legalbert_schema_version v;

-- Read a case and its ordered fact spans.
SELECT case_id, chunk_count, issue_count, content_token_count, embedding
FROM retrieval.active_legalbert_fact_case ORDER BY case_id LIMIT 1;

SELECT case_id, ordinal, fact_ordinals, char_start, char_end, chunk_text
FROM retrieval.active_legalbert_fact_chunk
WHERE case_id = (SELECT min(case_id) FROM retrieval.active_legalbert_fact_case)
ORDER BY ordinal;

-- Holdings are available through the source join and excluded from model inputs.
SELECT i.case_id, i.ordinal, i.issue_text, s.holding, i.embedding
FROM retrieval.active_legalbert_issue i
JOIN fr.legal_issue s USING (case_id, ordinal)
ORDER BY i.case_id, i.ordinal LIMIT 3;

-- Zero questions is a valid extraction.
SELECT case_id FROM retrieval.active_legalbert_fact_case WHERE issue_count = 0;
