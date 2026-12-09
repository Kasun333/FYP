"""Synthetic temporal regression cases; these do not assert legal correctness of any Act."""
from datetime import date
from types import SimpleNamespace

import pytest

from lklegis.history import engine, query, transitional
from lklegis.models import AffectedProvision, DateRecord
from lklegis.utils.io import read_json


def d(value):
    return date.fromisoformat(value)


@pytest.fixture
def chain(monkeypatch):
    value = engine.Chain(
        principal_id="TEST", principal_citation="Synthetic Act", enacted_on=d("2000-01-01"),
        commenced_on=d("2000-02-01"), commencement_basis="explicit date", base={"s1": "1. alpha beta"},
        headings={}, events=[], repeal=None, transitional=[], completeness={"complete": True},
        base_text_layer="pymupdf_text_layer")
    monkeypatch.setattr(query, "load_chain", lambda _: value)
    return value


def event(seq, effective="2001-01-01", enacted="2001-01-01", key="s1", old="alpha", new="bravo", **kwargs):
    ap = AffectedProvision(section="1", operation="SUBSTITUTION", instruction_text="synthetic substitution",
                           original_wording=old, new_wording=new, **kwargs)
    return engine.Event(f"A#{seq}", "A", "Synthetic Amendment", d(enacted) if enacted else None,
                        d(effective) if effective else None, "explicit", False, seq, ap, key, "A:1")


def test_multiple_amendments_and_effective_date_boundary(chain):
    chain.events = [event(1), event(2, "2002-01-01", "2002-01-01", old="bravo", new="charlie")]
    assert query.provision_at("TEST", "1", d("2000-12-31"))["text"] == "1. alpha beta"
    assert query.provision_at("TEST", "1", d("2001-01-01"))["text"] == "1. bravo beta"
    assert query.provision_at("TEST", "1", d("2002-01-01"))["text"] == "1. charlie beta"


def test_retrospective_amendment_has_two_time_axes(chain):
    chain.events = [event(1, "2001-01-01", "2002-01-01")]
    result = query.provision_at("TEST", "1", d("2001-06-01"))
    assert result["text"] == "1. bravo beta"
    assert result["text_as_known_on_that_date"] == "1. alpha beta"
    assert query.provision_at("TEST", "1", d("2001-06-01"), d("2001-06-01"))["text"] == "1. alpha beta"


def test_known_on_hides_later_principal_even_for_later_as_of(chain):
    assert query.provision_at("TEST", "1", d("2010-01-01"), d("1999-01-01"))["status"] == "NOT_YET_ENACTED"


def test_retrospective_principal_uses_explicit_commencement(chain):
    chain.commenced_on = d("1999-01-01")
    assert query.provision_at("TEST", "1", d("1999-06-01"))["status"] == "IN_FORCE"
    assert query.provision_at("TEST", "1", d("1999-06-01"), d("1999-06-01"))["status"] == "NOT_YET_ENACTED"


def test_unresolved_principal_never_falls_back_to_certification(chain):
    chain.commenced_on = None
    assert query.provision_at("TEST", "1", d("2010-01-01"))["status"] == "COMMENCEMENT_UNKNOWN"


def test_provision_specific_commencement(chain):
    chain.provision_commencements["s1"] = (d("2003-01-01"), "specific date", False, False)
    assert query.provision_at("TEST", "1", d("2002-12-31"))["status"] == "NOT_YET_IN_FORCE"
    assert query.provision_at("TEST", "1", d("2003-01-01"))["status"] == "IN_FORCE"


def test_pending_amendment_lowers_confidence_and_known_on_hides_future_pending(chain):
    chain.events = [event(1, None, "2002-01-01")]
    result = query.provision_at("TEST", "1", d("2003-01-01"))
    assert result["pending_amendments"] and result["confidence"] == "LOW"
    assert not query.provision_at("TEST", "1", d("2003-01-01"), d("2001-01-01"))["pending_amendments"]


def test_act_wide_group_respects_each_date_without_skipping_interleaved_event(chain):
    chain.events = [event(1, key="*"), event(2, old="beta", new="delta"),
                    event(3, "2003-01-01", key="*", old="delta", new="echo"),
                    event(4, None, key="*", old="bravo", new="future")]
    result = engine.text_at(chain, "s1", d("2002-01-01"))
    assert result["text"] == "1. bravo delta"
    assert [a.event_id for a in result["applied"]] == ["A#1", "A#2"]
    assert [a.event_id for a in result["pending"]] == ["A#4"]


