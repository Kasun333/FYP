"""Unit tests for identifiers, dates, classification, parsing rules and storage guarantees.
Test strings are synthetic examples written in the style of Sri Lankan statutes."""
from __future__ import annotations

from datetime import date

import pytest

from lklegis.classifiers.classify import classify
from lklegis.ids import (constitutional_amendment_id, gazette_instrument_id, numbered_id, ordinal_to_int,
                         parse_citation)
from lklegis.parsers.layout import Line, _join_labels, find_gutter, joined_for_matching
from lklegis.parsers.structure import CONTINUATION_RE, update_quote
from lklegis.relationship_extraction.relations import parse_instruction
from lklegis.utils.dates import parse_date, parse_worded_date
from lklegis.validators.validate import check_numbering


# ------------------------------------------------------------------ identifiers
def test_numbered_ids():
    assert numbered_id("PRINCIPAL_ACT", 2006, 10) == "LK-ACT-2006-10"
    assert numbered_id("AMENDMENT_ACT", 2015, 9) == "LK-ACT-2015-09"
    assert numbered_id("ORDINANCE", 1871, 10) == "LK-ORD-1871-10"


def test_ids_never_invented():
    assert numbered_id("PRINCIPAL_ACT", 2006, None) is None
    assert numbered_id("PRINCIPAL_ACT", None, 5) is None
    assert numbered_id("PRINCIPAL_ACT", 2010, 0) is None          # constitutional amendments listed as "0"
    assert gazette_instrument_id("REGULATION", 2024, "not a number") is None


def test_gazette_and_constitution_ids():
    assert gazette_instrument_id("REGULATION", 2024, "2371/13") == "LK-REG-2024-G2371-13"
    assert gazette_instrument_id("RULE", 2012, "1760/4") == "LK-RULE-2012-G1760-04"
    assert constitutional_amendment_id(21) == "LK-CONST-1978-AMD-21"


@pytest.mark.parametrize("word,n", [("Twenty First", 21), ("twenty-second", 22), ("Nineteenth", 19), ("21st", 21)])
def test_ordinals(word, n):
    assert ordinal_to_int(word) == n


def test_parse_citation():
    c = parse_citation("Section 7 of the Inland Revenue Act, No. 10 of  2006 (hereinafter referred to as")
    assert c["id"] == "LK-ACT-2006-10" and c["name"] == "Inland Revenue Act"
    c = parse_citation("THE Ordinance No. 2 of 1842, intituled")
    assert c["id"] == "LK-ORD-1842-02"
    c = parse_citation("under section 8 of Act No.23 of 2011")
    assert c["id"] == "LK-ACT-2011-23"
    c = parse_citation("Merchant Shipping Act. No.52 of 1971")
    assert c["id"] == "LK-ACT-1971-52"
    assert parse_citation("Section 44 of the Monetary Law Act is hereby repealed") is None   # no number -> no id


# ------------------------------------------------------------------ dates
@pytest.mark.parametrize("text,d", [
    ("[Certified on 30th October, 2015]", date(2015, 10, 30)),
    ("Certified on 31st of October, 2022", date(2022, 10, 31)),
    ("Sri Lanka of October 30, 2015", date(2015, 10, 30)),
    ("12 th February, 2024.", date(2024, 2, 12)),
    ("[7th September. 1978.]", date(1978, 9, 7)),
    ("dated 28 May 2012", date(2012, 5, 28)),
])
def test_parse_date(text, d):
    assert parse_date(text) == d


def test_parse_date_rejects_impossible():
    assert parse_date("31st February, 2015") is None
    assert parse_date("no date here") is None


def test_worded_dates_with_ocr_noise():
    assert parse_worded_date("the Thirtieth day of October, One thousand Eight hundred and Seventy-one") == date(1871, 10, 30)
    assert parse_worded_date("the Twenty-fifth day of October, One thousand Eight hundred : and Seventy-one.") == date(1871, 10, 25)
    assert parse_worded_date("the Fifteenth day of November, One thousand Hight hundred and Seventy-one") is None   # OCR typo


# ------------------------------------------------------------------ classification
def test_amendment_act_needs_title_and_long_title_for_high_confidence():
    c = classify({"doc_kind": "act", "short_title": "Inland Revenue (Amendment) Act, No. 9 of 2015",
                  "long_title": "AN ACT TO AMEND THE INLAND REVENUE ACT, NO. 10 OF 2006"})
    assert c.value == "AMENDMENT_ACT" and c.confidence > 0.9 and not c.needs_review


def test_principal_act():
    c = classify({"doc_kind": "act", "short_title": "Inland Revenue Act, No. 10 of 2006",
                  "long_title": "AN ACT TO PROVIDE FOR THE IMPOSITION OF INCOME TAX"})
    assert c.value == "PRINCIPAL_ACT"


