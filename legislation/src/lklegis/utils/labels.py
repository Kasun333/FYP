"""Helpers for statutory labels: roman numerals and repeated-letter paragraph labels.

Sri Lankan Acts use paragraph labels (a)..(z), (aa)..(zz), (aaa)... and roman sub-paragraphs
(i)..(lxxiv)...; OCR may also print '(Ixxiv)' with a capital I.
"""
from __future__ import annotations

import re

_ROMAN = [(1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
          (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]


def int_to_roman(n: int) -> str:
    out = ""
    for v, s in _ROMAN:
        while n >= v:
            out += s
            n -= v
    return out


def roman_to_int(s: str) -> int | None:
    s = s.lower()
    if not s or not re.fullmatch(r"[ivxlcdm]+", s):
        return None
    vals = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
    total, prev = 0, 0
    for ch in reversed(s):
        v = vals[ch]
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total if int_to_roman(total) == s else None          # reject non-canonical forms


def is_roman(s: str) -> bool:
    return roman_to_int(s) is not None


def next_roman(s: str | None) -> str | None:
    if s is None:
        return "i"
    n = roman_to_int(s)
    return int_to_roman(n + 1) if n else None


def is_letter_label(s: str) -> bool:
    return bool(re.fullmatch(r"([a-z])\1{0,9}", s))


def next_letter(s: str | None) -> str | None:
    """a->b, z->aa, qqqq->rrrr, zz->aaa."""
    if s is None:
        return "a"
    if not is_letter_label(s):
        return None
    if s[0] == "z":
        return "a" * (len(s) + 1)
    return chr(ord(s[0]) + 1) * len(s)


def normalise_label(s: str) -> str:
    """Strip brackets/spaces and repair a common misprint in roman numerals: a capital 'I' printed
    for a lower-case 'l' ('(Ixxiv)' = lxxiv, '(Ii)' = li, '(Iv)' = lv, '(I)' = l, '(xIv)' = xlv)."""
    t = re.sub(r"[\s()]", "", s or "")
    if t == "I":
        return "l"
    if re.fullmatch(r"I[ivxlc]*", t) and is_roman("l" + t[1:]):
        return "l" + t[1:]
    if re.fullmatch(r"[ivxlc]*I[ivxlcI]*", t) and is_roman(t.replace("I", "l")):
        return t.replace("I", "l")
    if re.fullmatch(r"[IVXLC][ivxlc]*", t) and is_roman(t.lower()):
        return t.lower()
    return t
