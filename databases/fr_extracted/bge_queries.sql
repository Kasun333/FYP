-- Run against fr_research. These queries only inspect the offline build.
SELECT * FROM retrieval.bge_build_health;

SELECT m.model_name, m.revision, m.dimensions, m.configuration,
       b.status, b.completed_at, b.verification
FROM retrieval.active_embedding a
JOIN retrieval.bge_build b USING (build_id)
JOIN retrieval.embedding_model m USING (model_version_id);

SELECT count(*) AS cases, min(vector_dims(embedding)) AS dimensions,
       min(vector_norm(embedding)) AS min_norm,
       max(vector_norm(embedding)) AS max_norm
FROM retrieval.active_bge_case;

SELECT count(*) AS chunks, max(content_token_count) AS max_content_tokens
FROM retrieval.active_bge_chunk;

SELECT case_id, chunk_count, content_token_count, extraction_sha256, facts_sha256
FROM retrieval.active_bge_case ORDER BY case_id;

-- Source offsets are zero-based Unicode character offsets, end-exclusive,
-- into bge_case.facts_text; fact_ordinals refer to the original extraction array.
SELECT ordinal, char_start, char_end, fact_ordinals, content_token_count, chunk_text
FROM retrieval.active_bge_chunk
WHERE case_id = 'SLLR-2019-X-sc-fr-198-2011-2701161c'
ORDER BY ordinal;

SELECT case_id, embedding
FROM retrieval.active_bge_case
WHERE case_id = 'SLLR-1983-V1-007';