-- Constitution research database. Applied transactionally by python -m lklegis.postgres.
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SCHEMA IF NOT EXISTS constitution;
CREATE TABLE constitution.schema_migration (
    version integer PRIMARY KEY, checksum text NOT NULL, installed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE constitution.dataset_revision (
    revision_id text PRIMARY KEY,
    principal_id text NOT NULL CHECK (principal_id = 'LK-CONST-1978'),
    imported_at timestamptz NOT NULL DEFAULT now(),
    coverage_checked_on date NOT NULL,
    in_force_from date NOT NULL,
    earliest_snapshot date NOT NULL,
    completeness jsonb NOT NULL,
    manifest jsonb NOT NULL,
    input_hashes jsonb NOT NULL,
    counts jsonb NOT NULL,
    CHECK (in_force_from <= earliest_snapshot AND earliest_snapshot <= coverage_checked_on)
);
CREATE TABLE constitution.active_dataset (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    revision_id text NOT NULL REFERENCES constitution.dataset_revision
);
CREATE TABLE constitution.asset (
    sha256 text PRIMARY KEY CHECK (sha256 ~ '^[a-f0-9]{64}$'),
    media_type text NOT NULL, original_bytes bytea NOT NULL
);
CREATE TABLE constitution.source_file (
    revision_id text REFERENCES constitution.dataset_revision,
    file_id text, sha256 text NOT NULL REFERENCES constitution.asset,
    original_filename text NOT NULL, stored_path text NOT NULL,
    representation text NOT NULL, language text NOT NULL,
    page_count integer, metadata jsonb NOT NULL,
    PRIMARY KEY (revision_id, file_id)
);
CREATE TABLE constitution.source_record (
    revision_id text REFERENCES constitution.dataset_revision,
    record_key text, source_name text NOT NULL,
    source_page_url text, document_url text, metadata jsonb NOT NULL,
    PRIMARY KEY (revision_id, record_key)
);
CREATE TABLE constitution.file_provenance (
    revision_id text, file_id text, ordinal integer,
    record_key text, authority text, document_url text, retrieved_at timestamptz,
    evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, file_id, ordinal),
    FOREIGN KEY (revision_id, file_id) REFERENCES constitution.source_file,
    FOREIGN KEY (revision_id, record_key) REFERENCES constitution.source_record
);
CREATE TABLE constitution.instrument (
    revision_id text REFERENCES constitution.dataset_revision,
    instrument_id text CHECK (instrument_id = 'LK-CONST-1978' OR instrument_id LIKE 'LK-CONST-1978-%'),
    title text NOT NULL, classification text NOT NULL, metadata jsonb NOT NULL,
    PRIMARY KEY (revision_id, instrument_id)
);
CREATE TABLE constitution.instrument_file (
    revision_id text, instrument_id text, file_id text, language text,
    representation text NOT NULL, evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, instrument_id, file_id, language),
    FOREIGN KEY (revision_id, instrument_id) REFERENCES constitution.instrument,
    FOREIGN KEY (revision_id, file_id) REFERENCES constitution.source_file
);
CREATE TABLE constitution.instrument_date (
    revision_id text, instrument_id text, ordinal integer,
    date_type text NOT NULL, date_value date, provision_ref text,
    depends_on text, evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, instrument_id, ordinal),
    FOREIGN KEY (revision_id, instrument_id) REFERENCES constitution.instrument
);
CREATE TABLE constitution.amendment_catalog (
    revision_id text REFERENCES constitution.dataset_revision,
    amendment_number integer CHECK (amendment_number > 0),
    enactment_status text NOT NULL, certified_on date,
    original_collected boolean NOT NULL, instrument_id text,
    evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, amendment_number),
    FOREIGN KEY (revision_id, instrument_id) REFERENCES constitution.instrument,
    CHECK (NOT original_collected OR instrument_id IS NOT NULL),
    CHECK (enactment_status <> 'NOT_ENACTED' OR NOT original_collected)
);
CREATE TABLE constitution.summary_source (
    revision_id text REFERENCES constitution.dataset_revision,
    source_id text, sha256 text NOT NULL REFERENCES constitution.asset,
    original_filename text NOT NULL, metadata jsonb NOT NULL,
    PRIMARY KEY (revision_id, source_id)
);
CREATE TABLE constitution.amendment_summary (
    revision_id text, source_id text, amendment_number integer,
    summary_text text, description_missing boolean NOT NULL,
    replay_eligible boolean NOT NULL DEFAULT false CHECK (NOT replay_eligible),
    verification_status text NOT NULL CHECK (verification_status = 'PENDING'),
    evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, source_id, amendment_number),
    FOREIGN KEY (revision_id, source_id) REFERENCES constitution.summary_source,
    FOREIGN KEY (revision_id, amendment_number) REFERENCES constitution.amendment_catalog
);
CREATE TABLE constitution.snapshot (
    revision_id text, instrument_id text, file_id text NOT NULL,
    through_amendment integer NOT NULL, as_of date NOT NULL,
    publisher_unofficial_edition boolean NOT NULL, evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, instrument_id),
    UNIQUE (revision_id, as_of),
    FOREIGN KEY (revision_id, instrument_id) REFERENCES constitution.instrument,
    FOREIGN KEY (revision_id, file_id) REFERENCES constitution.source_file,
    FOREIGN KEY (revision_id, through_amendment) REFERENCES constitution.amendment_catalog
);
CREATE TABLE constitution.source_document (
    revision_id text, instrument_id text, language text,
    file_id text NOT NULL, parser_version text, structure jsonb NOT NULL,
    PRIMARY KEY (revision_id, instrument_id, language),
    FOREIGN KEY (revision_id, instrument_id) REFERENCES constitution.instrument,
    FOREIGN KEY (revision_id, file_id) REFERENCES constitution.source_file
);
CREATE TABLE constitution.source_provision (
    revision_id text, instrument_id text, language text, node_path text,
    parent_path text, provision_id text, kind text NOT NULL, label text,
    heading text, source_text text, page_start integer, page_end integer,
    extraction_method text, evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, instrument_id, language, node_path),
    FOREIGN KEY (revision_id, instrument_id, language) REFERENCES constitution.source_document,
    FOREIGN KEY (revision_id, instrument_id, language, parent_path)
        REFERENCES constitution.source_provision DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE constitution.relationship (
    revision_id text, relationship_id text, source_id text NOT NULL, target_id text NOT NULL,
    relationship_type text NOT NULL, effective_date date, commencement_dependency text,
    verification_status text NOT NULL, evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, relationship_id),
    FOREIGN KEY (revision_id, source_id) REFERENCES constitution.instrument,
    FOREIGN KEY (revision_id, target_id) REFERENCES constitution.instrument
);
CREATE TABLE constitution.amendment_instruction (
    revision_id text, event_id text, relationship_id text NOT NULL,
    instrument_id text NOT NULL, provision_key text NOT NULL, sequence integer NOT NULL,
    operation text NOT NULL, enacted_on date, effective_from date,
    effective_basis text, default_date_rule boolean NOT NULL,
    instruction_text text NOT NULL, old_wording text, new_wording text,
    evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, event_id),
    FOREIGN KEY (revision_id, relationship_id) REFERENCES constitution.relationship,
    FOREIGN KEY (revision_id, instrument_id) REFERENCES constitution.instrument
);
CREATE TABLE constitution.transitional_provision (
    revision_id text, ordinal integer, source_id text NOT NULL,
    provision_label text, kind text NOT NULL, source_text text NOT NULL, evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, ordinal),
    FOREIGN KEY (revision_id, source_id) REFERENCES constitution.instrument
);
CREATE TABLE constitution.application_audit (
    revision_id text, event_id text, status text NOT NULL, detail text, evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, event_id),
    FOREIGN KEY (revision_id, event_id) REFERENCES constitution.amendment_instruction
);
CREATE TABLE constitution.temporal_caution (
    revision_id text, ordinal integer, source_id text NOT NULL,
    source_section text, reason text NOT NULL, evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, ordinal),
    FOREIGN KEY (revision_id, source_id) REFERENCES constitution.instrument
);
CREATE TABLE constitution.snapshot_comparison (
    revision_id text, from_snapshot text, to_snapshot text, provision_key text,
    comparison text NOT NULL, evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, from_snapshot, to_snapshot, provision_key),
    FOREIGN KEY (revision_id, from_snapshot) REFERENCES constitution.snapshot,
    FOREIGN KEY (revision_id, to_snapshot) REFERENCES constitution.snapshot
);
CREATE TABLE constitution.provision (
    revision_id text REFERENCES constitution.dataset_revision,
    provision_key text, label text NOT NULL, kind text NOT NULL, heading text,
    fr_focus boolean NOT NULL, fr_related boolean NOT NULL,
    PRIMARY KEY (revision_id, provision_key)
);
CREATE TABLE constitution.provision_version (
    revision_id text, version_id text, provision_key text NOT NULL,
    valid_from date NOT NULL, valid_until date,
    validity daterange GENERATED ALWAYS AS (daterange(valid_from, valid_until, '[)')) STORED,
    status text NOT NULL, provision_text text, confidence text,
    baseline_id text, verification_status text NOT NULL DEFAULT 'PENDING' CHECK (verification_status='PENDING'),
    result jsonb NOT NULL, history_evidence jsonb NOT NULL,
    PRIMARY KEY (revision_id, version_id),
    FOREIGN KEY (revision_id, provision_key) REFERENCES constitution.provision,
    FOREIGN KEY (revision_id, baseline_id) REFERENCES constitution.snapshot,
    CHECK (valid_until IS NULL OR valid_until > valid_from),
    CHECK (status NOT IN ('HISTORICAL_COVERAGE_GAP','PROVISION_EXTRACTION_GAP') OR provision_text IS NULL),
    EXCLUDE USING gist (revision_id WITH =, provision_key WITH =, validity WITH &&)
);
CREATE TABLE constitution.subprovision_version (
    revision_id text, version_id text, sub_path text[], provision_text text NOT NULL,
    extraction_method text NOT NULL DEFAULT 'existing_history_textops; machine parsed, not verified',
    PRIMARY KEY (revision_id, version_id, sub_path),
    FOREIGN KEY (revision_id, version_id) REFERENCES constitution.provision_version,
    CHECK (cardinality(sub_path) BETWEEN 1 AND 3)
);
CREATE TABLE constitution.artifact (
    revision_id text REFERENCES constitution.dataset_revision,
    path text, sha256 text NOT NULL, payload jsonb NOT NULL,
    PRIMARY KEY (revision_id, path)
);

