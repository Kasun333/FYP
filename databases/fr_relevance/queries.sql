-- Connect to the Neon database configured in .env. Choose a dataset_id if multiple builds exist.
SELECT d.dataset_id, d.created_at, count(DISTINCT r.query_id) AS queries,
       count(*) AS unique_pairs, count(bm25_rank) AS bm25_hits,
       count(bge_rank) AS bge_hits, count(hybrid_rank) AS combined_hits
FROM fr_relevance.dataset d JOIN fr_relevance.result r USING (dataset_id)
GROUP BY d.dataset_id ORDER BY d.created_at DESC;

-- All candidates for a query. Add AND hybrid_rank IS NOT NULL for just Combined.
SELECT query_id, result_id, bm25_rank, bge_rank, hybrid_rank, query_facts, result_facts
FROM fr_relevance.pairs
WHERE query_id = 'SLLR-1978-V1-013'
  AND dataset_id = (SELECT dataset_id FROM fr_relevance.dataset ORDER BY created_at DESC LIMIT 1)
ORDER BY hybrid_rank NULLS LAST, bm25_rank NULLS LAST, bge_rank;

-- Coverage and progress for each labeling protocol that has started.
SELECT r.dataset_id, p.protocol_id, p.model, count(*) AS total,
       count(l.grade) AS labeled, count(*) - count(l.grade) AS pending
FROM fr_relevance.result r CROSS JOIN fr_relevance.protocol p
LEFT JOIN fr_relevance.label l
  ON (l.dataset_id,l.query_id,l.result_id,l.protocol_id) =
     (r.dataset_id,r.query_id,r.result_id,p.protocol_id)
GROUP BY r.dataset_id, p.protocol_id, p.model;

-- Review grades and evidence. An absent grade means the pair has not been judged.
SELECT r.dataset_id, r.query_id, r.result_id, r.query_facts, r.result_facts,
       r.bm25_rank, r.bge_rank, r.hybrid_rank, l.protocol_id,
       l.grade, l.relevance, l.justification
FROM fr_relevance.pairs r
LEFT JOIN fr_relevance.label l USING (dataset_id,query_id,result_id)
WHERE r.query_id = 'SLLR-1978-V1-013'
ORDER BY r.dataset_id, l.protocol_id, r.hybrid_rank NULLS LAST, r.result_id;
