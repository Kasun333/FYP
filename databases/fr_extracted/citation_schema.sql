-- Identity records represent extracted cases and PDF-only cited judgments.
CREATE TABLE IF NOT EXISTS fr.case_identity (
    case_id text PRIMARY KEY,
    case_name text NOT NULL,
    has_extraction boolean NOT NULL,
    source_pdf_path text NOT NULL,
    pdf_path text,
    pdf_sha256 text NOT NULL,
    identity_sha256 text NOT NULL,
    source_file_sha256 text
);
CREATE TABLE IF NOT EXISTS fr.case_identifier_alias (
    identifier_key text NOT NULL,
    case_id text NOT NULL,
    citation text NOT NULL,
    evidence jsonb NOT NULL,
    PRIMARY KEY (identifier_key, case_id)
);
CREATE TABLE IF NOT EXISTS fr.case_citation_resolution (
    source_case_id text NOT NULL,
    ordinal integer NOT NULL,
    cited_case_id text,
    resolution_status text NOT NULL,
    resolution_method text,
    reason text NOT NULL,
    candidate_case_ids text[] NOT NULL,
    citation_sha256 text NOT NULL CHECK (length(citation_sha256) = 64),
    source_extraction_sha256 text NOT NULL,
    target_identity_sha256 text,
    PRIMARY KEY (source_case_id, ordinal),
    FOREIGN KEY (source_case_id, ordinal) REFERENCES fr.case_citation ON DELETE CASCADE,
    CHECK ((resolution_status = 'matched') = (cited_case_id IS NOT NULL)),
    CHECK (cited_case_id IS NULL OR cited_case_id <> source_case_id)
);
-- Migrate the initial FR-only mapping. The caller replaces derived rows in the
-- same transaction; the base extraction schema and all retrieval rows are intact.
INSERT INTO fr.case_identity
SELECT case_id, COALESCE(case_name, case_id), true, COALESCE(pdf_path, ''), pdf_path,
       COALESCE(pdf_sha256, ''), extraction_sha256, extraction_sha256
FROM fr.judgment ON CONFLICT (case_id) DO NOTHING;
ALTER TABLE fr.case_identifier_alias DROP CONSTRAINT IF EXISTS case_identifier_alias_case_id_fkey;
ALTER TABLE fr.case_identifier_alias ADD CONSTRAINT case_identifier_alias_case_id_fkey
    FOREIGN KEY (case_id) REFERENCES fr.case_identity ON DELETE CASCADE;
ALTER TABLE fr.case_citation_resolution DROP CONSTRAINT IF EXISTS case_citation_resolution_cited_case_id_fkey;
ALTER TABLE fr.case_citation_resolution ADD CONSTRAINT case_citation_resolution_cited_case_id_fkey
    FOREIGN KEY (cited_case_id) REFERENCES fr.case_identity ON DELETE CASCADE;
ALTER TABLE fr.case_citation_resolution DROP CONSTRAINT IF EXISTS case_citation_resolution_resolution_status_check;
ALTER TABLE fr.case_citation_resolution ADD CONSTRAINT case_citation_resolution_resolution_status_check
    CHECK (resolution_status IN ('matched','needs_review','unresolved','out_of_scope'));
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='fr'
               AND table_name='case_citation_resolution' AND column_name='target_extraction_sha256') THEN
        ALTER TABLE fr.case_citation_resolution RENAME COLUMN target_extraction_sha256 TO target_identity_sha256;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS case_citation_resolution_target_idx ON fr.case_citation_resolution(cited_case_id);
CREATE TABLE IF NOT EXISTS fr.citation_resolution_build (
    singleton boolean PRIMARY KEY CHECK (singleton),
    payload jsonb NOT NULL
);
CREATE OR REPLACE VIEW fr.resolved_case_citation AS
SELECT c.case_id AS source_case_id, c.ordinal, c.case_name, c.citation, c.treatment,
       CASE WHEN r.source_extraction_sha256 = s.extraction_sha256
                 AND (r.cited_case_id IS NULL OR
                      (r.target_identity_sha256 = t.identity_sha256 AND
                       (NOT t.has_extraction OR tj.extraction_sha256 = t.identity_sha256)))
            THEN r.cited_case_id END AS cited_case_id,
       CASE WHEN r.source_case_id IS NULL THEN 'unresolved'
            WHEN r.source_extraction_sha256 <> s.extraction_sha256
                 OR (r.cited_case_id IS NOT NULL AND
                     (r.target_identity_sha256 IS DISTINCT FROM t.identity_sha256 OR
                      (t.has_extraction AND tj.extraction_sha256 IS DISTINCT FROM t.identity_sha256)))
            THEN 'needs_review' ELSE r.resolution_status END AS resolution_status,
       r.resolution_method,
       CASE WHEN r.source_case_id IS NULL THEN 'not_built'
            WHEN r.source_extraction_sha256 <> s.extraction_sha256
                 OR (r.cited_case_id IS NOT NULL AND
                     (r.target_identity_sha256 IS DISTINCT FROM t.identity_sha256 OR
                      (t.has_extraction AND tj.extraction_sha256 IS DISTINCT FROM t.identity_sha256)))
            THEN 'stale_identity' ELSE r.reason END AS reason,
       r.candidate_case_ids,
       COALESCE(r.source_extraction_sha256 = s.extraction_sha256
                AND (r.cited_case_id IS NULL OR
                     (r.target_identity_sha256 = t.identity_sha256 AND
                      (NOT t.has_extraction OR tj.extraction_sha256 = t.identity_sha256))), false) AS source_current
FROM fr.case_citation c
JOIN fr.judgment s ON s.case_id = c.case_id
LEFT JOIN fr.case_citation_resolution r ON (r.source_case_id, r.ordinal) = (c.case_id, c.ordinal)
LEFT JOIN fr.case_identity t ON t.case_id = r.cited_case_id
LEFT JOIN fr.judgment tj ON tj.case_id = r.cited_case_id;
