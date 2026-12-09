"""Parse dates as printed in Sri Lankan legislation. Returns None when unsure (never guesses)."""
from __future__ import annotations

import re
from datetime import date
from typing import Optional

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
     "november", "december"], start=1)}
DAY_WORDS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
    "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14,
    "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18, "nineteenth": 19,
    "twentieth": 20, "thirtieth": 30,
}
UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}


def _mk(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date(text: str) -> Optional[date]:
    """'30th October, 2015' | '31st of October, 2022' | 'October 30, 2015' | '12 th February, 2024' |
    '7th September. 1978' | '28 May 2012' | '2024-02-13'."""
    if not text:
        return None
    t = re.sub(r"\s+", " ", text.strip())
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    if m:
        return _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"\b(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:day\s+)?(?:of\s+)?([A-Za-z]+)[\s.,]+(\d{4})\b", t)
    if m and m.group(2).lower() in MONTHS:
        return _mk(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    m = re.search(r"\b([A-Za-z]+)\s+(\d{1,2})\s*(?:st|nd|rd|th)?\s*,?\s*(\d{4})\b", t)
    if m and m.group(1).lower() in MONTHS:
        return _mk(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    return None


def _words_to_int(words: str) -> Optional[int]:
    """'One thousand Eight hundred and Seventy-one' -> 1871 ; 'Twenty-fifth' handled by day parser."""
    toks = [w for w in re.split(r"[\s\-]+", words.lower()) if w and w != "and"]
    total, current = 0, 0
    for w in toks:
        if w in UNITS:
            current += UNITS[w]
        elif w in TEENS:
            current += TEENS[w]
        elif w in TENS:
            current += TENS[w]
        elif w == "hundred":
            current *= 100
        elif w == "thousand":
            total += current * 1000
            current = 0
        else:
            return None
    return total + current or None


def _day_words(words: str) -> Optional[int]:
    toks = [w for w in re.split(r"[\s\-]+", words.lower()) if w]
    if len(toks) == 1:
        return DAY_WORDS.get(toks[0])
    if len(toks) == 2 and toks[0] in TENS and toks[1] in DAY_WORDS and DAY_WORDS[toks[1]] < 10:
        return TENS[toks[0]] + DAY_WORDS[toks[1]]
    return None


def parse_worded_date(text: str) -> Optional[date]:
    """'the Thirtieth day of October, One thousand Eight hundred and Seventy-one'."""
    m = re.search(r"([A-Za-z]+(?:[\s-][A-Za-z]+)?)\s+day\s+of\s+([A-Za-z]+)\s*,?\s*((?:[A-Za-z]+(?:\s[:;'\"|·•]+\s|[\s-])*){2,8})",
                  text or "")
    if not m or m.group(2).lower() not in MONTHS:
        return None
    words = [w for w in re.split(r"[\s]+", m.group(1)) if w.lower() != "the"]
    day = _day_words(" ".join(words[-2:])) or _day_words(words[-1]) if words else None
    # OCR often leaves stray marks between words ("Eight hundred : and Seventy-one"): drop isolated
    # punctuation tokens, and only end the year phrase at a real sentence/clause break.
    year_words = re.sub(r"\s+[:;'\"|·•]+\s+", " ", m.group(3) + " ")
    year_words = re.split(r"[.,;]", year_words)[0]
    year = _words_to_int(year_words)
    if not day or not year:
        return None
    return _mk(year, MONTHS[m.group(2).lower()], day)
