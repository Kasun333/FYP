"""Configure and run one cleaned judgment."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

# Make the package available when Python or VS Code launches this file directly.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .chunking import write_chunks
from .common import Case, OUTPUT_ROOT, case_workspace, load_case, merged_graph_path, read_json, read_manifest, write_json
from .export_case import write_final_graph
from .extract import EXTRACT_PROMPT, Ollama, OllamaSettings, extract_chunks, read_chunk_blocks
from .merge import merge_case

# Edit this one path to switch cases. Relative paths start at the repository root.
CASE_PATH = Path("dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt")
STOP_AFTER = "merge"  # "chunks", "extract" or "merge"
CASE_OUTPUT_ROOT = OUTPUT_ROOT
RUN_VERSION = "v8"  # Reuse this label to resume. Pick a new label for a fresh extraction.

CHUNK_TOKENS = 1250
OVERLAP_TOKENS = 200
VERIFY_CROSS_CHUNK_LINKS = False


def ollama_settings(version: str) -> OllamaSettings:
    return OllamaSettings(
        model="qwen3.5:9b-q4_K_M", context_tokens=16384, output_tokens=8192,
        check_fact_labels=(version == "v3"),
        target_labels=(version not in {"v1", "v2", "v3", "v4"}),
        review_relationships=(version not in {"v1", "v2", "v3", "v4", "v5"}),
        refine_relationships=(version not in {"v1", "v2", "v3", "v4", "v5", "v6"}),
        preserve_qualifications=(version not in {"v1", "v2", "v3", "v4", "v5", "v6", "v7"}),
    )


OLLAMA = ollama_settings(RUN_VERSION)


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
    rows = read_manifest()
    run_loaded_case(
        load_case(CASE_PATH, rows), rows, version=RUN_VERSION, settings=OLLAMA, output_root=CASE_OUTPUT_ROOT,
        stop_after=STOP_AFTER, verify_cross_chunk_links=VERIFY_CROSS_CHUNK_LINKS,
    )


def run_loaded_case(
    case: Case, rows: list[dict], *, version: str, settings: OllamaSettings, output_root: Path,
    stop_after: str = "merge", verify_cross_chunk_links: bool = False,
) -> Path:
    started = perf_counter()
    if stop_after not in {"chunks", "extract", "merge"}:
        raise ValueError(f"Unrecognized STOP_AFTER: {stop_after}")
    if version == "v4":
        raise ValueError("v4 is reserved for the offline export. Use v8 or a fresh run label.")
    with case_workspace(output_root, case.case_id, version=version) as case_dir:
        extraction_report = case_dir / "reports" / "extraction_run.json"
        if extraction_report.exists():
            previous = read_json(extraction_report)
            expected_revision = settings.extraction_revision
            if previous.get("extraction_revision") != expected_revision or previous.get("prompt") != EXTRACT_PROMPT.name:
                raise ValueError("This folder uses a different extraction revision. Set a new RUN_VERSION.")
        report_path = case_dir / "reports" / "pipeline_report.json"
        history_dir = report_path.parent / "invocations"
        history_dir.mkdir(exist_ok=True)
        invocation = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
        stage_seconds: dict[str, float] = {}
        report = {
            "case_id": case.case_id,
            "run_version": version,
            "invocation": invocation,
            "source_file": case.metadata["source_file"],
            "source_sha256": case.source_sha256,
            "stop_after": stop_after,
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
            if stop_after != "chunks":
                stage = "extract"
                write_json(report_path, report)
                with measure_stage(stage_seconds, stage):
                    blocks = read_chunk_blocks(case_dir, manifest)
                    client = Ollama(settings, case_dir)
                    extractions = extract_chunks(client, case, manifest, blocks)
                report["last_completed_stage"] = stage
            if stop_after == "merge":
                stage = "merge"
                write_json(report_path, report)
                print(f"Merging {case.case_id}", flush=True)
                with measure_stage(stage_seconds, stage):
                    merge_config = case_dir / "reports" / "merge_config.json"
                    config = {"verify_cross_chunk_links": verify_cross_chunk_links}
                    if settings.review_relationships:
                        config["review_relationships"] = True
                    if settings.refine_relationships:
                        config["evidence_based_links"] = True
                    remap_ids = settings.extraction_revision == 8
                    if remap_ids:
                        config["remap_description_ids"] = True
                    if merge_config.exists() and read_json(merge_config) != config:
                        raise ValueError("Merge settings changed. Set a new RUN_VERSION for this case.")
                    write_json(merge_config, config)
                    verifier = client if verify_cross_chunk_links else None
                    final_path = merged_graph_path(case_dir, case.case_id, case.metadata["source_file"])
                    full_path = None
                    if settings.target_labels:
                        full_path = final_path.parent / "full" / final_path.name
                        full_path.parent.mkdir(exist_ok=True)
                    graph, _ = merge_case(
                        case, extractions, blocks, rows, case_dir, verifier,
                        graph_path=full_path, refine_links=settings.review_relationships,
                        evidence_based_links=settings.refine_relationships, remap_description_ids=remap_ids,
                    )
                    if full_path is not None:
                        write_final_graph(
                            graph, final_path, full_path, case_dir / "reports" / "export_report.json",
                            remap_description_ids=remap_ids,
                        )
                        report["merged_graph"] = final_path.relative_to(case_dir).as_posix()
                        report["full_graph"] = full_path.relative_to(case_dir).as_posix()
                report["last_completed_stage"] = stage
        except (Exception, KeyboardInterrupt) as exc:
            report.update(status="failed", failed_stage=stage, error=str(exc) or type(exc).__name__)
            raise
        else:
            report["status"] = "complete"
            print(f"Completed {stop_after}: {case_dir}", flush=True)
        finally:
            total_seconds = round(perf_counter() - started, 3)
            report["total_elapsed_seconds"] = total_seconds
            write_json(report_path, report)
            write_json(history_dir / f"{invocation}.json", report)
            labels = {"chunks": "Chunking", "extract": "Extraction", "merge": "Merging"}
            print("\nTiming for this run", flush=True)
            for name, seconds in stage_seconds.items():
                label = labels[name]
                if report.get("failed_stage") == name:
                    label += " (incomplete)"
                print(f"  {label}: {format_duration(seconds)}", flush=True)
            print(f"  Total: {format_duration(total_seconds)}", flush=True)
    return case_dir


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
