"""CLI runner for extracting structured legal JSON from dataset/text_clean/*.txt.

Examples
--------
Run on one specific file:
    python -m extraction.run_extract --file dataset/text_clean/SLLR-1978-V1-005.txt

Run on one case by ID (looked up in dataset/text_clean/):
    python -m extraction.run_extract --case SLLR-1978-V1-005

Quick test on the first file in dataset/text_clean/:
    python -m extraction.run_extract --first

Batch run on the first 10 files (skipping already extracted ones):
    python -m extraction.run_extract --all --limit 10 --resume
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow running either as `python -m extraction.run_extract` or `python extraction/run_extract.py`
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extraction.extractor import (
    DEFAULT_HOST,
    DEFAULT_MODEL,
    DEFAULT_NUM_CTX,
    extract_from_file,
)

FYP_DIR = Path(__file__).resolve().parent.parent
TEXT_CLEAN_DIR = FYP_DIR / "dataset" / "text_clean"
DEFAULT_OUTPUT_DIR = FYP_DIR / "dataset" / "extracted"


def resolve_single_file(args: argparse.Namespace) -> Path:
    if args.file:
        path = Path(args.file)
        if not path.is_absolute():
            path = (FYP_DIR / path).resolve()
        return path

    if args.case:
        name = args.case if args.case.endswith(".txt") else f"{args.case}.txt"
        return (TEXT_CLEAN_DIR / name).resolve()

    if args.first:
        files = sorted(TEXT_CLEAN_DIR.glob("*.txt"))
        if not files:
            raise FileNotFoundError(f"No .txt files found in {TEXT_CLEAN_DIR}")
        return files[0]

    raise ValueError("Specify one of: --file, --case, --first, or --all")


def run_single(file_path: Path, args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = (FYP_DIR / output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    approx_tokens = int(file_path.stat().st_size / 3.5)
    print(f"Input file : {file_path}")
    print(f"Model      : {args.model}")
    print(f"Context    : {args.num_ctx} tokens (file ~{approx_tokens} tokens)")
    if approx_tokens > int(args.num_ctx * 0.85):
        print(
            f"Warning: file may exceed --num-ctx ({args.num_ctx}). "
            "Consider passing a larger --num-ctx (e.g. 32768).",
            file=sys.stderr,
        )
    print("Running extraction via Ollama...\n")

    try:
        result = extract_from_file(
            file_path,
            model=args.model,
            host=args.host,
            num_ctx=args.num_ctx,
            temperature=args.temperature,
            think=args.think,
            keep_markers=args.keep_markers,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print(
            "\nTroubleshooting:\n"
            "  1. Make sure Ollama is running (`ollama serve` or the Ollama desktop app).\n"
            f"  2. Verify the model is installed (`ollama list` should show {args.model}).",
            file=sys.stderr,
        )
        return 1

    out_path = output_dir / f"{result.case_id}.json"
    out_path.write_text(json.dumps(result.data, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(result.data, indent=2, ensure_ascii=False))
    print("\n--- Summary ---")
    print(f"Saved JSON : {out_path}")
    print(f"Elapsed    : {result.elapsed_seconds}s")
    if result.prompt_eval_count is not None or result.eval_count is not None:
        print(
            f"Tokens     : prompt={result.prompt_eval_count}, output={result.eval_count}"
        )
    return 0


def run_batch(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = (FYP_DIR / output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    files = sorted(TEXT_CLEAN_DIR.glob("*.txt"))
    if args.limit is not None:
        files = files[: args.limit]

    if not files:
        print(f"No .txt files found in {TEXT_CLEAN_DIR}", file=sys.stderr)
        return 1

    jsonl_path = output_dir / "extracted_cases.jsonl"
    errors_path = output_dir / "errors.jsonl"

    total = len(files)
    ok_count = 0
    skip_count = 0
    err_count = 0

    print(f"Batch extracting {total} file(s) with {args.model} -> {output_dir}")

    for idx, file_path in enumerate(files, start=1):
        case_id = file_path.stem
        out_path = output_dir / f"{case_id}.json"

        if args.resume and out_path.exists():
            skip_count += 1
            print(f"[{idx}/{total}] SKIP {case_id} (already exists)")
            continue

        try:
            result = extract_from_file(
                file_path,
                model=args.model,
                host=args.host,
                num_ctx=args.num_ctx,
                temperature=args.temperature,
                think=args.think,
                keep_markers=args.keep_markers,
            )
            out_path.write_text(
                json.dumps(result.data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            record = {"case_id": case_id, **result.data}
            with jsonl_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

            ok_count += 1
            print(f"[{idx}/{total}] OK   {case_id} ({result.elapsed_seconds}s)")
        except Exception as exc:
            err_count += 1
            with errors_path.open("a", encoding="utf-8") as f:
                f.write(
                    json.dumps({"case_id": case_id, "error": str(exc)}, ensure_ascii=False)
                    + "\n"
                )
            print(f"[{idx}/{total}] FAIL {case_id}: {exc}", file=sys.stderr)

    print(f"\nDone. ok={ok_count}, skipped={skip_count}, failed={err_count}")
    return 0 if err_count == 0 else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract structured legal JSON from dataset/text_clean/*.txt using Ollama."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument(
        "--file",
        help="Path to a single .txt file (e.g. dataset/text_clean/SLLR-1978-V1-005.txt).",
    )
    target.add_argument(
        "--case",
        help="Case ID in dataset/text_clean/ (e.g. SLLR-1978-V1-005).",
    )
    target.add_argument(
        "--first",
        action="store_true",
        help="Run on the first .txt file in dataset/text_clean/.",
    )
    target.add_argument(
        "--all",
        action="store_true",
        help="Run on all .txt files in dataset/text_clean/.",
    )

    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Ollama model name (default: {DEFAULT_MODEL}).")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Ollama server URL (default: {DEFAULT_HOST}).")
    parser.add_argument("--num-ctx", type=int, default=DEFAULT_NUM_CTX, help=f"Context window size (default: {DEFAULT_NUM_CTX}).")
    parser.add_argument("--temperature", type=float, default=0.0, help="Sampling temperature (default: 0.0).")
    parser.add_argument("--think", action="store_true", help="Enable Qwen3 thinking mode (slower, off by default).")
    parser.add_argument("--keep-markers", action="store_true", help="Keep synthetic `# SLLR-...` and `[page ...]` markers.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Directory to save extracted JSON files.")
    parser.add_argument("--limit", type=int, default=None, help="Max files to process in --all mode.")
    parser.add_argument("--resume", action="store_true", help="Skip already extracted files in --all mode.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.all:
        return run_batch(args)
    file_path = resolve_single_file(args)
    return run_single(file_path, args)


if __name__ == "__main__":
    raise SystemExit(main())
