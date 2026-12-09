-- Adds a separate research chain. Existing legal-date results and revisions are retained.
CREATE TABLE constitution.early_amendment_event (
    revision_id text, amendment_number integer CHECK(amendment_number BETWEEN 1 AND 16),
    certified_on date, enactment_status text NOT NULL, summary_source text,
    description_missing boolean NOT NULL, scope_unresolved boolean NOT NULL, evidence jsonb NOT NULL,
    PRIMARY KEY(revision_id,amendment_number),
    FOREIGN KEY(revision_id,amendment_number) REFERENCES constitution.amendment_catalog,
    FOREIGN KEY(revision_id,summary_source) REFERENCES constitution.summary_source
);
CREATE TABLE constitution.early_summary_change (
    revision_id text, amendment_number integer, change_ordinal integer,
    operation text NOT NULL, description text NOT NULL, evidence jsonb NOT NULL,
    PRIMARY KEY(revision_id,amendment_number,change_ordinal),
    FOREIGN KEY(revision_id,amendment_number) REFERENCES constitution.early_amendment_event
);
CREATE TABLE constitution.early_change_reference (
    revision_id text, amendment_number integer, change_ordinal integer, provision_key text,
    PRIMARY KEY(revision_id,amendment_number,change_ordinal,provision_key),
    FOREIGN KEY(revision_id,amendment_number,change_ordinal) REFERENCES constitution.early_summary_change
);
CREATE TABLE constitution.early_base_provision (
    revision_id text, provision_key text, source_file_id text NOT NULL, source_page integer,
    source_text text NOT NULL, reference_text text NOT NULL, evidence jsonb NOT NULL,
    PRIMARY KEY(revision_id,provision_key),
    FOREIGN KEY(revision_id,source_file_id) REFERENCES constitution.source_file
);
CREATE TABLE constitution.early_base_subprovision (
    revision_id text, provision_key text, sub_path text[], reference_text text NOT NULL,
    PRIMARY KEY(revision_id,provision_key,sub_path),
    FOREIGN KEY(revision_id,provision_key) REFERENCES constitution.early_base_provision
);

CREATE VIEW constitution.early_amendment_chain AS
SELECT e.amendment_number, e.certified_on, e.enactment_status, e.description_missing,
       e.scope_unresolved, e.summary_source, c.change_ordinal, c.operation, c.description,
       COALESCE((SELECT jsonb_agg(r.provision_key ORDER BY r.provision_key)
         FROM constitution.early_change_reference r
         WHERE (r.revision_id,r.amendment_number,r.change_ordinal)=(c.revision_id,c.amendment_number,c.change_ordinal)),
         '[]'::jsonb) AS mentioned_provisions,
       'SUMMARY_ONLY; mentions may include cross-references; certification is not proven commencement'::text AS evidence_status,
       e.revision_id
FROM constitution.early_amendment_event e JOIN constitution.active_dataset USING(revision_id)
LEFT JOIN constitution.early_summary_change c USING(revision_id,amendment_number);

-- One chronological period per distinct certification date; same-day Acts stay together.
CREATE VIEW constitution.early_chain_periods AS
WITH boundaries AS (
    SELECT r.revision_id,r.in_force_from AS from_date FROM constitution.dataset_revision r
    JOIN constitution.active_dataset USING(revision_id)
    UNION
    SELECT e.revision_id,e.certified_on FROM constitution.early_amendment_event e
    JOIN constitution.active_dataset USING(revision_id)
    WHERE e.enactment_status='ENACTED' AND e.certified_on IS NOT NULL
), periods AS (
    SELECT b.*, lead(from_date) OVER(PARTITION BY revision_id ORDER BY from_date) AS next_date FROM boundaries b
)
SELECT p.revision_id,p.from_date AS assumed_from,COALESCE(p.next_date,d.earliest_snapshot) AS assumed_until,
    (SELECT COALESCE(jsonb_agg(e.amendment_number ORDER BY e.certified_on,e.amendment_number),'[]'::jsonb)
     FROM constitution.early_amendment_event e WHERE e.revision_id=p.revision_id
       AND e.enactment_status='ENACTED' AND e.certified_on<=p.from_date) AS amendments_certified_by_date,
    'CHRONOLOGY_ONLY; certification-based periods do not establish effective legal wording'::text AS status
FROM periods p JOIN constitution.dataset_revision d USING(revision_id);

CREATE FUNCTION constitution.article_research_at(
    article text, incident_date date, sub_path text[] DEFAULT ARRAY[]::text[], requested_revision text DEFAULT NULL
) RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE
    strict_result jsonb; rid text; k text; base constitution.early_base_provision%ROWTYPE;
    chronology jsonb; changes jsonb; gaps jsonb; wording text; outcome text;
