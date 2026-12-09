"""Extract document-level metadata from the text of the first pages.

Every value is taken from the document text (MACHINE_EXTRACTED) or derived by an explicit rule
(MACHINE_INFERRED), with the supporting text kept as evidence. Missing values stay None.
"""
from __future__ import annotations

import re
from typing import Optional

from ..ids import ordinal_to_int, parse_citation
from ..models import DateRecord, Evidence
from ..parsers.layout import PageLayout, joined_for_matching
from ..utils.dates import parse_date, parse_worded_date

CERT_RE = re.compile(r"[\[{(]\s*Certified\s+on\s+([^\]}\)]{6,40})[\]})]", re.I)
PUB_RE = re.compile(r"Published as a Supplement to Part[\s\-]*I+\s+of the Gazette of the Democratic\s+Socialist Republic of\s+"
                    r"Sri Lanka of\s+([A-Z][a-z]+\s+\d{1,2}\s*,\s*\d{4})", re.I)
LONG_TITLE_RE = re.compile(r"\b(An\s+Act\s+to\s+.+?)(?=\s*(?:WHEREAS|Whereas|BE\s+it\s+enacted|Be\s+it\s+enacted))", re.I | re.S)
ORD_LONG_TITLE_RE = re.compile(r"\b(An\s+Ordinance\s+to\s+[^.]{5,400}\.)", re.I | re.S)
CITED_AS_RE = re.compile(r"may be cited as (?:the\s+)?(.+?)(?:,\s*and\s+(?:shall|the)|\s+and\s+(?:shall|comes?)\b|;|(?<!\bNo)(?<!\bNos)\.(?:\s|$))", re.I)
CONST_AMD_RE = re.compile(r"\b([A-Za-z]+(?:[\s\-]+[A-Za-z]+)?)\s+Amendment\s+to\s+the\s+Constitution", re.I)
COVER_ACT_RE = re.compile(r"([A-Z][A-Z0-9 ,'’&().\-]*?)\s*ACT\s*,?\s*No\.?\s*(\d{1,3})\s*,?\s*OF\s*(\d{4})")
GAZETTE_RE = re.compile(r"No\.\s*(\d{3,5})\s*/\s*(\d{1,3})\s*[-–—]+\s*[A-Za-z]+day\s*,?\s*([A-Za-z]+\s+\d{1,2}\s*,\s*\d{4})", re.I)
MADE_BY_RE = re.compile(r"\b(REGULATIONS|RULES|ORDERS?|NOTIFICATION|DIRECTIONS?|BY-LAWS)\s+made\s+by\s+(.{5,400}?(?<!\bNo)\.)(?=\s|$)")
GAZ_AMENDS_RE = re.compile(r"(?P<what>Regulations|Rules|Order)\b.{0,250}?published in (?:the\s+)?Gazette\s+Extraordinary\s+"
                           r"No\.\s*(\d{3,5})\s*/\s*(\d{1,3})(?:\s+(?:of|dated)\s+([A-Za-z0-9 ,]{6,25}?\d{4}))?"
                           r".{0,200}?(?:is|are)\s+hereby\s+amended", re.I | re.S)
COMMENCE_PATTERNS = [
    (re.compile(r"((?:shall\s+(?:be\s+deemed\s+(?:for\s+all\s+purposes\s+)?to\s+have\s+)?come|comes)\s+into\s+operat\w*\s+on\s+"
                r"(?:the\s+)?([A-Z][a-z]+\s+\d{1,2},?\s*\d{4}|\d{1,2}(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?[A-Z][a-z]+,?\s*\d{4})"
                r"(?:\s*,?\s*(?:unless|except|save)\s+[^.]{0,120})?)", re.I),      # keep exceptions with the date
     "date"),
    (re.compile(r"(shall\s+come\s+into\s+operation\s+on\s+such\s+date\s+as\s+the\s+Minister\s+may\s+(?:by\s+)?(?:appoint|Order).{0,120}?Gazette)", re.I),
     "order"),
    (re.compile(r"(shall\s+come\s+into\s+operation\s+on\s+the\s+date\s+on\s+which\s+the\s+certificate\s+of\s+the\s+Speaker\s+is\s+endorsed\s+thereon)", re.I),
     "speaker"),
    (re.compile(r"(shall\s+come\s+into\s+operation\s+from\s+the\s+date\s+of\s+the\s+passing\s+thereof)", re.I), "passing"),
]


