"""Constitution import/date integrity. Opt in to live PostgreSQL with LKLEGIS_TEST_POSTGRES=1.

Integration mutations are rolled back; existing imported revisions are preserved.
"""
from copy import deepcopy
from datetime import date, timedelta
import os

import pytest

from lklegis.history.query import provision_at
from lklegis.postgres.store import PRINCIPAL, article_at, connect, import_bundle, interval_end, prepare_bundle, subprovisions


@pytest.fixture(scope="module")
def bundle():
    return prepare_bundle()


def test_inclusive_dates_become_exclusive_without_losing_last_day():
    assert interval_end("2001-10-02") == "2001-10-03"
    assert interval_end("2024-02-29") == "2024-03-01"
    assert interval_end(None) is None


def test_subparagraphs_do_not_repeat_their_parent_label():
    text = "14. (1) Rights include\n(a) speech;\n(b) assembly;\n(c) association.\n(2) Other wording."
    indexed = subprovisions(text)
    assert indexed[("1", "c")] == "(c) association."
    assert ("1", "c", "c") not in indexed
    assert indexed[("2",)] == "(2) Other wording."


def test_constitution_scope_sources_and_summary_limits(bundle):
    rows = bundle["rows"]
    assert len(rows["instrument"]) == 12
    assert all(r["instrument_id"].startswith(PRINCIPAL) for r in rows["instrument"])
    assert len(rows["amendment_catalog"]) == 22
    assert next(r for r in rows["amendment_catalog"] if r["amendment_number"]==12)["enactment_status"] == "NOT_ENACTED"
    assert len(rows["amendment_summary"]) == 17
    assert all(not r["replay_eligible"] for r in rows["amendment_summary"])
    assert len(rows["snapshot"]) == 5
    assert len(rows["amendment_instruction"]) == 219
    assert len(rows["provision_version"]) == 1652
    assert len(bundle["assets"]) == 13  # Twelve PDFs plus the exact supplied text.
    assert all(r["publisher_unofficial_edition"] for r in rows["snapshot"])


@pytest.fixture(scope="module")
def db(bundle):
    if os.environ.get("LKLEGIS_TEST_POSTGRES") != "1":
        pytest.skip("Set LKLEGIS_TEST_POSTGRES=1 to run PostgreSQL integration checks")
    pytest.importorskip("psycopg")
    with connect() as conn:
        with conn.transaction(force_rollback=True):
            import_bundle(conn, bundle)
            yield conn


def test_all_sql_interval_boundaries_match_existing_engine(db, bundle):
    for row in bundle["rows"]["provision_version"]:
        days = [date.fromisoformat(row["valid_from"])]
        if row["valid_until"]:
            days.append(date.fromisoformat(row["valid_until"]) - timedelta(days=1))
        for day in days:
            actual = article_at(db, row["provision_key"], day)
            expected = provision_at(PRINCIPAL, row["provision_key"], day)
            assert (actual["status"], actual["text"]) == (expected["status"], expected["text"]), (row["version_id"], day)
            assert actual["as_of"] == str(day)


@pytest.mark.parametrize("article,day,sub", [
    ("12","1992-07-27",["1"]), ("12","2001-10-02",["1"]), ("12","2001-10-03",["1"]),
    ("14","2022-10-31",["1","a"]), ("14A","2015-05-14",["1"]), ("14A","2015-05-15",["1"]),
    ("46","2015-05-15",["1"]), ("107","2026-09-24",["5"]), ("107","2026-09-25",["5"]),
    ("137","2026-09-24",[]), ("137","2026-09-25",[]), ("12","2022-10-31",["999"]),
    ("999","2022-10-31",[]), ("12","1978-09-06",[]), ("sch:First Schedule","2022-10-31",[]),
])
def test_date_and_subarticle_cases(db, article, day, sub):
    actual = article_at(db, article, day, sub)
    expected = provision_at(PRINCIPAL, article, date.fromisoformat(day), sub=sub)
    assert (actual["status"],actual["text"]) == (expected["status"],expected["text"])


