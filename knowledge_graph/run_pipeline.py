#!/usr/bin/env python3
"""Run the full pipeline for ONE judgment, and stop after any stage. For many judgments use run_pipeline_batch.py.

  1. extract    pipeline/graph_extraction/run_case.py makes the case JSON with the local LLM
  2. validate   validator.py checks that JSON
  3. database   embedding_pipeline.py makes the embeddings and ingestion.py writes the case to Neo4j

Change CASE, START_AT and STOP_AFTER below, or give them on the command line:

  python run_pipeline.py                                    the judgment in CASE, up to STOP_AFTER
  python run_pipeline.py --stop-after database              all stages
  python run_pipeline.py --start-at validate --stop-after validate    check the JSON that is already extracted
  python run_pipeline.py --case SLLR-1978-V1-013            another judgment, as a case ID or a file path
  python run_pipeline.py --status                           show the last stage of each case

The last finished stage of each case is saved in pipeline_progress.csv. Extraction continues from its saved chunks.

LLM cases go to their own database, never to the one with the Claude Code cases, because both use the same IDs. Its
settings are the NEO4J_LLM_ lines in .env (see .env.example). Without them, only extract and validate can run.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
# VS Code's Run button may use another .venv. Run again with the one that has PyTorch and Neo4j.
VENV = BASE_DIR / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
if __name__ == "__main__" and VENV_PYTHON.is_file() and Path(sys.prefix).resolve() != VENV:
    print(f"Switching to {VENV_PYTHON}", flush=True)
    raise SystemExit(subprocess.call([str(VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]]))

for folder in (BASE_DIR, BASE_DIR.parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import embedding_pipeline  # noqa: E402
import ingestion  # noqa: E402
import run_all_cases as importer  # noqa: E402
from pipeline.graph_extraction import run_case as extraction  # noqa: E402
from pipeline.graph_extraction.case_pipeline import sized_version  # noqa: E402
from pipeline.graph_extraction.common import FR_DIR, merged_graph_path, read_json  # noqa: E402

# The judgment to run. The path starts at the folder of this script.
CASE = "../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt"
START_AT = "extract"  # "extract" or "validate". "validate" uses the JSON that is already extracted.
STOP_AFTER = "extract"  # "extract", "validate" or "database". "database" needs the NEO4J_LLM_ settings in .env.
DATABASE_SETTINGS = "NEO4J_LLM"  # Another name, such as "NEO4J_GEMINI", reads another group of settings from .env.

STAGES = ("extract", "validate", "database")
TEXT_DIR = FR_DIR / "text_clean"
PROGRESS_PATH = BASE_DIR / "pipeline_progress.csv"
COLUMNS = ["case_id", "stage", "status", "entities", "facts", "relationships", "citations",
           "imported_database", "imported_hash", "finished_at", "message"]
# The extraction needs its own Python, which has other packages.
EXTRACT_SCRIPT = Path(extraction.__file__).resolve()
EXTRACT_PYTHON = extraction.VENV_PYTHON


def find_case(value: str) -> str:
    """Return the case ID for a judgment file or a case ID. A path can start at this script or at the current folder."""
    if not value.lower().endswith(".txt"):
        path = TEXT_DIR / f"{value}.txt"
    else:
        path = next((folder / value for folder in (BASE_DIR, Path.cwd()) if (folder / value).is_file()), BASE_DIR / value)
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"There is no judgment at {path}")
    if path.parent != TEXT_DIR.resolve():
        raise ValueError(f"The judgment must be in {TEXT_DIR.resolve()}, because the dataset list has only those files")
    return path.stem


def result_path(case_id: str) -> Path:
    """Return the case JSON that run_case.py writes for its current version and chunk size."""
    version, _ = sized_version(extraction.RUN_VERSION, extraction.CHUNK_TOKENS)
    return merged_graph_path(extraction.CASE_OUTPUT_ROOT / "runs" / version / case_id, case_id)


def extract(case_id: str, judgment_date: str | None = None) -> None:
    command = [str(EXTRACT_PYTHON), str(EXTRACT_SCRIPT), "--case", str(TEXT_DIR / f"{case_id}.txt")]
    if judgment_date:
        command += ["--judgment-date", judgment_date]
    if extraction.STOP_AFTER != "merge":
        raise importer.StepError("extract", 'Set STOP_AFTER = "merge" in run_case.py. It stops before the case JSON is made.')
    code = subprocess.call(command)
    if code == 130:
        raise KeyboardInterrupt
    if code:
        raise importer.StepError("extract", f"run_case.py stopped with code {code}. Its message is above.")


def finished_result(case_id: str) -> Path:
    """Return the case JSON, but not one that is left from an unfinished run."""
    path = result_path(case_id)
    report = path.parents[1] / "reports" / "pipeline_report.json"
    if not path.is_file() or not report.is_file():
        raise importer.StepError("validate", f"There is no extracted JSON at {path}. Start at extract.")
    if read_json(report).get("status") != "complete":
        raise importer.StepError("validate", "The last extraction of this case did not finish. Start at extract.")
    return path


def use_llm_database(env_file: Path) -> None:
    """Point this run at the database for LLM cases, and refuse the main one.

    With only a database name, the address and login are those of the main server."""
    ingestion.load_env_file(env_file)
    main_db = {key: os.getenv(f"NEO4J_{key}", "").strip() for key in ("URI", "USERNAME", "PASSWORD", "DATABASE")}
    own = {key: os.getenv(f"{DATABASE_SETTINGS}_{key}", "").strip() for key in main_db}
    if not own["URI"] and not own["DATABASE"]:
        raise importer.RunStopped(
            f"There is no database for LLM cases yet. Add {DATABASE_SETTINGS}_DATABASE, or {DATABASE_SETTINGS}_URI for another "
            f"server, to {env_file}. Until then use --stop-after extract or validate.")
    if own["URI"] and not (own["USERNAME"] and own["PASSWORD"]):
        raise importer.RunStopped(f"{DATABASE_SETTINGS}_URI also needs {DATABASE_SETTINGS}_USERNAME and {DATABASE_SETTINGS}_PASSWORD.")
    chosen = {key: own[key] or main_db[key] for key in ("URI", "USERNAME", "PASSWORD")}
    chosen["DATABASE"] = own["DATABASE"] or "neo4j"  # The usual name on another server.

    def place(settings: dict[str, str]) -> tuple[str, str]:
        address = settings["URI"].split("://")[-1].rstrip("/").casefold()
        return address, (settings["DATABASE"] or "neo4j").casefold()

    if place(chosen) == place(main_db):
        raise importer.RunStopped(f"The {DATABASE_SETTINGS}_ settings point to the main database, which has the Claude Code cases. "
                                  "Use another database.")
    os.environ.update({f"NEO4J_{key}": value for key, value in chosen.items()})


def in_database(case_id: str) -> bool:
    """True when Neo4j has this case itself, not only a citation of it. connect() has loaded the settings."""
    from neo4j import GraphDatabase

    uri, username, password, database = ingestion.check_environment()
    with GraphDatabase.driver(uri, auth=(username, password)) as driver, driver.session(database=database) as session:
        record = session.run("MATCH (c:Case {case_id: $case_id}) RETURN c.ingestion_status AS status", case_id=case_id).single()
    return bool(record) and record["status"] != "PLACEHOLDER"


def check_database(case_id: str, row: dict[str, Any], database: str, digest: str | None = None) -> bool:
    """Return True when exactly this result is already imported. Refuse to mix two results of one case."""
    if not in_database(case_id):
        return False
    ours = row.get("imported_database") == database
    if ours and digest in (None, row.get("imported_hash")):
        return digest is not None
    origin = "an older result of this pipeline" if ours else "another extraction"
    raise importer.StepError("database", f"Neo4j already has this case from {origin}. The facts would mix, so nothing was written. "
                             "Use --stop-after validate, or another database.")


def run_one(case_id: str, row: dict[str, Any], options: argparse.Namespace, settings: dict[str, Any], database: str) -> None:
    """Run the chosen stages and record each finished one in row."""
    if database:
        check_database(case_id, row, database)  # Before the extraction, which can take many minutes.
    if options.start_at == "extract":
        print(f"\n{case_id}: extract", flush=True)
        extract(case_id, options.judgment_date)
        row["stage"] = "extract"
    if options.stop_after == "extract":
        return

    print(f"\n{case_id}: validate", flush=True)
    path = finished_result(case_id)
    case = importer.validate(path, settings)
    row.update(stage="validate", entities=len(case["entities"]), facts=len(case["facts"]),
               relationships=len(case["fact_relationships"]), citations=len(case["citations"]))
    print(f"Valid: {path}", flush=True)
    if options.stop_after == "validate":
        return

    print(f"\n{case_id}: database", flush=True)
    digest = importer.file_hash(path)
    if check_database(case_id, row, database, digest):
        print("This result is already in Neo4j.", flush=True)
    else:
        importer.embed(case, importer.prepare_model(options.model), options.batch_size)
        importer.ingest(case, settings["vocabulary"], options.env_file)
    row.update(stage="database", imported_database=database, imported_hash=digest)


def run(case_ids: list[str], options: argparse.Namespace, progress_path: Path, *, most_failures: int | None = None) -> int:
    """Run the cases one after another. most_failures stops the run after that many failures in a row."""
    rows = importer.read_progress(progress_path)
    settings = importer.load_settings()
    database = ""
    if options.stop_after == "database":
        use_llm_database(options.env_file)
        database = importer.connect(options.env_file)
        importer.quiet_model_messages()
    importer.write_progress(progress_path, rows, COLUMNS)  # Fail now, not after an extraction, if the CSV is open in Excel.

    failed = in_a_row = 0
    for number, case_id in enumerate(case_ids, 1):
        if len(case_ids) > 1:
            print(f"\n=== Case {number}/{len(case_ids)}: {case_id}", flush=True)
        row = {**rows.get(case_id, {}), "case_id": case_id, "status": "success", "message": ""}
        stop: BaseException | None = None
        try:
            run_one(case_id, row, options, settings, database)
            in_a_row = 0
        except importer.StepError as exc:
            failed += 1
            in_a_row += 1
            row.update(status="failed", message=f"{exc.step}: {' '.join(str(exc).split())}"[:500])
        except (importer.RunStopped, KeyboardInterrupt) as exc:
            row.update(status="stopped", message=" ".join(str(exc).split())[:500] or "Stopped by the user")
            stop = exc
        row["finished_at"] = datetime.now().isoformat(timespec="seconds")
        rows[case_id] = row
        importer.write_progress(progress_path, rows, COLUMNS)
        print(f"\n{case_id}: {row['status']} | last finished stage: {row.get('stage') or 'none'}"
              + (f" | {row['message']}" if row["message"] else ""), flush=True)
        if stop:
            raise stop
        if in_a_row == most_failures:
            raise importer.RunStopped(f"{in_a_row} cases failed one after another. Read the messages above, then run it again.")
    print(f"\n{len(case_ids) - failed} of {len(case_ids)} finished. Progress: {progress_path}")
    return int(bool(failed))


def show_status(progress_path: Path) -> int:
    rows = importer.read_progress(progress_path)
    for case_id, row in rows.items():
        print(f"{case_id}: {row['status']}, last finished stage {row['stage'] or 'none'}, {row['finished_at']} {row['message']}")
    if not rows:
        print("No case has been run yet.")
    return 0


def add_options(parser: argparse.ArgumentParser, stop_after: str) -> None:
    """Add the options that both pipeline scripts have."""
    parser.add_argument("--stop-after", choices=STAGES, default=stop_after)
    parser.add_argument("--status", action="store_true", help="Show the progress of every case and stop")
    parser.add_argument("--env-file", type=Path, default=BASE_DIR / ".env", help="Neo4j settings (default: .env)")
    parser.add_argument("--model", default=embedding_pipeline.DEFAULT_MODEL, help="Hugging Face embedding model")
    parser.add_argument("--batch-size", type=int, default=8, help="Texts embedded at a time")


def guarded(work) -> int:
    """Turn the problems that stop a whole run into a short message."""
    try:
        return work()
    except (importer.RunStopped, OSError, ValueError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nStopped. Run it again to continue.", file=sys.stderr)
        return 130


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case", default=CASE, help="The judgment to run: a case ID, or the path of its .txt file")
    parser.add_argument("--start-at", choices=STAGES[:2], default=START_AT)
    parser.add_argument("--judgment-date", metavar="YYYY-MM-DD", help="Checked delivery date of this case")
    add_options(parser, STOP_AFTER)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")
    if args.status:
        return show_status(PROGRESS_PATH)
    if STAGES.index(args.start_at) > STAGES.index(args.stop_after):
        parser.error("--start-at must not come after --stop-after")
    try:
        case_id = find_case(args.case)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Case: {case_id} | Stages: {args.start_at} to {args.stop_after}")
    return guarded(lambda: run([case_id], args, PROGRESS_PATH))


if __name__ == "__main__":
    raise SystemExit(main())
