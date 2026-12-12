"""Step 2 - Extract text page by page (with provenance and quality flags).

Input : dataset/manifest.csv (Step 1) + the PDFs
Output: dataset/pages.jsonl            one JSON record per PDF page (raw text, unchanged)
        dataset/extraction_report.csv  one row per document (quality summary)
        dataset/text/<case_id>.txt     human-readable text with page markers (for checking/annotation)

Every PDF already has a text layer (scans OCR'd by the publisher), so we read that layer with
PyMuPDF and only *flag* pages that need attention:

  needs_ocr       the page image has much more ink than the text layer explains: a scan with no
                  text layer, or Sinhala/Tamil passages the publisher's English OCR skipped.
                  Detected by rendering the page and comparing ink coverage with character count.
  spaced_letters  OCR split words into letters ('C O U R T', 'recom m endation') - fixable in Step 3
  unknown_words   many words that occur nowhere else in the corpus (garbled OCR)

pages.jsonl fields
  case_id, page (1-based PDF page), printed_page (law-report page number read from the running
  header, null if absent/implausible), printed_page_inferred (gaps filled from neighbouring pages),
  text, n_chars, n_tokens, alpha_ratio, known_word_ratio, single_char_ratio, ink_ratio,
  needs_ocr, spaced_letters, unknown_words, layout ("law_report" | "web_retyped"),
  source ("pdf_text_layer")
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext

import numpy as np
import pandas as pd
import pymupdf

from common import DATASET_DIR, EXTRACTION_REPORT_CSV, FYP_DIR, MANIFEST_CSV, PAGES_JSONL, TEXT_DIR

MIN_KNOWN_WORD_RATIO = 0.80   # share of words found in >= MIN_DOC_FREQ documents of the corpus
MIN_DOC_FREQ = 3
MAX_SINGLE_CHAR_RATIO = 0.25  # share of one-letter tokens
RENDER_DPI = 30               # low-resolution render, only used to measure ink coverage
MIN_INK_FOR_OCR = 0.02        # ignore nearly blank pages ('I agree.' pages score ~0.005)
TEXT_TO_INK_FLOOR = 0.3       # flag if chars < 30% of what the page's ink normally corresponds to
                              # (0.4 flagged dark-background scans that have a full text layer)

RE_WORD = re.compile(r"[A-Za-z]+")
RE_ONLY_NUMBER = re.compile(r"^\d(?:\s?\d){0,3}$")                 # '331', '2 8 8'
RE_TRAILING_NUMBER = re.compile(r"[)\]\.]\s*(\d{1,4})\s*$")        # '... (De Alwis, J.) 287'
RE_WEB_RETYPED = re.compile(r"\b\d{4}/V\d-SRI-LR-\d+\b", re.IGNORECASE)  # '2014/V1-SRI-LR-128'


def find_printed_page(text: str) -> int | None:
    """Law-report page number from the running header at the top of the page."""
    lines = [l.strip() for l in text.splitlines() if l.strip()][:8]
    for line in lines:
        if RE_ONLY_NUMBER.match(line):
            return int(line.replace(" ", ""))
    for line in lines[:3]:
        if m := RE_TRAILING_NUMBER.search(line):
            return int(m.group(1))
    return None


def infer_page_sequence(detected: list[int | None]) -> tuple[list[int | None], list[int | None], float]:
    """Keep detected numbers that agree with a nearby page, then fill gaps that are unambiguous.

    PDFs sometimes contain unnumbered inserted pages (tables, annexes), so a single global offset
    is wrong; we only fill a gap when the numbers on both sides leave no doubt.
    Returns (plausible, inferred, consistency).
    """
    n = len(detected)
    plausible: list[int | None] = [None] * n
    for i, p in enumerate(detected):
        if p is None:
            continue
        if n == 1 or any(detected[j] is not None and detected[j] - p == j - i
                         for j in range(max(0, i - 4), min(n, i + 5)) if j != i):
            plausible[i] = p

    inferred = plausible[:]
    known = [i for i, p in enumerate(plausible) if p is not None]
    for a, b in zip(known, known[1:]):
        if plausible[b] - plausible[a] == b - a:
            for k in range(a + 1, b):
                inferred[k] = plausible[a] + (k - a)
    if known:  # pages before the first / after the last numbered page (first page often unnumbered)
        for k in range(known[0]):
            inferred[k] = plausible[known[0]] - (known[0] - k)
        for k in range(known[-1] + 1, n):
            inferred[k] = plausible[known[-1]] + (k - known[-1])

    n_detected = sum(p is not None for p in detected)
    consistency = len(known) / n_detected if n_detected else 0.0
    return plausible, inferred, consistency


def ink_ratio(page: pymupdf.Page) -> float:
    """Mean darkness (0 = white, 1 = black) of the page body; top 10% skipped (running header).

    Mean darkness rather than a dark-pixel count: thin Sinhala/Tamil strokes render as light
    grey at low resolution and would be missed by a threshold.
    """
    pix = page.get_pixmap(dpi=RENDER_DPI, colorspace=pymupdf.csGRAY, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
    body = img[int(pix.height * 0.10):]
    return float((255 - body.astype(np.int16)).mean() / 255) if body.size else 0.0


def read_document(pdf_path: str, tessdata: str | None = None) -> tuple[list[dict], str]:
    """Text layer + ink measure for every page (runs in a worker process)."""
    try:
        with pymupdf.open(FYP_DIR / pdf_path) as pdf:
            pages = []
            for p in pdf:
                original = p.get_text("text")
                ink = ink_ratio(p)
                text, source = original, "pdf_text_layer"
                if tessdata and len(original.strip()) < 50 and ink >= MIN_INK_FOR_OCR:
                    tp = p.get_textpage_ocr(language="eng", dpi=200, full=True, tessdata=tessdata)
                    candidate = p.get_text("text", textpage=tp)
                    if len(candidate.strip()) > len(original.strip()):
                        text, source = candidate, "tesseract_ocr_eng_200dpi"
                pages.append(dict(text=text, ink=ink, source=source, original=original))
            return pages, ""
    except Exception as e:                                       # keep going; report the failure
        return [], f"{type(e).__name__}: {e}"


def page_metrics(text: str) -> dict:
    stripped = re.sub(r"\s+", "", text)
    tokens = text.split()
    return dict(
        n_chars=len(stripped),
        n_tokens=len(tokens),
        alpha_ratio=round(sum(c.isalpha() for c in stripped) / len(stripped), 3) if stripped else 0.0,
        single_char_ratio=round(sum(len(t) == 1 and t.isalpha() for t in tokens) / len(tokens), 3) if tokens else 0.0,
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", default=str(MANIFEST_CSV))
    ap.add_argument("--output-dir", help="write this batch into a separate dataset directory")
    ap.add_argument("--tessdata", help="Tesseract data directory; OCR pages with absent/very short text layers")
    ap.add_argument("--no-txt", action="store_true", help="skip writing dataset/text/*.txt")
    ap.add_argument("--limit", type=int, help="only process the first N documents (for testing)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1),
                    help="parallel worker processes for reading PDFs")
    args = ap.parse_args()
    from pathlib import Path
    output_dir = Path(args.output_dir) if args.output_dir else DATASET_DIR
    pages_path = output_dir / "pages.jsonl"
    report_path = output_dir / "extraction_report.csv"
    text_dir = output_dir / "text"

    manifest = pd.read_csv(args.manifest)
    if args.limit:
        manifest = manifest.head(args.limit)

    # Pass 1 (parallel): read every page's text layer and measure ink coverage.
    rows = list(manifest.itertuples(index=False))
    docs, errors = [], {}
    with (ProcessPoolExecutor(max_workers=args.workers) if args.workers > 1 else nullcontext()) as pool:
        paths, tessdata = [r.pdf_path for r in rows], [args.tessdata] * len(rows)
        results = pool.map(read_document, paths, tessdata, chunksize=8) if pool else map(read_document, paths, tessdata)
        for i, (row, (pages, err)) in enumerate(zip(rows, results), 1):
            if err:
                errors[row.case_id] = err
            docs.append((row, pages))
            if i % 500 == 0:
                print(f"  read {i}/{len(rows)} documents", flush=True)

    # Corpus vocabulary: a word is 'known' if it appears in several documents.
    # OCR damage ('Adm inistrator') produces fragments that are rare across documents.
    doc_freq = Counter()
    for _, pages in docs:
        doc_freq.update({w.lower() for p in pages for w in RE_WORD.findall(p["text"]) if len(w) > 1})
    known = {w for w, n in doc_freq.items() if n >= MIN_DOC_FREQ}

    # Typical characters per unit of ink on normal pages, used to spot ink without text.
    chars_per_ink = statistics.median(
        len(re.sub(r"\s+", "", p["text"])) / p["ink"] for _, pages in docs for p in pages if p["ink"] > 0.05)

    # Pass 2: metrics, flags, printed page numbers; write outputs.
    output_dir.mkdir(parents=True, exist_ok=True)
    if not args.no_txt:
        text_dir.mkdir(parents=True, exist_ok=True)
    report = []
    with open(pages_path, "w", encoding="utf-8") as out:
        for row, pages in docs:
            web_retyped = any(RE_WEB_RETYPED.search(p["text"]) for p in pages[:2])
            layout = "court_judgment" if getattr(row, "doc_type", "") == "court_judgment" else (
                "web_retyped" if web_retyped else "law_report")
            detected = [None if web_retyped else find_printed_page(p["text"]) for p in pages]
            plausible, inferred, consistency = infer_page_sequence(detected)
            records = []
            for idx, p in enumerate(pages):
                m = page_metrics(p["text"])
                words = [w.lower() for w in RE_WORD.findall(p["text"]) if len(w) > 1]
                m["known_word_ratio"] = round(sum(w in known for w in words) / len(words), 3) if words else 0.0
                needs_ocr = p["ink"] >= MIN_INK_FOR_OCR and m["n_chars"] < TEXT_TO_INK_FLOOR * chars_per_ink * p["ink"]
                rec = dict(
                    case_id=row.case_id, page=idx + 1, printed_page=plausible[idx],
                    printed_page_inferred=inferred[idx], text=p["text"], **m, ink_ratio=round(p["ink"], 4),
                    needs_ocr=needs_ocr,
                    spaced_letters=not needs_ocr and m["single_char_ratio"] > MAX_SINGLE_CHAR_RATIO,
                    unknown_words=not needs_ocr and bool(words) and m["known_word_ratio"] < MIN_KNOWN_WORD_RATIO,
                    layout=layout, source=p["source"],
                )
                if p["source"] != "pdf_text_layer":
                    rec["original_text_layer"] = p["original"]
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                records.append(rec)

            if not args.no_txt and records:
                with open(text_dir / f"{row.case_id}.txt", "w", encoding="utf-8") as fh:
                    fh.write(f"# {row.case_id} | {row.case_name} | {row.pdf_path}\n")
                    for r in records:
                        flag = " [NEEDS OCR]" if r["needs_ocr"] else ""
                        fh.write(f"\n===== page {r['page']} (printed {r['printed_page_inferred'] or '?'}){flag} =====\n")
                        fh.write(r["text"])

            report.append(dict(
                case_id=row.case_id, include=row.include, n_pages=len(records),
                layout=layout,
                n_chars=sum(r["n_chars"] for r in records),
                pages_needs_ocr=sum(r["needs_ocr"] for r in records),
                pages_spaced_letters=sum(r["spaced_letters"] for r in records),
                pages_unknown_words=sum(r["unknown_words"] for r in records),
                median_known_word_ratio=statistics.median(r["known_word_ratio"] for r in records) if records else None,
                first_printed_page=inferred[0] if inferred else None,
                last_printed_page=inferred[-1] if inferred else None,
                printed_page_consistency=round(consistency, 3),
                error=errors.get(row.case_id, ""),
            ))

    rep = pd.DataFrame(report)
    rep.to_csv(report_path, index=False, encoding="utf-8")

    inc = rep[rep.include]
    print(f"\nWrote {pages_path}, {report_path}" + ("" if args.no_txt else f", {text_dir}/"))
    print(f"  documents: {len(rep)}  (included cases: {len(inc)})   errors: {len(errors)}")
    print(f"  pages: {rep.n_pages.sum()}   included-case pages: {inc.n_pages.sum()}")
    print(f"  included pages needing OCR: {inc.pages_needs_ocr.sum()} in {(inc.pages_needs_ocr > 0).sum()} cases")
    print(f"  included pages with spaced-letter OCR: {inc.pages_spaced_letters.sum()}"
          f"   with many unknown words: {inc.pages_unknown_words.sum()}")
    print(f"  web-retyped documents (no law-report page numbers): {(inc.layout == 'web_retyped').sum()}")
    print(f"  printed page numbers resolved for {inc.first_printed_page.notna().sum()}/{len(inc)} cases")
    print(f"  median known-word ratio: {inc.median_known_word_ratio.median():.3f}   chars per ink unit: {chars_per_ink:.0f}")


if __name__ == "__main__":
    main()
