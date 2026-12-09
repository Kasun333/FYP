"""Text operations used to apply amending instructions to provision text.

Matching is done in a "key space" that ignores whitespace, line breaks, hyphenation, dashes, case and
quote styles, so that "Act, No.8 of  2014" in an amending Act matches "Act, No. 8 of 2014" in the
principal Act. Every match is mapped back to exact positions in the provision text.
"""
from __future__ import annotations

import re

from ..utils.labels import next_letter, next_roman, normalise_label

QUOTE_MAP = {"“": '"', "”": '"', "‘": "'", "’": "'", "`": "'"}
SKIP = set(" \t\n\r-‐‑–— ")
LABEL_START_RE = re.compile(r"^(?:\d+[A-Z]*\s*\.\s|\(\s?[0-9a-zA-Z]{1,10}\s?\)|[“\"]\(|Provided\b|PART\b|CHAPTER\b|Explanation\b)")
KEEP_HYPHEN_PREFIX = re.compile(r"(?:^|\W)(sub|non|re|co|pre|self|inter|ex|quasi|semi|cross|over|under|post|anti|multi)-$", re.I)


CONTINUATION_RE = re.compile(r"^\(\s?[0-9a-zA-Z]{1,10}\s?\)\s*(?:of|thereof|and|or|to|in|is|are|shall|which|as|has|have|were|was)\b")


def reflow(text: str) -> str:
    """Join printed lines into logical lines: a new line only where a label / section number begins.
    A line such as '(c) of section 30 ...' continues a cross-reference and is NOT a new item.
    Line-end hyphenation is removed except after common prefixes ('sub-paragraph')."""
    out: list[str] = []
    for raw in (text or "").split("\n"):
        s = raw.strip()
        if not s:
            continue
        if out and (not LABEL_START_RE.match(s) or CONTINUATION_RE.match(s)):
            prev = out[-1]
            if prev.endswith("-") and s[:1].islower() and not KEEP_HYPHEN_PREFIX.search(prev):
                out[-1] = prev[:-1] + s
            elif prev.endswith("-"):
                out[-1] = prev + s
            else:
                out[-1] = f"{prev} {s}"
        else:
            out.append(s)
    return "\n".join(re.sub(r"[ \t]{2,}", " ", l) for l in out)


def keyed(text: str) -> tuple[str, list[int]]:
    chars, idx = [], []
    for i, ch in enumerate(text):
        if ch in SKIP:
            continue
        chars.append(QUOTE_MAP.get(ch, ch).lower())
        idx.append(i)
    return "".join(chars), idx


def keyed_alnum(text: str) -> tuple[str, list[int]]:
    """Like keyed(), but letters and digits only (punctuation-insensitive)."""
    chars, idx = [], []
    for i, ch in enumerate(text):
        if ch.isalnum():
            chars.append(ch.lower())
            idx.append(i)
    return "".join(chars), idx


def find_all(text: str, needle: str, start: int = 0, end: int | None = None, fuzzy: bool = False) -> list[tuple[int, int]]:
    """All matches of `needle` in text[start:end], as exact (start, end) positions in `text`.
    fuzzy=True ignores punctuation (used only as a second pass, and reported as such)."""
    end = len(text) if end is None else end
    k, idx = (keyed_alnum if fuzzy else keyed)(text)
    nk, _ = (keyed_alnum if fuzzy else keyed)(needle)
    nk = nk.strip("\"'")
    if not nk:
        return []
    out = []
    pos = k.find(nk)
    while pos >= 0:
        s, e = idx[pos], idx[pos + len(nk) - 1] + 1
        if s >= start and e <= end:
            out.append((s, e))
        pos = k.find(nk, pos + 1)
    return out


def label_positions(text: str, label: str, start: int = 0, end: int | None = None) -> list[int]:
    """Positions where '(label)' starts a logical line (optionally after a section number like '7. ')."""
    end = len(text) if end is None else end
    if re.fullmatch(r"[ivxlc]+", label):
        # printed roman numerals sometimes use a capital I for a lower-case l: '(xIv)' = (xlv), '(I)' = (l)
        lab = "".join("[lI]" if ch == "l" else re.escape(ch) for ch in label)
    else:
        lab = re.escape(label)
    rx = re.compile(r"(?m)^(?:\d+[A-Z]*(?:\s*\.\s*|\s+))?(?:\(\s?\d+[A-Z]?\s?\)\s*)?\(\s?" + lab + r"\s?\)")
    out = []
    for m in rx.finditer(text, start, end):
        # position of the label itself (the last '(' in the match)
        out.append(m.start() + m.group(0).rfind("("))
    return out