def _first(pattern: re.Pattern, text: str):
    return pattern.search(text)


def _find_page(layouts: list[PageLayout], snippet: str) -> Optional[int]:
    key = re.sub(r"\W+", "", snippet.lower())[:40]
    for pl in layouts:
        page_text = re.sub(r"\W+", "", " ".join(l.text for l in pl.body + pl.furniture + pl.margin).lower())
        if key and key in page_text:
            return pl.page
    return None


def detect_kind(text: str) -> str:
    head = text[:4000]
    if re.search(r"The Gazette of the Democratic Socialist Republic of Sri Lanka", head, re.I) and GAZETTE_RE.search(head):
        return "gazette"
    if CONST_AMD_RE.search(head):
        return "constitutional_amendment"
    if re.search(r"may be cited as .{0,120}?\bAct\b|ACT\s*,?\s*No\.?\s*\d", head, re.I):
        return "act"
    if re.search(r"CONSTITUTION OF THE DEMOCRATIC\s+SOCIALIST\s+REPUBLIC OF SRI LANKA", head, re.I):
        return "constitution"
    if re.search(r"\bAn\s+Ordinance\s+to\b", head, re.I):
        return "ordinance"
    return "unknown"


def extract_dates(text: str, layouts: list[PageLayout], file_id: str, kind: str) -> list[DateRecord]:
    out: list[DateRecord] = []

    def ev(snippet: str) -> Evidence:
        return Evidence(file_id=file_id, page=_find_page(layouts, snippet), text=snippet)

    m = CERT_RE.search(text)
    cert = parse_date(m.group(1)) if m else None
    if m:
        out.append(DateRecord(date_type="CERTIFICATION", value=cert, raw_text=m.group(0), evidence=ev(m.group(0))))
    m = PUB_RE.search(text)
    if m:
        out.append(DateRecord(date_type="PUBLICATION", value=parse_date(m.group(1)), raw_text=m.group(0), evidence=ev(m.group(0))))
    for pat, how in COMMENCE_PATTERNS:
        m = pat.search(text)
        if not m:
            continue
        raw = m.group(1)
        if how == "date":
            out.append(DateRecord(date_type="COMMENCEMENT", value=parse_date(m.group(2)), raw_text=raw, evidence=ev(raw)))
        elif how == "order":
            out.append(DateRecord(date_type="COMMENCEMENT", raw_text=raw, evidence=ev(raw),
                                  depends_on="Order of the Minister published in the Gazette (separate instrument)",
                                  provenance_level="MACHINE_INFERRED"))
        elif how == "speaker":
            out.append(DateRecord(date_type="COMMENCEMENT", value=cert, raw_text=raw, evidence=ev(raw),
                                  depends_on="date of the Speaker's certificate", provenance_level="MACHINE_INFERRED"))
        elif how == "passing":
            out.append(DateRecord(date_type="COMMENCEMENT", raw_text=raw, evidence=ev(raw),
                                  depends_on="date of passing (see ENACTMENT dates)", provenance_level="MACHINE_INFERRED"))
        break
    if kind == "ordinance":
        for label, pat in (("passed in Legislative Council", r"Passed\s+in\s+Council,?\s+the\s+(.{10,120}?)\.\s"),
                           ("assented to by the Governor", r"Assented\s+to\s+by\s+His\s+Excellency\s+the\s+Governor,?\s+the\s+(.{10,120}?)(?:,\s*and|\.)")):
            m = re.search(pat, text, re.I | re.S)
            if m:
                out.append(DateRecord(date_type="ENACTMENT", value=parse_worded_date("the " + m.group(1)),
                                      raw_text=m.group(0).strip(), provision_ref=label, evidence=ev(m.group(0))))
    if kind == "constitution":
        m = re.search(r"\[\s*(\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]+[.,]?\s*\d{4})\.?\s*\]", text)
        if m:
            out.append(DateRecord(date_type="COMMENCEMENT", value=parse_date(m.group(1)), raw_text=m.group(0),
                                  evidence=ev(m.group(0)), provenance_level="MACHINE_INFERRED",
                                  depends_on="bracketed date printed under the title (revised-edition convention: date of operation)"))
    return out


