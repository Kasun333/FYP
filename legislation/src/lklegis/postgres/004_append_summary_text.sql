-- Preserve reference wording and append summary annotations rather than replacing it.
CREATE OR REPLACE FUNCTION constitution.with_summary_text(result jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE selected jsonb; wording text; annotations text; has_subject boolean;
        reference_wording text; has_reference boolean; representation text;
BEGIN
    IF result->>'status' IS DISTINCT FROM 'SUMMARY_CHANGE_REQUIRES_TEXT' THEN RETURN result; END IF;
    SELECT EXISTS(SELECT 1 FROM jsonb_array_elements(result->'summary_changes_mentioning_article') c
        WHERE c->>'reference_role'='SUMMARY_SUBJECT') INTO has_subject;
    SELECT jsonb_agg(c ORDER BY ord), string_agg(c->>'description', E'\n\n' ORDER BY ord),
        string_agg('Amendment ' || (c->>'amendment_number') || ' (certified ' ||
            COALESCE(c->>'certified_on','date unknown') || E'):\n' || (c->>'description'), E'\n\n' ORDER BY ord)
      INTO selected,wording,annotations
      FROM jsonb_array_elements(result->'summary_changes_mentioning_article') WITH ORDINALITY AS changes(c,ord)
      WHERE NOT has_subject OR c->>'reference_role'='SUMMARY_SUBJECT';
    IF wording IS NULL OR btrim(wording)='' THEN RETURN result; END IF;
    reference_wording := result->>'reference_text';
    has_reference := reference_wording IS NOT NULL AND btrim(reference_wording)<>'';
    representation := CASE WHEN has_reference THEN 'REFERENCE_TEXT_WITH_SUMMARIES' ELSE 'AMENDMENT_SUMMARY' END;
    RETURN result || jsonb_build_object(
        'status',CASE WHEN has_reference THEN 'REFERENCE_TEXT_WITH_SUMMARIES' ELSE 'SUMMARY_TEXT_ONLY' END,
        'text',CASE WHEN has_reference THEN reference_wording ||
            E'\n\nAmendment summaries (descriptions; not verbatim amended wording)\n' || annotations ELSE wording END,
        'summary_text',wording,'summary_annotations',annotations,'reference_text_preserved',has_reference,
        'previous_status','SUMMARY_CHANGE_REQUIRES_TEXT','text_representation',representation,
        'exact_article_wording',false,'applicability_established',false,
        'provenance_level',CASE WHEN has_reference THEN 'REFERENCE_AND_USER_PROVIDED_SUMMARY' ELSE 'USER_PROVIDED_SUMMARY' END,
        'text_scope',CASE WHEN has_reference THEN 'REFERENCE_WITH_SUMMARY_NOTES'
            WHEN has_subject THEN 'ARTICLE_OR_SCHEDULE_SUMMARY' ELSE 'RELATED_SUMMARY_MENTIONS' END,
        'text_sources',selected,'reference_source',result->'source_reference',
        'source_reference',CASE WHEN has_reference THEN jsonb_build_object('representation',representation,
            'reference',result->'source_reference','summary_sources',selected)
            ELSE jsonb_build_object('representation',representation,'sources',selected) END,
        'summary_note','Existing reference wording is preserved and supplied amendment descriptions are appended as notes. If no reference wording exists, only summaries are displayed. This is not a consolidated legal version. Any requested subparagraph is not resolved by this summary.',
        'assumptions',COALESCE(result->'assumptions','[]'::jsonb) || jsonb_build_array(
            'Amendment summaries are appended without editing reference wording; descriptions remain ineligible for legal-text replay.'));
END $$;
