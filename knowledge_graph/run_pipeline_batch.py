#!/usr/bin/env python3
"""Run the full pipeline for the judgments that are not in the CSV yet, one after another.

Each case goes through the stages of run_pipeline.py up to STOP_AFTER: extract, validate, database. A case is left out when

  - pipeline_progress.csv says that it finished the STOP_AFTER stage, or
  - extracted_cases/import_progress.csv says that its Claude Code extraction is already in Neo4j
    (set SKIP_CLAUDE_CASES to False to extract these with the LLM too).

Change LIMIT and STOP_AFTER below, or give them on the command line:

  python run_pipeline_batch.py --dry-run            show the next cases, run nothing
  python run_pipeline_batch.py                      the next LIMIT cases
  python run_pipeline_batch.py --limit 0            all cases that are left
  python run_pipeline_batch.py --stop-after validate

Run it again to continue. New cases come first, then the ones that failed before.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VENV = BASE_DIR / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
if __name__ == "__main__" and VENV_PYTHON.is_file() and Path(sys.prefix).resolve() != VENV:
    print(f"Switching to {VENV_PYTHON}", flush=True)
    raise SystemExit(subprocess.call([str(VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]]))

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import run_pipeline as pipeline  # noqa: E402

LIMIT = 5  # Cases per run. One case takes about 10 to 30 minutes with the local LLM. 0 runs all that are left.
STOP_AFTER = "extract"  # "extract", "validate" or "database". "database" needs the NEO4J_LLM_ settings in .env.
SKIP_CLAUDE_CASES = True
MOST_FAILURES = 3  # Stop after this many failures in a row, because then the problem is usually not the case.
IMPORT_PROGRESS_PATH = pipeline.importer.CASES_DIR / pipeline.importer.PROGRESS_NAME


def waiting_cases(case_ids: list[str], progress: dict, imported: dict, stop_after: str) -> tuple[list[str], int]:
    """Return the cases that are left, and how many of the others are only in the import CSV."""
    needed = pipeline.STAGES.index(stop_after)

    def finished(row: dict) -> bool:
        return row["status"] == "success" and row["stage"] in pipeline.STAGES[needed:]

    open_cases = [case_id for case_id in case_ids if not (case_id in progress and finished(progress[case_id]))]
    left = [case_id for case_id in open_cases if imported.get(case_id, {}).get("status") != "success"]
    # A case that fails every time must not keep the new ones waiting.
    left.sort(key=lambda case_id: progress.get(case_id, {}).get("status") == "failed")
    return left, len(open_cases) - len(left)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=LIMIT, help="Most cases to run now. 0 runs all that are left")
    parser.add_argument("--dry-run", action="store_true", help="Show what would run, then stop")
    pipeline.add_options(parser, STOP_AFTER)
    args = parser.parse_args(argv)
    args.start_at, args.judgment_date = "extract", None
    sys.stdout.reconfigure(errors="replace")
    if args.limit < 0:
        parser.error("--limit must be 0 or more")
    if args.status:
        return pipeline.show_status(pipeline.PROGRESS_PATH)

    def work() -> int:
        case_ids = sorted(path.stem for path in pipeline.TEXT_DIR.glob("*.txt"))
        read = pipeline.importer.read_progress
        imported = read(IMPORT_PROGRESS_PATH) if SKIP_CLAUDE_CASES else {}
        left, by_import = waiting_cases(case_ids, read(pipeline.PROGRESS_PATH), imported, args.stop_after)
        chosen = left[:args.limit] if args.limit else left
        print(f"Judgments: {len(case_ids)} | finished by this pipeline: {len(case_ids) - len(left) - by_import} | "
              f"skipped, done with Claude Code: {by_import} | left: {len(left)} | this run: {len(chosen)}, to {args.stop_after}")
        if args.dry_run or not chosen:
            print("Next: " + (", ".join(chosen[:20]) or "nothing"))
            return 0
        return pipeline.run(chosen, args, pipeline.PROGRESS_PATH, most_failures=MOST_FAILURES)

    return pipeline.guarded(work)


if __name__ == "__main__":
    raise SystemExit(main())
