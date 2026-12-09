"""Snapshot safety and source-backed Constitution integration regressions."""
from datetime import date
from dataclasses import replace

import pytest

from lklegis.history.engine import Chain, Event, select_snapshot, text_at, load_chain
from lklegis.history.query import provision_at
from lklegis.models import AffectedProvision
from lklegis.parsers.constitution_snapshot import ARTICLE, replay_text
from lklegis.parsers.structure import load_structure
from lklegis.constitution_build import snapshot_identity


def d(s):
    return date.fromisoformat(s)


@pytest.fixture
def synthetic():
    chain = Chain("LK-CONST-1978", "Synthetic Constitution", None, d("1978-09-07"), "explicit",
                  {"s1": "unsafe old base"}, {}, [], None, [], {"complete": False}, "pymupdf_text_layer",
                  require_snapshot=True)
    chain.snapshots = [dict(instrument_id="SNAP", as_of=d("2001-10-03"), through_amendment=17,
                           texts={"s1": "1. revised alpha"}, parse_warnings=[], tombstones=["s2"])]
    return chain


def test_no_backward_projection(synthetic):
    r = text_at(synthetic, "s1", d("2000-01-01"))
    assert r["coverage_gap"] and r["text"] is None


def test_cutoff_and_known_on(synthetic):
    assert select_snapshot(synthetic, d("2001-10-02")) is None
    assert select_snapshot(synthetic, d("2001-10-03"))
    assert text_at(synthetic, "s1", d("2026-01-01"), d("2000-01-01"))["coverage_gap"]


def test_incorporated_amendment_never_applied_twice(synthetic):
    ap = AffectedProvision(section="1", operation="SUBSTITUTION", original_wording="alpha", new_wording="beta", instruction_text="synthetic substitution")
    old = Event("17#1", "LK-CONST-1978-AMD-17", "17", d("2001-10-03"), d("2001-10-03"), "explicit", False, 1, ap, "s1", "17")
    later = replace(old, event_id="18#1", instrument_id="LK-CONST-1978-AMD-18", effective_from=d("2010-09-09"), enacted_on=d("2010-09-09"))
    synthetic.events = [old, later]
    assert text_at(synthetic, "s1", d("2009-01-01"))["text"] == "1. revised alpha"
    result = text_at(synthetic, "s1", d("2010-09-09"))
    assert result["text"] == "1. revised beta"
    assert len(result["applied"]) == 1


def test_missing_extraction_is_not_repeal(synthetic):
    assert text_at(synthetic, "s9", d("2010-01-01"))["provision_gap"]
    assert not text_at(synthetic, "s2", d("2010-01-01"))["provision_gap"]


def test_snapshot_cutoff_not_publication_year():
    identity = snapshot_identity("Revised Edition 2023 (As amended up to 31st October 2022) up to the Twenty First Amendment unofficial edition")
    assert identity["as_of"] == "2022-10-31"
    assert identity["through_amendment"] == 21
    assert identity["publisher_unofficial_edition"]


def test_editorial_markers_and_continuation_boundaries():
    assert replay_text("137. not more than 127[nineteen] other Judges") == "137. not more than nineteen other Judges"
    assert ARTICLE.match("163 [155FFF. The Commission")[1] == "155FFF"
    assert ARTICLE.match("40(1), the Speaker includes") is None


@pytest.fixture(scope="module")
def collected():
    if not load_structure("LK-CONST-1978-CONSOL-AMD21"):
        pytest.skip("Constitution collection is not installed")
    load_chain.cache_clear()
    return load_chain("LK-CONST-1978")


@pytest.mark.parametrize("number", [17,18,19,20,21])
def test_whole_snapshot_and_fr_boundaries(collected, number):
    doc = load_structure(f"LK-CONST-1978-CONSOL-AMD{number}")
    labels = {p.label for p in doc.body}
    assert {str(i) for i in range(10,18)} | {"126", "107", "137", "172"} <= labels
    assert len(doc.schedules) == 9
    assert "Other Consequential" not in next(p.text for p in doc.body if p.label == "172")
    assert next(p.text for p in doc.body if p.label == "126").startswith("126.")


def test_missing_twelfth_not_invented(collected):
    assert "LK-CONST-1978-AMD-12" not in collected.completeness["missing_original_amendments"]
    assert not collected.completeness["in_dataset_but_no_instructions_extracted"]


def test_22nd_boundary_and_known_on(collected):
    before = provision_at("LK-CONST-1978", "Article 137", d("2026-09-24"))
    after = provision_at("LK-CONST-1978", "Article 137", d("2026-09-25"))
    assert "nineteen" in before["text"]
    assert "twenty four" in after["text"]
    assert after["amendments_applied"][0]["status"] == "APPLIED_EXACT"
    earlier_knowledge = provision_at("LK-CONST-1978", "137", d("2026-09-25"), d("2026-09-24"))
    assert earlier_knowledge["text"] == before["text"]
    retirement = provision_at("LK-CONST-1978", "107", d("2026-09-25"), sub=["5"])
    assert "sixty-seven" in retirement["text"] and "shall not apply" in retirement["text"]


def test_19th_deferred_commencement_not_hidden_by_snapshot(collected):
    result = provision_at("LK-CONST-1978", "46", d("2015-06-01"))
    assert result["status"] == "APPLICABILITY_REVIEW_REQUIRED"
    assert result["confidence"] == "LOW" and result["temporal_cautions"]
    assert provision_at("LK-CONST-1978", "12", d("2015-06-01"))["status"] == "IN_FORCE"


def test_pre_snapshot_gap_and_later_inserted_fr_article(collected):
    assert provision_at("LK-CONST-1978", "12", d("2000-01-01"))["status"] == "HISTORICAL_COVERAGE_GAP"
    assert "right of access" in provision_at("LK-CONST-1978", "14A", d("2015-05-15"))["text"].lower()
    assert provision_at("LK-CONST-1978", "14A", d("2014-01-01"))["text"] is None
    assert provision_at("LK-CONST-1978", "14A", d("2014-01-01"))["status"] == "NOT_IN_FORCE_ON_THIS_DATE"


def test_damaged_fr_row_recovered_from_same_pdf(collected):
    doc = load_structure("LK-CONST-1978-CONSOL-AMD20")
    article = next(p for p in doc.body if p.label == "10")
    assert "Every person is entitled to freedom of thought" in " ".join(article.text.split())
    assert article.extraction_method == "pymupdf_with_ocr_row_recovery"
    assert any(n.get("digital_text") == "10. person of" and n.get("page") == article.page_start for n in doc.editorial_notes)
