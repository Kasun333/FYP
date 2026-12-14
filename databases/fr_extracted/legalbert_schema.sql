-- Versioned independently of the existing retrieval and BM25 migrations.
CREATE TABLE retrieval.legalbert_schema_version (
    version integer PRIMARY KEY,
    storage text NOT NULL CHECK (storage IN ('pgvector', 'array')),
    checksum text NOT NULL
);
CREATE TABLE retrieval.legalbert_build (
    build_id text PRIMARY KEY,
    model_version_id text NOT NULL REFERENCES retrieval.embedding_model,
    corpus_sha256 text NOT NULL,
    expected_cases integer NOT NULL CHECK (expected_cases > 0),
    expected_chunks integer NOT NULL CHECK (expected_chunks >= expected_cases),
    expected_issues integer NOT NULL CHECK (expected_issues >= 0),
    status text NOT NULL DEFAULT 'building' CHECK (status IN ('building','ready')),
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    verification jsonb
);

-- Preserve historical builds when the importer replaces a judgment.
CREATE TABLE retrieval.legalbert_fact_case (
    build_id text REFERENCES retrieval.legalbert_build,
    case_id text NOT NULL,
    extraction_sha256 text NOT NULL,
    facts_sha256 text NOT NULL,
    facts_text text NOT NULL,
    chunk_count integer NOT NULL CHECK (chunk_count > 0),
    issue_count integer NOT NULL CHECK (issue_count >= 0),
    content_token_count integer NOT NULL CHECK (content_token_count > 0),
    embedding vector(768) NOT NULL CHECK (abs(vector_norm(embedding)-1) < 0.0001),
    embedding_sha256 text NOT NULL,
    PRIMARY KEY (build_id, case_id)
);
CREATE TABLE retrieval.legalbert_fact_chunk (
    build_id text NOT NULL,
    case_id text NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal > 0),
    char_start integer NOT NULL CHECK (char_start >= 0),
    char_end integer NOT NULL CHECK (char_end > char_start),
    fact_ordinals integer[] NOT NULL,
    chunk_text text NOT NULL,
    text_sha256 text NOT NULL,
    content_token_count integer NOT NULL CHECK (content_token_count BETWEEN 1 AND 510),
    embedding vector(768) NOT NULL CHECK (abs(vector_norm(embedding)-1) < 0.0001),
    embedding_sha256 text NOT NULL,
    PRIMARY KEY (build_id, case_id, ordinal),
    FOREIGN KEY (build_id, case_id) REFERENCES retrieval.legalbert_fact_case ON DELETE CASCADE
);
CREATE TABLE retrieval.legalbert_issue (
    build_id text NOT NULL,
    case_id text NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal > 0),
    issue_text text NOT NULL,
    text_sha256 text NOT NULL,
    content_token_count integer NOT NULL CHECK (content_token_count > 0),
    embedding vector(768) NOT NULL CHECK (abs(vector_norm(embedding)-1) < 0.0001),
    embedding_sha256 text NOT NULL,
    PRIMARY KEY (build_id, case_id, ordinal),
    FOREIGN KEY (build_id, case_id) REFERENCES retrieval.legalbert_fact_case ON DELETE CASCADE
);
CREATE TABLE retrieval.active_legalbert (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    build_id text NOT NULL REFERENCES retrieval.legalbert_build
);
CREATE VIEW retrieval.legalbert_build_health AS
SELECT b.build_id, b.status, b.expected_cases, b.expected_chunks, b.expected_issues,
       counts.*, a.build_id IS NOT NULL AS active,
       b.status = 'ready' AND counts.stored_cases = b.expected_cases
       AND counts.stored_chunks = b.expected_chunks AND counts.stored_issues = b.expected_issues
       AND b.expected_cases = (SELECT count(*) FROM fr.judgment)
       AND NOT EXISTS (
           SELECT 1 FROM retrieval.legalbert_fact_case c LEFT JOIN fr.judgment j USING (case_id)
           WHERE c.build_id = b.build_id AND j.extraction_sha256 IS DISTINCT FROM c.extraction_sha256
       ) AS source_current
FROM retrieval.legalbert_build b LEFT JOIN retrieval.active_legalbert a USING (build_id)
CROSS JOIN LATERAL (
    SELECT (SELECT count(*) FROM retrieval.legalbert_fact_case c WHERE c.build_id=b.build_id) stored_cases,
           (SELECT count(*) FROM retrieval.legalbert_fact_chunk c WHERE c.build_id=b.build_id) stored_chunks,
           (SELECT count(*) FROM retrieval.legalbert_issue i WHERE i.build_id=b.build_id) stored_issues
) counts;

CREATE VIEW retrieval.active_legalbert_fact_case AS
SELECT c.* FROM retrieval.legalbert_fact_case c JOIN retrieval.legalbert_build_health h USING (build_id)
WHERE h.active AND h.source_current;
CREATE VIEW retrieval.active_legalbert_fact_chunk AS
SELECT c.* FROM retrieval.legalbert_fact_chunk c JOIN retrieval.legalbert_build_health h USING (build_id)
WHERE h.active AND h.source_current;
CREATE VIEW retrieval.active_legalbert_issue AS
SELECT i.* FROM retrieval.legalbert_issue i JOIN retrieval.legalbert_build_health h USING (build_id)
WHERE h.active AND h.source_current;