def _next_label(label: str) -> str | None:
    if label.isdigit():
        return str(int(label) + 1)
    m = re.fullmatch(r"(\d+)([A-Z]+)", label)
    if m:
        return None
    return next_roman(label) if re.fullmatch(r"[ivxlc]+", label) and not re.fullmatch(r"([a-z])\1*", label) else next_letter(label)


ANY_LABEL_RE = re.compile(r"(?m)^(?:\d+[A-Z]*(?:\s*\.\s*|\s+))?(?:\(\s?\d+[A-Z]?\s?\)\s*)?\(\s?([0-9a-zA-Z]{1,10})\s?\)")


def _labels_in(text: str, s: int, e: int) -> list[tuple[int, str]]:
    out = []
    for m in ANY_LABEL_RE.finditer(text, s, e):
        lb = m.group(1)
        if re.fullmatch(r"[ivxlcI]+", lb):
            lb = normalise_label(lb)                    # '(xIv)' -> 'xlv'
        out.append((m.start() + m.group(0).rfind("("), lb))
    return out


def _is_nested_letter(text: str, pos: int, label: str, s: int, e: int) -> bool:
    """A letter label such as '(b)' is nested (an inner list item, not the paragraph we want) when a
    roman series that was running before it continues after it, e.g. (xvi) ... (a) (b) ... (xvii)."""
    if not re.fullmatch(r"([a-z])\1*", label) or label in ("i", "v", "x", "l", "c"):
        return False
    before = [lb for p, lb in _labels_in(text, s, pos) if re.fullmatch(r"[ivxlc]+", lb) and next_roman(lb)]
    if not before:
        return False
    cont = next_roman(before[-1])
    sib = next_letter(label)
    for p, lb in _labels_in(text, pos + 1, e):
        if lb == sib or lb == "i":          # sibling found, or the candidate starts its own (i), (ii) ... list
            return False
        if lb == cont:
            return True
    return False


def _family_end(text: str, start: int, label: str, e: int) -> int:
    """End of the last item of a list when it has no next sibling: the first later label that is
    clearly not part of the same series (a number for lettered/roman items; for roman items also a
    letter far from the current numeral, e.g. '(c)' after '(lx)')."""
    roman_val = None
    from ..utils.labels import roman_to_int
    if re.fullmatch(r"[ivxlc]+", label) and not re.fullmatch(r"([a-z])\1*", label):
        roman_val = roman_to_int(label)
    for p, lb in _labels_in(text, start + 1, e):
        if lb.isdigit():
            return p
        if roman_val is not None:
            v = roman_to_int(lb) if re.fullmatch(r"[ivxlc]+", lb) else None
            if re.fullmatch(r"[a-z]+", lb) and (v is None or abs(v - roman_val) > 5):
                return p
    return e


def _candidate_ends(text: str, start: int, label: str, e: int) -> list[int]:
    nxt = _next_label(label)
    ends = [p for p in label_positions(text, nxt, start + 1, e)] if nxt else []
    ends = [p for p in ends if not _is_nested_letter(text, p, nxt, start, e)]
    if not ends:
        ends = [_family_end(text, start, label, e)]
    return ends + ([e] if ends[-1] != e else [])


def find_span(text: str, labels: list[str | None]) -> tuple[int, int] | None:
    """Narrow down to the span of e.g. ['1', 'b', 'xvii'] (subsection, paragraph, sub-paragraph).
    Each level is searched inside the previous span. Nested inner lists are skipped, and the search
    backtracks over alternative candidates when a deeper label is not found."""
    labs = [normalise_label(l) for l in labels if l]
    if not labs:
        return (0, len(text))

    def search(i: int, s: int, e: int) -> tuple[int, int] | None:
        lab = labs[i]
        for p in label_positions(text, lab, s, e):
            if _is_nested_letter(text, p, lab, s, e):
                continue
            for end in _candidate_ends(text, p, lab, e):
                if i + 1 == len(labs):
                    return (p, end)
                deeper = search(i + 1, p, end)
                if deeper:
                    return deeper
        return None

    return search(0, 0, len(text))


def strip_trailing_connector(text: str) -> str:
    return text.rstrip()
