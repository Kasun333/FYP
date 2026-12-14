-- Connect to fr_research. These queries inspect the offline index registry.
SELECT b.build_id, b.document_count, b.token_count, b.vocabulary_size,
       b.average_document_length, h.source_current, b.artifact_path,
       b.artifact_sha256, b.created_at
FROM retrieval.bm25_build b
JOIN retrieval.active_bm25 a USING (build_id)
JOIN retrieval.bm25_build_health h USING (build_id);

-- Case mapping (only returned when the database sources are current).
SELECT d.ordinal, d.case_id, j.case_name, d.token_count, d.facts_sha256
FROM retrieval.active_bm25_document d JOIN fr.judgment j USING (case_id)
ORDER BY d.ordinal;

-- Both methods use the same corpus identity and case IDs.
SELECT m.build_id AS bm25_build, m.bge_build_id,
       m.corpus_sha256 = b.corpus_sha256 AS same_corpus,
       m.document_count AS bm25_cases, b.expected_cases AS bge_cases
FROM retrieval.bm25_build m JOIN retrieval.active_bm25 a USING (build_id)
JOIN retrieval.bge_build b ON b.build_id = m.bge_build_id;

SELECT b.configuration, b.verification
FROM retrieval.bm25_build b JOIN retrieval.active_bm25 a USING (build_id);

-- Full BM25 term statistics are in the local JSON artifact, not SQL tables.
-- Run build_bm25.py verify to check that artifact and current JSON source files.

WITH case_index AS (
    SELECT
        d.case_id,
        d.ordinal,
        pg_read_file(
            'C:/Users/User/Desktop/FYP/' || b.artifact_path
        )::jsonb AS index_data
    FROM retrieval.active_bm25_document d
    JOIN retrieval.bm25_build b USING (build_id)
    WHERE d.case_id = 'SLLR-1983-V2-010'
)
SELECT
    c.case_id,
    t.key AS token,
    t.value::integer AS token_count
FROM case_index c
CROSS JOIN LATERAL jsonb_each_text(
    c.index_data -> 'term_frequencies' -> c.ordinal
) AS t
ORDER BY token_count DESC, token;