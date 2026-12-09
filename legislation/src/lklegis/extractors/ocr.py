"""Tesseract OCR wrapper (TSV output -> lines with boxes and confidences)."""
from __future__ import annotations

import csv
import io
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import pymupdf

from ..models import TextLine
from ..utils.config import load_config


class OcrUnavailable(RuntimeError):
    pass


def _cfg() -> dict:
    return load_config("extraction")["ocr"]


@lru_cache(maxsize=1)
def tesseract_version() -> str:
    exe = _cfg()["tesseract_path"]
    if not Path(exe).exists():
        raise OcrUnavailable(f"Tesseract not found at {exe}")
    out = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (out.stdout or out.stderr).splitlines()[0].strip()


def ocr_settings() -> dict:
    c = _cfg()
    return {"engine": "tesseract", "version": tesseract_version(), "languages": c["languages"],
            "dpi": c["dpi"], "psm": c["psm"], "split_gap_ratio": c.get("split_gap_ratio", 0.03),
            "line_splitting": "margin-column-v5"}


def ocr_page_cached(pdf_path: Path, sha256: str, page_index: int):
    """OCR results are cached per (file bytes, page, OCR settings) so reruns never repeat OCR work."""
    from ..utils.config import STATE_DIR
    from ..utils.io import read_json, write_json
    import hashlib, json
    key = hashlib.sha256(json.dumps(ocr_settings(), sort_keys=True).encode()).hexdigest()[:10]
    cache = STATE_DIR / "ocr_cache" / f"{sha256[:16]}_p{page_index + 1:04d}_{key}.json"
    hit = read_json(cache)
    if hit:
        return hit["text"], [TextLine(**l) for l in hit["lines"]], hit["mean"], hit["low"]
    text, lines, mean, low = ocr_page(pdf_path, page_index)
    write_json(cache, {"text": text, "lines": [l.model_dump(mode="json") for l in lines], "mean": mean, "low": low})
    return text, lines, mean, low


def ocr_page(pdf_path: Path, page_index: int) -> tuple[str, list[TextLine], float | None, int]:
    """OCR one page. Returns (text, lines, mean word confidence, number of low-confidence words)."""
    c = _cfg()
    with pymupdf.open(pdf_path) as doc:
        pix = doc[page_index].get_pixmap(dpi=c["dpi"])
    with tempfile.TemporaryDirectory() as tmp:
        img = Path(tmp) / "page.png"
        pix.save(img)
        res = subprocess.run([c["tesseract_path"], str(img), "stdout", "-l", c["languages"], "--psm", str(c["psm"]), "tsv"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"tesseract failed: {res.stderr[:300]}")
    scale = 72.0 / c["dpi"]
    groups: dict[tuple, list[dict]] = {}
    for row in csv.DictReader(io.StringIO(res.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not (row.get("text") or "").strip():
            continue
        key = (int(row["block_num"]), int(row["par_num"]), int(row["line_num"]))
        groups.setdefault(key, []).append(row)

    # Split a Tesseract "line" wherever there is a large horizontal gap: otherwise marginal notes
    # printed beside the body text get glued onto body lines.
    # Two rules: (a) any gap wider than split_gap_ratio of the page width; (b) a smaller gap (> 20px)
    # that crosses into a margin column. Margin columns are located from lines that stand alone in
    # the outer 35% of the page (e.g. the continuation lines of a marginal note).
    gap_px = c.get("split_gap_ratio", 0.03) * pix.width
    W = pix.width

    def edges(ws):
        return min(int(w["left"]) for w in ws), max(int(w["left"]) + int(w["width"]) for w in ws)

    spans = [edges(ws) for ws in groups.values()]
    right_starts = [l for l, r in spans if l > 0.65 * W and (r - l) < 0.3 * W]
    left_ends = [r for l, r in spans if r < 0.35 * W and (r - l) < 0.3 * W]
    margin_r_start = min(right_starts) if right_starts else None    # left edge of right margin column
    margin_l_end = max(left_ends) if len(left_ends) >= 2 else None   # right edge of left margin column

    def crosses_edge(prev: dict, w: dict) -> bool:
        p_right, w_left = int(prev["left"]) + int(prev["width"]), int(w["left"])
        if w_left - p_right <= 20:
            return False
        if margin_r_start is not None and w_left >= margin_r_start - 10 and p_right < margin_r_start - 20:
            return True
        return margin_l_end is not None and p_right <= margin_l_end + 10 and w_left > margin_l_end + 20

    split_groups: dict[tuple, list[dict]] = {}
    for key, words in groups.items():
        words = sorted(words, key=lambda w: int(w["left"]))
        part, current = 0, [words[0]]
        for prev, w in zip(words, words[1:]):
            if int(w["left"]) - (int(prev["left"]) + int(prev["width"])) > gap_px or crosses_edge(prev, w):
                split_groups[key + (part,)] = current
                part, current = part + 1, []
            current.append(w)
        split_groups[key + (part,)] = current
    groups = split_groups

    lines, confs, low = [], [], 0
    text_parts, prev_par = [], None
    for key in sorted(groups):
        words = groups[key]
        wc = [float(w["conf"]) for w in words if float(w["conf"]) >= 0]
        confs.extend(wc)
        low += sum(1 for v in wc if v < c["low_confidence_word"])
        x0 = min(int(w["left"]) for w in words)
        y0 = min(int(w["top"]) for w in words)
        x1 = max(int(w["left"]) + int(w["width"]) for w in words)
        y1 = max(int(w["top"]) + int(w["height"]) for w in words)
        txt = " ".join(w["text"] for w in words)
        lines.append(TextLine(text=txt, bbox=(x0 * scale, y0 * scale, x1 * scale, y1 * scale),
                              conf=round(sum(wc) / len(wc), 1) if wc else None))
        if prev_par is not None and key[:2] != prev_par:
            text_parts.append("")                       # blank line between paragraphs
        text_parts.append(txt)
        prev_par = key[:2]
    mean = round(sum(confs) / len(confs), 1) if confs else None
    return "\n".join(text_parts), lines, mean, low
