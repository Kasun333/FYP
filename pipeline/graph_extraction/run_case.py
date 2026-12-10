"""Configure and run one cleaned judgment."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter

# Make the package available when Python or VS Code launches this file directly.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .chunking import write_chunks
from .common import OUTPUT_ROOT, case_workspace, load_case, read_json, read_manifest, write_json
from .extract import Ollama, OllamaSettings, extract_chunks, read_chunk_blocks
from .merge import merge_case
from .validate import validate_case

# Edit this one path to switch cases. Relative paths start at the repository root.
CASE_PATH = Path("dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt")
STOP_AFTER = "merge"  # "chunks", "extract", "merge" or "validate"
CASE_OUTPUT_ROOT = OUTPUT_ROOT

CHUNK_TOKENS = 1250
OVERLAP_TOKENS = 200
OLLAMA = OllamaSettings(model="qwen3.5:9b-q4_K_M", context_tokens=8192, output_tokens=4096)
VERIFY_CROSS_CHUNK_LINKS = False


@contextmanager
def measure_stage(stage_seconds: dict[str, float], stage: str):
    started = perf_counter()
    try:
        yield
    finally:
        stage_seconds[stage] = round(perf_counter() - started, 3)


def format_duration(seconds: float) -> str:
    minutes, remainder = divmod(round(seconds, 2), 60)
    if minutes:
        return f"{int(minutes)}m {remainder:05.2f}s"
    return f"{remainder:.2f}s"


def run_case() -> None:
    started = perf_counter()
    if STOP_AFTER not in {"chunks", "extract", "merge", "validate"}:
        raise ValueError(f"Unrecognized STOP_AFTER: {STOP_AFTER}")
    rows = read_manifest()
    case = load_case(CASE_PATH, rows)
    with case_workspace(CASE_OUTPUT_ROOT, case.case_id) as case_dir:
        report_path = case_dir / "reports" / "pipeline_report.json"
        stage_seconds: dict[str, float] = {}
        report = {
            "case_id": case.case_id,
            "source_file": case.metadata["source_file"],
            "source_sha256": case.source_sha256,
            "stop_after": STOP_AFTER,
            "last_completed_stage": None,
            "status": "running",
            "stage_seconds": stage_seconds,
        }
        write_json(report_path, report)
        stage = "chunks"
        try:
            with measure_stage(stage_seconds, stage):
                manifest = write_chunks(case, case_dir / "chunks", CHUNK_TOKENS, OVERLAP_TOKENS)
            report["last_completed_stage"] = stage
            report["chunk_count"] = len(manifest["chunks"])
            print(f"{case.case_id}: {report['chunk_count']} chunks at {case_dir / 'chunks'}", flush=True)
            if STOP_AFTER != "chunks":
                stage = "extract"
                write_json(report_path, report)
                with measure_stage(stage_seconds, stage):
                    blocks = read_chunk_blocks(case_dir, manifest)
                    client = Ollama(OLLAMA, case_dir)
                    extractions = extract_chunks(client, case, manifest, blocks)
                report["last_completed_stage"] = stage
            if STOP_AFTER in {"merge", "validate"}:
                stage = "merge"
                write_json(report_path, report)
                print(f"Merging {case.case_id}", flush=True)
                with measure_stage(stage_seconds, stage):
                    merge_config = case_dir / "reports" / "merge_config.json"
                    config = {"verify_cross_chunk_links": VERIFY_CROSS_CHUNK_LINKS}
                    if merge_config.exists() and read_json(merge_config) != config:
                        raise ValueError("Merge settings changed. Archive the case folder or choose a different output root.")
                    write_json(merge_config, config)
                    verifier = client if VERIFY_CROSS_CHUNK_LINKS else None
                    graph, review = merge_case(case, extractions, blocks, rows, case_dir, verifier)
                report["last_completed_stage"] = stage
            if STOP_AFTER == "validate":
                stage = "validate"
                write_json(report_path, report)
                with measure_stage(stage_seconds, stage):
                    validation = validate_case(case, graph, blocks, {row["case_id"] for row in rows}, case_dir, review)
                    if not validation["valid"]:
                        raise ValueError("Graph validation failed. See validated/validation_report.json.")
                report["last_completed_stage"] = stage
        except (Exception, KeyboardInterrupt) as exc:
            report.update(status="failed", failed_stage=stage, error=str(exc) or type(exc).__name__)
            raise
        else:
            report["status"] = "complete"
            print(f"Completed {STOP_AFTER}: {case_dir}", flush=True)
        finally:
            total_seconds = round(perf_counter() - started, 3)
            report["total_elapsed_seconds"] = total_seconds
            write_json(report_path, report)
            labels = {"chunks": "Chunking", "extract": "Extraction", "merge": "Merging", "validate": "Validation"}
            print("\nTiming for this run", flush=True)
            for name, seconds in stage_seconds.items():
                label = labels[name]
                if report.get("failed_stage") == name:
                    label += " (incomplete)"
                print(f"  {label}: {format_duration(seconds)}", flush=True)
            print(f"  Total: {format_duration(total_seconds)}", flush=True)


def main() -> int:
    if len(sys.argv) > 1:
        print("Set CASE_PATH and STOP_AFTER inside run_case.py. This script takes no arguments.", file=sys.stderr)
        return 2
    try:
        run_case()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Graph extraction stopped: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Graph extraction interrupted.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