def test_title_only_amendment_is_flagged():
    c = classify({"doc_kind": "act", "short_title": "X (Amendment) Act, No. 1 of 2020", "long_title": None})
    assert c.value == "AMENDMENT_ACT" and c.needs_review


def test_listing_conflict_is_flagged():
    c = classify({"doc_kind": "gazette", "gazette_kind": "REGULATIONS", "listing_hint": "ACT"})
    assert c.needs_review and any("conflicts" in e for e in c.evidence)


def test_unknown_gazette_notice_is_other():
    c = classify({"doc_kind": "gazette", "gazette_kind": None})
    assert c.value == "OTHER" and c.needs_review


def test_constitutional_amendment():
    c = classify({"doc_kind": "constitutional_amendment", "short_title": "Twenty First Amendment to the Constitution",
                  "long_title": "AN ACT TO AMEND THE CONSTITUTION OF THE DEMOCRATIC SOCIALIST REPUBLIC OF SRI LANKA"})
    assert c.value == "AMENDMENT_ACT" and c.subtype == "CONSTITUTIONAL_AMENDMENT"


# ------------------------------------------------------------------ amendment instructions
def test_substitution_of_words():
    ap = parse_instruction('(1) by the substitution in sub-paragraph (xvii) of that paragraph for the words and figures '
                           '“on or before March 31, 2008 or for any year”, of the words and figures “on or before March 31, 2008”;',
                           {"section": "7", "paragraph": "b"}, "2", 2)
    assert ap.operation == "SUBSTITUTION"
    assert ap.section == "7" and ap.paragraph == "b" and ap.subparagraph == "xvii"
    assert ap.original_wording.startswith("on or before March 31, 2008 or")
    assert ap.new_wording == "on or before March 31, 2008"


def test_substitution_from_to_range():
    ap = parse_instruction('(1) in paragraph (a) of that subsection, by the substitution for all the words and figures from '
                           '“sums paid” to the words and figures “subsection (2)”, of the words “sums so paid”;', {"section": "9"}, "9", 5)
    assert ap.operation == "SUBSTITUTION" and ap.original_wording.startswith("from “sums paid”")


def test_insertion_and_addition():
    ap = parse_instruction('1. by the insertion, immediately after sub rule (2) of Rule 12, of the following sub rules: - “(3) All issues.”',
                           {}, "1", 1)
    assert ap.operation == "INSERTION" and ap.section == "12" and ap.subsection == "2"
    assert ap.new_wording.startswith("(3)")
    ap = parse_instruction('(4) by the addition immediately after sub-paragraph (lxxiii) of that paragraph, of the following new '
                           'sub-paragraph:- “(lxxiv) the Diabetes Association.”', {"section": "7"}, "2", 3)
    assert ap.operation == "ADDITION" and ap.subparagraph == "lxxiii"


def test_repeal_and_unknown():
    ap = parse_instruction("(b) by the repeal of paragraph (c) thereof;", {"section": "5"}, "3", 1)
    assert ap.operation == "REPEAL"
    ap = parse_instruction("(c) something the rules do not recognise", {"section": "5"}, "3", 1)
    assert ap.operation == "OTHER"                 # never guessed


# ------------------------------------------------------------------ parsing helpers
def test_quote_tracking():
    assert update_quote(0, "“(lxxiv) the Diabetes Association") == 1
    assert update_quote(1, "Act, No. 1 of 1992.” .") == 0
    assert update_quote(0, 'purposes of this paragraph " law " includes') == 0      # straight quotes toggle


def test_continuation_is_not_a_label():
    assert CONTINUATION_RE.match("(1) of that section as follows:-")
    assert not CONTINUATION_RE.match("(1) Every person shall")


def test_join_labels_and_gutter():
    a = Line(1, "(4)", 224.7, 203, 235.2, 213)
    b = Line(1, "by the addition immediately after", 247.2, 203, 451, 213)
    m = Line(1, "Amendment of", 139, 488, 192, 496)               # margin note far to the left: not joined
    out = _join_labels([a, b, m])
    assert any(l.text.startswith("(4) by the addition") for l in out) and any(l.text == "Amendment of" for l in out)
    left = [Line(1, "x" * 40, 90, 100 + 12 * i, 280, 110 + 12 * i) for i in range(10)]
    right = [Line(1, "y" * 40, 300, 100 + 12 * i, 520, 110 + 12 * i) for i in range(10)]
    assert 280 <= find_gutter(left + right, 584) <= 300
    assert find_gutter(left, 584) is None


def test_dehyphenation_for_matching_only():
    assert joined_for_matching(["Monetary Law (Amend-", "ment) Act, No. 62 of 1980."]) == "Monetary Law (Amendment) Act, No. 62 of 1980."


def test_numbering_check():
    r = check_numbering(["1", "2", "3", "3A", "5", "5"])
    assert r["gaps"] == ["3->5"] and r["duplicates"] == ["5"]
