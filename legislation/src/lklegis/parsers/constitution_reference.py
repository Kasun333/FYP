"""Layout profile for the two-column Constitution reference (revised edition).

Separate printed marginal notes before row merging. The raw extraction is retained;
removed layout elements are returned as margin/furniture, not discarded source text.
"""
from collections import defaultdict
import re
import statistics

import pymupdf

from ..extractors.pdf_text import _split_line_chars
from ..models import TextLine
from ..registry import load_file, raw_path

from .layout import _to_line, analyse


def _pieces(pdf_page, bounds, split):
    """Split mixed margin/body PDF lines using their original font spans.

    Some margins are only a few points from body text, so the general extractor's
    gap threshold cannot separate them. Preserve character order within each piece.
    """
    for block in pdf_page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for original in _split_line_chars(line):
                groups = []
                for char, span in original:
                    col = int((span["bbox"][0]+span["bbox"][2])/2 >= split)
                    b = bounds.get(col)
                    margin = bool(b and .06*pdf_page.rect.height < span["bbox"][1] < .92*pdf_page.rect.height and (
                        span["bbox"][2] <= b[0]+3 or span["bbox"][0] >= b[1]-3 or
                        (span["size"] < b[2]*.94 and span["bbox"][0] < b[0]-12)))
                    if re.fullmatch(r"\s*\d+[A-Z]*\s*[.,]?\s*", "".join(c['c'] for c in span['chars'])):
                        margin = False
                    zone = (margin,col)
                    if not groups or groups[-1][0] != zone:
                        groups.append((zone, []))
                    groups[-1][1].append((char,span))
                for (margin,col), cells in groups:
                    ink = [(c,s) for c,s in cells if c["c"].strip()]
                    if not ink:
                        continue
                    main = max((s for _,s in ink),key=lambda s:sum(t is s for _,t in ink))
                    yield margin,col,TextLine(
                        text="".join(c["c"] for c,_ in cells).strip(),
                        bbox=(min(c["bbox"][0] for c,_ in ink),min(c["bbox"][1] for c,_ in ink),
                              max(c["bbox"][2] for c,_ in ink),max(c["bbox"][3] for c,_ in ink)),
                        size=main["size"],font=main["font"],bold=bool(main["flags"] & 16) or "Bold" in main["font"])


def reference_layouts(ext, page_start=None, page_end=None):
    with pymupdf.open(raw_path(load_file(ext.file_id))) as pdf:
        return _reference_layouts(ext,pdf,page_start,page_end)


def _reference_layouts(ext,pdf,page_start,page_end):
    margins, footers = defaultdict(list), defaultdict(list)
    gutters = {}
    pages = []
    for page in ext.pages:
        split = page.width / 2
        bounds = {}
        spans = [s for block in pdf[page.page-1].get_text("dict")["blocks"]
                 for line in block.get("lines",[]) for s in line["spans"]]
        for col in (0, 1):
            wide = [s for s in spans if s['size'] >= 9.8
                    and s['bbox'][2]-s['bbox'][0] > .25*page.width
                    and .06*page.height < s['bbox'][1] < .92*page.height
                    and ((s['bbox'][0]+s['bbox'][2])/2 < split if col == 0 else (s['bbox'][0]+s['bbox'][2])/2 > split)]
            if len(wide) >= 5:
                left = sorted(s['bbox'][0] for s in wide)
                right = sorted(s['bbox'][2] for s in wide)
                bounds[col] = (left[int(len(left)*.1)],right[min(len(right)-1,int(len(right)*.9))],
                               statistics.median(s['size'] for s in wide))
        if len(bounds)==2 and page.page>1 and bounds[0][1]<bounds[1][0]:
            split = (bounds[0][1]+bounds[1][0])/2
            gutters[page.page] = split
        kept = []
        pieces = _pieces(pdf[page.page-1],bounds,split) if page.page>1 and bounds else ((False,0,l) for l in page.lines)
        for margin, col, line in pieces:
            text = line.text.strip()
            if re.fullmatch(r"1/\d+", text) and line.bbox[1] > .85*page.height:
                footers[page.page].append(line)
            elif margin:
                margins[page.page].append((col,line))
            else:
                kept.append(line)
        pages.append(page.model_copy(update={"lines":kept}))
    layouts = analyse(ext.model_copy(update={"pages":pages}),page_start,page_end,gutters=gutters)
    for layout in layouts:
        for col, raw in margins[layout.page]:
            line = _to_line(layout.page,raw,layout.method)
            line.col = col
            layout.margin.append(line)
        layout.furniture.extend(_to_line(layout.page,l,layout.method) for l in footers[layout.page])
    return layouts
