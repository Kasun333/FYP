"""Validation, inventories and quality reports.

Outputs
  data/indexes/document_inventory.csv      one row per instrument x file (status columns)
  data/indexes/section_inventory.csv       one row per provision
  data/validation/duplicate_documents.csv  identical bytes from several places / several files per instrument
  data/validation/missing_documents.csv    not found / failed / referenced-but-not-in-dataset / manual acquisition
  data/validation/manual_review.csv        every item a person should check, with the reason
  data/validation/validation_summary.json  statistics
  data/processed/structured_json/<id>.en.document.json   combined document export (metadata+structure+relationships)

Nothing here marks anything as legally verified: automatic checks only produce AUTO_CHECKED/flags.
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

import pymupdf

from ..downloaders.downloader import STATUS_FILE
from ..extractors.pdf_text import load_extraction
from ..ids import fs_name
from ..models import Provision
from ..parsers.structure import iter_sections, load_structure, pick_file
from ..registry import iter_files, iter_instruments, load_source_records, raw_path
from ..utils.config import INDEX_DIR, REL_DIR, STRUCT_DIR, VALID_DIR, load_config
from ..utils.io import read_json, sha256_file, utc_now, write_json


def _write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:      # BOM: opens cleanly in Excel
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _walk(provs: list[Provision]):
    for p in provs:
        yield p
        yield from _walk(p.children)


def check_files() -> tuple[list[dict], list[dict]]:
    results, problems = [], []
    for f in iter_files():
        r = {"file_id": f.file_id, "exists": False, "sha256_ok": False, "opens": False, "page_count_ok": False}
        path = raw_path(f)
        if path.exists():
            r["exists"] = True
            r["sha256_ok"] = sha256_file(path) == f.sha256
            try:
                with pymupdf.open(path) as d:
                    r["opens"] = True
                    r["page_count_ok"] = d.page_count == f.page_count
            except Exception as exc:
                r["error"] = str(exc)
        for k in ("exists", "sha256_ok", "opens", "page_count_ok"):
            if not r[k]:
                problems.append({"item": f.file_id, "check": f"file.{k}", "reason": f"original file check failed: {k}"})
        results.append(r)
    return results, problems


def check_numbering(labels: list[str]) -> dict:
    nums = []
    for lb in labels:
        m = re.fullmatch(r"(\d+)([A-Z]*)", lb or "")
        if m:
            nums.append((int(m.group(1)), m.group(2), lb))
    dup = [lb for lb, c in Counter(labels).items() if c > 1]
    gaps, order = [], []
    plain = [n for n, s, _ in nums if not s]
    for a, b in zip(plain, plain[1:]):
        if b > a + 1:
            gaps.append(f"{a}->{b}")
        if b <= a:
            order.append(f"{a}->{b}")
    first = plain[0] if plain else None
    return {"count": len(labels), "first": first, "last": plain[-1] if plain else None, "gaps": gaps,
            "duplicates": dup, "out_of_order": order}


def validate_all() -> dict:
    review: list[dict] = []
    missing: list[dict] = []
    records = load_source_records()
    status = read_json(STATUS_FILE, {})

    # ---------------------------------------------------------------- files
    file_checks, file_problems = check_files()
    review += file_problems
    files = {f.file_id: f for f in iter_files()}

    # ---------------------------------------------------------------- discovery / download completeness
    sample_keys = {s["key"] for s in load_config("prototype_sample")["samples"]}
    found_keys = {r.sample_key for r in records.values() if r.sample_key}
    for k in sorted(sample_keys - found_keys):
        missing.append({"item": k, "category": "NOT_FOUND_AT_SOURCE", "detail": "sample target not found by collector"})
    for key, st in status.items():
        if st["status"] in ("FAILED", "UNAVAILABLE"):
            missing.append({"item": key, "category": st["status"], "detail": st.get("reason", "")})

    # ---------------------------------------------------------------- instruments
    inv_rows, sec_rows, struct_stats = [], [], {}
    rels = (read_json(REL_DIR / "legislation_relationships.json", {}) or {}).get("relationships", [])
    inst_ids = set()
    meta_complete = Counter()
    instruments = list(iter_instruments())
    for inst in instruments:
        lid = inst.legislation_id
        inst_ids.add(lid)
        for flag in inst.review_flags:
            review.append({"item": lid, "check": "metadata", "reason": flag})
        for fld in ("title", "number", "year", "long_title", "official_citation"):
            meta_complete[fld] += int(bool(getattr(inst, fld)))
        meta_complete["certification_or_publication_date"] += int(any(d.date_type in ("CERTIFICATION", "PUBLICATION") for d in inst.dates))
        meta_complete["commencement_info"] += int(any(d.date_type == "COMMENCEMENT" for d in inst.dates))
        if any(r.representation != "ORIGINAL" for lv in inst.language_versions for r in lv.files) and \
                not any(r.representation == "ORIGINAL" for lv in inst.language_versions for r in lv.files):
            missing.append({"item": lid, "category": "MANUAL_ACQUISITION",
                            "detail": "original publication not available; only a non-original representation was obtained"})

        doc = load_structure(lid)
        fref = pick_file(inst)
        ext = load_extraction(fref.file_id) if fref else None
        sections = list(iter_sections(doc.body)) if doc else []
        num = check_numbering([s.label for s in sections])
        empty = [s.provision_id for s in _walk(doc.body)] if False else \
            [s.provision_id for s in sections if not re.sub(r"\W", "", s.text.split("\n", 1)[-1] if "\n" in s.text else s.text[3:])]
        no_heading = [s.label for s in sections if not s.heading]
        pages = range(fref.page_start or 1, (fref.page_end or (ext.page_count if ext else 0)) + 1) if fref else range(0)
        bad_pages = [p.provision_id for p in _walk(doc.body)] if False else \
            [p.provision_id for p in _walk(doc.body + doc.schedules) if p.page_start and p.page_start not in pages] if doc else []
        low_ocr = []
        if ext:
            low_ocr = [p.page for p in ext.pages if p.page in pages and p.needs_review]
        struct_stats[lid] = {"sections": len(sections), "numbering": num, "empty_sections": empty,
                             "sections_without_heading": len(no_heading), "page_reference_errors": bad_pages,
                             "pages_needing_ocr_review": low_ocr,
                             "parse_warnings": doc.parse_warnings if doc else ["not parsed"],
                             "schedules": len(doc.schedules) if doc else 0}
        if not doc:
            review.append({"item": lid, "check": "structure", "reason": "not parsed"})
        else:
            if num["gaps"] or num["duplicates"] or num["out_of_order"]:
                review.append({"item": lid, "check": "structure.numbering",
                               "reason": f"gaps={num['gaps']} duplicates={num['duplicates']} out_of_order={num['out_of_order']}"})
            for e in empty:
                review.append({"item": e, "check": "structure.empty", "reason": "section has no text after its number"})
            for w in doc.parse_warnings:
                review.append({"item": lid, "check": "structure.parse_warning", "reason": w})
            for p in low_ocr:
                review.append({"item": f"{lid} page {p}", "check": "ocr", "reason": "low OCR confidence / little text"})

        f = files.get(fref.file_id) if fref else None
        st = next((status.get(p.source_record_key, {}) for p in (f.provenance if f else []) if p.source_record_key in status), {})
        for lv in inst.language_versions:
            for r in lv.files:
                ff = files.get(r.file_id)
                prov = ff.provenance[0] if ff and ff.provenance else None
                inv_rows.append({
                    "legislation_id": lid, "title": inst.title, "instrument_type": inst.classification.value if inst.classification else None,
                    "subtype": inst.classification.subtype if inst.classification else None,
                    "classification_confidence": inst.classification.confidence if inst.classification else None,
                    "number": inst.number, "year": inst.year, "official_citation": inst.official_citation,
                    "gazette_reference": inst.gazette_reference, "language": lv.language,
                    "file_id": r.file_id, "representation": r.representation,
                    "page_range": f"{r.page_start}-{r.page_end}" if r.page_start else "all",
                    "sha256": ff.sha256 if ff else None, "size_bytes": ff.size_bytes if ff else None,
                    "page_count": ff.page_count if ff else None, "text_layer": ff.text_layer if ff else None,
                    "source_institution": prov.institution if prov else None, "document_url": prov.document_url if prov else None,
                    "retrieved_at": prov.retrieved_at if prov else None, "n_sources": len(ff.provenance) if ff else 0,
                    "legal_status": inst.legal_status[0].status if inst.legal_status else "UNKNOWN",
                    "discovered": True, "downloaded": bool(ff), "processed": bool(doc),
                    "needs_ocr": bool(ff and ff.pages_needing_ocr), "ocr_pages": len(ff.pages_needing_ocr) if ff else 0,
                    "extraction_errors": bool(st.get("status") == "FAILED"), "unavailable": False,
                    "needs_manual_verification": bool(inst.review_flags) or bool(doc and (num["gaps"] or doc.parse_warnings)),
                    "n_sections": len(sections), "review_flags": " | ".join(inst.review_flags),
                })
        if doc:
            for p in _walk(doc.body + doc.schedules):
                sec_rows.append({"legislation_id": lid, "provision_id": p.provision_id, "kind": p.kind, "unit_name": p.unit_name,
                                 "label": p.label, "heading": (p.heading or "").replace("\n", " "),
                                 "page_start": p.page_start, "page_end": p.page_end, "n_chars": len(p.text),
                                 "n_children": len(p.children), "extraction_method": p.extraction_method,
                                 "ocr_mean_conf": p.ocr_mean_conf})

        # combined export (document-level JSON in the agreed shape)
        my = [r for r in rels if r["source_id"] == lid or r["target_id"] == lid]
        export = {
            "schema_version": inst.schema_version, "legislation_id": lid, "title": inst.title,
            "document_type": inst.classification.value if inst.classification else None,
            "document_subtype": inst.classification.subtype if inst.classification else None,
            "number": inst.number, "year": inst.year, "official_citation": inst.official_citation,
            "jurisdiction": inst.jurisdiction, "language": "English",
            "source": [p.model_dump(mode="json") for p in (f.provenance if f else [])],
            "dates": [d.model_dump(mode="json") for d in inst.dates],
            "legal_status": [s.model_dump(mode="json") for s in inst.legal_status],
            "file_metadata": {"file_id": f.file_id if f else None, "filename": f.original_filename if f else None,
                              "sha256": f.sha256 if f else None, "page_count": f.page_count if f else None,
                              "page_range": [fref.page_start, fref.page_end] if fref and fref.page_start else None,
                              "representation": fref.representation if fref else None,
                              "is_scanned": (f.text_layer in ("SCANNED", "MIXED")) if f else None,
                              "extraction_method": (doc.body[0].extraction_method if doc and doc.body else None)},
            "classification": inst.classification.model_dump(mode="json") if inst.classification else None,
            "relationships": {
                "amends": [r["target_id"] or r["target_citation"] for r in my if r["source_id"] == lid and r["relationship_type"] == "AMENDS"],
                "amended_by": [r["source_id"] for r in my if r["target_id"] == lid and r["relationship_type"] == "AMENDS"],
                "repeals": [r["target_id"] or r["target_citation"] for r in my if r["source_id"] == lid and r["relationship_type"] == "REPEALS"],
                "repealed_by": [r["source_id"] for r in my if r["target_id"] == lid and r["relationship_type"] == "REPEALS"],
                "made_under": [r["target_id"] for r in my if r["source_id"] == lid and r["relationship_type"] == "MADE_UNDER"],
                "subsidiary_instruments": [r["source_id"] for r in my if r["target_id"] == lid and r["relationship_type"] == "MADE_UNDER"],
                "provenance_level": "MACHINE_INFERRED", "verification_status": "PENDING",
                "details_file": "data/relationships/legislation_relationships.json",
            },
            "structure": (doc.model_dump(mode="json") if doc else None),
            "review_flags": inst.review_flags, "generated_at": utc_now(),
        }
        write_json(STRUCT_DIR / f"{fs_name(lid)}.en.document.json", export)

    # ---------------------------------------------------------------- relationships
    rel_stats = Counter()
    for r in rels:
        rel_stats[f"{r['relationship_type']}"] += 1
        if not r["target_id"]:
            review.append({"item": r["relationship_id"], "check": "relationship.target",
                           "reason": f"target not identifiable: {r['target_citation']!r}"})
            missing.append({"item": r["target_citation"], "category": "TARGET_UNRESOLVED", "detail": f"cited by {r['source_id']}"})
        elif r["target_id"] not in inst_ids:
            missing.append({"item": r["target_id"], "category": "REFERENCED_NOT_IN_DATASET",
                            "detail": f"{r['relationship_type']} from {r['source_id']} ({r['target_citation']})"})
        for a in r["affected_provisions"]:
            rel_stats["affected_provisions"] += 1
            rel_stats[f"op.{a['operation']}"] += 1
            if a["operation"] == "OTHER":
                review.append({"item": f"{r['source_id']} s.{a['source_section']}", "check": "relationship.operation",
                               "reason": "amending instruction not recognised: " + a["instruction_text"][:150].replace("\n", " ")})
            if a.get("target_provision_found") is False:
                rel_stats["affected_not_found_in_target"] += 1
                review.append({"item": f"{r['source_id']} -> {r['target_id']} s.{a['section']}", "check": "relationship.target_provision",
                               "reason": "affected provision not present in the parsed target text (may have been inserted by "
                                         "a later amendment not yet in the dataset, or a parsing gap)"})
            elif a.get("target_provision_found") is True:
                rel_stats["affected_found_in_target"] += 1
        if not r.get("effective_date") and r["relationship_type"] in ("AMENDS", "REPEALS") and not r.get("commencement_dependency"):
            rel_stats["without_commencement_info"] += 1

    # de-duplicate missing list
    seen, missing_u = set(), []
    for m in missing:
        k = (m["item"], m["category"])
        if k not in seen:
            seen.add(k)
            missing_u.append(m)

    # ---------------------------------------------------------------- duplicates
    dup_rows = []
    for f in files.values():
        if len(f.provenance) > 1:
            dup_rows.append({"type": "SAME_BYTES_MULTIPLE_SOURCES", "file_id": f.file_id, "sha256": f.sha256,
                             "detail": "; ".join(p.document_url for p in f.provenance)})
    for inst in instruments:
        refs = [r for lv in inst.language_versions for r in lv.files if r.representation == "ORIGINAL"]
        if len({r.file_id for r in refs}) > 1:
            dup_rows.append({"type": "INSTRUMENT_HAS_SEVERAL_ORIGINAL_FILES", "file_id": ",".join(r.file_id for r in refs),
                             "sha256": "", "detail": f"{inst.legislation_id}: compare publications manually"})

    # ---------------------------------------------------------------- write
    _write_csv(INDEX_DIR / "document_inventory.csv", inv_rows, list(inv_rows[0].keys()) if inv_rows else ["legislation_id"])
    _write_csv(INDEX_DIR / "section_inventory.csv", sec_rows, list(sec_rows[0].keys()) if sec_rows else ["legislation_id"])
    _write_csv(VALID_DIR / "duplicate_documents.csv", dup_rows, ["type", "file_id", "sha256", "detail"])
    _write_csv(VALID_DIR / "missing_documents.csv", missing_u, ["item", "category", "detail"])
    _write_csv(VALID_DIR / "manual_review.csv", review, ["item", "check", "reason"])

    ocr_pages = sum(len(f.pages_needing_ocr) for f in files.values())
    exts = [load_extraction(fid) for fid in files]
    confs = [p.ocr_mean_conf for e in exts if e for p in e.pages if p.ocr_mean_conf is not None]
    n = len(instruments) or 1
    summary = {
        "generated_at": utc_now(),
        "note": "Automatic checks only. Nothing in this dataset is legally verified until reviewed by a person.",
        "documents": {
            "instruments": len(instruments), "files": len(files),
            "by_type": dict(Counter(i.classification.value for i in instruments if i.classification)),
            "classification_needs_review": sum(1 for i in instruments if i.classification and i.classification.needs_review),
            "non_original_only": sum(1 for m in missing_u if m["category"] == "MANUAL_ACQUISITION"),
        },
        "files": {"all_checks_passed": all(all(v for k, v in r.items() if k != "file_id" and k != "error") for r in file_checks),
                  "checks": file_checks},
        "extraction": {
            "text_layer": dict(Counter(f.text_layer for f in files.values())),
            "pages_total": sum(f.page_count or 0 for f in files.values()), "pages_ocr": ocr_pages,
            "ocr_mean_confidence": round(sum(confs) / len(confs), 1) if confs else None,
            "ocr_pages_below_threshold": sum(1 for e in exts if e for p in e.pages if p.needs_review),
        },
        "metadata_completeness": {k: f"{v}/{len(instruments)}" for k, v in meta_complete.items()},
        "structure": struct_stats,
        "relationships": dict(rel_stats),
        "missing_documents": dict(Counter(m["category"] for m in missing_u)),
        "duplicates": len(dup_rows),
        "manual_review_items": len(review),
        "manual_review_by_check": dict(Counter(r["check"] for r in review)),
    }
    write_json(VALID_DIR / "validation_summary.json", summary)
    return {k: summary[k] for k in ("documents", "extraction", "metadata_completeness", "relationships",
                                    "missing_documents", "duplicates", "manual_review_items", "manual_review_by_check")} | \
        {"structure_overview": {k: {"sections": v["sections"], "gaps": v["numbering"]["gaps"][:6],
                                    "no_heading": v["sections_without_heading"], "warnings": len(v["parse_warnings"])}
                                for k, v in struct_stats.items()},
         "files_ok": summary["files"]["all_checks_passed"]}
