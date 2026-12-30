"""Run run_full_case.py over many judgments and remember which ones are done.

Every API model with a key in .env handles one case at a time. Progress is saved after each answer in
knowledge_graph/graph_extraction/full_case_progress.csv, so running this again continues with what is left.
"""

import subprocess
import sys
from pathlib import Path

# VS Code's Run button may use another .venv. Run again with this pipeline's own Python.
VENV = Path(__file__).resolve().parent / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
if __name__ == "__main__" and VENV_PYTHON.is_file() and Path(sys.prefix).resolve() != VENV:
    print(f"Switching to {VENV_PYTHON}", flush=True)
    raise SystemExit(subprocess.call([str(VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]]))

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

import argparse
import csv
import threading
from datetime import datetime
from io import StringIO

from . import run_full_case as full
from .common import FR_DIR, FYP_DIR, write_bytes
from .model_api.api_clients import AccountError
from .run_all_models import labelled_output, run_together

# Change these, or use --prompt, --limit and --providers.
PROMPT = "prompt_1"  # A file in prompts/full_case/, without .txt
LIMIT = 5  # Cases per run, because every case costs money or free-tier quota. None runs them all.
PROVIDERS = ("gemini",)  # Any of "gemini", "chatgpt", "claude", "groq", "other_llm". () uses every key.

CASE_DIR = FR_DIR / "text_clean"
PROGRESS_PATH = FYP_DIR / "knowledge_graph" / "graph_extraction" / "full_case_progress.csv"
COLUMNS = ["prompt", "case_id", "model", "status", "message", "updated"]
FINISHED = {"success", "too_long"}  # Sending a too long case again would cost the same and fail again.
FAILURES_BEFORE_STOPPING = 3


def read_progress(path: Path) -> dict[tuple, dict]:
    if not path.is_file():
        return {}
    rows = csv.DictReader(StringIO(path.read_bytes().decode("utf-8-sig"), newline=""))
    return {(row["prompt"], row["case_id"], row["model"]): row for row in rows}


def save_progress(path: Path, progress: dict[tuple, dict]) -> None:
    output = StringIO(newline="")
    writer = csv.DictWriter(output, COLUMNS, restval="", extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(progress[key] for key in sorted(progress))
    write_bytes(path, output.getvalue().encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", default=PROMPT, help="Name of a file in prompts/full_case/, without .txt")
    parser.add_argument("--limit", type=int, default=LIMIT, help="Most cases to run now. 0 runs them all")
    parser.add_argument("--providers", nargs="*", default=PROVIDERS, help="Such as gemini claude. Give none to use every key")
    parser.add_argument("--dry-run", action="store_true", help="Show what would run, then stop")
    args = parser.parse_args(argv)
    try:
        prompt_path = full.PROMPT_DIR / f"{args.prompt}.txt"
        if not full.PROMPT_NAME.fullmatch(args.prompt) or not prompt_path.is_file():
            raise ValueError(f"No prompt named {args.prompt!r} in {full.PROMPT_DIR}")
        models, skipped = full.find_api_models(full.ENV_PATH)
        if args.providers:
            models = [m for m in models if m.family in args.providers]
        if not models:
            raise ValueError(f"No API models to run. Check PROVIDERS and the keys in {full.ENV_PATH}.")
        progress = read_progress(PROGRESS_PATH)

        def pending(case_id: str) -> list:
            return [m for m in models
                    if progress.get((args.prompt, case_id, m.name), {}).get("status") not in FINISHED]

        # Cleaned files are named after their case ID.
        paths = sorted(CASE_DIR.glob("*.txt"))
        waiting = [path for path in paths if pending(path.stem)]
        chosen = waiting[:args.limit] if args.limit else waiting
        print(f"Models: {', '.join(m.name for m in models)} | Prompt: {args.prompt}")
        for reason in skipped:
            print(f"  Skipped {reason}")
        print(f"Cases: {len(paths)} | finished: {len(paths) - len(waiting)} | left: {len(waiting)} "
              f"| this run: {len(chosen)}")
        if args.dry_run:
            print("Next: " + (", ".join(path.stem for path in chosen[:20]) or "nothing"))
            return 0

        rows = full.read_manifest()
        stop = threading.Event()
        failures = {m.name: 0 for m in models}
        stopped: set[str] = set()
        succeeded = failed = 0

        def mark(case_id: str, model: str, status: str, message: str) -> None:
            progress[args.prompt, case_id, model] = {
                "prompt": args.prompt, "case_id": case_id, "model": model, "status": status,
                "message": " ".join(message.split())[:300], "updated": datetime.now().isoformat(timespec="seconds"),
            }
            save_progress(PROGRESS_PATH, progress)

        for number, path in enumerate(chosen, 1):
            case_id = path.stem
            todo = [m for m in pending(case_id) if m.name not in stopped]
            if not todo:
                if len(stopped) == len(models):
                    break
                continue
            print(f"\nCase {number}/{len(chosen)}: {case_id}", flush=True)
            try:
                case = full.load_case(path, rows)
            except (OSError, ValueError) as exc:
                failed += len(todo)
                for model in todo:
                    mark(case_id, model.name, "failed", str(exc))
                print(f"  {exc}", flush=True)
                continue

            def record(model, work) -> None:
                nonlocal succeeded, failed
                try:
                    result = work()
                except Exception as exc:  # One model or case failing must leave the others running.
                    message = str(exc) or type(exc).__name__
                    mark(case.case_id, model.name, "too_long" if "needs chunks" in message else "failed", message)
                    failed += 1
                    failures[model.name] += 1
                    print(f"  {model.name}: FAILED: {message}", flush=True)
                    if isinstance(exc, AccountError) or failures[model.name] >= FAILURES_BEFORE_STOPPING:
                        stopped.add(model.name)
                        print(f"  {model.name} is left out for the rest of this run.", flush=True)
                    return
                counts = " ".join(f"{key}{count}" for key, count in result["counts"].items())
                full.save_prompt_scores(full.SCORES_PATH, args.prompt, case.case_id, {model.column: counts})
                ready = result["report"]["neo4j_ready"]
                mark(case.case_id, model.name, "success", counts if ready else f"{counts}, not ready for Neo4j")
                succeeded += 1
                failures[model.name] = 0
                print(f"  {model.name}: success {counts}", flush=True)

            with labelled_output() as output:
                run_together(todo, lambda model: full.extract_full_case(model, case, prompt_path, stop, None),
                             record, stop, output)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Batch stopped: {exc}. If a CSV is open in Excel, close it and run this again.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Batch interrupted. Run this again to continue.", file=sys.stderr)
        return 130
    print(f"\nSucceeded: {succeeded} | Failed: {failed}")
    print(f"Progress: {PROGRESS_PATH}\nScores: {full.SCORES_PATH}")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
