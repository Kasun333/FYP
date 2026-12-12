"""OCR explicitly reviewed pages in an unmerged batch, then reclean affected cases.

The JSON plan is a list of {case_id, page, reason}; PDF pages are 1-based.
Uses English OCR. Original PDFs and original text layers are preserved.
"""
from __future__ import annotations
import argparse
import json
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf

from common import FYP_DIR
from import_local_cases import read_csv, write_csv
from step2_extract_text import page_metrics, RE_WORD, MIN_DOC_FREQ, TEXT_TO_INK_FLOOR, MIN_INK_FOR_OCR


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--tessdata", required=True)
    args = parser.parse_args()
    batch = args.batch
    info = json.loads((batch / "import_summary.json").read_text(encoding="utf-8"))
    if info.get("merged"):
        raise ValueError("Repairs must precede merging the batch")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    targets = {(r["case_id"], r["page"]): r["reason"] for r in plan}
    manifest = {r["case_id"]:r for r in read_csv(batch / "manifest.csv")}
    records = [json.loads(line) for line in (batch / "pages.jsonl").open(encoding="utf-8")]
    selected = [r for r in records if (r["case_id"],r["page"]) in targets]
    if len(selected) != len(targets):
        raise ValueError("Some requested pages are missing")
    for row in selected:
        with pymupdf.open(FYP_DIR / manifest[row["case_id"]]["pdf_path"]) as doc:
            page = doc[row["page"]-1]
            tp = page.get_textpage_ocr(language="eng", dpi=300, full=True, tessdata=args.tessdata)
            text = page.get_text("text", textpage=tp)
        if len(text.strip()) <= len(row["text"].strip()):
            raise ValueError(f"OCR did not improve text coverage: {row['case_id']}")
        row.setdefault("original_text_layer", row["text"])
        row.update(text=text, source="tesseract_ocr_eng_300dpi_reviewed",
                   ocr_review_reason=targets[(row["case_id"],row["page"])], **page_metrics(text))
    by_case = defaultdict(list)
    for row in records:
        by_case[row["case_id"]].append(row)
    doc_freq = Counter()
    for pages in by_case.values():
        doc_freq.update({w.lower() for p in pages for w in RE_WORD.findall(p["text"]) if len(w)>1})
    known = {w for w,n in doc_freq.items() if n >= MIN_DOC_FREQ}
    typical = statistics.median(r["n_chars"]/r["ink_ratio"] for r in records if r["ink_ratio"]>0.05)
    for row in selected:
        words = [w.lower() for w in RE_WORD.findall(row["text"]) if len(w)>1]
        row["known_word_ratio"] = round(sum(w in known for w in words)/len(words),3) if words else 0
        row["needs_ocr"] = row["ink_ratio"] >= MIN_INK_FOR_OCR and row["n_chars"] < TEXT_TO_INK_FLOOR*typical*row["ink_ratio"]
        row["unknown_words"] = not row["needs_ocr"] and bool(words) and row["known_word_ratio"] < .8
        row["spaced_letters"] = not row["needs_ocr"] and row["single_char_ratio"] > .25
    with (batch / "pages.jsonl.tmp").open("w", encoding="utf-8") as out:
        for row in records:
            out.write(json.dumps(row, ensure_ascii=False)+"\n")
    (batch / "pages.jsonl.tmp").replace(batch / "pages.jsonl")
    affected = sorted({cid for cid,_ in targets})
    reports = read_csv(batch / "extraction_report.csv")
    for row in reports:
        if row["case_id"] not in affected:
            continue
        pages = by_case[row["case_id"]]
        row.update(n_chars=sum(p["n_chars"] for p in pages),
                   pages_needs_ocr=sum(p["needs_ocr"] for p in pages),
                   pages_spaced_letters=sum(p["spaced_letters"] for p in pages),
                   pages_unknown_words=sum(p["unknown_words"] for p in pages),
                   median_known_word_ratio=statistics.median(p["known_word_ratio"] for p in pages))
        source = manifest[row["case_id"]]
        with (batch / "text" / (row["case_id"]+".txt")).open("w", encoding="utf-8") as f:
            f.write(f"# {row['case_id']} | {source['case_name']} | {source['pdf_path']}\n")
            for pg in pages:
                flag = " [NEEDS OCR]" if pg["needs_ocr"] else ""
                f.write(f"\n===== page {pg['page']} (printed {pg['printed_page_inferred'] or '?'}){flag} =====\n"+pg["text"])
    write_csv(batch / "extraction_report.csv", reports, list(reports[0]))
    subprocess.run([sys.executable, str(Path(__file__).with_name("step3_clean_text.py")),
                    "--dataset-dir", str(batch), "--only", *affected], check=True)
    fixes = {r["case_id"]:r for r in (json.loads(line) for line in (batch/"cases_clean.sample.jsonl").open(encoding="utf-8"))}
    with (batch/"cases_clean.jsonl").open(encoding="utf-8") as inp, (batch/"cases_clean.jsonl.tmp").open("w", encoding="utf-8") as out:
        for line in inp:
            rec = json.loads(line)
            out.write(json.dumps(fixes[rec["case_id"]], ensure_ascii=False)+"\n" if rec["case_id"] in fixes else line)
    (batch/"cases_clean.jsonl.tmp").replace(batch/"cases_clean.jsonl")
    fixes = {r["case_id"]:r for r in read_csv(batch/"clean_report.sample.csv")}
    report = read_csv(batch/"clean_report.csv")
    write_csv(batch/"clean_report.csv", [fixes.get(r["case_id"],r) for r in report], list(report[0]))
    info["reviewed_ocr_repairs"] = plan
    (batch/"import_summary.json").write_text(json.dumps(info,indent=2),encoding="utf-8")
    print(f"Repaired {len(selected)} pages and recleaned {len(affected)} cases")


if __name__ == "__main__":
    main()
