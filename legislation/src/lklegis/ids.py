"""Dataset identifiers and citation parsing.

Identifiers are built ONLY from numbers/years that appear in the source document or listing.
If a required part is unknown, a function returns None rather than inventing a value.
"""
from __future__ import annotations

import hashlib
import re
from typing import Optional

PREFIX = {
    "CONSTITUTION": "LK-CONST", "PRINCIPAL_ACT": "LK-ACT", "AMENDMENT_ACT": "LK-ACT",
    "ORDINANCE": "LK-ORD", "LAW": "LK-LAW", "REGULATION": "LK-REG", "RULE": "LK-RULE",
    "ORDER": "LK-ORDER", "OTHER": "LK-OTHER",
}
ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
    "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13,
    "fourteenth": 14, "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18,
    "nineteenth": 19, "twentieth": 20,
}


def _num(n: int | str) -> str:
    s = str(int(n)) if str(n).isdigit() else str(n)
    return s.zfill(2) if s.isdigit() else s


def numbered_id(instrument_type: str, year: Optional[int], number: Optional[int | str]) -> Optional[str]:
    """LK-ACT-2006-10, LK-ORD-1871-10 ... (None if year or number unknown)."""
    if year is None or number in (None, "", "0", 0):
        return None
    return f"{PREFIX[instrument_type]}-{int(year)}-{_num(number)}"


def constitution_id(year: int) -> str:
    return f"LK-CONST-{year}"


def constitutional_amendment_id(n: int, constitution_year: int = 1978) -> str:
    return f"LK-CONST-{constitution_year}-AMD-{n}"


def gazette_instrument_id(instrument_type: str, year: int, gazette_no: str, seq: int = 1) -> Optional[str]:
    """LK-REG-2024-G2371-13 (seq > 1 only when one gazette holds several instruments)."""
    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", gazette_no or "")
    if not m:
        return None
    base = f"{PREFIX[instrument_type]}-{year}-G{int(m.group(1))}-{m.group(2).zfill(2)}"
    return base if seq == 1 else f"{base}-{seq}"


def ordinal_to_int(word: str) -> Optional[int]:
    """'Twenty First' / 'twenty-first' / '21st' -> 21."""
    w = word.lower().replace("-", " ").strip()
    m = re.fullmatch(r"(\d+)(st|nd|rd|th)?", w)
    if m:
        return int(m.group(1))
    parts = w.split()
    if len(parts) == 1:
        return ORDINALS.get(parts[0])
    if len(parts) == 2 and parts[0] == "twenty" and parts[1] in ORDINALS and ORDINALS[parts[1]] < 10:
        return 20 + ORDINALS[parts[1]]
    if len(parts) == 2 and parts[0] == "thirty" and parts[1] in ORDINALS and ORDINALS[parts[1]] < 10:
        return 30 + ORDINALS[parts[1]]
    return None


# "Inland Revenue Act, No. 10 of 2006"   "Judicature Act, No. 2 of 1978"   "Ordinance No. 2 of 1842"
CITATION_RE = re.compile(
    r"(?P<name>(?:[A-Z(][\w'’()&,.\-]*\s+(?:(?:[A-Z(][\w'’()&,.\-]*|of|and|for|on|in|the)\s+){0,12}?)?)"
    r"(?P<kind>Act|Ordinance|Law)\s*[,.]?\s*(?:\(\s*Chapter\s*\d+\s*\)\s*,?\s*)?"
    r"No\.?\s*(?P<num>\d{1,3})\s*,?\s*of\s*(?P<year>1[789]\d\d|20\d\d)",
)


def parse_citation(text: str) -> Optional[dict]:
    """Parse the first statutory citation in text. Returns dict(kind, number, year, name, id, raw)."""
    m = CITATION_RE.search(text or "")
    if not m:
        return None
    kind = m.group("kind")
    itype = {"Act": "PRINCIPAL_ACT", "Ordinance": "ORDINANCE", "Law": "LAW"}[kind]
    name = re.sub(r"\s+", " ", m.group("name")).strip(" ,")
    name = re.sub(r"^(?:the|of|by|under|in|to)\s+", "", name, flags=re.I)
    return {
        "kind": kind, "number": int(m.group("num")), "year": int(m.group("year")),
        "name": f"{name} {kind}".strip() if name else kind,
        "id": numbered_id(itype, int(m.group("year")), int(m.group("num"))),
        "raw": re.sub(r"\s+", " ", m.group(0)).strip(),
    }


def stable_hash(*parts: object, n: int = 16) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:n]


def file_id_from_sha(sha256: str) -> str:
    return f"F-{sha256[:16]}"


def fs_name(identifier: str) -> str:
    """Identifier -> safe file name (ids never contain path separators, but be defensive)."""
    return identifier.replace("/", "__")
