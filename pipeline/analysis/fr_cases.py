"""Find Fundamental Rights (FR) cases: applications to the Supreme Court under Article 126.

Input : dataset/cases_clean.jsonl (Step 3)
Output: dataset/fr_cases.csv - every case with any FR evidence, its tier and the evidence text

Evidence tiers (first matching tier wins)
  1 fr_case_number   case number marks it FR: 'S.C. (F.R.) Application No. 86/95', 'SC FR 559/03',
                     'S.C. Application No. 208/95/FR'                     (standard from ~1995)
  2 article_126      the headnote says the application is made under Article 126
  3 fr_catchwords    Supreme Court case (not numbered as an appeal / leave / reference) whose
                     catchwords are about fundamental rights               (pre-1995 style)
  4 fr_procedure     the judgment uses FR-application procedure wording: 'leave to proceed' or
                     'infringement of his/her fundamental rights'. Also accepted for a case
                     numbered 'S.C. Appeal' when its catchwords/headnote are FR or Article 126
                     (e.g. Union Apparels v. DG Customs, printed as 'SC APPEAL NO. 490/99').
  5 fr_articles      Supreme Court 'Application' whose catchwords cite the fundamental-rights
                     Articles 10-14A / 17 of the Constitution (Article 99(13) party-expulsion
                     petitions excluded)
Cases with FR wording that fail these tests (e.g. appeals that raise an FR point) are written
with tier 'not_fr_mention' so they can be reviewed.
"""
from __future__ import annotations

import json
import csv
import re
import sys
from functools import lru_cache
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATASET_DIR  # noqa: E402

FR = r"F\.?\s?R\.?"
RE_FR_NUMBER = re.compile(
    rf"\bS\.?\s?C\.?\s*[\(\[]?\s*{FR}\s*[\)\]]?\s*(APPLICATION|APPLN|APPL|APP|NO|\d)"   # S.C. (F.R.) Application
    rf"|\bS\.?\s?C\.?\s*(APPLICATION|APPLN|APP)\.?\s*[\(\[]\s*{FR}\s*[\)\]]"             # S.C. Application (F.R.)
    rf"|\b(APPLICATION|APPLN|APP|NO)\.?\s*(NO\.?)?\s*[\d/ ]+\s*[\(\[/]\s*{FR}\s*[\)\]]?"  # ...No. 210/97(FR), 208/95/FR
    rf"|\bS\.?\s?C\.?\s*\d+\s*/\s*\d+\s*\(\s*{FR}\s*\)"                                    # S.C. 283/1993 (FR)
    rf"|\b{FR}\s+(APPLICATION|PETITION)"
    rf"|^\W*{FR}\s*(NO\.?|APPLICATION)?\s*\d"                                              # FR 343/99
    rf"|S\.?\s?C\..*\bFundamental\s+Rights\b",                                             # S.C. ... - Fundamental Rights
    re.I)
RE_FR_PROCEDURE = re.compile(
    r"leave\s+to\s+proceed"
    r"|infringe?ment\s+of\s+(his|her|their|its|the\s+petitioners?'?s?)\s+fundamental\s+rights?", re.I)
RE_ART99 = re.compile(r"Article\s+99|expul", re.I)
# Other Supreme Court proceedings recognisable from the title block even without an 'S.C.' number:
# constitutional determinations on Bills ('SD NOS. 12 ... OF 2002'), election petitions.
RE_OTHER_PROCEEDING = re.compile(
    r"\bS\.?\s?D\.?\s*NOS?\b|SPECIAL\s+DETERMINATION|\bBILL\b|AMENDMENT\s+TO\s+THE\s+CONSTITUTION"
    r"|ELECTION\s+PETITION", re.I)
RE_ART126 = re.compile(
    r"(application|petition)s?\s+(\w+\s+){0,5}under\s+(the\s+provisions\s+of\s+)?Article\s+126"
    r"|Article\s+126\s*(\(\s*\d\s*\))?\s+of\s+the\s+Constitution"
    r"|in\s+terms\s+of\s+Article\s+126", re.I)