-- The active revision is explicit; historical imports remain available by revision_id.
CREATE VIEW constitution.article_versions AS
SELECT p.label AS article, p.heading, p.kind, p.fr_focus, p.fr_related,
       v.version_id, v.valid_from, v.valid_until, v.status, v.provision_text,
       v.confidence, v.baseline_id, v.verification_status, v.revision_id
FROM constitution.provision_version v
JOIN constitution.provision p USING (revision_id, provision_key)
JOIN constitution.active_dataset a USING (revision_id);
CREATE VIEW constitution.fr_article_versions AS
SELECT * FROM constitution.article_versions WHERE fr_focus OR fr_related;
CREATE VIEW constitution.amendments AS
SELECT c.amendment_number, c.enactment_status, c.certified_on, c.original_collected,
       c.instrument_id, s.summary_text, s.description_missing, s.source_id AS summary_source,
       c.evidence, c.revision_id
FROM constitution.amendment_catalog c JOIN constitution.active_dataset a USING (revision_id)
LEFT JOIN constitution.amendment_summary s USING (revision_id, amendment_number);

CREATE FUNCTION constitution.article_at(
    article text, incident_date date, sub_path text[] DEFAULT ARRAY[]::text[], requested_revision text DEFAULT NULL
) RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE
    rid text; k text; rev constitution.dataset_revision%ROWTYPE;
    v constitution.provision_version%ROWTYPE; answer jsonb; selected_text text;
