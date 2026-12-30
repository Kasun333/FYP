"""Extract one whole judgment with a single prompt, using every API model that has a key in .env.

This is the comparison method for the chunk pipeline in run_all_models.py. It does not use local models.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import threading
from bisect import bisect_right
from dataclasses import replace
from io import StringIO
from pathlib import Path
from time import perf_counter

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .common import (
    FYP_DIR, OUTPUT_ROOT, Case, case_workspace, digest, fingerprint, load_case, read_json, read_manifest,
    write_bytes, write_json,
)
from .citation_ids import add_ids
from .export_case import find_judgment_date
from .extract import PassageRecoveryNeeded, cached_stage
from .model_api.api_clients import PatientConnection
from .model_api.run_case import ENV_PATH
from .run_all_models import Model, find_api_models, labelled_output, run_together
from .run_case import CASE_PATH, OLLAMA
from .schema import NULLABLE_TEXT, TEXT, array, choice, obj

PROMPT_DIR = Path(__file__).with_name("prompts") / "full_case"
SCORES_PATH = FYP_DIR / "knowledge_graph" / "graph_extraction" / "full_case_scores.csv"
VOCABULARY_PATH = FYP_DIR / "knowledge_graph" / "Vocabulary_V1.json"
PROMPT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}")
# The reply holds the whole graph. Gemini allows about 64K tokens, including the reasoning allowance.
SETTINGS = replace(OLLAMA, context_tokens=1_000_000, output_tokens=48_000, retries=1, timeout_seconds=1800)
COLLECTIONS = {"E": "entities", "F": "facts", "R": "fact_relationships", "C": "citations"}
PAGE_LINE = re.compile(r"^\[page (\d+)[^\]\n]*\][ \t\r]*$", re.MULTILINE)


def case_schema() -> dict:
    """Build the samplecase.json layout with the labels in Vocabulary_V1.json."""
    labels = {name: choice(*values) for name, values in read_json(VOCABULARY_PATH).items()}
    return obj(
        case_metadata=obj(court=NULLABLE_TEXT, judgment_date=NULLABLE_TEXT, case_number=NULLABLE_TEXT),
        entities=array(obj(entity_id=TEXT, name=TEXT, raw_entity_type=TEXT,
                           canonical_entity_type=labels["entity_types"], description=TEXT)),
        facts=array(obj(
            fact_id=TEXT, fact_type=labels["fact_types"], description=TEXT, source_type=labels["source_types"],
            evidence_text=TEXT, predicate=obj(raw_predicate=TEXT, description=TEXT),
            legal_status=labels["legal_statuses"],
            participants=array(obj(entity_id=TEXT, raw_role=TEXT, role_description=TEXT)),
        ), minimum=1),
        fact_relationships=array(obj(
            source_fact_id=TEXT, target_fact_id=TEXT, raw_relationship=TEXT,
            relationship_type=labels["fact_relationship_types"], description=TEXT, evidence_text=TEXT,
        )),
        citations=array(obj(cited_case_title=TEXT, citation_treatment=labels["citation_treatments"], evidence_text=TEXT)),
    )


def check_ids(result: dict) -> dict:
    for collection, field in (("entities", "entity_id"), ("facts", "fact_id")):
        ids = [row[field] for row in result[collection]]
        if len(ids) != len(set(ids)):
            raise ValueError(f"Every {field} must be unique.")
    return result


def plain(text: str) -> str:
    """Ignore spacing, case and quotation mark style when looking for a quote."""
    return re.sub(r"\s+", "", text).translate(str.maketrans("“”‘’–—", "\"\"''--")).casefold()


class QuoteFinder:
    """Check that a quotation is in the judgment and find its page."""

    def __init__(self, text: str):
        self.text, self.starts, self.pages = "", [], []
        page, position = None, 0
        for marker in [*PAGE_LINE.finditer(text), None]:
            self.starts.append(len(self.text))
            self.pages.append(page)
            self.text += plain(text[position:marker.start() if marker else len(text)])
            if marker:
                page, position = int(marker[1]), marker.end()

    def find(self, quote: str) -> tuple[bool, int | None]:
        offset = self.text.find(plain(quote))
        return (False, None) if offset < 0 else (True, self.pages[bisect_right(self.starts, offset) - 1])


def build_graph(case: Case, reply: dict, judgment_date: str | None) -> tuple[dict, dict]:
    """Number the records, add page numbers and list anything that needs a manual check."""
    quotes = QuoteFinder(case.text)
    missing, dropped = [], []
    entity_ids = {row["entity_id"]: f"{case.case_id}_E{i}" for i, row in enumerate(reply["entities"], 1)}
    fact_ids = {row["fact_id"]: f"{case.case_id}_F{i}" for i, row in enumerate(reply["facts"], 1)}

    def page_of(label: str, quote: str) -> int | None:
        found, page = quotes.find(quote)
        if not found:
            missing.append({"record": label, "evidence_text": quote})
        return page

    facts = []
    for row in reply["facts"]:
        identifier = fact_ids[row["fact_id"]]
        participants = []
        for person in row["participants"]:
            if person["entity_id"] in entity_ids:
                participants.append({**person, "entity_id": entity_ids[person["entity_id"]]})
            else:
                dropped.append(f"{identifier}: participant with unknown entity {person['entity_id']}")
        facts.append({
            "fact_id": identifier, "fact_type": row["fact_type"], "description": row["description"],
            "source_type": row["source_type"],
            "source": {"paragraph_number": None, "page_number": page_of(identifier, row["evidence_text"]),
                       "evidence_text": row["evidence_text"]},
            "predicate": row["predicate"], "legal_status": row["legal_status"], "participants": participants,
        })
    links = []
    for index, row in enumerate(reply["fact_relationships"], 1):
        ends = row["source_fact_id"], row["target_fact_id"]
        if ends[0] == ends[1] or not set(ends) <= fact_ids.keys():
            dropped.append(f"relationship {index}: invalid facts {ends[0]} -> {ends[1]}")
            continue
        page_of(f"relationship {index}", row["evidence_text"])
        links.append({**row, "source_fact_id": fact_ids[ends[0]], "target_fact_id": fact_ids[ends[1]]})
    for index, row in enumerate(reply["citations"], 1):
        page_of(f"citation {index}", row["evidence_text"])

    citations, citations_to_check = add_ids(case.case_id, reply["citations"])
    metadata = reply["case_metadata"]
    printed = find_judgment_date(case.text)
    graph = {
        "case_id": case.case_id, "case_title": case.title,
        "case_metadata": {
            "court": case.metadata.get("court") or metadata["court"],
            "judgment_date": judgment_date or printed or metadata["judgment_date"],
            "case_number": case.metadata.get("case_number") or metadata["case_number"],
        },
        "entities": [{**row, "entity_id": entity_ids[row["entity_id"]]} for row in reply["entities"]],
        "facts": facts, "fact_relationships": links,
        "citations": citations,
    }
    checked = len(facts) + len(reply["citations"]) + len(links)
    return graph, {
        "judgment_date_from": "command" if judgment_date else "judgment text" if printed else "model",
        "quotes_checked": checked, "quotes_not_found": missing, "dropped_references": dropped,
        "citations_to_check": citations_to_check,
    }


def validate(graph: dict) -> dict:
    from knowledge_graph import validator

    folder = validator.DEFAULT_DIR
    report = validator.validate_case(graph, *(
        validator.read_json(folder / name) for name in ("schema_V1.json", "samplecase.json", "Vocabulary_V1.json")
    ))
    # A quote that is not in the judgment has no page. Keep the paid answer and report it as not ready for Neo4j.
    unlocated = {f"$.facts[{i}].source.page_number: expected int, found NoneType"
                 for i, fact in enumerate(graph["facts"]) if fact["source"]["page_number"] is None}
    errors = [error for error in report.errors if error not in unlocated]
    if errors:
        hint = (" Run again with --judgment-date YYYY-MM-DD." if any("judgment_date" in e for e in errors) else "")
        raise ValueError(f"The graph failed Neo4j validation: {'; '.join(errors[:3])}.{hint} The saved answer is reused.")
    return {"neo4j_ready": report.valid, "validation_warnings": report.warnings}


def extract_full_case(model: Model, case: Case, prompt_path: Path, stop: threading.Event,
                      judgment_date: str | None) -> dict:
    started = perf_counter()
    prompt, schema = prompt_path.read_text(encoding="utf-8"), case_schema()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", model.column).strip("-")
    with case_workspace(OUTPUT_ROOT, case.case_id, version=f"full-{prompt_path.stem}-{slug}") as case_dir:
        client = model.client_factory(replace(SETTINGS, model=model.name), case_dir)
        client.connection = PatientConnection(client.connection, client.service_name, stop)
        run = {
            "prompt": prompt_path.name, "prompt_sha256": digest(prompt.encode("utf-8")),
            "schema_sha256": fingerprint(schema), "source_sha256": case.source_sha256,
            "model": model.name, "model_digest": client.model_digest, "output_tokens": SETTINGS.output_tokens,
        }
        run_path = case_dir / "reports" / "extraction_run.json"
        answered = (case_dir / "extracted" / "stages" / "full_case.json").exists()
        if answered and read_json(run_path) != run:
            raise ValueError(f"{prompt_path.name}, the case text or the model setup changed after this result was saved. "
                             "Save the new prompt as a new file, such as prompt_2.txt.")
        write_json(run_path, run)
        try:
            response = cached_stage(
                client, "full_case", prompt,
                {"case_id": case.case_id, "case_title": case.title, "judgment": case.text},
                schema, check_ids, allow_passage_recovery=True,
            )
        except PassageRecoveryNeeded as exc:
            # Sending the same request again would cost the same and stop at the same place.
            raise RuntimeError(f"The answer was longer than the model's output limit, so this case needs chunks ({exc})") from exc
        graph, report = build_graph(case, response["result"], judgment_date)
        report.update(validate(graph))
        report["requests"] = client.requests_sent
        report_path = case_dir / "reports" / "full_case_report.json"
        # A reused answer keeps the time of the run that produced it.
        previous = read_json(report_path) if report_path.exists() and not client.requests_sent else {}
        report["seconds"] = previous.get("seconds", round(perf_counter() - started, 1))
        write_json(report_path, report)
        saved = model.result_path(OUTPUT_ROOT / "full_cases" / prompt_path.stem / case.case_id)
        saved.parent.mkdir(parents=True, exist_ok=True)
        write_json(saved, graph)
    return {"counts": {key: len(graph[name]) for key, name in COLLECTIONS.items()}, "saved": saved, "report": report}


def save_prompt_scores(path: Path, prompt: str, case_id: str, cells: dict[str, str]) -> None:
    """Keep one row per prompt and case, with a column per model and an empty one for the expert."""
    raw = path.read_bytes().decode("utf-8-sig") if path.is_file() else ""
    reader = csv.DictReader(StringIO(raw, newline=""))
    rows, columns = list(reader), list(reader.fieldnames or ["prompt", "case_id", "expert"])
    if not {"prompt", "case_id", "expert"} <= set(columns):
        raise ValueError(f"{path} needs the columns prompt, case_id and expert.")
    for name in cells:
        if name not in columns:
            columns.insert(columns.index("expert"), name)
    row = next((r for r in rows if (r["prompt"], r["case_id"]) == (prompt, case_id)), None)
    if row is None:
        row = {"prompt": prompt, "case_id": case_id}
        rows.append(row)
    row.update(cells)
    output = StringIO(newline="")
    writer = csv.DictWriter(output, columns, restval="", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    write_bytes(path, output.getvalue().encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, default=CASE_PATH, help="Cleaned judgment. Defaults to CASE_PATH in run_case.py")
    parser.add_argument("--prompt", default="prompt_1", help="Name of a file in prompts/full_case/, without .txt")
    parser.add_argument("--judgment-date", metavar="YYYY-MM-DD", help="Verified delivery date")
    parser.add_argument("--dry-run", action="store_true", help="List the models that would run, then stop")
    args = parser.parse_args(argv)
    outcomes: dict[str, str] = {}
    cells: dict[str, str] = {}
    sheet_error = ""
    try:
        prompt_path = PROMPT_DIR / f"{args.prompt}.txt"
        if not PROMPT_NAME.fullmatch(args.prompt) or not prompt_path.is_file():
            raise ValueError(f"No prompt named {args.prompt!r} in {PROMPT_DIR}")
        models, skipped = find_api_models(ENV_PATH)
        case = load_case(args.case, read_manifest())
        print(f"Case: {case.case_id} (about {len(case.text) // 4:,} tokens) | Prompt: {args.prompt}")
        print(f"API models, together: {', '.join(m.name for m in models) or 'none'}")
        for reason in skipped:
            print(f"  Skipped {reason}")
        if args.dry_run:
            return 0
        if not models:
            raise ValueError(f"No API models to run. Add a key to {ENV_PATH}.")
        if len({m.column for m in models}) != len(models):
            raise ValueError("Two models share a CSV column. Give each one its own name.")
        stop = threading.Event()

        def record(model: Model, work) -> None:
            nonlocal sheet_error
            try:
                result = work()
            except Exception as exc:  # Any problem with one model must leave the others running.
                outcomes[model.name] = f"FAILED: {exc or type(exc).__name__}"
                return
            cells[model.column] = " ".join(f"{key}{count}" for key, count in result["counts"].items())
            report = result["report"]
            found = report["quotes_checked"] - len(report["quotes_not_found"])
            outcomes[model.name] = (f"{cells[model.column]} | {found}/{report['quotes_checked']} quotes found in the "
                                    f"judgment{'' if report['neo4j_ready'] else ', NOT READY FOR NEO4J'} | {result['saved']}")
            try:
                save_prompt_scores(SCORES_PATH, args.prompt, case.case_id, cells)
                sheet_error = ""
            except OSError as exc:
                sheet_error = (f"The CSV was not updated: {exc}. Close it in Excel and run this command again. "
                               "Saved answers are reused.")

        with labelled_output() as output:
            run_together(models, lambda model: extract_full_case(model, case, prompt_path, stop, args.judgment_date),
                         record, stop, output)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Extraction stopped: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Extraction interrupted. Finished answers are saved.", file=sys.stderr)
        return 130
    print(f"\nFull-case results for {case.case_id}, {args.prompt}")
    for name, outcome in outcomes.items():
        print(f"  {name}: {outcome}")
    print(sheet_error or f"Scores: {SCORES_PATH}")
    return int(bool(sheet_error) or any(outcome.startswith("FAILED") for outcome in outcomes.values()))


if __name__ == "__main__":
    raise SystemExit(main())