RE_FR_WORDS = re.compile(r"fundamental\s+rights?|violation\s+of\s+fundamental", re.I)
RE_FR_ARTICLES = re.compile(r"Articles?\s*(1[0-4]|17)\s*(\(|A\b|,|\s|-|$)", re.I)
RE_SC_NUMBER = re.compile(r"^\W*S\.?\s?C\.?\b", re.I)
RE_NOT_APPLICATION = re.compile(
    r"APPEAL|SPECIAL\s+LEAVE|SPL\.?\s*L\.?\s*A|\bL\.?\s?A\.?\b|LEAVE\s+TO\s+APPEAL|REFERENCE|REF\b|RULE\b"
    r"|ELECTION|DETERMINATION|BILL|CONTEMPT|HABEAS", re.I)

# Modern standalone judgments have long party/address lists, not report catchwords.
RE_MODERN_FR = re.compile(
    r"^\s*(?:(?:Application|Case)\s+No\.?\s*[:.]?\s*)?"
    r"(?:S\.?\s*C\.?\s*[/ .-]*[\[(]?\s*F\.?\s*/?\s*R\.?\s*A?\s*[\])]?"
    r"|F\.?\s*/?\s*R\.?)\s*[/ .:-]*(?:(?:Applications?|Case)\.?\s*)?(?:Nos?\.?\s*[:.]?\s*)?(?:REF\s*)?"
    r"[(/ .:-]*\d+[A-Z]?\s*[/.-]\s*\d{2,4}\b"
    r"|^\s*S\.?\s*C\.?\s+Application\s+No\.?\s*\d+/\d{2,4}\s*\(F\.?\s*R\.?\)", re.I | re.M)
RE_MODERN_OTHER = re.compile(
    r"^\s*S\.?\s*C\.?\s*[/ .-]*(?:\(\s*)?"
    r"(?:Appeal|H\.?\s*C\.?|CHC|SPL|Special\s+Leave|L\.?\s*A\.?|Rule|SD|TAB)\b", re.I | re.M)
RE_MODERN_APPLICATION = re.compile(
    r"(?:In\s+the\s+matter\s+of\s+an?\s+)?Application\s+(?:under\b|in\s+terms\b).{0,350}?"
    r"Articles?\s*(?:17\s*(?:\([^)]*\))?\s*(?:and|&|,)\s*)?126\b", re.I | re.S)
RE_MODERN_BODY_APPLICATION = re.compile(
    r"\bThis\s+is\s+an?\s+Application\s+filed\s+under\s+Article\s*126\b", re.I)


@lru_cache(maxsize=1)
def classification_overrides():
    path = Path(__file__).with_name("fr_classification_overrides.csv")
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as handle:
        return {r["case_id"]: r for r in csv.DictReader(handle)}


def classify_modern(rec: dict) -> dict | None:
    front = rec.get("classification_header", rec["text"][:12000])
    front = front.replace("\u019f", "ti").replace("\u01a9", "tt")
    # Stop before the judgment body so a cited precedent cannot supply its docket.
    front = re.split(r"^\s*BEFORE\s*:", front,
                     maxsplit=1, flags=re.I | re.M)[0]
    match = RE_MODERN_FR.search(front)
    other = RE_MODERN_OTHER.search(front)
    application = RE_MODERN_APPLICATION.search(front)
    override = classification_overrides().get(rec["case_id"])
    if override:
        evidence = override["evidence"]
        if re.sub(r"\s+", " ", evidence).strip() not in re.sub(r"\s+", " ", rec["text"]):
            raise ValueError(f"Classification override evidence missing: {rec['case_id']}")
        tier = override["tier"]
    elif match and (not other or application):
        tier, evidence = "1 fr_case_number", match.group().strip()
    elif (match := application or (RE_MODERN_BODY_APPLICATION.search(rec["text"][:12000]) if not other else None)):
        tier, evidence = "2 article_126", match.group().strip()
    elif RE_FR_WORDS.search(front) or re.search(r"Article[s]?\s+126\b", front, re.I):
        tier, evidence = "not_fr_mention", "FR wording without an identified FR proceeding in the title pages"
    else:
        return None
    return dict(case_id=rec["case_id"], year=int(rec["case_id"][5:9]), case_name=rec["case_name"],
                court_guess=rec["court_guess"], tier=tier,
                sc_number=match.group().strip()[:80] if match else "",
                evidence=re.sub(r"\s+", " ", evidence).strip())


