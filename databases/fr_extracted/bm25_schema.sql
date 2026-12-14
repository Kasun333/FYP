-- Independent versioning: the existing BGE schema checksum remains unchanged.
CREATE TABLE retrieval.bm25_schema_version (version integer PRIMARY KEY, checksum text NOT NULL);
CREATE TABLE retrieval.bm25_build (
    build_id text PRIMARY KEY,
    bge_build_id text NOT NULL REFERENCES retrieval.bge_build,
    corpus_sha256 text NOT NULL,
    configuration jsonb NOT NULL,
    artifact_path text NOT NULL,
    artifact_sha256 text NOT NULL CHECK (length(artifact_sha256) = 64),
    document_count integer NOT NULL CHECK (document_count > 0),
    token_count bigint NOT NULL CHECK (token_count > 0),
    vocabulary_size integer NOT NULL CHECK (vocabulary_size > 0),
    average_document_length double precision NOT NULL CHECK (average_document_length > 0),
    verification jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
-- Snapshot IDs are not foreign keys to mutable source rows (see bge_schema.sql).
CREATE TABLE retrieval.bm25_document (
    build_id text REFERENCES retrieval.bm25_build,
    ordinal integer NOT NULL CHECK (ordinal >= 0),
    case_id text NOT NULL,
    extraction_sha256 text NOT NULL,
    facts_sha256 text NOT NULL,
    tokens_sha256 text NOT NULL,
    token_count integer NOT NULL CHECK (token_count > 0),
    PRIMARY KEY (build_id, ordinal),
    UNIQUE (build_id, case_id)
);
CREATE TABLE retrieval.active_bm25 (
    name text PRIMARY KEY CHECK (name = 'bm25_facts'),
    build_id text NOT NULL REFERENCES retrieval.bm25_build
);
CREATE VIEW retrieval.bm25_build_health AS
WITH current_facts AS (
    SELECT case_id, encode(sha256(convert_to(string_agg(fact, E'\n' ORDER BY ordinal), 'UTF8')), 'hex') AS facts_sha256
    FROM fr.fact GROUP BY case_id
)
SELECT b.build_id, b.document_count,
    (SELECT count(*) FROM retrieval.bm25_document d WHERE d.build_id = b.build_id) AS stored_documents,
    EXISTS (SELECT 1 FROM retrieval.active_embedding a JOIN retrieval.bge_build_health h USING (build_id)
            WHERE a.name = 'bge_facts' AND a.build_id = b.bge_build_id AND h.source_current)
    AND b.document_count = (SELECT count(*) FROM fr.judgment)
    AND b.document_count = (SELECT count(*) FROM retrieval.bm25_document d WHERE d.build_id = b.build_id)
    AND NOT EXISTS (
        SELECT 1 FROM retrieval.bm25_document d
        LEFT JOIN fr.judgment j USING (case_id) LEFT JOIN current_facts f USING (case_id)
        WHERE d.build_id = b.build_id AND
        (j.case_id IS NULL OR f.case_id IS NULL OR j.extraction_sha256 <> d.extraction_sha256 OR f.facts_sha256 <> d.facts_sha256)
    ) AS source_current
FROM retrieval.bm25_build b;
CREATE VIEW retrieval.active_bm25_document AS
SELECT d.* FROM retrieval.bm25_document d
JOIN retrieval.active_bm25 a USING (build_id)
JOIN retrieval.bm25_build_health h USING (build_id)
WHERE a.name = 'bm25_facts' AND h.source_current;
