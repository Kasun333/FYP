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
import random
import tempfile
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


# Each pilot item is an editorial reading of a passage. These keys describe
# the reviewed record format; the PDF supplies the evidence during assembly.
PILOT_FIELDS = {
    "material_facts": "description", "petitioners_allegations": "description",
    "respondents_contentions": "description", "admitted_facts": "description",
    "legal_issues": "question", "laws_applied": "judicial_use",
    "court_reasoning": "description", "decision_holding": "description",
    "citations_and_authorities": "case_name", "secondary_authorities": "work",
}


def pilot_chunks(pdf, numbered_start=None, section_starts=()):
    """One physical PDF page per chunk. Retain printed paragraph boundaries."""
    import pymupdf
    next_number = 1
    current_section = None
    with pymupdf.open(pdf) as doc:
        for page in doc:
            raw = page.get_text()
            markers = []
            if numbered_start and page.number + 1 >= numbered_start["page"]:
                for match in re.finditer(r"(?m)^[ \t]*(\d+)\.[ \t]*(?=\s|[A-Z])", raw):
                    if int(match[1]) != next_number:
                        continue
                    if next_number == 1 and not " ".join(raw[match.end():].split()).startswith(numbered_start["opening"]):
                        continue
                    prefix = " ".join(raw[:match.start(1)].split())
                    markers.append({"offset": len(prefix) + bool(prefix), "paragraph": next_number})
                    next_number += 1
            text = " ".join(raw.split())
            boundaries = []
            for section in section_starts:
                if section["pdf_page"] == page.number + 1:
                    offset = section["start"]
                    if not text.startswith(section["opening"], offset):
                        raise ValueError(f"Section boundary differs from PDF page {page.number + 1}")
                    boundaries.append((offset, section["section"]))
            if current_section and (not boundaries or boundaries[0][0] > 0):
                boundaries.insert(0, (0, current_section))
            sections = []
            for index, (start, label) in enumerate(boundaries):
                end = boundaries[index + 1][0] if index + 1 < len(boundaries) else len(text)
                sections.append({"section": label, "start": start, "end": end})
                current_section = label
            yield {"pdf_page": page.number + 1, "text": text, "markers": markers, "sections": sections}


def check_pilot_record(record, manifest_row, chunks):
    """Check the schema, source identity, and every reviewed excerpt."""
    cid = manifest_row["case_id"]
    if record["case_id"] != cid or record["schema_version"] != "2.0":
        raise ValueError(f"{cid}: incorrect record identity or schema")
    authority = record["authority"]
    for key in ("court_name", "judges", "case_numbers", "parties", "decision_year", "decision_date", "report_year", "reported_citation"):
        if key not in authority:
            raise ValueError(f"{cid}: missing authority.{key}")
    if set(authority["parties"]) != {"petitioners", "respondents"}:
        raise ValueError(f"{cid}: missing party roles")
    if authority["decision_date"] and int(authority["decision_date"][:4]) != authority["decision_year"]:
        raise ValueError(f"{cid}: inconsistent decision year")
    if "facts" in record:
        raise ValueError(f"{cid}: legacy mixed fact field in format 2.0")
    groups = [("authority", [authority], "court_name")]
    groups.extend((key, record[key], field) for key, field in PILOT_FIELDS.items())
    for group, items, field in groups:
        seen = set()
        if not isinstance(items, list):
            raise ValueError(f"{cid}: {group} must be an array")
        for item in items:
            if not item[field] or item[field] in seen:
                raise ValueError(f"{cid}: empty or duplicate {group} item")
            seen.add(item[field])
            evidence = item["evidence"]
            if not evidence or item["pdf_pages"] != sorted({e["pdf_page"] for e in evidence}):
                raise ValueError(f"{cid}: inconsistent page references in {group}")
            for e in evidence:
                page = e["pdf_page"]
                if not 1 <= page <= len(chunks):
                    raise ValueError(f"{cid}: invalid PDF page {page}")
                chunk = chunks[page - 1]
                start, end = e["start"], e["end"]
                sections = [s["section"] for s in chunk["sections"] if s["start"] < end and start < s["end"]]
                if not sections or e["source_sections"] != sections:
                    raise ValueError(f"{cid}: incorrect source section on PDF page {page}")
                if not (0 <= start < end <= len(chunk["text"]) and chunk["text"][start:end] == e["quote"]):
                    raise ValueError(f"{cid}: source mismatch on PDF page {page} in {group}")
                if e.get("paragraph") is not None:
                    marks = [(c["pdf_page"], m["offset"], m["paragraph"]) for c in chunks[:page] for m in c["markers"]]
                    at_start = [n for p, off, n in marks if (p, off) <= (page, start)]
                    at_end = [n for p, off, n in marks if (p, off) < (page, end)]
                    if not at_start or at_start[-1] != e["paragraph"] or at_end[-1] != e["paragraph"]:
                        raise ValueError(f"{cid}: paragraph mismatch on page {page}")
            if group == "laws_applied" and not all(item.get(k) for k in ("instrument", "provision", "role")):
                raise ValueError(f"{cid}: incomplete legal provision")
            if group == "citations_and_authorities" and not {"citation_as_identified", "treatment"} <= item.keys():
                raise ValueError(f"{cid}: incomplete authority fields")


