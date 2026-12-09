"""Page layout analysis shared by metadata extraction and structure parsing.

Every line of a page is put into exactly one group:
  furniture - running headers, page numbers, printer's codes, legacy-font (non-English) lines
  margin    - marginal notes printed beside the body column (these are section headings)
  body      - the legal text itself
Nothing is deleted from the extracted text; this only decides how lines are used.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import dataclass, field

from ..models import ExtractionResult, TextLine

WIDE = 0.28          # a line wider than this share of the page width is "body width"
# no trailing "." - "182." at the foot of a page is a section number, not a page number
PAGE_NO_RE = re.compile(r"^[\(\[{]?\s*[\dlI]{1,4}\s*[\)\]}]?$|^\(?[ivxlc]{1,6}\)?$")
PRINT_CODE_RE = re.compile(
    r"\b(?:PL|PG)\s*[-—–]?\s*\d{3,}|\(\d{2}/\d{2,4}\)\s*$|\bEOG\s*\d|^[@©®]?\s*\d{4,6}\s*[—–-]\s*[\d,]+\s*\(\d+\)"
    r"|can be downloaded from|Printed at the department of Government Printing", re.I)


@dataclass
class Line:
    page: int
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    bold: bool = False
    size: float | None = None
    conf: float | None = None
    method: str = ""
    col: int = 0                             # text column on the page (0 = left / only column)
    indent: float | None = None              # x0 relative to the body column's left edge

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def h(self) -> float:
        return max(1.0, self.y1 - self.y0)


@dataclass
class PageLayout:
    page: int
    width: float
    height: float
    method: str
    body: list[Line] = field(default_factory=list)
    margin: list[Line] = field(default_factory=list)
    furniture: list[Line] = field(default_factory=list)
    body_left: float | None = None
    body_right: float | None = None
    ocr_mean_conf: float | None = None
    columns: int = 1


def _norm_key(text: str) -> str:
    return re.sub(r"[\d\W_]+", "", text.lower())


def _to_line(page: int, tl: TextLine, method: str) -> Line:
    x0, y0, x1, y1 = tl.bbox
    return Line(page, tl.text.strip(), x0, y0, x1, y1, bool(tl.bold), tl.size, tl.conf, method)


def _merge_rows(lines: list[Line]) -> list[Line]:
    """Join pieces printed on the same baseline (e.g. a bold '1.' and the text after it)."""
    lines = sorted(lines, key=lambda l: (l.yc, l.x0))
    rows: list[list[Line]] = []
    for ln in lines:
        if rows:
            last = rows[-1][-1]
            if abs(ln.yc - last.yc) < 0.5 * min(ln.h, last.h) and                     (ln.x0 >= last.x1 - 2 or ln.x1 <= rows[-1][0].x0 + 2):     # piece to the right OR left
                rows[-1].append(ln)
                continue
        rows.append([ln])
    merged = []
    for row in rows:
        row.sort(key=lambda l: l.x0)
        first = row[0]
        text = " ".join(r.text for r in row)
        confs = [r.conf for r in row if r.conf is not None]
        merged.append(Line(first.page, text, first.x0, min(r.y0 for r in row), max(r.x1 for r in row),
                           max(r.y1 for r in row), first.bold, first.size,
                           round(sum(confs) / len(confs), 1) if confs else None, first.method, first.col))
    return merged


def analyse(ext: ExtractionResult, page_start: int | None = None, page_end: int | None = None,
            *, gutters: dict[int, float] | None = None) -> list[PageLayout]:
    pages = [p for p in ext.pages if (page_start is None or p.page >= page_start) and (page_end is None or p.page <= page_end)]
    # When analysing a page range inside a big volume, use the whole file for repetition statistics.
    all_pages = ext.pages
    n = len(all_pages)

    # 1. repeated header/footer text (running heads)
    band_counts: Counter[str] = Counter()
    for p in all_pages:
        keys = set()
        for tl in p.lines:
            y0, y1 = tl.bbox[1], tl.bbox[3]
            if y1 < 0.25 * p.height or y0 > 0.85 * p.height:
                k = _norm_key(tl.text)
                if len(k) >= 4:
                    keys.add(k)
        band_counts.update(keys)
    repeat_min = max(3, int(0.2 * n))
    repeated = {k for k, c in band_counts.items() if c >= repeat_min}

    # 2. document-level body column per page parity (fallback for short pages)
    parity_bounds: dict[int, list[tuple[float, float]]] = {0: [], 1: []}
    for p in all_pages:
        for tl in p.lines:
            if not tl.flags and (tl.bbox[2] - tl.bbox[0]) > WIDE * p.width:
                parity_bounds[p.page % 2].append((tl.bbox[0], tl.bbox[2]))

    def bounds(items: list[tuple[float, float]]) -> tuple[float, float] | None:
        if len(items) < 3:
            return None
        xs0 = sorted(a for a, _ in items)
        xs1 = sorted(b for _, b in items)
        # second-smallest left edge / second-largest right edge: stable across pages and robust
        # to a single stray line (percentiles drift on pages full of indented quoted text)
        return xs0[1], xs1[-2]

    doc_bounds = {k: bounds(v) for k, v in parity_bounds.items()}

    layouts = []
    for p in pages:
        pl = PageLayout(p.page, p.width, p.height, p.method, ocr_mean_conf=p.ocr_mean_conf)
        cand: list[Line] = []
        for tl in p.lines:
            ln = _to_line(p.page, tl, p.method)
            if not ln.text:
                continue
            top = ln.y1 < 0.25 * p.height
            bottom = ln.y0 > 0.78 * p.height
            if tl.flags:                                               # legacy-font Sinhala etc.
                pl.furniture.append(ln)
            elif (top or ln.y0 > 0.85 * p.height) and _norm_key(ln.text) in repeated:
                pl.furniture.append(ln)
            elif (ln.y1 < 0.235 * p.height or ln.y0 > 0.85 * p.height) and PAGE_NO_RE.match(ln.text) and (ln.x1 - ln.x0) < 0.12 * p.width:
                pl.furniture.append(ln)
            elif bottom and PRINT_CODE_RE.search(ln.text):
                pl.furniture.append(ln)
            elif re.fullmatch(r"EOG\s*\d+\s*[-–]\s*\d+", ln.text):        # gazette printer's job number
                pl.furniture.append(ln)
            else:
                cand.append(ln)

        cand = _join_labels(cand)
        gutter = (gutters or {}).get(p.page) or find_gutter(cand, p.width)
        columns = ([[l for l in cand if l.x1 <= gutter + 2], [l for l in cand if l.x1 > gutter + 2]]
                   if gutter else [cand])
        pl.columns = len(columns)
        for col_no, col in enumerate(columns):
            wide = [(l.x0, l.x1) for l in col if (l.x1 - l.x0) > (WIDE / len(columns)) * p.width]
            b = bounds(wide) or (None if gutter else doc_bounds.get(p.page % 2))
            body, margin = [], []
            if b:
                if col_no == 0:
                    pl.body_left, pl.body_right = b
                for ln in col:
                    ln.col = col_no
                    hanging_number = (bool(re.fullmatch(r"[\dlI]{1,4}[A-Z]{0,3}\s*[.,]", ln.text))
                                      and ln.x1 > b[0] - 25 and ln.x0 < b[0] + 30)   # left edge only
                    if not hanging_number and (ln.x1 <= b[0] + 3 or ln.x0 >= b[1] - 3):
                        margin.append(ln)
                    else:
                        body.append(ln)
            else:
                for ln in col:
                    ln.col = col_no
                body = col
            merged = _merge_rows(body)
            left_edge = b[0] if b else (min((l.x0 for l in merged), default=0.0))
            for ln in merged:
                ln.indent = round(ln.x0 - left_edge, 1)
            pl.body.extend(merged)                       # column order: left column first, then right
            pl.margin.extend(sorted(margin, key=lambda l: (l.y0, l.x0)))
        layouts.append(pl)
    return layouts


def _join_labels(lines: list[Line]) -> list[Line]:
    """Join a label printed as a separate piece ('1.', '(4)', '(a)', '(xvii)') to the text that
    follows it on the same baseline, so labels are never mistaken for marginal notes.
    Order-independent: the label may sort before or after its text (baselines differ slightly)."""
    label_re = re.compile(r"^[“\"‘]?\(?[\dlI]{1,4}[A-Z]{0,3}\)?[.,]?$|^[“\"‘]?\(\s?[a-z]{1,10}\s?\)$|^[“\"‘]?\(\s?[ivxlcI]{1,8}\s?\)$|^[“\"‘]?\([A-Z]\)$")
    lines = sorted(lines, key=lambda l: (l.yc, l.x0))
    used: set[int] = set()
    joined: dict[int, Line] = {}
    for i, a in enumerate(lines):
        if i in used or not label_re.match(a.text):
            continue
        best = None
        for j in range(max(0, i - 8), min(i + 8, len(lines))):
            if j == i or j in used:
                continue
            b = lines[j]
            gap = b.x0 - a.x1
            if abs(b.yc - a.yc) < 0.6 * min(a.h, b.h) and 0 <= gap <= 22 and not label_re.match(b.text):
                if best is None or gap < best[1]:
                    best = (j, gap)
        if best:
            j = best[0]
            b = lines[j]
            used.update({i, j})
            joined[i] = Line(a.page, f"{a.text} {b.text}", a.x0, min(a.y0, b.y0), b.x1, max(a.y1, b.y1), a.bold,
                             b.size or a.size, a.conf if b.conf is None else b.conf, a.method, a.col)
    out = []
    for i, ln in enumerate(lines):
        if i in joined:
            out.append(joined[i])
        elif i not in used:
            out.append(ln)
    return out


def find_gutter(lines: list[Line], width: float) -> float | None:
    """x position of an empty vertical gutter between two text columns, or None (single column)."""
    if len(lines) < 12:
        return None
    best = None
    for gx in range(int(0.35 * width), int(0.65 * width), 2):
        crossing = sum(1 for l in lines if l.x0 < gx - 2 and l.x1 > gx + 2)
        left = sum(1 for l in lines if l.x1 <= gx and (l.x1 - l.x0) > 0.15 * width)
        right = sum(1 for l in lines if l.x0 >= gx and (l.x1 - l.x0) > 0.15 * width)
        if crossing <= max(1, 0.03 * len(lines)) and left >= 0.25 * len(lines) and right >= 0.25 * len(lines):
            score = (crossing, abs(gx - width / 2))
            if best is None or score < best[0]:
                best = (score, gx)
    return best[1] if best else None


def group_margin_notes(margin: list[Line]) -> list[Line]:
    """Combine consecutive marginal-note lines into single notes (one per heading)."""
    notes: list[Line] = []
    # group per column and per side (left/right margin), top to bottom
    for ln in sorted(margin, key=lambda l: (l.col, round(l.x0 / 60), l.y0)):
        if notes:
            last = notes[-1]
            gap = ln.y0 - last.y1
            if 0 - ln.h < gap < 0.9 * ln.h and abs(ln.x0 - last.x0) < 15 and ln.col == last.col:
                # keep the printed line breaks (verbatim); consumers may normalise for display
                notes[-1] = Line(last.page, last.text + "\n" + ln.text,
                                 min(last.x0, ln.x0), last.y0, max(last.x1, ln.x1), ln.y1, method=last.method, col=last.col)
                continue
        notes.append(Line(ln.page, ln.text, ln.x0, ln.y0, ln.x1, ln.y1, method=ln.method, col=ln.col))
    return sorted(notes, key=lambda n: (n.col, n.y0))


def body_text(layouts: list[PageLayout]) -> str:
    return "\n".join(l.text for pl in layouts for l in pl.body)


def joined_for_matching(lines: list[str]) -> str:
    """Single-line text for regex matching only (never stored as statutory text):
    removes end-of-line hyphenation ('Amend-' + 'ment') and collapses whitespace."""
    out = ""
    for t in lines:
        t = t.strip()
        if not t:
            continue
        if out.endswith("-") and t[:1].islower():
            out = out[:-1] + t
        else:
            out = f"{out} {t}" if out else t
    return re.sub(r"\s+", " ", out)


def median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None