BEGIN
    IF article IS NULL OR btrim(article)='' OR incident_date IS NULL THEN
        RAISE EXCEPTION 'An article and incident date are required';
    END IF;
    rid := COALESCE(requested_revision, (SELECT revision_id FROM constitution.active_dataset WHERE singleton));
    SELECT * INTO rev FROM constitution.dataset_revision WHERE revision_id=rid;
    IF NOT FOUND THEN RAISE EXCEPTION 'Dataset revision unavailable; import Constitution data first'; END IF;
    k := btrim(article);
    IF k NOT LIKE 'sch:%' THEN
        k := regexp_replace(k, '^(article|art\.?|section)\s+', '', 'i');
        k := 's' || upper(regexp_replace(k, '^[sa](?=[0-9])', '', 'i'));
    END IF;
    answer := jsonb_build_object('principal','LK-CONST-1978','provision',k,'as_of',incident_date,
        'sub_provision',sub_path,'revision_id',rid,'recorded_at',rev.imported_at,
        'coverage_checked_on',rev.coverage_checked_on,'verification_status','PENDING',
        'provenance_level','MACHINE_INFERRED','chain_completeness',rev.completeness,
        'text',NULL,'confidence','LOW');
    IF incident_date < rev.in_force_from THEN
        RETURN answer || jsonb_build_object('status','NOT_YET_IN_FORCE');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM constitution.provision p WHERE p.revision_id=rid AND p.provision_key=k) THEN
        RETURN answer || jsonb_build_object('status','PROVISION_NOT_FOUND');
    END IF;
    SELECT * INTO v FROM constitution.provision_version pv
        WHERE pv.revision_id=rid AND pv.provision_key=k AND pv.validity @> incident_date;
    IF NOT FOUND THEN
        RETURN answer || jsonb_build_object('status','HISTORICAL_COVERAGE_GAP');
    END IF;
    answer := v.result || answer || jsonb_build_object('status',v.status,'text',v.provision_text,
        'confidence',v.confidence,'version_id',v.version_id,'valid_from',v.valid_from,'valid_until',v.valid_until);
    IF cardinality(sub_path) > 0 AND v.provision_text IS NOT NULL THEN
        SELECT sp.provision_text INTO selected_text FROM constitution.subprovision_version sp
            WHERE sp.revision_id=rid AND sp.version_id=v.version_id AND sp.sub_path=article_at.sub_path;
        IF NOT FOUND THEN
            answer := answer || jsonb_build_object('status','SUB_PROVISION_NOT_FOUND','text',NULL,
                'subprovision_note','Path not found by the existing parser; inspect the complete article.');
        ELSE
            answer := answer || jsonb_build_object('text',selected_text);
        END IF;
    END IF;
    IF incident_date > rev.coverage_checked_on THEN
        answer := answer || jsonb_build_object('confidence','LOW','coverage_current',false,
            'caveats',COALESCE(answer->'caveats','[]'::jsonb) || jsonb_build_array(
                'Incident date is later than the source coverage check; later amendments may be missing.'));
    ELSE
        answer := answer || jsonb_build_object('coverage_current',true);
    END IF;
    RETURN answer;
END $$;
COMMENT ON FUNCTION constitution.article_at IS
'Selects the machine-reconstructed article by legal date within a recorded dataset revision. No known_on/legal-knowledge-time inference. Review status, baseline and temporal_cautions before relying on the wording.';