def extract_reviewed_spans(record, chunks):
    """Materialize reviewed passage selections from the original page text."""
    items = [record["authority"]]
    for group in PILOT_FIELDS:
        items.extend(record[group])
    boundaries = [(c["pdf_page"], m["offset"], m["paragraph"]) for c in chunks for m in c["markers"]]
    for item in items:
        for ref in item["evidence"]:
            page, start, end = ref["pdf_page"], ref["start"], ref["end"]
            if not 1 <= page <= len(chunks):
                raise ValueError(f"Unknown PDF page {page}")
            text = chunks[page - 1]["text"]
            if not 0 <= start < end <= len(text):
                raise ValueError(f"Invalid span on PDF page {page}")
            quote = text[start:end]
            if "quote" in ref and ref["quote"] != quote:
                raise ValueError(f"Reviewed quotation differs from PDF page {page}")
            ref["quote"] = quote
            ref["source_sections"] = [s["section"] for s in chunks[page - 1]["sections"]
                                      if start < s["end"] and s["start"] < end]
            prior = [n for p, off, n in boundaries if (p, off) <= (page, start)]
            crosses = any(p == page and start < off < end for p, off, n in boundaries)
            if prior and not crosses and ref.get("location") != "footnote":
                ref["paragraph"] = prior[-1]
        item["pdf_pages"] = sorted({e["pdf_page"] for e in item["evidence"]})
    return record


def write_pilot_json(path, data):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, suffix=".tmp", delete=False, encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
        out.write("\n")
    Path(out.name).replace(path)


def export_reviewed_pilot(root, show_chunks=None, annotations=None):
    samples = root / "structured_samples"
    manifest = sorted(read_csv(root / "manifest.csv"), key=lambda row: row["case_id"])
    # Freeze this experiment to the selected documents if the corpus grows.
    combined = samples / "random_10_fr_judgments.json"
    if combined.exists():
        selection = json.loads(combined.read_text(encoding="utf-8"))
        ids = [r["case_id"] for r in selection["judgments"]]
        sampling = selection["sampling"]
    else:
        if len(manifest) != 813:
            raise ValueError("The original pilot was drawn from 813 records; supply its existing combined file")
        ids = [r["case_id"] for r in random.Random(42).sample(manifest, 10)]
        sampling = {"seed": 42, "sample_size": 10, "population_size": 813,
                    "method": "Python random.Random(42).sample over case_id-sorted manifest rows"}
    by_id = {r["case_id"]: r for r in manifest}
    if len(ids) != 10 or len(set(ids)) != 10 or not set(ids) <= by_id.keys():
        raise ValueError("Invalid pilot selection")
    if len(manifest) == 813 and ids != [r["case_id"] for r in random.Random(42).sample(manifest, 10)]:
        raise ValueError("Selection differs from the original seed-42 pilot")
    if show_chunks and show_chunks not in ids:
        raise ValueError("Select a case from the ten-case pilot")
    records = []
    reviewed = {}
    if annotations is not None:
        for record in annotations:
            if record["case_id"] in reviewed:
                raise ValueError("Duplicate reviewed judgment")
            reviewed[record["case_id"]] = record
        if set(reviewed) != set(ids):
            raise ValueError("Reviewed annotations must match the selected ten judgments")
    for cid in ([show_chunks] if show_chunks else ids):
        row = by_id[cid]
        record = reviewed[cid] if reviewed else json.loads((samples / f"{cid}.json").read_text(encoding="utf-8"))
        source = record["source"]
        pdf = root / row["pdf_path"]
        if (source["pdf_path"] != row["pdf_path"] or source["clean_text_path"] != row["clean_text_path"]
                or digest(pdf) != source["pdf_sha256"] or source["pdf_sha256"] != row["pdf_sha256"]):
            raise ValueError(f"{cid}: PDF provenance mismatch")
        chunks = list(pilot_chunks(pdf, source.get("numbered_reasons_start"), source.get("section_starts", ())))
        if show_chunks:
            for chunk in chunks:
                print(json.dumps(chunk, ensure_ascii=True))
            return
        if reviewed:
            extract_reviewed_spans(record, chunks)
        check_pilot_record(record, row, chunks)
        records.append(record)
    bundle = {"schema_version": "2.0", "sampling": sampling, "judgments": records}
    if reviewed:
        for record in records:
            write_pilot_json(samples / (record["case_id"] + ".json"), record)
    write_pilot_json(combined, bundle)
    print(f"Verified and assembled {len(records)} reviewed judgments in {combined}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="add cases, retaining and verifying every existing case")
    pilot = parser.add_mutually_exclusive_group()
    pilot.add_argument("--pilot-export", action="store_true", help="verify reviewed extractions and assemble their JSON bundle")
    pilot.add_argument("--pilot-chunks", metavar="CASE_ID", help="print original PDF page chunks for passage review")
    pilot.add_argument("--pilot-annotations", type=Path, metavar="JSON", help="extract cited PDF spans from ten reviewed, categorized annotations")
    args = parser.parse_args()
    output = DATASET_DIR / "fundamental_rights"
    if args.pilot_export or args.pilot_chunks or args.pilot_annotations:
        reviewed = json.loads(args.pilot_annotations.read_text(encoding="utf-8")) if args.pilot_annotations else None
        export_reviewed_pilot(output, args.pilot_chunks, reviewed)
        return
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