BEGIN
    strict_result := constitution.article_at(article,incident_date,sub_path,requested_revision);
    IF strict_result->>'status' NOT IN ('HISTORICAL_COVERAGE_GAP','PROVISION_NOT_FOUND') THEN
        RETURN strict_result || jsonb_build_object('research_mode','EXISTING_SNAPSHOT_CHAIN');
    END IF;
    rid := strict_result->>'revision_id'; k := strict_result->>'provision';
    IF incident_date >= (SELECT earliest_snapshot FROM constitution.dataset_revision WHERE revision_id=rid) THEN
        RETURN strict_result;
    END IF;
    IF NOT EXISTS(SELECT 1 FROM constitution.early_amendment_event WHERE revision_id=rid) THEN
        RETURN strict_result || jsonb_build_object('research_mode','EARLY_CHAIN_NOT_IMPORTED');
    END IF;
    SELECT COALESCE(jsonb_agg(jsonb_build_object('amendment_number',e.amendment_number,
        'certified_on',e.certified_on,'summary_source',e.summary_source,'scope_unresolved',e.scope_unresolved)
        ORDER BY e.certified_on,e.amendment_number),'[]'::jsonb)
      INTO chronology FROM constitution.early_amendment_event e
      WHERE e.revision_id=rid AND e.enactment_status='ENACTED' AND e.certified_on<=incident_date;
    SELECT COALESCE(jsonb_agg(jsonb_build_object('amendment_number',e.amendment_number,
        'certified_on',e.certified_on,'operation',c.operation,'description',c.description,
        'summary_source',e.summary_source,'reference_role','UNVERIFIED_MENTION')
        ORDER BY e.certified_on,e.amendment_number,c.change_ordinal),'[]'::jsonb)
      INTO changes FROM constitution.early_change_reference r
      JOIN constitution.early_summary_change c USING(revision_id,amendment_number,change_ordinal)
      JOIN constitution.early_amendment_event e USING(revision_id,amendment_number)
      WHERE r.revision_id=rid AND r.provision_key=k AND e.enactment_status='ENACTED' AND e.certified_on<=incident_date;
    SELECT COALESCE(jsonb_agg(jsonb_build_object('amendment_number',e.amendment_number,
        'reason','Description or scope/date evidence incomplete; may affect any article')),'[]'::jsonb)
      INTO gaps FROM constitution.early_amendment_event e
      WHERE e.revision_id=rid AND e.enactment_status='ENACTED' AND (e.certified_on<=incident_date OR e.certified_on IS NULL)
        AND (e.scope_unresolved OR e.certified_on IS NULL);
    SELECT * INTO base FROM constitution.early_base_provision b WHERE b.revision_id=rid AND b.provision_key=k;
    wording := base.reference_text;
    outcome := CASE WHEN jsonb_array_length(changes)>0 THEN 'SUMMARY_CHANGE_REQUIRES_TEXT'
                    WHEN wording IS NOT NULL THEN 'PROVISIONAL_REFERENCE_TEXT'
                    ELSE 'REFERENCE_TEXT_UNAVAILABLE' END;
    IF cardinality(sub_path)>0 AND wording IS NOT NULL THEN
        SELECT b.reference_text INTO wording FROM constitution.early_base_subprovision b
          WHERE b.revision_id=rid AND b.provision_key=k AND b.sub_path=article_research_at.sub_path;
        IF wording IS NULL AND outcome='PROVISIONAL_REFERENCE_TEXT' THEN outcome := 'SUB_PROVISION_NOT_FOUND'; END IF;
    END IF;
    RETURN strict_result || jsonb_build_object(
        'research_mode','EARLY_SUMMARY_CHAIN','status',outcome,'strict_status',strict_result->>'status',
        'text',CASE WHEN outcome='PROVISIONAL_REFERENCE_TEXT' THEN wording ELSE NULL END,
        'reference_text',wording,'applicability_established',false,'confidence','LOW',
        'verification_status','PENDING','provenance_level','SUMMARY_BASED_RESEARCH',
        'chronology',chronology,'summary_changes_mentioning_article',changes,'unresolved_scope',gaps,
        'source_reference',jsonb_build_object('instrument_id','LK-CONST-1978','file_id',base.source_file_id,
            'page',base.source_page,'evidence',base.evidence),
        'assumptions',jsonb_build_array(
            'Certification dates order the supplied summaries; effective dates, retrospective operation and transitional provisions are not established.',
            'The reference PDF is a revised edition mentioning Amendments 1 and 2; it is not a verified original 1978 baseline.',
            'No mention of this article does not prove it unchanged; a missing amendment description may affect any article.',
            'Descriptions are not substituted for exact legal wording. Reference text is supplied for research, not as established applicable law.'),
        'version_id',NULL,'valid_from',NULL,'valid_until',NULL);
END $$;
