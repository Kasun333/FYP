"""Copy the existing FR selection into a self-contained dataset.

Run from any directory: python pipeline/analysis/export_fr_cases.py
Uses fr_cases.csv produced by fr_cases.py; does not change classifications.
"""
from __future__ import annotations

import csv
import argparse
import hashlib
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATASET_DIR, FYP_DIR  # noqa: E402

FR_TIERS = {
    "1 fr_case_number", "2 article_126", "3 fr_catchwords",
    "4 fr_procedure", "5 fr_articles",
}


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="add cases, retaining and verifying every existing case")
    args = parser.parse_args()
    output = DATASET_DIR / "fundamental_rights"
    classifications = read_csv(DATASET_DIR / "fr_cases.csv")
    unknown = {r["tier"] for r in classifications} - FR_TIERS - {"not_fr_mention"}
    if unknown:
        raise ValueError(f"Unknown classification tiers: {sorted(unknown)}")
    selected = sorted(
        (r for r in classifications if r["tier"] in FR_TIERS),
        key=lambda r: r["case_id"],
    )
    ids = {r["case_id"] for r in selected}
    if not selected or len(ids) != len(selected):
        raise ValueError("FR selection is empty or contains duplicate case IDs")
    manifest = {}
    for row in read_csv(DATASET_DIR / "manifest.csv"):
        if row["include"].lower() == "true":
            if row["case_id"] in manifest:
                raise ValueError(f"Duplicate included manifest ID: {row['case_id']}")
            manifest[row["case_id"]] = row

    # Validate every source before creating the export.
    records = {}
    with (DATASET_DIR / "cases_clean.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            record = json.loads(line)
            case_id = record["case_id"]
            if case_id in ids:
                if case_id in records:
                    raise ValueError(f"Duplicate cleaned record: {case_id}")
                records[case_id] = record
    if records.keys() != ids:
        raise ValueError(f"Missing cleaned records: {sorted(ids - records.keys())}")

    exports = []
    for row in selected:
        case_id = row["case_id"]
        if not re.fullmatch(r"SLLR-[A-Za-z0-9-]+", case_id):
            raise ValueError(f"Invalid case ID: {case_id}")
        source = manifest[case_id]
        pdf = (FYP_DIR / source["pdf_path"]).resolve()
        clean = DATASET_DIR / "text_clean" / f"{case_id}.txt"
        if not pdf.is_relative_to(FYP_DIR.resolve()):
            raise ValueError(f"PDF outside project: {pdf}")
        if not pdf.is_file() or not clean.is_file():
            raise FileNotFoundError(f"Missing PDF or cleaned text for {case_id}")
        pdf_hash = digest(pdf)
        if pdf_hash != source["sha256"]:
            raise ValueError(f"PDF differs from source manifest: {case_id}")
        exports.append((pdf, clean, {
            **row,
            "pdf_path": f"pdfs/{case_id}.pdf",
            "clean_text_path": f"text_clean/{case_id}.txt",
            "source_pdf_path": source["pdf_path"],
            "source_clean_text_path": clean.relative_to(FYP_DIR).as_posix(),
            "source_url": source["source_url"],
            "pdf_sha256": pdf_hash,
            "clean_text_sha256": digest(clean),
        }))

    if output.exists() and args.update:
        previous = read_csv(output / "manifest.csv")
        if not {r["case_id"] for r in previous} <= ids:
            raise ValueError("Update would remove existing FR cases; review selection first")
        by_id = {row["case_id"]: row for _, _, row in exports}
        for old in previous:
            new = by_id[old["case_id"]]
            for key in ("pdf_sha256", "clean_text_sha256"):
                if old[key] != new[key]:
                    raise ValueError(f"Existing source changed: {old['case_id']} ({key})")
        for _, _, row in exports:
            for key, hash_key in (("pdf_path", "pdf_sha256"), ("clean_text_path", "clean_text_sha256")):
                path = output / row[key]
                if path.exists() and digest(path) != row[hash_key]:
                    raise ValueError(f"Existing export changed: {path}")
    output.mkdir(exist_ok=args.update)
    (output / "pdfs").mkdir(exist_ok=args.update)
    (output / "text_clean").mkdir(exist_ok=args.update)
    for pdf, clean, row in exports:
        for source, relative, expected in (
            (pdf, row["pdf_path"], row["pdf_sha256"]),
            (clean, row["clean_text_path"], row["clean_text_sha256"]),
        ):
            destination = output / relative
            if not destination.exists():
                shutil.copy2(source, destination)
            if digest(destination) != expected:
                raise ValueError(f"Copy verification failed: {destination}")
    with (output / "manifest.csv.tmp").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(exports[0][2]))
        writer.writeheader()
        writer.writerows(row for _, _, row in exports)
    with (output / "cases_clean.jsonl.tmp").open("w", encoding="utf-8") as handle:
        for row in selected:
            handle.write(json.dumps(records[row["case_id"]], ensure_ascii=False) + "\n")
    summary = {
        "case_count": len(selected),
        "pdf_count": len(exports),
        "clean_text_count": len(exports),
        "classification_source": "dataset/fr_cases.csv",
        "classification_note": (
            "Existing heuristic FR classifications, tiers 1-5; not independently "
            "legally reviewed. Cases marked not_fr_mention are excluded."
        ),
        "excluded_mentions": sum(r["tier"] == "not_fr_mention" for r in classifications),
        "tiers": dict(sorted(Counter(r["tier"] for r in selected).items())),
        "pdf_note": "Original PDF bytes preserved; filenames use stable case IDs.",
        "copy_verification": "SHA-256 verified for every PDF and cleaned text file",
    }
    (output / "summary.json.tmp").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8",
    )
    for filename in ("manifest.csv", "cases_clean.jsonl", "summary.json"):
        (output / (filename + ".tmp")).replace(output / filename)
    print(f"Exported {len(selected)} FR cases to {output}")
    print("All PDF and cleaned-text copies verified with SHA-256.")


if __name__ == "__main__":
    main()
