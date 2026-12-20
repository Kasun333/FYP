CREATE SCHEMA IF NOT EXISTS fr_relevance;

CREATE TABLE IF NOT EXISTS fr_relevance.dataset (
    dataset_id text PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    recipe jsonb NOT NULL
);

-- Every judgment is also a query. Both sides of a pair refer to this frozen text.
CREATE TABLE IF NOT EXISTS fr_relevance.query (
    dataset_id text REFERENCES fr_relevance.dataset,
    case_id text NOT NULL,
    facts text NOT NULL CHECK (length(trim(facts)) > 0),
    excluded_case_ids text[] NOT NULL,
    PRIMARY KEY (dataset_id, case_id),
    CHECK (case_id = ANY(excluded_case_ids))
);

-- A missing method rank means this result was outside that method's top 25.
CREATE TABLE IF NOT EXISTS fr_relevance.result (
    dataset_id text NOT NULL,
    query_id text NOT NULL,
    result_id text NOT NULL,
    bm25_rank smallint CHECK (bm25_rank BETWEEN 1 AND 25),
    bm25_score double precision,
    bge_rank smallint CHECK (bge_rank BETWEEN 1 AND 25),
    bge_score double precision,
    hybrid_rank smallint CHECK (hybrid_rank BETWEEN 1 AND 25),
    hybrid_score double precision,
    PRIMARY KEY (dataset_id, query_id, result_id),
    FOREIGN KEY (dataset_id, query_id) REFERENCES fr_relevance.query,
    FOREIGN KEY (dataset_id, result_id) REFERENCES fr_relevance.query,
    UNIQUE (dataset_id, query_id, bm25_rank),
    UNIQUE (dataset_id, query_id, bge_rank),
    UNIQUE (dataset_id, query_id, hybrid_rank),
    CHECK (query_id <> result_id),
    CHECK (num_nonnulls(bm25_rank, bge_rank, hybrid_rank) > 0),
    CHECK ((bm25_rank IS NULL) = (bm25_score IS NULL)),
    CHECK ((bge_rank IS NULL) = (bge_score IS NULL)),
    CHECK ((hybrid_rank IS NULL) = (hybrid_score IS NULL))
);

CREATE OR REPLACE VIEW fr_relevance.pairs AS
SELECT r.*, q.facts AS query_facts, c.facts AS result_facts
FROM fr_relevance.result r
JOIN fr_relevance.query q ON (q.dataset_id,q.case_id) = (r.dataset_id,r.query_id)
JOIN fr_relevance.query c ON (c.dataset_id,c.case_id) = (r.dataset_id,r.result_id);

CREATE TABLE IF NOT EXISTS fr_relevance.protocol (
    protocol_id text PRIMARY KEY,
    model text NOT NULL,
    settings jsonb NOT NULL
);

-- Unjudged pairs have no label row. Grade 0 is an explicit judgment.
CREATE TABLE IF NOT EXISTS fr_relevance.label (
    dataset_id text NOT NULL,
    query_id text NOT NULL,
    result_id text NOT NULL,
    protocol_id text REFERENCES fr_relevance.protocol,
    grade smallint NOT NULL CHECK (grade BETWEEN 0 AND 3),
    relevance text GENERATED ALWAYS AS
        ((ARRAY['not relevant','partially relevant','relevant','highly relevant'])[grade+1]) STORED,
    justification text NOT NULL CHECK (length(trim(justification)) BETWEEN 1 AND 1000),
    response_id text NOT NULL,
    token_usage jsonb NOT NULL,
    labeled_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (dataset_id, query_id, result_id, protocol_id),
    FOREIGN KEY (dataset_id, query_id, result_id) REFERENCES fr_relevance.result
);