def test_deferred_commencement_and_future_coverage_are_visible(db):
    deferred = article_at(db,"46","2015-05-15",["1"])
    assert deferred["status"] == "APPLICABILITY_REVIEW_REQUIRED"
    assert deferred["temporal_cautions"]
    future = article_at(db,"12","2099-01-01",["1"])
    assert future["confidence"] == "LOW" and future["coverage_current"] is False
    assert any("coverage check" in s for s in future["caveats"])


def test_no_double_replay_and_original_bytes_preserved(db):
    from hashlib import sha256
    assert db.execute("SELECT count(*) FROM constitution.application_audit a JOIN constitution.active_dataset d USING(revision_id) WHERE status='INCORPORATED_IN_SNAPSHOT'").fetchone()[0] == 217
    for digest, content in db.execute("SELECT sha256, original_bytes FROM constitution.asset"):
        assert sha256(content).hexdigest() == digest


def test_overlapping_intervals_and_broken_foreign_keys_rejected(db, bundle):
    import psycopg
    rid = bundle["revision_id"]
    with pytest.raises(psycopg.errors.ExclusionViolation), db.transaction():
        db.execute("INSERT INTO constitution.provision_version (revision_id,version_id,provision_key,valid_from,status,result,history_evidence) "
            "VALUES (%s,'test-overlap','s12','2023-01-01','IN_FORCE','{}','{}')", (rid,))
    with pytest.raises(psycopg.errors.ForeignKeyViolation), db.transaction():
        db.execute("INSERT INTO constitution.instrument_file VALUES (%s,'LK-CONST-1978','missing-file','ENGLISH','ORIGINAL','{}')", (rid,))


def test_import_is_idempotent_and_new_revisions_preserve_old_data(db, bundle):
    before = db.execute("SELECT count(*) FROM constitution.dataset_revision").fetchone()[0]
    assert import_bundle(db,bundle)["imported"] is False
    assert db.execute("SELECT count(*) FROM constitution.dataset_revision").fetchone()[0] == before
    newer = deepcopy(bundle)
    newer["revision_id"] = "integration-test-revision"
    with db.transaction(force_rollback=True):
        assert import_bundle(db,newer)["imported"] is True
        assert db.execute("SELECT count(*) FROM constitution.dataset_revision").fetchone()[0] == before + 1
        assert article_at(db,"12","2023-01-01",["1"],bundle["revision_id"])["text"]
        import_bundle(db,bundle)
        assert db.execute("SELECT revision_id FROM constitution.active_dataset").fetchone()[0] == newer["revision_id"]


def test_failed_import_rolls_back_everything(db, bundle):
    import psycopg
    broken = deepcopy(bundle)
    broken["revision_id"] = "integration-test-failure"
    broken["rows"]["instrument_file"][0]["file_id"] = "does-not-exist"
    active = db.execute("SELECT revision_id FROM constitution.active_dataset").fetchone()[0]
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        import_bundle(db,broken)
    assert not db.execute("SELECT 1 FROM constitution.dataset_revision WHERE revision_id=%s",(broken["revision_id"],)).fetchone()
    assert db.execute("SELECT revision_id FROM constitution.active_dataset").fetchone()[0] == active


def research(db, article, day, sub=None, revision=None):
    return db.execute("SELECT constitution.article_research_at(%s,%s::date,%s::text[],%s)",
        (article,day,sub or [],revision)).fetchone()[0]


def test_early_summary_ranges_and_cross_references():
    from lklegis.postgres.early_chain import mentioned_provisions
    assert mentioned_provisions('Replacement of Articles 22 and 23.') == ['s22','s23']
    assert len(mentioned_provisions('Insertion of Articles 154 A to 154 T.')) == 20
    assert mentioned_provisions('Amendment of Article 101 to refer to Article 157A and Seventh Schedule.') == [
        's101','s157A','sch:Seventh Schedule']


