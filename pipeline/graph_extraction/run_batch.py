"""Resume v8 extraction across the cleaned Fundamental Rights judgments."""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .common import (
    Case, FR_DIR, OUTPUT_ROOT, fingerprint, load_case, merged_graph_path, read_json, read_manifest, write_bytes,
)
from .export_case import EXPORT_SCHEMA
from .case_pipeline import run_loaded_case
from .extract import OllamaSettings, OllamaUnavailableError
from .schema import schema_issues
from .validate import validate_references

VERSION = "v8"
CASE_LIMIT = 10
PUBLISH_DIR = FR_DIR / "extracted_case_graphs" / VERSION
TRACKER_NAME = "extraction_progress.csv"
HEADERS = ("Case Name", "Extractor Note")
SETTINGS = OllamaSettings(
    model="qwen3.5:9b-q4_K_M",
    context_tokens=16384,
    output_tokens=8192,
    target_labels=True,
    review_relationships=True,
    refine_relationships=True,
    preserve_qualifications=True,
)


def read_notes(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != list(HEADERS):
            raise ValueError(f"{path} must have these columns: {', '.join(HEADERS)}")
        notes: dict[str, str] = {}
        for name, note in reader:
            if name in notes:
                raise ValueError(f"Duplicate checklist entry: {name}")
            notes[name] = note
    return notes


def write_notes(path: Path, notes: dict[str, str]) -> None:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(HEADERS)
    writer.writerows(notes.items())
    write_bytes(path, output.getvalue().encode("utf-8-sig"))


def completed_note(case: Case, graph_bytes: bytes) -> str:
    # Keep the checklist portable across Git checkouts using LF or CRLF.
    checksum = fingerprint([
        case.text.replace("\r\n", "\n"),
        graph_bytes.decode("utf-8").replace("\r\n", "\n"),
    ])
    return f"Extracted [{checksum}]"


def checked_graph(graph_bytes: bytes, case: Case) -> dict:
    graph = json.loads(graph_bytes)
    issues = schema_issues(graph, EXPORT_SCHEMA) or validate_references(graph)
    if issues:
        raise ValueError(f"Invalid exported graph: {issues[0]}")
    if graph["case_id"] != case.case_id or graph["case_title"] != case.title:
        raise ValueError(f"Exported graph belongs to a different case than {case.case_id}.")
    return graph


def archived_graph(case_dir: Path, case: Case) -> bytes | None:
    """Find a completed v8 export for the current source, even before a batch run."""
    reports = case_dir / "reports"
    try:
        report = read_json(reports / "pipeline_report.json")
        expected = {
            "case_id": case.case_id, "run_version": VERSION, "source_sha256": case.source_sha256,
            "status": "complete", "last_completed_stage": "merge",
        }
        if not isinstance(report, dict) or any(report.get(key) != value for key, value in expected.items()):
            return None
        if read_json(reports / "extraction_run.json")["extraction_revision"] != SETTINGS.extraction_revision:
            return None
        graph_bytes = merged_graph_path(case_dir, case.case_id, case.metadata["source_file"]).read_bytes()
        graph = checked_graph(graph_bytes, case)
        counts = {key: len(graph[key]) for key in ("entities", "facts", "fact_relationships", "citations")}
        export = read_json(reports / "export_report.json")
        if export["schema_valid"] is True and export["counts"] == counts:
            return graph_bytes
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return None


def process_cases(publish_dir: Path, *, sync_only: bool, limit: int | None) -> int:
    rows = read_manifest()
    by_path: dict[str, list[dict]] = {}
    for row in rows:
        key = Path(row["clean_text_path"]).as_posix().casefold()
        by_path.setdefault(key, []).append(row)

    cases = []
    for path in sorted((FR_DIR / "text_clean").iterdir()):
        if not path.is_file() or path.suffix.casefold() != ".txt":
            continue
        matched = by_path.get(path.relative_to(FR_DIR).as_posix().casefold(), [])
        name = f"{matched[0]['case_name']} [{matched[0]['case_id']}]" if len(matched) == 1 else path.name
        cases.append((path, matched, name))
    if not cases:
        raise ValueError(f"No cleaned judgments found in {FR_DIR / 'text_clean'}.")
    if len({name for _, _, name in cases}) != len(cases):
        raise ValueError("Multiple cleaned files have the same case name and ID in the manifest.")
    case_ids = [matched[0]["case_id"] for _, matched, _ in cases if len(matched) == 1]
    if len(set(case_ids)) != len(case_ids):
        raise ValueError("Multiple cleaned files share a case ID in the manifest.")

    tracker = publish_dir / TRACKER_NAME
    previous = read_notes(tracker)
    notes = {name: previous.get(name, "Pending") for _, _, name in cases}
    if notes != previous or not tracker.exists():
        write_notes(tracker, notes)

    selected = cases if sync_only else cases[:limit]
    if not sync_only:
        print(f"Processing the first {len(selected)} of {len(cases)} cases in filename order.", flush=True)
    for index, (source_path, matched, name) in enumerate(selected, 1):
        note = notes[name]
        try:
            case = load_case(source_path, matched)
            final_path = publish_dir / f"{case.case_id}.json"
            if note.startswith("Extracted") and final_path.is_file():
                graph_bytes = final_path.read_bytes()
                try:
                    if note == completed_note(case, graph_bytes):
                        checked_graph(graph_bytes, case)
                        continue
                except ValueError:
                    pass
            if note.startswith("Extracted"):
                notes[name] = note = "Pending"
                write_notes(tracker, notes)

            case_dir = OUTPUT_ROOT / "runs" / VERSION / case.case_id
            graph_bytes = archived_graph(case_dir, case)
            if graph_bytes is None and not sync_only:
                print(f"Case {index}/{len(selected)} ({case.case_id})", flush=True)
                case_dir = run_loaded_case(case, rows, version=VERSION, settings=SETTINGS, output_root=OUTPUT_ROOT)
                graph_bytes = archived_graph(case_dir, case)
                if graph_bytes is None:
                    raise ValueError(f"No verified v8 export for {case.case_id} in {case_dir}.")
            if graph_bytes is not None:
                write_bytes(final_path, graph_bytes)
                note = completed_note(case, graph_bytes)
                print(f"Extracted {case.case_id}: {final_path}", flush=True)
        except OllamaUnavailableError:
            raise
        except (OSError, ValueError, RuntimeError) as exc:
            note = "Failed: " + " ".join(str(exc).split())[:300]
            print(f"{source_path.name}: {note}", file=sys.stderr, flush=True)
        if note != notes[name]:
            notes[name] = note
            write_notes(tracker, notes)

    extracted = sum(note.startswith("Extracted") for note in notes.values())
    failed = sum(note.startswith("Failed:") for note in notes.values())
    print(f"{len(notes)} cases: {extracted} extracted, {len(notes) - extracted - failed} pending, {failed} failed.")
    print(f"Checklist: {tracker}")
    return 1 if any(notes[name].startswith("Failed:") for _, _, name in selected) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync-only", action="store_true", help="Update the CSV and copy completed v8 exports without Ollama.")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--limit", type=int, default=CASE_LIMIT, help=f"Process the first N cases (default: {CASE_LIMIT}).")
    scope.add_argument("--all", action="store_true", help="Process every available case.")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be a positive number.")
    lock = PUBLISH_DIR / ".running"
    try:
        PUBLISH_DIR.mkdir(parents=True, exist_ok=True)
        try:
            lock.mkdir()
        except FileExistsError as exc:
            raise ValueError(f"Batch is locked: {lock}. Remove it only if the previous run has stopped.") from exc
        try:
            return process_cases(PUBLISH_DIR, sync_only=args.sync_only, limit=None if args.all else args.limit)
        finally:
            lock.rmdir()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Batch stopped: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Batch interrupted. Run it again to resume.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
