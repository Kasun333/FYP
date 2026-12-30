#!/usr/bin/env python3
"""Send every case in extracted_cases to Neo4j, one case at a time.

For each <CASE_ID>.json:
  1. validator.py            check the JSON
  2. embedding_pipeline.py   make the embeddings
  3. ingestion.py            write the case to Neo4j
Then the case is marked in extracted_cases/import_progress.csv and the next case starts.

Run it again at any time: finished cases are skipped. Failed, new and changed cases are done again.
The CSV remembers which database a case went to, so another database in .env starts from the beginning.

  python run_all_cases.py --check          validate all files only, no database and no CSV
  python run_all_cases.py --limit 1        import the next case only
  python run_all_cases.py                  import all remaining cases
  python run_all_cases.py --case SLLR-1978-V1-006
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import embedding_pipeline
import ingestion
import validator

BASE_DIR = Path(__file__).resolve().parent
CASES_DIR = BASE_DIR / "extracted_cases"
PROGRESS_NAME = "import_progress.csv"
# New PyTorch versions refuse the old model file of Legal-BERT. This is the same model in the safe
# safetensors format, made by Hugging Face's conversion bot (pull request 1 of the model).
SAFE_REVISIONS = {embedding_pipeline.DEFAULT_MODEL: "418b58a010be042386a2ad50f350a9881ef3c578"}
COLUMNS = ["case_id", "status", "failed_step", "entities", "facts", "relationships", "citations",
           "database", "file_hash", "finished_at", "message"]


class StepError(Exception):
    """A problem with one case. The run goes on with the next case."""

    def __init__(self, step: str, message: str) -> None:
        super().__init__(message)
        self.step = step


class RunStopped(Exception):
    """A problem that would make every other case fail too, such as no database or no model."""


def read_progress(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return {row["case_id"]: row for row in csv.DictReader(stream)}


def write_progress(path: Path, rows: dict[str, dict[str, Any]], columns: list[str] = COLUMNS) -> None:
    """Write a temporary file first, so a crash never leaves half a CSV."""
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows[case_id] for case_id in sorted(rows))
    for attempt in range(5):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            if attempt == 4:
                temporary.unlink(missing_ok=True)
                raise PermissionError(f"Cannot write {path}. Close it in Excel and run again.") from None
            time.sleep(1)


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def is_done(row: dict[str, str] | None, digest: str, database: str) -> bool:
    return bool(row) and row["status"] == "success" and row["file_hash"] == digest and row["database"] == database


def load_settings() -> dict[str, Any]:
    return {name: validator.read_json(BASE_DIR / filename) for name, filename in
            (("template", "schema_V1.json"), ("sample", "samplecase.json"), ("vocabulary", "Vocabulary_V1.json"))}


def validate(path: Path, settings: dict[str, Any]) -> dict[str, Any]:
    try:
        case = embedding_pipeline.load_case(path)
    except (ValueError, OSError) as exc:
        raise StepError("validate", str(exc)) from exc
    report = validator.validate_case(case, settings["template"], settings["sample"], settings["vocabulary"])
    if not report.valid:
        raise StepError("validate", f"{len(report.errors)} error(s): " + "; ".join(report.errors[:3]))
    if case["case_id"] != path.stem:
        raise StepError("validate", f"case_id is {case['case_id']!r}, but the file name is {path.name}")
    return case


def quiet_model_messages() -> None:
    """Hide the loading bars and reports, which would be printed again for every case."""
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    try:
        from transformers.utils import logging
    except ImportError:
        return  # The embedding step explains how to install it.
    logging.set_verbosity_error()
    logging.disable_progress_bar()


def prepare_model(model: str) -> str:
    """Return a local folder with the safe model files, or the name itself for another model."""
    if model not in SAFE_REVISIONS:
        return model
    files = ["config.json", "model.safetensors", "vocab.txt", "tokenizer_config.json", "special_tokens_map.json"]
    try:
        from huggingface_hub import snapshot_download
        options = {"revision": SAFE_REVISIONS[model], "allow_patterns": files}
        try:
            folder = snapshot_download(model, local_files_only=True, **options)
            if all((Path(folder) / name).exists() for name in files):
                return folder
        except FileNotFoundError:
            pass  # Not downloaded yet.
        return snapshot_download(model, **options)
    except Exception as exc:
        raise RunStopped(f"Cannot get the embedding model {model}: {exc}") from exc


def embed(case: dict[str, Any], model: str, batch_size: int) -> None:
    try:
        targets, texts = embedding_pipeline.collect_embedding_targets(case)
        vectors = embedding_pipeline.create_embeddings(texts, model, batch_size, 512)
    except Exception as exc:
        raise StepError("embed", str(exc)) from exc
    if len(vectors) != len(targets):
        raise StepError("embed", "the model returned a different number of embeddings than texts")
    for target, vector in zip(targets, vectors):
        target["object"][target["field"]] = vector


def use_standard_certificates() -> None:
    """Also trust the standard certifi list, because Windows may not know the certificate of Neo4j Aura.

    The certificate is still checked. A list that is already set in SSL_CERT_FILE is kept.
    """
    try:
        import certifi
    except ImportError:
        return
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())


def connect(env_file: Path) -> str:
    """Check the connection before any work, and return a short name for this database.

    The name has a hash of the address, not the address itself, because the CSV can be committed.
    """
    try:
        use_standard_certificates()
        ingestion.load_env_file(env_file)
        uri, username, password, database = ingestion.check_environment()
        from neo4j import GraphDatabase
        with GraphDatabase.driver(uri, auth=(username, password)) as driver:
            driver.verify_connectivity()
    except Exception as exc:
        raise RunStopped(f"Cannot connect to Neo4j: {exc}") from exc
    return f"{database}-{hashlib.sha256(uri.encode()).hexdigest()[:8]}"


def ingest(case: dict[str, Any], vocabulary: dict[str, Any], env_file: Path) -> None:
    arrays = {"facts": case["facts"], "entities": case["entities"]}
    try:
        ingestion.ingest_case(arrays, case, vocabulary, env_file)
    except Exception as exc:
        # These neo4j errors mean the connection is lost or the login is wrong, not that the case is bad.
        if type(exc).__name__ in {"ServiceUnavailable", "SessionExpired", "AuthError", "TokenExpired",
                                  "ConfigurationError"}:
            raise RunStopped(f"Lost the connection to Neo4j: {exc}") from exc
        raise StepError("ingest", str(exc)) from exc


def check_files(paths: list[Path], settings: dict[str, Any]) -> int:
    failed = 0
    for path in paths:
        try:
            embedding_pipeline.collect_embedding_targets(validate(path, settings))
        except (StepError, ValueError) as exc:
            failed += 1
            print(f"{path.stem}: INVALID - {exc}")
    print(f"Checked {len(paths)} cases: {len(paths) - failed} valid, {failed} invalid")
    return 1 if failed else 0


def run(paths: list[Path], progress_path: Path, settings: dict[str, Any], *, env_file: Path, model: str,
        batch_size: int = 8, limit: int | None = None, again: bool = False) -> int:
    rows = read_progress(progress_path)
    database = connect(env_file)
    quiet_model_messages()
    model = prepare_model(model)
    write_progress(progress_path, rows)  # Fail now, not after an import, if the CSV is open in Excel.

    hashes = {path: file_hash(path) for path in paths}
    waiting = [path for path in paths if again or not is_done(rows.get(path.stem), hashes[path], database)]
    selected = waiting[:limit]
    print(f"{len(paths)} cases: {len(paths) - len(waiting)} already done, {len(waiting)} waiting, "
          f"{len(selected)} in this run")

    failed = 0
    for number, path in enumerate(selected, 1):
        case_id = path.stem
        old = rows.get(case_id)
        if old and old["status"] == "success" and old["database"] == database and old["file_hash"] != hashes[path]:
            print(f"{case_id}: changed since the last import. Facts or links that were removed from the file "
                  f"stay in Neo4j.")
        row: dict[str, Any] = {"case_id": case_id, "database": database, "file_hash": hashes[path]}
        stop: RunStopped | None = None
        try:
            case = validate(path, settings)
            row.update(entities=len(case["entities"]), facts=len(case["facts"]),
                       relationships=len(case["fact_relationships"]), citations=len(case["citations"]))
            embed(case, model, batch_size)
            ingest(case, settings["vocabulary"], env_file)
            row["status"] = "success"
        except StepError as exc:
            row.update(status="failed", failed_step=exc.step, message=" ".join(str(exc).split())[:500])
            failed += 1
        except RunStopped as exc:
            row.update(status="failed", failed_step="ingest", message=" ".join(str(exc).split())[:500])
            stop = exc
        row["finished_at"] = datetime.now().isoformat(timespec="seconds")
        rows[case_id] = row
        write_progress(progress_path, rows)
        detail = f" at {row['failed_step']}: {row['message']}" if row["status"] == "failed" else ""
        print(f"[{number}/{len(selected)}] {case_id}: {row['status']}{detail}", flush=True)
        if stop:
            raise stop

    print(f"Finished: {len(selected) - failed} imported, {failed} failed. Progress: {progress_path}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="validate the files only, no database and no CSV")
    parser.add_argument("--case", nargs="+", metavar="CASE_ID", help="only these cases")
    parser.add_argument("--limit", type=int, help="import at most this many cases in this run")
    parser.add_argument("--again", action="store_true", help="also import cases that are already done")
    parser.add_argument("--model", default=embedding_pipeline.DEFAULT_MODEL, help="Hugging Face embedding model")
    parser.add_argument("--batch-size", type=int, default=8, help="texts embedded at a time")
    parser.add_argument("--env-file", type=Path, default=BASE_DIR / ".env", help="Neo4j settings (default: .env)")
    args = parser.parse_args(argv)
    if args.batch_size < 1 or (args.limit is not None and args.limit < 1):
        parser.error("--limit and --batch-size must be 1 or more")
    sys.stdout.reconfigure(errors="replace")

    paths = sorted(CASES_DIR.glob("*.json"))
    if args.case:
        unknown = set(args.case) - {path.stem for path in paths}
        if unknown:
            parser.error(f"not in {CASES_DIR}: {', '.join(sorted(unknown))}")
        paths = [path for path in paths if path.stem in args.case]
    if not paths:
        print(f"No case files in {CASES_DIR}. Run pipeline/graph_extraction/copy_cases.py first.", file=sys.stderr)
        return 2

    try:
        settings = load_settings()
        if args.check:
            return check_files(paths, settings)
        return run(paths, CASES_DIR / PROGRESS_NAME, settings, env_file=args.env_file, model=args.model,
                   batch_size=args.batch_size, limit=args.limit, again=args.again)
    except (RunStopped, OSError, json.JSONDecodeError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nStopped. Run it again to continue from this case.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
