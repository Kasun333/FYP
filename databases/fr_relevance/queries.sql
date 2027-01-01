-- Connect to the Neon database configured in .env. Choose a dataset_id if multiple builds exist.
SELECT d.dataset_id, d.created_at, count(DISTINCT r.query_id) AS queries,
       count(*) AS unique_pairs, count(bm25_rank) AS bm25_hits,
       count(bge_rank) AS bge_hits, count(hybrid_rank) AS combined_hits
FROM fr_relevance.dataset d JOIN fr_relevance.result r USING (dataset_id)
GROUP BY d.dataset_id ORDER BY d.created_at DESC;

-- Combined top 25 with any overlapping BM25 and BGE ranks.
SELECT query_id, result_id, bm25_rank, bge_rank, hybrid_rank, query_facts, result_facts
FROM fr_relevance.pairs
WHERE query_id = 'SLLR-1978-V1-013'
  AND hybrid_rank IS NOT NULL
  AND dataset_id = (SELECT dataset_id FROM fr_relevance.dataset ORDER BY created_at DESC LIMIT 1)
ORDER BY hybrid_rank;

-- Count each combined pair once even if both providers have labeled it.
SELECT r.dataset_id, count(*) AS combined_pairs,
       count(*) FILTER (WHERE NOT EXISTS (
           SELECT 1 FROM fr_relevance.label l
           WHERE (l.dataset_id,l.query_id,l.result_id) = (r.dataset_id,r.query_id,r.result_id)
       )) AS without_any_label
FROM fr_relevance.result r
WHERE r.hybrid_rank IS NOT NULL
GROUP BY r.dataset_id;

-- Coverage and progress for each labeling protocol that has started.
SELECT r.dataset_id, p.protocol_id, p.model, count(*) AS total,
       count(l.grade) AS labeled, count(*) - count(l.grade) AS pending,
       count(*) FILTER (WHERE l.grade IS NULL AND c.oversized) AS pending_oversized
FROM fr_relevance.result r CROSS JOIN fr_relevance.protocol p
LEFT JOIN fr_relevance.label l
  ON (l.dataset_id,l.query_id,l.result_id,l.protocol_id) =
     (r.dataset_id,r.query_id,r.result_id,p.protocol_id)
LEFT JOIN fr_relevance.label_claim c
  ON (c.dataset_id,c.query_id,c.result_id,c.protocol_id) =
     (r.dataset_id,r.query_id,r.result_id,p.protocol_id)
WHERE r.hybrid_rank IS NOT NULL
GROUP BY r.dataset_id, p.protocol_id, p.model;

-- Review grades and evidence. An absent grade means the pair has not been judged.
SELECT r.dataset_id, r.query_id, r.result_id, r.query_facts, r.result_facts,
       r.bm25_rank, r.bge_rank, r.hybrid_rank, l.protocol_id, p.model,
       l.grade, l.relevance, l.justification
FROM fr_relevance.pairs r
LEFT JOIN fr_relevance.label l USING (dataset_id,query_id,result_id)
LEFT JOIN fr_relevance.protocol p ON p.protocol_id = l.protocol_id
WHERE r.query_id = 'SLLR-1978-V1-013' AND r.hybrid_rank IS NOT NULL
ORDER BY r.dataset_id, l.protocol_id, r.hybrid_rank, r.result_id;

-- Compare independent judgments. Larger disagreements appear first.
SELECT g.dataset_id, g.query_id, g.result_id,
       g.protocol_id AS groq_protocol, g.grade AS groq_grade, g.justification AS groq_reason,
       m.protocol_id AS gemini_protocol, m.grade AS gemini_grade, m.justification AS gemini_reason
FROM fr_relevance.label g
JOIN fr_relevance.protocol gp ON gp.protocol_id = g.protocol_id
JOIN fr_relevance.label m USING (dataset_id,query_id,result_id)
JOIN fr_relevance.protocol mp ON mp.protocol_id = m.protocol_id
WHERE gp.model = 'openai/gpt-oss-120b' AND mp.model = 'gemini-3.1-flash-lite'
ORDER BY abs(g.grade - m.grade) DESC, g.query_id, g.result_id
LIMIT 100;

-- Parallel worker activity after workers.sql has been installed.
SELECT dataset_id, protocol_id,
       count(*) FILTER (WHERE expires_at > now()) AS active_claims,
       count(*) FILTER (WHERE expires_at <= now()) AS expired_claims,
       count(*) FILTER (WHERE oversized AND owner IS NULL) AS deferred_413
FROM fr_relevance.label_claim
GROUP BY dataset_id, protocol_id;
