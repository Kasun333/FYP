"""Import supplied amendment summaries without treating them as executable legal wording."""
from datetime import datetime
import hashlib
from pathlib import Path
import re

from .constitution import DIRECTORY
from .utils.io import read_json, write_json, utc_now

HEADER = re.compile(r"^(\d+)(?:st|nd|rd|th)\s+Amendment\s*(?:[–—-]\s*Certified\s*[–—-]\s*(\d{2}/\d{2}/\d{4})|\(Not enacted\.\))\s*$", re.I | re.M)
CHANGE_START = re.compile(r"^(Amendment|Insertion|Replacement|Repeal|Addition)\s+of\b", re.M)
ARTICLE_REFERENCE = re.compile(r"\bArticles?\s+(\d+(?:\s*[A-Z]\b)?(?:\s+(?:and|to)\s+\d+(?:\s*[A-Z]\b)?)?)")


def parse_summaries(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    headings = list(HEADER.finditer(text))
    records = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        body = text[heading.end():end].strip()
        starts = list(CHANGE_START.finditer(body))
        changes = []
        for i, start in enumerate(starts):
            statement = body[start.start():starts[i + 1].start() if i + 1 < len(starts) else len(body)].strip()
            changes.append({"description": statement, "change_word": start[1],
                            "article_references_as_written": ARTICLE_REFERENCE.findall(statement),
                            "reference_scope": "Mentions only; may include cross-references, not just amendment targets."})
        records.append({"number": int(heading[1]), "heading_as_supplied": heading[0].strip(),
                        "certified_on_as_supplied": datetime.strptime(heading[2], "%d/%m/%Y").date().isoformat() if heading[2] else None,
                        "enactment_status_as_supplied": "ENACTED" if heading[2] else "NOT_ENACTED",
                        "summary_text": body, "description_missing": not bool(body), "changes": changes,
                        "representation": "SUMMARY_ONLY", "replay_eligible": False,
                        "verification_status": "PENDING", "provenance_level": "USER_PROVIDED"})
    if not records:
        raise ValueError("No amendment headings found in the supplied text")
    if len({r["number"] for r in records}) != len(records):
        raise ValueError("Duplicate amendment headings need review before import")
    return records


def import_summaries(input_path, directory=DIRECTORY):
    source = Path(input_path)
    raw = source.read_bytes()
    records = parse_summaries(raw.decode("utf-8-sig"))
    digest = hashlib.sha256(raw).hexdigest()
    source_id = "USER-SUMMARY-" + digest[:16]
    saved_source = directory / "user_supplied" / f"{digest}.txt"
    saved_source.parent.mkdir(parents=True, exist_ok=True)
    if saved_source.exists() and saved_source.read_bytes() != raw:
        raise ValueError("Stored source checksum collision; refusing to overwrite")
    if not saved_source.exists():
        saved_source.write_bytes(raw)
    manifest_path = directory / "manifest.json"
    manifest = read_json(manifest_path, {})
    catalog = {r["number"]: r for r in manifest.get("amendment_catalog", [])}
    for record in records:
        row = catalog.setdefault(record["number"], {"number": record["number"], "status": "REQUIRES_REVIEW", "original_collected": False})
        conflicts = []
        if row.get("certified_on") and row["certified_on"] != record["certified_on_as_supplied"]:
            conflicts.append("Supplied certification date differs from the existing catalogue")
        if row.get("status") in ("ENACTED", "NOT_ENACTED") and row["status"] != record["enactment_status_as_supplied"]:
            conflicts.append("Supplied enactment status differs from the existing catalogue")
        record["catalog_conflicts"] = conflicts
        record["source_id"] = source_id
        record["source_line"] = next(i for i, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1)
                                     if line.strip() == record["heading_as_supplied"])
        row["user_summary"] = record
        row["summary_sources"] = sorted(set(row.get("summary_sources", [])) | {source_id})
    report = {"source_id": source_id, "sha256": digest, "imported_at": utc_now(),
              "original_filename": source.name, "stored_source": saved_source.relative_to(directory).as_posix(),
              "provenance_level": "USER_PROVIDED", "representation": "SUMMARY_ONLY",
              "note": "Certification is not assumed to be commencement. Descriptions do not supply complete old/new legal wording; these records do not enter amendment replay or establish unchanged provisions by omission.",
              "amendments": records}
    write_json(directory / "user_supplied" / f"{source_id}.json", report)
    write_json(directory / "user_supplied_amendment_summaries.json", report)
    manifest["amendment_catalog"] = sorted(catalog.values(), key=lambda r: r["number"])
    manifest.setdefault("user_supplied_summary_sources", {})[source_id] = {
        "sha256": digest, "report": f"user_supplied/{source_id}.json", "representation": "SUMMARY_ONLY",
        "numbers": [r["number"] for r in records]}
    write_json(manifest_path, manifest)
    return {"imported": len(records), "source_id": source_id, "change_descriptions": sum(len(r["changes"]) for r in records),
            "description_missing": [r["number"] for r in records if r["description_missing"]],
            "not_enacted": [r["number"] for r in records if r["enactment_status_as_supplied"] == "NOT_ENACTED"],
            "conflicts": [r["number"] for r in records if r["catalog_conflicts"]], "historical_coverage_changed": False}