def extract_metadata(layouts: list[PageLayout], file_id: str, kind_hint: str | None = None) -> dict:
    """Returns a dict of raw metadata values with evidence (no identifiers decided here)."""
    lines = [l.text for pl in layouts for l in pl.body]
    text = joined_for_matching(lines)
    all_text = joined_for_matching([l.text for pl in layouts for l in pl.body + pl.margin + pl.furniture])
    kind = kind_hint or detect_kind(all_text)
    md: dict = {"doc_kind": kind, "evidence": {}}

    m = CITED_AS_RE.search(text)
    if m:
        md["short_title"] = m.group(1).strip().rstrip(".")
        md["evidence"]["short_title"] = m.group(0)
    m = (ORD_LONG_TITLE_RE if kind == "ordinance" else LONG_TITLE_RE).search(text)
    if m:
        md["long_title"] = re.sub(r"\s+", " ", m.group(1)).strip()
    m = COVER_ACT_RE.search(all_text[:1500])
    if m:
        name = re.sub(r"^.*?SRI\s+LANKA\s+", "", m.group(1)).strip()
        md["cover_title"] = f"{name} ACT, No. {m.group(2)} OF {m.group(3)}".strip()
        md["cover_number"], md["cover_year"] = int(m.group(2)), int(m.group(3))

    if kind == "act":
        cit = parse_citation(md.get("short_title") or "") or (
            {"number": md.get("cover_number"), "year": md.get("cover_year")} if md.get("cover_number") else None)
        if cit:
            md["number"], md["year"] = cit["number"], cit["year"]
            md["number_source"] = "short-title clause" if md.get("short_title") and parse_citation(md["short_title"]) else "cover title"
    elif kind == "constitutional_amendment":
        m = CONST_AMD_RE.search(md.get("short_title") or "") or CONST_AMD_RE.search(all_text)
        if m:
            md["amendment_ordinal_text"] = m.group(1)
            md["amendment_number"] = ordinal_to_int(m.group(1))
            md.setdefault("short_title", m.group(0))
    elif kind == "constitution":
        md["title"] = "The Constitution of the Democratic Socialist Republic of Sri Lanka"
        m = re.search(r"\[\s*\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]+[.,]?\s*(\d{4})\.?\s*\]", all_text)
        if m:
            md["year"] = int(m.group(1))
            md["evidence"]["year"] = m.group(0)
    elif kind == "gazette":
        m = GAZETTE_RE.search(all_text)
        if m:
            md["gazette_no"] = f"{int(m.group(1))}/{m.group(2).zfill(2)}"
            md["gazette_date"] = parse_date(m.group(3))
            md["year"] = md["gazette_date"].year if md["gazette_date"] else None
            md["evidence"]["gazette"] = m.group(0)
        m = MADE_BY_RE.search(text)
        if m:
            md["gazette_kind"] = m.group(1).upper()
            md["long_title"] = f"{m.group(1)} made by {m.group(2)}"
            parent = parse_citation(m.group(2))
            if parent:
                md["parent"] = parent
        m = GAZ_AMENDS_RE.search(text)
        if m:
            d = parse_date(m.group(4) or "")
            md["amends_gazette"] = {"instrument_word": m.group("what"), "gazette_no": f"{int(m.group(2))}/{m.group(3).zfill(2)}",
                                    "date_text": m.group(4), "year": d.year if d else None,
                                    "evidence": re.sub(r"\s+", " ", m.group(0))[:500]}
        m = re.search(r"(\d{1,2})\s*(?:st|nd|rd|th)?\s*,?\s*([A-Z][a-z]+)\s*,\s*(\d{4})\s*\.\s*(?:Colombo|$)", text)
        if m:
            md["date_made"] = {"value": parse_date(f"{m.group(1)} {m.group(2)} {m.group(3)}"), "raw": m.group(0)}

    md["dates"] = extract_dates(all_text, layouts, file_id, kind)
    revised_pages = sum(1 for pl in layouts if any(re.search(r"\[\s*Cap\.\s*\d+|\bCap\.\s*\d+\s*\]", l.text) for l in pl.furniture + pl.margin + pl.body[:2]))
    md["revised_edition_marker_pages"] = revised_pages
    return md