def test_act_wide_counts_follow_event_ids_after_length_sort():
    events = [event(1, key="*", old="short", new="small"),
              event(2, key="*", old="long phrase", new="longer")]
    texts = {"s1": "short short long phrase"}
    assert engine._apply_act_wide(texts, events) == {"A#1": 2, "A#2": 1}
    assert texts["s1"] == "small small longer"


def test_whole_section_substitution_without_wording_preserves_original(chain):
    chain.events = [event(1, old=None, new=None)]
    result = engine.text_at(chain, "s1", d("2002-01-01"))
    assert result["text"] == chain.base["s1"]
    assert result["applied"][0].status == "FAILED_NO_NEW_WORDING"


def test_failed_compound_instruction_is_atomic(chain):
    chain.events = [event(1, old='alpha", and for the words "missing', new='bravo", and "found')]
    result = engine.text_at(chain, "s1", d("2002-01-01"))
    assert result["text"] == chain.base["s1"]
    assert result["confidence"] == "LOW"


def repeal(chain, effective="2003-01-01"):
    chain.repeal = {"by": "R", "citation": "Synthetic Repeal", "effective_from": d(effective) if effective else None,
                    "enacted_on": d("2002-01-01"), "basis": "explicit", "default_rule": False,
                    "pending": effective is None, "evidence": {}}


def test_repeal_boundary_keeps_audit_and_incomplete_chain_confidence(chain):
    chain.completeness["complete"] = False
    chain.events = [event(1)]
    repeal(chain)
    assert query.provision_at("TEST", "1", d("2002-12-31"))["status"] == "IN_FORCE"
    result = query.provision_at("TEST", "1", d("2003-01-01"))
    assert result["status"] == "REPEALED" and result["text"] is None
    assert result["last_version_before_repeal"] == "1. bravo beta"
    assert result["confidence"] == "LOW" and result["amendments_applied"]


def test_pending_repeal_is_reported(chain):
    repeal(chain, None)
    result = query.provision_at("TEST", "1", d("2004-01-01"))
    assert result["pending_repeal"] and result["confidence"] == "LOW"


def test_repeal_with_unknown_enactment_is_pending_for_known_on(chain):
    repeal(chain)
    chain.repeal["enacted_on"] = None
    result = query.provision_at("TEST", "1", d("2004-01-01"), d("2004-01-01"))
    assert result["status"] == "IN_FORCE" and result["pending_repeal"]
    assert result["confidence"] == "LOW"


def test_case_comparison_detects_repeal_even_when_last_text_identical(chain):
    repeal(chain)
    result = query.case_lookup("TEST", "1", event_date=d("2002-01-01"), decision_date=d("2004-01-01"))
    assert result["different_versions_across_dates"] and result["savings_alert"]


def test_case_requires_at_least_one_date(chain):
    with pytest.raises(ValueError, match="at least one"):
        query.case_lookup("TEST", "1")


def test_missing_provisions_are_not_reported_in_force(chain):
    assert query.provision_at("TEST", "999", d("2004-01-01"))["status"] == "PROVISION_NOT_FOUND"
    assert query.provision_at("TEST", "1", d("2004-01-01"), sub=["99"])["status"] == "SUB_PROVISION_NOT_FOUND"


def test_transitions_are_available_even_without_edit_to_requested_section(chain):
    chain.events = [event(1, key="s2")]
    chain.transitional = [{"source_id": "A", "text": "Synthetic savings clause"}]
    assert query.provision_at("TEST", "1", d("2002-01-01"))["transitional_provisions"] == chain.transitional
    assert not query.provision_at("TEST", "1", d("2002-01-01"), d("2000-06-01"))["transitional_provisions"]


def instrument(*records):
    return SimpleNamespace(dates=[DateRecord(date_type="CERTIFICATION", value=d("2000-01-01")), *records],
                           classification=SimpleNamespace(value="PRINCIPAL_ACT"))


def test_explicit_unparsed_commencement_does_not_use_default():
    inst = instrument(DateRecord(date_type="COMMENCEMENT", raw_text="unparsed date"))
    when, _, default, unresolved = engine._commence(inst)
    assert when is None and unresolved and not default


def test_specific_source_section_date_overrides_general_commencement():
    inst = instrument(DateRecord(date_type="COMMENCEMENT", value=d("2001-01-01")),
                      DateRecord(date_type="PROVISION_COMMENCEMENT", provision_ref="section 2", value=d("2002-01-01")))
    assert engine._commence(inst, "2")[0] == d("2002-01-01")
    assert engine._commence(inst, "3")[0] == d("2001-01-01")


def test_conflicting_commencement_requires_review():
    inst = instrument(DateRecord(date_type="COMMENCEMENT", value=d("2001-01-01")),
                      DateRecord(date_type="COMMENCEMENT", value=d("2002-01-01")))
    assert engine._commence(inst)[0] is None