def header_parts(text: str) -> tuple[list[str], str]:
    """Short title-block lines at the top, and the first long paragraph (the catchwords)."""
    lines = text.split("\n")[:60]
    catch_idx = next((i for i, l in enumerate(lines) if len(l) >= 120), len(lines))
    header = [l for l in lines[:catch_idx] if len(l) < 160]
    catchwords = lines[catch_idx] if catch_idx < len(lines) else ""
    return header, catchwords


def classify(rec: dict) -> dict | None:
    if rec.get("layout") == "court_judgment":
        return classify_modern(rec)
    text = rec["text"]
    header, catch = header_parts(text)
    head_txt = " | ".join(header)
    number_lines = [l for l in header if RE_SC_NUMBER.match(l) or re.search(r"\b(APPLICATION|APPEAL)\b", l, re.I)]
    sc_number = next((l for l in header if RE_SC_NUMBER.match(l)), "")
    is_sc = rec["court_guess"] == "Supreme Court" or bool(sc_number)
    sc_application = bool(sc_number) and re.search(r"APPLICATION|APPLN|\bNO\b|\d", sc_number, re.I) \
        and not RE_NOT_APPLICATION.search(sc_number)
    early = text[:6000]
    numbered_other = (bool(sc_number) and bool(RE_NOT_APPLICATION.search(sc_number))) \
        or bool(RE_OTHER_PROCEEDING.search(head_txt))

    m = next((RE_FR_NUMBER.search(l) for l in number_lines if RE_FR_NUMBER.search(l)), None) \
        or RE_FR_NUMBER.search(head_txt)
    if m:
        tier, evidence = "1 fr_case_number", m.string[max(0, m.start() - 20):m.end() + 25]
    elif is_sc and (m := RE_ART126.search(early)) and not (sc_number and RE_NOT_APPLICATION.search(sc_number)):
        tier, evidence = "2 article_126", early[max(0, m.start() - 40):m.end() + 40]
    elif is_sc and not numbered_other and RE_FR_WORDS.search(catch[:600]):
        tier, evidence = "3 fr_catchwords", catch[:160]
    elif is_sc and (m := RE_FR_PROCEDURE.search(text[:15000])) and (
            not numbered_other or RE_FR_WORDS.search(catch[:600]) or RE_ART126.search(early)):
        tier, evidence = "4 fr_procedure", text[max(0, m.start() - 60):m.end() + 60]
    elif is_sc and not numbered_other and RE_FR_ARTICLES.search(catch[:400]) and re.search(r"Constitution", catch[:400]) \
            and not RE_ART99.search(catch[:400]):
        tier, evidence = "5 fr_articles", catch[:160]
    elif RE_FR_WORDS.search(catch[:600]) or RE_ART126.search(early):
        tier, evidence = "not_fr_mention", (catch[:160] or early[:160])
    else:
        return None
    return dict(case_id=rec["case_id"], year=int(rec["case_id"][5:9]), case_name=rec["case_name"],
                court_guess=rec["court_guess"], tier=tier, sc_number=sc_number[:80],
                evidence=re.sub(r"\s+", " ", evidence).strip())


def main() -> None:
    rows = []
    with open(DATASET_DIR / "cases_clean.jsonl", encoding="utf-8") as fh:
        for line in fh:
            if (r := classify(json.loads(line))):
                rows.append(r)
    df = pd.DataFrame(rows).sort_values(["tier", "year", "case_id"])
    out = DATASET_DIR / "fr_cases.csv"
    df.to_csv(out, index=False, encoding="utf-8")
    fr = df[df.tier != "not_fr_mention"]
    print(f"Wrote {out}")
    print(f"FR cases: {len(fr)}  (reviewed-out FR mentions: {(df.tier == 'not_fr_mention').sum()})")
    print(fr.tier.value_counts().sort_index().to_string())
    print("by court_guess:", fr.court_guess.value_counts().to_dict())


if __name__ == "__main__":
    main()
