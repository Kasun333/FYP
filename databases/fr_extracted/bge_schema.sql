-- Derived snapshots deliberately retain case_id without a foreign key to fr.judgment:
-- the source importer deletes/reinserts changed rows. Source hashes gate active views.
CREATE SCHEMA retrieval;
CREATE TABLE retrieval.schema_version (
    version integer PRIMARY KEY,
    checksum text NOT NULL
);
CREATE TABLE retrieval.embedding_model (
    model_version_id text PRIMARY KEY,
    model_name text NOT NULL,
    revision text NOT NULL,
    dimensions integer NOT NULL CHECK (dimensions > 0),
    configuration jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE retrieval.bge_build (
    build_id text PRIMARY KEY,
    model_version_id text NOT NULL REFERENCES retrieval.embedding_model,
    corpus_sha256 text NOT NULL,
    expected_cases integer NOT NULL CHECK (expected_cases > 0),
    expected_chunks integer NOT NULL CHECK (expected_chunks >= expected_cases),
    status text NOT NULL CHECK (status IN ('building', 'ready')),
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    verification jsonb
);
CREATE TABLE retrieval.bge_case (
    build_id text REFERENCES retrieval.bge_build,
    case_id text NOT NULL,
    extraction_sha256 text NOT NULL CHECK (length(extraction_sha256) = 64),
    facts_sha256 text NOT NULL CHECK (length(facts_sha256) = 64),
    facts_text text NOT NULL,
    chunk_count integer NOT NULL CHECK (chunk_count > 0),
    content_token_count integer NOT NULL CHECK (content_token_count > 0),
    embedding vector(1024) NOT NULL,
    embedding_sha256 text NOT NULL CHECK (length(embedding_sha256) = 64),
    PRIMARY KEY (build_id, case_id),
    CHECK (abs(vector_norm(embedding) - 1.0) < 0.0001)
);
CREATE TABLE retrieval.bge_chunk (
    build_id text NOT NULL,
    case_id text NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal > 0),
    char_start integer NOT NULL CHECK (char_start >= 0),
    char_end integer NOT NULL CHECK (char_end > char_start),
    fact_ordinals integer[] NOT NULL,
    chunk_text text NOT NULL,
    text_sha256 text NOT NULL CHECK (length(text_sha256) = 64),
    content_token_count integer NOT NULL CHECK (content_token_count > 0),
    embedding vector(1024) NOT NULL,
    embedding_sha256 text NOT NULL CHECK (length(embedding_sha256) = 64),
    PRIMARY KEY (build_id, case_id, ordinal),
    FOREIGN KEY (build_id, case_id) REFERENCES retrieval.bge_case ON DELETE CASCADE,
    CHECK (abs(vector_norm(embedding) - 1.0) < 0.0001)
);
CREATE TABLE retrieval.active_embedding (
    name text PRIMARY KEY CHECK (name = 'bge_facts'),
    build_id text NOT NULL REFERENCES retrieval.bge_build
);
CREATE VIEW retrieval.bge_build_health AS
SELECT b.build_id, b.status, b.expected_cases, b.expected_chunks,
       (SELECT count(*) FROM retrieval.bge_case c WHERE c.build_id = b.build_id) AS stored_cases,
       (SELECT count(*) FROM retrieval.bge_chunk c WHERE c.build_id = b.build_id) AS stored_chunks,
       b.status = 'ready'
       AND b.expected_cases = (SELECT count(*) FROM fr.judgment)
       AND b.expected_cases = (SELECT count(*) FROM retrieval.bge_case c WHERE c.build_id = b.build_id)
       AND NOT EXISTS (
           SELECT 1 FROM retrieval.bge_case c LEFT JOIN fr.judgment j USING (case_id)
           WHERE c.build_id = b.build_id
             AND (j.case_id IS NULL OR j.extraction_sha256 <> c.extraction_sha256)
       ) AS source_current
FROM retrieval.bge_build b;
CREATE VIEW retrieval.active_bge_case AS
SELECT c.* FROM retrieval.bge_case c
JOIN retrieval.active_embedding a ON a.build_id = c.build_id
JOIN retrieval.bge_build_health h ON h.build_id = c.build_id
WHERE a.name = 'bge_facts' AND h.source_current;
CREATE VIEW retrieval.active_bge_chunk AS
SELECT c.* FROM retrieval.bge_chunk c
JOIN retrieval.active_embedding a ON a.build_id = c.build_id
JOIN retrieval.bge_build_health h ON h.build_id = c.build_id
WHERE a.name = 'bge_facts' AND h.source_current;