def test_early_chain_retains_missing_description_and_not_enacted(bundle):
    events = {r['amendment_number']:r for r in bundle['rows']['early_amendment_event']}
    assert len(events) == 16
    assert events[2]['scope_unresolved'] and events[2]['description_missing']
    assert events[12]['enactment_status'] == 'NOT_ENACTED'
    assert not any(c['amendment_number']==12 for c in bundle['rows']['early_summary_change'])
    assert len(bundle['rows']['early_summary_change']) == 46


def test_109_1998_gets_reference_text_with_explicit_assumptions(db):
    result = research(db,'109','1998-01-01')
    assert result['status'] == 'PROVISIONAL_REFERENCE_TEXT'
    assert result['text'].startswith('109.')
    assert result['applicability_established'] is False
    assert result['strict_status'] == 'HISTORICAL_COVERAGE_GAP'
    assert result['valid_from'] is None and result['valid_until'] is None
    assert result['confidence'] == 'LOW'
    assert [r['amendment_number'] for r in result['unresolved_scope']] == [2]
    assert result['summary_changes_mentioning_article'] == []
    assert len(result['chronology']) == 15
    assert all(r['amendment_number']!=12 for r in result['chronology'])
    assert '1st and 2nd' in result['source_reference']['evidence']['warning']
    assert research(db,'109','1998-01-01',['1'])['text'].startswith('(1)')
    assert research(db,'109','1998-01-01',['99'])['status'] == 'SUB_PROVISION_NOT_FOUND'


def test_summary_change_boundary_does_not_fabricate_replacement_text(db):
    before = research(db,'18','1987-11-13')
    after = research(db,'18','1987-11-14')
    assert before['status'] == 'PROVISIONAL_REFERENCE_TEXT'
    assert after['status'] == 'REFERENCE_TEXT_WITH_SUMMARIES'
    assert after['text'] and after['reference_text']
    assert after['exact_article_wording'] is False
    assert [c['amendment_number'] for c in after['summary_changes_mentioning_article']] == [13]
    assert research(db,'154T','1988-01-01')['status'] == 'SUMMARY_TEXT_ONLY'
    assert research(db,'sch:Seventh Schedule','1984-01-01')['status'] == 'SUMMARY_TEXT_ONLY'
    assert research(db,'sch:First Schedule','1980-01-01')['status'] == 'PROVISIONAL_REFERENCE_TEXT'
    assert research(db,'sch:First Schedule','1984-01-01')['status'] == 'REFERENCE_TEXT_WITH_SUMMARIES'


def test_same_day_amendments_and_scope_gap_boundary(db):
    before = research(db,'11','1988-12-16')
    after = research(db,'11','1988-12-17')
    assert [r['amendment_number'] for r in before['chronology']][-1] == 14
    assert [r['amendment_number'] for r in after['chronology']][-2:] == [15,16]
    assert research(db,'11','1979-02-25')['unresolved_scope'] == []
    assert research(db,'11','1979-02-26')['unresolved_scope'][0]['amendment_number'] == 2
    periods=db.execute('SELECT assumed_from,assumed_until,amendments_certified_by_date FROM constitution.early_chain_periods ORDER BY assumed_from').fetchall()
    assert len(periods)==15
    assert periods[-1][2][-2:]==[15,16]
    assert all(a[1]==b[0] for a,b in zip(periods,periods[1:]))


def test_research_preserves_snapshot_and_precommencement_results(db):
    for day in ['1978-09-06','2001-10-03','2005-01-01']:
        normal=article_at(db,'11',day)
        result=research(db,'11',day)
        assert (result['status'],result['text']) == (normal['status'],normal['text'])
    assert article_at(db,'109','1998-01-01')['status']=='HISTORICAL_COVERAGE_GAP'
    assert db.execute('SELECT count(*) FROM constitution.schema_migration').fetchone()[0] == 4