def test_default_rule_is_not_used_for_regulations():
    inst = instrument()
    inst.classification.value = "REGULATION"
    assert engine._commence(inst)[0] is None


def test_relationship_date_and_dependency_are_not_discarded():
    inst = instrument()
    assert engine._relationship_commence(inst, {"effective_date": "2002-01-01"})[0] == d("2002-01-01")
    assert engine._relationship_commence(inst, {"commencement_dependency": "separate order"})[0] is None


def test_specific_source_section_overrides_relationship_general_date():
    inst = instrument(DateRecord(date_type="PROVISION_COMMENCEMENT", provision_ref="2", value=d("2003-01-01")))
    assert engine._relationship_commence(inst, {"effective_date": "2002-01-01"}, "2")[0] == d("2003-01-01")


def test_unknown_enactment_is_not_silently_visible_on_known_on(chain):
    chain.events = [event(1, enacted=None)]
    result = engine.text_at(chain, "s1", d("2002-01-01"), d("2002-01-01"))
    assert result["text"] == chain.base["s1"] and result["confidence"] == "LOW"
    assert result["pending"][0].status == "PENDING_ENACTMENT_DATE"


def test_default_principal_date_lowers_confidence(chain):
    chain.commencement_default_rule = True
    assert query.provision_at("TEST", "1", d("2002-01-01"))["confidence"] == "MEDIUM"


def test_unplaced_instruction_lowers_confidence(chain):
    chain.events = [event(1, key="?")]
    assert engine.text_at(chain, "s1", d("2002-01-01"))["confidence"] == "LOW"


def prepare_export(chain, monkeypatch, tmp_path):
    def loader(_):
        return chain
    loader.cache_clear = lambda: None
    monkeypatch.setattr(query, "load_chain", loader)
    monkeypatch.setattr(query, "load_config", lambda _: {"chains": [{"principal": "TEST"}]})
    monkeypatch.setattr(query, "HISTORY_DIR", tmp_path)
    monkeypatch.setattr(query, "REL_DIR", tmp_path)


def test_export_retains_failed_boundary_and_open_ended_interval(chain, monkeypatch, tmp_path):
    chain.events = [event(1, old="missing")]
    prepare_export(chain, monkeypatch, tmp_path)
    query.build_history()
    versions = read_json(tmp_path / "TEST.versions.json")["sections"]["s1"]["versions"]
    assert len(versions) == 2 and versions[0]["text"] == versions[1]["text"]
    assert versions[0]["valid_to"] == "2000-12-31"
    assert versions[1]["confidence"] == "LOW" and versions[1]["valid_to"] is None
    assert versions[1]["changed_by"][0]["status"].startswith("FAILED")


def test_export_unknown_commencement_does_not_invent_interval(chain, monkeypatch, tmp_path):
    chain.commenced_on = None
    prepare_export(chain, monkeypatch, tmp_path)
    query.build_history()
    version = read_json(tmp_path / "TEST.versions.json")["sections"]["s1"]["versions"][0]
    assert version["valid_from"] is None and version["text"] is None
    assert version["status"] == "COMMENCEMENT_UNKNOWN"


def test_completeness_flags_collected_act_with_no_instructions(chain, monkeypatch):
    monkeypatch.setattr(transitional, "iter_instruments", lambda: [])
    monkeypatch.setattr(transitional, "load_source_records", lambda: {})
    monkeypatch.setattr(transitional, "load_instrument", lambda _: object())
    rels = [{"target_id": "TEST", "source_id": "A", "relationship_type": "AMENDS", "extractor": "rules-v0.1"}]
    result = transitional.completeness_report(chain, rels)
    assert not result["complete"] and result["in_dataset_but_no_instructions_extracted"] == ["A"]


def test_completeness_flags_uncollected_listing_candidate(chain, monkeypatch):
    monkeypatch.setattr(transitional, "iter_instruments", lambda: [])
    monkeypatch.setattr(transitional, "load_source_records", lambda: {
        "record": SimpleNamespace(sample_key="chain:TEST", listing_number="1/2001", record_key="record")})
    result = transitional.completeness_report(chain, [])
    assert not result["complete"] and result["uncollected_discovery_candidates"] == ["record"]


def test_cli_rejects_empty_case_dates_without_traceback(chain, capsys):
    from lklegis.cli import main
    with pytest.raises(SystemExit) as exc:
        main(["case", "TEST", "1"])
    assert exc.value.code == 2
    assert "at least one" in capsys.readouterr().err
