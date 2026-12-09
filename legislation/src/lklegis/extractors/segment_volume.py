"""Locate individual Ordinances inside a bound annual volume (page ranges only - the volume file is
never split or modified). Results are MACHINE_INFERRED and always flagged for human review."""
from __future__ import annotations

import re

from ..parsers.layout import PageLayout

# OCR renders "No. 10.— 1871." as 'Mo. 10.— 1871.', '3o. 11.—1871,', 'Wo. 13.—1871.', 'iro. 22.—1871.' ...
HEAD_RE = re.compile(r"^\W{0,3}[A-Za-z0-9]{0,3}[oO0][.,:;]?\s*([0-9£A-Za-z]{1,4})\s*[.,]?\s*[—–\-]+\s*(\d{4})[.,]?\s*$")
ORD_START_RE = re.compile(r"^\W{0,2}A[nu]\s+Ord[il1]nance\b", re.I)


def find_headings(layouts: list[PageLayout], year: int) -> list[dict]:
    """Headings 'No. N.—YEAR' that are immediately followed by 'An Ordinance ...' (running heads are not)."""
    found = []
    for pl in layouts:
        body = pl.body
        for i, ln in enumerate(body):
            m = HEAD_RE.match(ln.text)
            if not m or m.group(2) != str(year):
                continue
            if not any(ORD_START_RE.match(nxt.text) for nxt in body[i + 1:i + 4]):
                continue
            raw = m.group(1)
            number = int(raw) if raw.isdigit() else None
            found.append({"page": pl.page, "line_index": i, "heading_text": ln.text, "number_raw": raw,
                          "number": number, "y0": ln.y0})
    return found


def segment(layouts: list[PageLayout], year: int, wanted: list[int]) -> tuple[list[dict], list[str]]:
    heads = find_headings(layouts, year)
    warnings = []
    unreadable = [h for h in heads if h["number"] is None]
    if unreadable:
        warnings.append(f"{len(unreadable)} ordinance heading number(s) unreadable by OCR: "
                        + ", ".join(repr(h['heading_text']) for h in unreadable))
    by_page = {pl.page: pl for pl in layouts}
    segments = []
    for n in wanted:
        hits = [h for h in heads if h["number"] == n]
        if not hits:
            warnings.append(f"Ordinance No. {n} of {year} not found in volume")
            continue
        if len(hits) > 1:
            warnings.append(f"Ordinance No. {n} of {year}: {len(hits)} candidate headings; first used")
        start = hits[0]
        later = [h for h in heads if (h["page"], h["line_index"]) > (start["page"], start["line_index"])]
        if later:
            nxt = later[0]
            before = by_page[nxt["page"]].body[:nxt["line_index"]]
            chars_before = sum(len(l.text) for l in before if len(l.text) > 45)
            end_page = nxt["page"] if (nxt["page"] == start["page"] or chars_before > 150) else nxt["page"] - 1
            next_info = {"page": nxt["page"], "line_index": nxt["line_index"], "heading_text": nxt["heading_text"]}
        else:
            end_page = max(by_page)
            next_info = None
            warnings.append(f"Ordinance No. {n}: no following heading; segment runs to end of volume")
        segments.append({
            "number": n, "year": year, "page_start": start["page"], "page_end": end_page,
            "start": {"page": start["page"], "line_index": start["line_index"], "heading_text": start["heading_text"]},
            "next_heading": next_info,
            "method": "ocr_heading_detection ('No. N.—YEAR' followed by 'An Ordinance')",
            "provenance_level": "MACHINE_INFERRED", "needs_review": True,
        })
    return segments, warnings


def trim_to_segment(layouts: list[PageLayout], seg: dict) -> list[PageLayout]:
    """Drop body lines before the start heading and from the next heading onward (same pages only)."""
    out = []
    for pl in layouts:
        if not (seg["page_start"] <= pl.page <= seg["page_end"]):
            continue
        body = list(pl.body)
        nxt = seg.get("next_heading")
        if nxt and pl.page == nxt["page"]:
            body = body[:nxt["line_index"]]
        if pl.page == seg["start"]["page"]:
            body = body[seg["start"]["line_index"]:]
            margin = [m for m in pl.margin if m.y0 >= (body[0].y0 - 5 if body else 0)]
        else:
            margin = pl.margin
        if nxt and pl.page == nxt["page"] and pl.body[nxt["line_index"]:]:
            cut_y = pl.body[nxt["line_index"]].y0
            margin = [m for m in margin if m.y0 < cut_y - 5]
        copy = PageLayout(pl.page, pl.width, pl.height, pl.method, body=body, margin=margin, furniture=pl.furniture,
                          body_left=pl.body_left, body_right=pl.body_right, ocr_mean_conf=pl.ocr_mean_conf)
        out.append(copy)
    return out