def test_article_33_appends_summary_and_preserves_reference(db):
    before=research(db,'33','1984-03-05')
    result=research(db,'33','1985-01-01')
    assert before['status']=='PROVISIONAL_REFERENCE_TEXT'
    assert result['status']=='REFERENCE_TEXT_WITH_SUMMARIES'
    assert result['reference_text']==before['text']
    assert result['text'].startswith(before['text']+'\n\nAmendment summaries')
    assert result['text'].endswith(result['text_sources'][0]['description'])
    assert 'Amendment 8 (certified 1984-03-06)' in result['text']
    assert result['reference_text_preserved'] is True
    assert result['source_reference']['reference']['file_id']==before['source_reference']['file_id']
    assert result['source_reference']['summary_sources']==result['text_sources']
    assert result['exact_article_wording'] is False
    assert research(db,'33','1985-01-01')['text']==result['text']  # no accumulating annotations


def test_multiple_summaries_are_appended_in_order_without_changing_source(db):
    result=research(db,'161','1985-01-01')
    assert result['text'].startswith(result['reference_text']+'\n\nAmendment summaries')
    numbers=[s['amendment_number'] for s in result['text_sources']]
    assert numbers==[4,5,6]
    positions=[result['text'].index(f'Amendment {n} (certified') for n in numbers]
    assert positions==sorted(positions)
    assert result['text'].count('Amendment summaries (descriptions; not verbatim amended wording)')==1


def test_157a_uses_supplied_insertion_summary_with_provenance(db):
    result=research(db,'157A','1985-01-01')
    assert result['status']=='SUMMARY_TEXT_ONLY'
    assert result['text']=='Insertion of Article 157A regarding the prohibition against violation of territorial integrity of Sri Lanka.'
    assert result['text_representation']=='AMENDMENT_SUMMARY'
    assert result['exact_article_wording'] is False and result['applicability_established'] is False
    assert len(result['text_sources'])==1
    assert result['text_sources'][0]['amendment_number']==6
    assert result['text_sources'][0]['certified_on']=='1983-08-08'
    assert result['text_sources'][0]['summary_source'].startswith('USER-SUMMARY-')
    assert result['source_reference']['representation']=='AMENDMENT_SUMMARY'
    assert research(db,'157A','1983-08-07')['text'] is None
    assert research(db,'157A','1983-08-08')['text']==result['text']
    assert article_at(db,'157A','1985-01-01')['text'] is None


def test_summary_is_not_presented_as_exact_subparagraph(db):
    result=research(db,'157A','1985-01-01',['1'])
    assert result['text']==research(db,'157A','1985-01-01')['text']
    assert result['text_scope']=='ARTICLE_OR_SCHEDULE_SUMMARY'
    assert 'subparagraph is not resolved' in result['summary_note']


def test_corrected_reference_layout_reaches_sql_without_silent_renumbering(db):
    result = research(db,'52','1990-01-01')
    assert result['status']=='PROVISIONAL_REFERENCE_TEXT'
    assert result['text'].startswith('52. (1) There shall be for each Ministry')
    assert '(4)' in result['text'] and '53.' not in result['text']
    evidence=result['source_reference']['evidence']
    assert evidence['parser_version']=='0.3.1'
    assert evidence['parse_warnings_scope'].startswith('SOURCE_DOCUMENT')
    assert len(evidence['parse_warnings'])==1 and 'printed 117' in evidence['parse_warnings'][0]
    assert 'of the Parliament' not in research(db,'42','1990-01-01')['text']
    assert 'Acting' not in research(db,'109','1990-01-01')['text']
    assert research(db,'127','1990-01-01')['text'] is None
    unresolved=db.execute("SELECT count(*) FROM constitution.source_document s JOIN constitution.active_dataset USING(revision_id), "
        "LATERAL jsonb_array_elements(s.structure->'editorial_notes') n "
        "WHERE s.instrument_id='LK-CONST-1978' AND n->>'reason'='UNRESOLVED_ARTICLE_LABEL'").fetchone()[0]
    assert unresolved>0
