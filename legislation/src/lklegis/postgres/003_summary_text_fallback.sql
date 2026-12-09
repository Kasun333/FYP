-- User-requested summary text for early research results lacking exact wording.
CREATE FUNCTION constitution.with_summary_text(result jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE selected jsonb; wording text; has_subject boolean;
BEGIN
    IF result->>'status' IS DISTINCT FROM 'SUMMARY_CHANGE_REQUIRES_TEXT' THEN RETURN result; END IF;
    SELECT EXISTS(SELECT 1 FROM jsonb_array_elements(result->'summary_changes_mentioning_article') c
        WHERE c->>'reference_role'='SUMMARY_SUBJECT') INTO has_subject;
    SELECT jsonb_agg(c ORDER BY ord), string_agg(c->>'description', E'\n\n' ORDER BY ord)
      INTO selected,wording
      FROM jsonb_array_elements(result->'summary_changes_mentioning_article') WITH ORDINALITY AS changes(c,ord)
      WHERE NOT has_subject OR c->>'reference_role'='SUMMARY_SUBJECT';
    IF wording IS NULL OR btrim(wording)='' THEN RETURN result; END IF;
    RETURN result || jsonb_build_object('status','SUMMARY_TEXT_ONLY','text',wording,
        'previous_status','SUMMARY_CHANGE_REQUIRES_TEXT','text_representation','AMENDMENT_SUMMARY',
        'exact_article_wording',false,'applicability_established',false,'provenance_level','USER_PROVIDED_SUMMARY',
        'text_scope',CASE WHEN has_subject THEN 'ARTICLE_OR_SCHEDULE_SUMMARY' ELSE 'RELATED_SUMMARY_MENTIONS' END,
        'text_sources',selected,'reference_source',result->'source_reference',
        'source_reference',jsonb_build_object('representation','AMENDMENT_SUMMARY','sources',selected),
        'summary_note','Supplied amendment description used as display text. This is not the verbatim article or a reconstructed legal version. Any requested subparagraph is not resolved by this summary.',
        'assumptions',COALESCE(result->'assumptions','[]'::jsonb) || jsonb_build_array(
            'The user requested summary text when exact amended wording is unavailable; summary descriptions remain ineligible for legal-text replay.'));
END $$;

CREATE OR REPLACE FUNCTION constitution.article_research_at(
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
        'summary_source',e.summary_source,'reference_role',CASE WHEN c.evidence->'summary_subject_provisions' ? k THEN 'SUMMARY_SUBJECT' ELSE 'UNVERIFIED_MENTION' END)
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
    RETURN constitution.with_summary_text(strict_result || jsonb_build_object(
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
        'version_id',NULL,'valid_from',NULL,'valid_until',NULL));
END $$;
