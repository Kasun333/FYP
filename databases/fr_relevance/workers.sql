-- Ephemeral job ownership plus durable flags for pairs rejected with HTTP 413.
CREATE TABLE IF NOT EXISTS fr_relevance.label_claim (
    dataset_id text NOT NULL,
    query_id text NOT NULL,
    result_id text NOT NULL,
    protocol_id text REFERENCES fr_relevance.protocol,
    owner uuid,
    expires_at timestamptz,
    oversized boolean NOT NULL DEFAULT false,
    PRIMARY KEY (dataset_id, query_id, result_id, protocol_id),
    FOREIGN KEY (dataset_id, query_id, result_id) REFERENCES fr_relevance.result,
    CHECK ((owner IS NULL) = (expires_at IS NULL)),
    CHECK (owner IS NOT NULL OR oversized)
);

CREATE INDEX IF NOT EXISTS result_label_order ON fr_relevance.result
    (dataset_id, md5(query_id || '/' || result_id), query_id, result_id);
