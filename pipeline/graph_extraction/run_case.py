"""Configure and run one cleaned judgment from the repository root."""

from __future__ import annotations

import sys
from pathlib import Path

from .chunking import write_chunks
from .common import OUTPUT_ROOT, case_workspace, load_case, read_json, read_manifest, write_json
from .extract import Ollama, OllamaSettings, extract_chunks, read_chunk_blocks
from .merge import merge_case
from .validate import validate_case

# Edit this one path to switch cases. Relative paths start at the repository root.
CASE_PATH = Path("dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt")
STOP_AFTER = "chunks"  # "chunks", "extract", "merge" or "validate"
CASE_OUTPUT_ROOT = OUTPUT_ROOT

CHUNK_TOKENS = 1250
OVERLAP_TOKENS = 200
OLLAMA = OllamaSettings(model="qwen3.5:9b-q4_K_M", context_tokens=8192, output_tokens=4096)
VERIFY_CROSS_CHUNK_LINKS = False


def run_case() -> None:
    if STOP_AFTER not in {"chunks", "extract", "merge", "validate"}:
        raise ValueError(f"Unrecognized STOP_AFTER: {STOP_AFTER}")
    rows = read_manifest()
    case = load_case(CASE_PATH, rows)
    with case_workspace(CASE_OUTPUT_ROOT, case.case_id) as case_dir:
        report_path = case_dir / "reports" / "pipeline_report.json"
        report = {
            "case_id": case.case_id,
            "source_file": case.metadata["source_file"],
            "source_sha256": case.source_sha256,
            "stop_after": STOP_AFTER,
            "last_completed_stage": None,
            "status": "running",
        }
        write_json(report_path, report)
        stage = "chunks"
        try:
            manifest = write_chunks(case, case_dir / "chunks", CHUNK_TOKENS, OVERLAP_TOKENS)
            report["last_completed_stage"] = stage
            report["chunk_count"] = len(manifest["chunks"])
            print(f"{case.case_id}: {report['chunk_count']} chunks at {case_dir / 'chunks'}", flush=True)
            if STOP_AFTER != "chunks":
                stage = "extract"
                write_json(report_path, report)
                blocks = read_chunk_blocks(case_dir, manifest)
                client = Ollama(OLLAMA, case_dir)
                extractions = extract_chunks(client, case, manifest, blocks)
                report["last_completed_stage"] = stage
            if STOP_AFTER in {"merge", "validate"}:
                stage = "merge"
                write_json(report_path, report)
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
                validation = validate_case(case, graph, blocks, {row["case_id"] for row in rows}, case_dir, review)
                if not validation["valid"]:
                    raise ValueError("Graph validation failed. See validated/validation_report.json.")
                report["last_completed_stage"] = stage
        except (Exception, KeyboardInterrupt) as exc:
            report.update(status="failed", failed_stage=stage, error=str(exc) or type(exc).__name__)
            write_json(report_path, report)
            raise
        report["status"] = "complete"
        write_json(report_path, report)
        print(f"Completed {STOP_AFTER}: {case_dir}", flush=True)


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
