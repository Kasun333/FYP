-- Run in the Neon SQL Editor on the database containing fr and retrieval.
SELECT (SELECT count(*) FROM fr.judgment) AS judgments,
       (SELECT count(*) FROM fr.resolved_case_citation) AS citations,
       (SELECT count(*) FROM retrieval.active_bm25_document) AS bm25_documents;

SELECT 'BGE-M3 facts' AS representation, count(*) AS vectors, min(vector_dims(embedding)) AS dimensions
FROM retrieval.active_bge_case
UNION ALL SELECT 'BGE-M3 chunks', count(*), min(vector_dims(embedding)) FROM retrieval.active_bge_chunk
UNION ALL SELECT 'Legal-BERT facts', count(*), min(vector_dims(embedding)) FROM retrieval.active_legalbert_fact_case
UNION ALL SELECT 'Legal-BERT chunks', count(*), min(vector_dims(embedding)) FROM retrieval.active_legalbert_fact_chunk
UNION ALL SELECT 'Legal-BERT issues', count(*), min(vector_dims(embedding)) FROM retrieval.active_legalbert_issue;

SELECT a.build_id, octet_length(f.content) AS bytes,
       coalesce(encode(sha256(f.content), 'hex') = b.artifact_sha256, false) AS checksum_ok
FROM retrieval.active_bm25 a JOIN retrieval.bm25_build b USING (build_id)
LEFT JOIN retrieval.bm25_artifact f USING (build_id);
