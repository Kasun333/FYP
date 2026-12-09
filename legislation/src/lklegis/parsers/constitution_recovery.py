"""Recover visibly printed words omitted by a consolidated PDF's digital text layer.

Only fragmented body rows with large horizontal holes are candidates. OCR comes from
the same immutable page, must retain the digital tokens in order, and is recorded.
The raw extraction is never overwritten.
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import re

from ..extractors.ocr import ocr_page_cached
from ..registry import load_file, raw_path
from ..models import TextLine


def recover_rows(ext, body_size, file_id):
    candidates = {}
    for page in ext.pages:
        rows = defaultdict(list)
        for line in page.lines:
            if line.size and line.size >= body_size * .94 and 85 < line.bbox[1] < page.height - 40:
                rows[round(line.bbox[1] / 3)].append(line)
        broken = []
        for row in rows.values():
            row.sort(key=lambda l: l.bbox[0])
            if len(row) >= 2 and any(b.bbox[0] - a.bbox[2] > body_size * 2.2 for a,b in zip(row,row[1:])):
                broken.append(row)
        if broken:
            candidates[page.page] = broken
    if not candidates:
        return ext, []
    f = load_file(file_id)
    print(f"Checking {len(candidates)} fragmented pages against OCR: {file_id}", flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(lambda n: (n, ocr_page_cached(raw_path(f), f.sha256, n - 1)), candidates))
    ext = ext.model_copy(deep=True)
    notes = []
    tokens = lambda t: re.findall(r"[a-z0-9]+", t.lower())
    for page in ext.pages:
        for row in candidates.get(page.page, []):
            x0, y0 = min(l.bbox[0] for l in row), min(l.bbox[1] for l in row)
            x1, y1 = max(l.bbox[2] for l in row), max(l.bbox[3] for l in row)
            ocr_lines = [l for l in results[page.page][1] if y0 - 2 <= (l.bbox[1] + l.bbox[3])/2 <= y1 + 2
                         and l.bbox[0] >= x0 - 5 and l.bbox[0] <= x1 + 10]
            ocr_lines.sort(key=lambda l: l.bbox[0])
            source = " ".join(l.text for l in row)
            recovered = " ".join(l.text for l in ocr_lines)
            source_tokens, recovered_tokens = tokens(source), tokens(recovered)
            it = iter(recovered_tokens)
            preserves = all(any(t == s for t in it) for s in source_tokens)
            if not preserves or len(recovered_tokens) <= len(source_tokens) or len(recovered) < len(source) + 8:
                continue
            conf = min((l.conf or 0 for l in ocr_lines), default=0)
            if conf < 75:
                continue
            boxes = {l.bbox for l in row}
            page.lines = [l for l in page.lines if l.bbox not in boxes]
            page.lines.append(TextLine(text=recovered, bbox=(x0,y0,max(l.bbox[2] for l in ocr_lines),y1),
                                       size=body_size, conf=conf, flags=["CONSTITUTION_OCR_ROW_RECOVERY"]))
            notes.append({"page": page.page, "reason": "OCR recovered words omitted by the PDF text layer",
                          "digital_text": source, "text": recovered, "confidence": conf,
                          "bbox": [x0,y0,x1,y1], "method": "tesseract_ocr", "file_id": file_id})
    return ext, notes
