"""Stage newly added 2015-2025 court PDFs without rebuilding historical records.

Run --prepare --batch dataset/imports/2015_2025, then the existing extraction
and cleaning scripts against that batch. Review outputs before --merge.
Source URLs are left blank when no download metadata exists.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
from collections import Counter
from pathlib import Path

import pymupdf

from common import DATASET_DIR, FYP_DIR, RAW_DIR, detect_court, normalise_for_compare
from step1_manifest import parse_file


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    with Path(path).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def prepare(batch, years):
    batch.mkdir(parents=True, exist_ok=False)
    old = read_csv(DATASET_DIR / "manifest.csv")
    known = {r["pdf_path"] for r in old}
    byte_seen = {}
    for r in old:
        if r["include"].lower() == "true":
            byte_seen.setdefault(r["sha256"], r["case_id"])
    text_seen = {}
    # Compare with original text layers, not the repaired/trimmed text.
    current, buf = None, []
    with (DATASET_DIR / "pages.jsonl").open(encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            if current != rec["case_id"] and buf:
                value = normalise_for_compare("".join(buf))
                if len(value) >= 100:
                    text_seen.setdefault(hashlib.sha256(value.encode()).hexdigest(), current)
                buf = []
            current = rec["case_id"]
            buf.append(rec["text"])
    if buf:
        value = normalise_for_compare("".join(buf))
        if len(value) >= 100:
            text_seen.setdefault(hashlib.sha256(value.encode()).hexdigest(), current)
    rows, quality = [], []
    used_ids = {r["case_id"] for r in old}
    for year in years:
        paths = sorted((RAW_DIR / str(year)).glob("*.pdf"), key=lambda p: (len(p.name), p.name.lower()))
        for path in paths:
            rel = path.relative_to(FYP_DIR).as_posix()
            if rel in known:
                continue
            cid = parse_file(year, path.name)["case_id"]
            # A path suffix prevents long, truncated filenames colliding; stable on reruns.
            cid = re.sub(r"[^A-Za-z0-9-]", "-", cid) + "-" + hashlib.sha256(rel.encode()).hexdigest()[:8]
            if cid in used_ids:
                raise ValueError(f"ID collision: {cid}")
            used_ids.add(cid)
            file_hash = sha(path)
            error = ""
            try:
                with pymupdf.open(path) as doc:
                    texts = [page.get_text() for page in doc]
                    n_pages = len(doc)
            except Exception as exc:
                texts, n_pages, error = [], 0, str(exc)
            full = "".join(texts)
            normalized = normalise_for_compare(full)
            text_hash = hashlib.sha256(normalized.encode()).hexdigest() if len(normalized) >= 100 else None
            duplicate = byte_seen.get(file_hash, "") or (text_seen.get(text_hash, "") if text_hash else "")
            reason = f"exact duplicate of {duplicate}" if duplicate else (
                "PDF extraction error" if error else "no usable text layer; OCR required" if len(full.strip()) < 100 else "")
            if not reason:
                byte_seen[file_hash] = cid
                if text_hash:
                    text_seen[text_hash] = cid
            first = "\n".join(texts[:2])
            court = detect_court(first)
            if court == "unknown" and re.search(r"IN\s+THE\s+SUPREME\s+COURT", first, re.I):
                court = "Supreme Court"
            row = dict.fromkeys(old[0], "")
            row.update(case_id=cid, year=year, report_years="", case_name=path.stem,
                       doc_type="court_judgment", include=not reason, exclude_reason=reason,
                       court_guess=court, n_pages=n_pages, bytes=path.stat().st_size,
                       sha256=file_hash, exact_duplicate_of=duplicate, pdf_path=rel)
            rows.append(row)
            quality.append(dict(case_id=cid, pdf_path=rel, error=error,
                                text_chars=len(full.strip()), low_text_pages=sum(len(t.strip()) < 50 for t in texts),
                                n_pages=n_pages, include=not reason, exclude_reason=reason))
        print(f"Scanned {year}: {len(paths)} PDFs", flush=True)
    write_csv(batch / "manifest.csv", rows, list(old[0]))
    write_csv(batch / "source_quality.csv", quality, list(quality[0]))
    before = batch / "before"
    before.mkdir()
    files = ["manifest.csv", "pages.jsonl", "cases_clean.jsonl", "extraction_report.csv",
             "clean_report.csv", "cut_off_cases.csv", "fr_cases.csv",
             "fundamental_rights/manifest.csv", "fundamental_rights/cases_clean.jsonl",
             "fundamental_rights/summary.json"]
    hashes = {}
    for name in files:
        source = DATASET_DIR / name
        hashes[name] = sha(source)
        # Large raw/clean JSONL files are preserved as byte-identical prefixes on merge.
        if name not in ("pages.jsonl", "cases_clean.jsonl"):
            target = before / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    info = dict(new_pdfs=len(rows), included_cases=sum(r["include"] for r in rows),
                exclusions=dict(Counter(r["exclude_reason"].split(" of ")[0] for r in rows if not r["include"])),
                years=years, existing_fr_count=len(read_csv(DATASET_DIR / "fundamental_rights/manifest.csv")),
                baseline_sha256=hashes,
                metadata_note="year is the supplied folder year, not an inferred incident year; case_name is the filename label; source URLs unavailable")
    (batch / "import_summary.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(json.dumps({k:v for k,v in info.items() if k != "baseline_sha256"}, indent=2))


def merge(batch):
    info = json.loads((batch / "import_summary.json").read_text(encoding="utf-8"))
    if info.get("merged"):
        raise ValueError("Batch already merged")
    for name, expected in info["baseline_sha256"].items():
        if sha(DATASET_DIR / name) != expected:
            raise ValueError(f"Dataset changed since staging: {name}")
    new_manifest = read_csv(batch / "manifest.csv")
    expected = {r["case_id"] for r in new_manifest if r["include"].lower() == "true"}
    with (batch / "cases_clean.jsonl").open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f]
    if {r["case_id"] for r in records} != expected or len(records) != len(expected):
        raise ValueError("Cleaned records do not match included manifest")
    if any(not r["text"].strip() for r in records):
        raise ValueError("Empty cleaned case")
    report = read_csv(batch / "extraction_report.csv")
    if any(r["error"] for r in report):
        raise ValueError("Resolve extraction errors before merging")
    for folder in ("text", "text_clean"):
        for source in (batch / folder).glob("*.txt"):
            if (DATASET_DIR / folder / source.name).exists():
                raise ValueError(f"Would overwrite existing text: {source.name}")
    names = ["manifest.csv", "pages.jsonl", "cases_clean.jsonl", "extraction_report.csv", "clean_report.csv"]
    # Prepare all replacement metadata files first. Old JSONL bytes remain unchanged.
    for name in names:
        target = DATASET_DIR / (name + ".import-tmp")
        if name.endswith(".jsonl"):
            with target.open("wb") as out:
                for source in (DATASET_DIR / name, batch / name):
                    with source.open("rb") as inp:
                        shutil.copyfileobj(inp, out)
        else:
            existing = read_csv(DATASET_DIR / name)
            additions = read_csv(batch / name)
            if {r["case_id"] for r in existing} & {r["case_id"] for r in additions}:
                raise ValueError(f"Duplicate case IDs in {name}")
            write_csv(target, existing + additions, list(existing[0]))
    for folder in ("text", "text_clean"):
        for source in (batch / folder).glob("*.txt"):
            shutil.copy2(source, DATASET_DIR / folder / source.name)
    for name in names:
        (DATASET_DIR / (name + ".import-tmp")).replace(DATASET_DIR / name)
    info["merged"] = True
    (batch / "import_summary.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"Merged {len(new_manifest)} source records and {len(records)} cleaned cases; historical JSONL preserved.")


def accept_ocr(batch):
    """Include formerly textless PDFs only after successful, traceable OCR extraction."""
    rows = read_csv(batch / "manifest.csv")
    reports = read_csv(batch / "extraction_report.csv")
    by_id = {r["case_id"]: r for r in reports}
    headers = {}
    with (batch / "pages.jsonl").open(encoding="utf-8") as f:
        for line in f:
            pg = json.loads(line)
            if pg["page"] <= 2:
                headers[pg["case_id"]] = headers.get(pg["case_id"], "") + pg["text"]
    accepted = []
    for row in rows:
        report = by_id[row["case_id"]]
        if row["exclude_reason"] == "no usable text layer; OCR required" and not report["error"] and int(report["n_chars"]) >= 100:
            row.update(include="True", exclude_reason="", court_guess=detect_court(headers[row["case_id"]]))
            report["include"] = "True"
            accepted.append(row["case_id"])
    write_csv(batch / "manifest.csv", rows, list(rows[0]))
    write_csv(batch / "extraction_report.csv", reports, list(reports[0]))
    info = json.loads((batch / "import_summary.json").read_text(encoding="utf-8"))
    info.update(ocr_recovered=accepted, included_cases=sum(r["include"].lower() == "true" for r in rows),
                exclusions=dict(Counter(r["exclude_reason"].split(" of ")[0] for r in rows if r["include"].lower() != "true")))
    (batch / "import_summary.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"Recovered {len(accepted)} textless PDFs using OCR")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--prepare", action="store_true")
    modes.add_argument("--merge", action="store_true")
    modes.add_argument("--accept-ocr", action="store_true")
    parser.add_argument("--years", type=int, nargs="+", default=list(range(2015, 2026)))
    args = parser.parse_args()
    if args.prepare:
        prepare(args.batch, args.years)
    elif args.accept_ocr:
        accept_ocr(args.batch)
    else:
        merge(args.batch)
