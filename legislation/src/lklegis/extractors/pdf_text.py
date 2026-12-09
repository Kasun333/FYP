"""Page-level text extraction with automatic choice between the PDF text layer and OCR.

Per page:
  1. read the text layer with PyMuPDF (lines + positions + fonts)
  2. tag legacy-font Sinhala lines (ASCII-mapped fonts such as FM Abhaya) - kept verbatim, but not
     counted as English text
  3. decide: DIGITAL (good text layer) / needs OCR (no text, or garbled text) / blank
  4. OCR only the pages that need it (never OCR good digital pages)
Outputs data/processed/extracted_text/<file_id>.json (+ .txt with page markers for human checking).
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor

import pymupdf

from ..models import ExtractionResult, PageText, TextLine
from ..registry import iter_files, raw_path, save_file
from ..utils.config import TEXT_DIR, VALID_DIR, config_hash, load_config
from ..utils.io import atomic_write_text, read_json, utc_now, write_json
from . import ocr

log = logging.getLogger(__name__)

LEGACY_FONT_RE = re.compile(r"^(?:[A-Z]{6}\+)?(FM|GP-|DL-|Kaputa|Thibus|Bamini|Baamini|Kalaham)", re.I)
EXTRACTOR_VERSION = "0.7"
PUNCT = "()[]{}\"“”‘’'.,;:!?—–-*•"
WORD_RE = re.compile(r"^(?:[A-Za-z]+(?:[-'’][A-Za-z]+)*|\d+(?:[.,/:]\d+)*(?:st|nd|rd|th|[A-Za-z])?|[ivxlcIVXLC]+|[a-zA-Z])$")


def _good_token(tok: str) -> bool:
    core = tok.strip(PUNCT)
    if not core:
        return True                                   # pure punctuation such as "—" or ":-"
    if not WORD_RE.match(core):
        return False
    if core.isalpha() and len(core) >= 5 and not re.search(r"[aeiouyAEIOUY]", core):
        return False                                  # long vowel-less "words" are typical of garbage
    return True


def english_quality(text: str) -> float | None:
    """Share of tokens that look like English words, numbers or legal labels (0..1)."""
    toks = text.split()
    if len(toks) < 5:
        return None
    return round(sum(1 for t in toks if _good_token(t)) / len(toks), 3)


def output_path(file_id: str):
    return TEXT_DIR / f"{file_id}.json"


def _split_line_chars(ln: dict) -> list[list[tuple[dict, dict]]]:
    """Split one PDF text line into pieces wherever two consecutive characters are far apart.
    Some text layers put a marginal note and body text on the same 'line'."""
    pieces: list[list[tuple[dict, dict]]] = [[]]
    prev = None
    for span in ln["spans"]:
        gap_limit = max(8.0, 1.6 * span["size"])
        for ch in span["chars"]:
            if prev is not None and ch["bbox"][0] - prev["bbox"][2] > gap_limit and pieces[-1]:
                if ch["c"].strip() or True:
                    pieces.append([])
            pieces[-1].append((ch, span))
            if ch["c"].strip():
                prev = ch
    return [p for p in pieces if "".join(c["c"] for c, _ in p).strip()]


def _text_layer_page(page: pymupdf.Page) -> tuple[list[TextLine], str]:
    lines: list[TextLine] = []
    for b in page.get_text("rawdict")["blocks"]:
        for ln in b.get("lines", []):
            for piece in _split_line_chars(ln):
                txt = "".join(c["c"] for c, _ in piece)
                if not txt.strip():
                    continue
                spans = [s for _, s in piece]
                main = max(set(id(s) for s in spans), key=lambda i: sum(1 for s in spans if id(s) == i))
                span = next(s for s in spans if id(s) == main)
                inked = [c for c, _ in piece if c["c"].strip()]
                bbox = (min(c["bbox"][0] for c in inked), min(c["bbox"][1] for c in inked),
                        max(c["bbox"][2] for c in inked), max(c["bbox"][3] for c in inked))
                flags = ["LEGACY_SINHALA_FONT"] if LEGACY_FONT_RE.match(span["font"]) else []
                lines.append(TextLine(text=txt.strip(), bbox=tuple(round(v, 2) for v in bbox), size=round(span["size"], 2),
                                      bold=bool(span["flags"] & 16) or "Bold" in span["font"], font=span["font"], flags=flags))
    lines.sort(key=lambda l: (round(l.bbox[1] / 3), l.bbox[0]))
    return lines, page.get_text("text")


def extract_file(f, force: bool = False) -> dict:
    out = output_path(f.file_id)
    chash = f"{config_hash('extraction')}-v{EXTRACTOR_VERSION}"
    prev = read_json(out)
    if prev and not force and prev.get("sha256") == f.sha256 and prev.get("config_hash") == chash:
        return {"file_id": f.file_id, "skipped": "up to date"}

    cfg = load_config("extraction")
    tl, oc = cfg["text_layer"], cfg["ocr"]
    path = raw_path(f)
    pages: list[PageText] = []
    ocr_needed: list[int] = []
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc):
            lines, text = _text_layer_page(page)
            eng_text = "\n".join(l.text for l in lines if not l.flags)
            n_chars = len(re.sub(r"\s", "", eng_text))
            quality = english_quality(eng_text)
            has_images = bool(page.get_images())
            reasons = []
            if n_chars < tl["min_chars_per_page"] and has_images:
                reasons.append("no usable text layer (scanned page)")
            elif quality is not None and quality < tl["min_english_quality"]:
                reasons.append(f"garbled text layer (english_quality={quality})")
            pt = PageText(page=i + 1, method="pymupdf_text_layer", width=page.rect.width, height=page.rect.height,
                          text=text, lines=lines, n_chars=n_chars, english_quality=quality)
            if not lines and not has_images:
                pt.method = "blank"
            if reasons:
                pt.review_reasons = reasons
                ocr_needed.append(i)
            if any(l.flags for l in lines):
                pt.review_reasons.append("contains legacy-font Sinhala lines (tagged, not used as English text)")
            pages.append(pt)

    ocr_info = None
    if ocr_needed:
        ocr_info = ocr.ocr_settings() | {"processed_at": utc_now()}
        log.info("%s: OCR on %d/%d pages", f.file_id, len(ocr_needed), len(pages))
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda i: (i, ocr.ocr_page_cached(path, f.sha256, i)), ocr_needed))
        for i, (text, lines, mean, low) in results:
            p = pages[i]
            p.method, p.text, p.lines = "tesseract_ocr", text, lines
            p.n_chars = len(re.sub(r"\s", "", text))
            p.english_quality = english_quality(text)
            p.ocr_mean_conf, p.low_conf_words = mean, low
            if mean is None or mean < oc["low_confidence_page"]:
                p.needs_review = True
                p.review_reasons.append(f"low OCR confidence ({mean})")
            if p.n_chars < tl["min_chars_per_page"]:
                p.needs_review = True
                p.review_reasons.append("OCR produced almost no text")

    methods: dict[str, int] = {}
    for p in pages:
        methods[p.method] = methods.get(p.method, 0) + 1
    content_methods = {m for m in methods if m != "blank"}
    text_layer = ("SCANNED" if content_methods == {"tesseract_ocr"} else
                  "DIGITAL" if content_methods <= {"pymupdf_text_layer"} else "MIXED")
    if any("garbled" in r for p in pages for r in p.review_reasons):
        text_layer = "GARBLED" if text_layer == "DIGITAL" else text_layer

    result = ExtractionResult(file_id=f.file_id, sha256=f.sha256, page_count=len(pages), text_layer=text_layer,
                              methods=methods, ocr=ocr_info, config_hash=chash, processed_at=utc_now(), pages=pages)
    write_json(out, result.model_dump(mode="json"))
    atomic_write_text(out.with_suffix(".txt"),
                      "".join(f"\n===== page {p.page} [{p.method}] =====\n{p.text}" for p in pages))
    f.text_layer = text_layer
    f.pages_needing_ocr = [i + 1 for i in ocr_needed]
    save_file(f)

    report = {
        "file_id": f.file_id, "original_filename": f.original_filename, "page_count": len(pages),
        "text_layer": text_layer, "methods": methods, "ocr": ocr_info,
        "pages_needing_review": [{"page": p.page, "reasons": p.review_reasons} for p in pages if p.needs_review],
        "pages_with_notes": [{"page": p.page, "reasons": p.review_reasons} for p in pages if p.review_reasons and not p.needs_review],
        "mean_ocr_conf": (round(sum(p.ocr_mean_conf for p in pages if p.ocr_mean_conf) /
                                max(1, sum(1 for p in pages if p.ocr_mean_conf)), 1) if ocr_needed else None),
        "generated_at": utc_now(),
    }
    write_json(VALID_DIR / "extraction_reports" / f"{f.file_id}.json", report)
    return {"file_id": f.file_id, "text_layer": text_layer, "methods": methods,
            "review_pages": len(report["pages_needing_review"])}


def load_extraction(file_id: str) -> ExtractionResult | None:
    data = read_json(output_path(file_id))
    return ExtractionResult(**data) if data else None


def extract_all(force: bool = False) -> list[dict]:
    results = []
    for f in iter_files():
        try:
            results.append(extract_file(f, force=force))
        except Exception as exc:
            log.exception("extraction failed for %s", f.file_id)
            results.append({"file_id": f.file_id, "error": str(exc)})
    return results
