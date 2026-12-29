"""Check and save full-case graphs written in a Claude Code chat, without API calls.

  save_extraction.py --next 5          list the next cases that are not done
  save_extraction.py SLLR-1978-V1-006  check that case's answer, save the graph and mark it in the CSV

Answers are text files in graph_extraction/manual/answers/. Each line is one record, with fields split by " | ":

  META | court | YYYY-MM-DD | case number
  E1 | name | ENTITY_TYPE | description
  F1 | FACT_TYPE | SOURCE_TYPE | LEGAL_STATUS | PREDICATE | description | exact quote | E1=role; E2=role
  R | F1 > F2 | RELATIONSHIP_TYPE | LABEL | description | exact quote
  C | cited case | TREATMENT | exact quote

A case that is not in the main dataset has its text in manual/texts/ and its row in manual/extra_cases.csv.
"""

import argparse
import csv
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from . import run_full_case as full
from .common import OUTPUT_ROOT, load_case, read_json, read_manifest, write_json
from .run_full_batch import CASE_DIR, PROGRESS_PATH, read_progress, save_progress

PROMPT = "prompt_1"
MODEL = "claude-opus-5-6-claude-code"  # Not an API result, so it has its own name.
ANSWER_DIR = OUTPUT_ROOT / "manual" / "answers"
EXTRA_DIR = OUTPUT_ROOT / "manual" / "texts"
EXTRA_MANIFEST = OUTPUT_ROOT / "manual" / "extra_cases.csv"
FIELDS = {"META": 4, "E": 4, "F": 8, "R": 6, "C": 4}


def read_answer(path: Path) -> dict:
    """Turn the text file into the reply format that run_full_case.py uses."""
    reply = {"case_metadata": None, "entities": [], "facts": [], "fact_relationships": [], "citations": []}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        cells = [cell.strip() for cell in line.split(" | ")]
        kind = "META" if cells[0] == "META" else cells[0][0]
        if FIELDS.get(kind) != len(cells) or not all(cells):
            raise ValueError(f"Line {number} needs {FIELDS.get(kind, 'known')} filled fields: {line[:80]}")
        if kind == "META":
            court, date, docket = (None if cell == "null" else cell for cell in cells[1:])
            reply["case_metadata"] = {"court": court, "judgment_date": date, "case_number": docket}
        elif kind == "E":
            reply["entities"].append({"entity_id": cells[0], "name": cells[1], "raw_entity_type": cells[2],
                                      "canonical_entity_type": cells[2], "description": cells[3]})
        elif kind == "F":
            participants = [part.strip().split("=", 1) for part in cells[7].split(";")]
            reply["facts"].append({
                "fact_id": cells[0], "fact_type": cells[1], "source_type": cells[2], "legal_status": cells[3],
                "predicate": {"raw_predicate": cells[4], "description": cells[4].replace("_", " ").capitalize()},
                "description": cells[5], "evidence_text": cells[6],
                "participants": [{"entity_id": e, "raw_role": role, "role_description": role} for e, role in participants],
            })
        elif kind == "R":
            source, target = cells[1].split(" > ")
            reply["fact_relationships"].append({
                "source_fact_id": source, "target_fact_id": target, "relationship_type": cells[2],
                "raw_relationship": cells[3], "description": cells[4], "evidence_text": cells[5]})
        else:
            reply["citations"].append({"cited_case_title": cells[1], "citation_treatment": cells[2],
                                       "evidence_text": cells[3]})
    if reply["case_metadata"] is None:
        raise ValueError("The META line is missing.")
    return reply


def find_case(case_id: str):
    """Load a case from the main dataset or, if it is not there, from the extra cases."""
    path = CASE_DIR / f"{case_id}.txt"
    if path.is_file() or not EXTRA_MANIFEST.is_file():
        return load_case(path, read_manifest())
    with EXTRA_MANIFEST.open(encoding="utf-8-sig", newline="") as file:
        return load_case(EXTRA_DIR / f"{case_id}.txt", list(csv.DictReader(file)))


def find_problems(reply: dict, report: dict) -> list[str]:
    """Reject anything a careful reader would have to correct by hand."""
    labels = read_json(full.VOCABULARY_PATH)
    problems = [f"quote not in the judgment, {m['record']}: {m['evidence_text'][:90]}" for m in report["quotes_not_found"]]
    problems += report["dropped_references"]
    for rows, field, allowed in (
        ("entities", "canonical_entity_type", "entity_types"), ("facts", "fact_type", "fact_types"),
        ("facts", "source_type", "source_types"), ("facts", "legal_status", "legal_statuses"),
        ("fact_relationships", "relationship_type", "fact_relationship_types"),
        ("citations", "citation_treatment", "citation_treatments"),
    ):
        problems += [f"{field} {row[field]!r} is not in the vocabulary" for row in reply[rows]
                     if row[field] not in labels[allowed]]
    for rows, field in (("entities", "name"), ("facts", "description"), ("citations", "cited_case_title")):
        counts = Counter(re.sub(r"\W+", "", row[field]).casefold() for row in reply[rows])
        problems += [f"repeated {field}: {row[field][:80]}" for row in reply[rows]
                     if counts[re.sub(r"\W+", "", row[field]).casefold()] > 1]
    pairs = Counter((r["source_fact_id"], r["target_fact_id"]) for r in reply["fact_relationships"])
    problems += [f"repeated relationship {a} > {b}" for (a, b), count in pairs.items() if count > 1]
    return problems


def find_notes(reply: dict) -> list[str]:
    """List loose records. They can be correct, so they do not stop the save."""
    linked = {r[end] for r in reply["fact_relationships"] for end in ("source_fact_id", "target_fact_id")}
    used = {p["entity_id"] for f in reply["facts"] for p in f["participants"]}
    return ([f"{f['fact_id']} has no relationship" for f in reply["facts"] if f["fact_id"] not in linked]
            + [f"{e['entity_id']} ({e['name']}) is in no fact" for e in reply["entities"] if e["entity_id"] not in used])


def save_case(case_id: str, judgment_date: str | None = None) -> bool:
    status, message = "failed", ""
    try:
        case = find_case(case_id)
        reply = full.check_ids(read_answer(ANSWER_DIR / f"{case_id}.txt"))
        graph, report = full.build_graph(case, reply, judgment_date)
        if graph["case_metadata"]["judgment_date"] != reply["case_metadata"]["judgment_date"]:
            raise ValueError(f"The judgment text gives the date {graph['case_metadata']['judgment_date']}, "
                             f"the answer gives {reply['case_metadata']['judgment_date']}")
        problems = find_problems(reply, report)
        if problems:
            raise ValueError(f"{len(problems)} problem(s):\n    " + "\n    ".join(problems))
        report.update(full.validate(graph))
        report["notes"] = find_notes(reply)
        report["method"] = f"Written in a Claude Code chat from the whole judgment, following {PROMPT}. Not an API call."
        folder = OUTPUT_ROOT / "full_cases" / PROMPT / case_id / "claude"
        folder.mkdir(parents=True, exist_ok=True)
        write_json(folder / f"{MODEL}.json", graph)
        write_json(folder / f"{MODEL}.report.json", report)
        message = " ".join(f"{key}{len(graph[name])}" for key, name in full.COLLECTIONS.items())
        full.save_prompt_scores(full.SCORES_PATH, PROMPT, case_id, {MODEL: message})
        status = "success"
        for note in report["validation_warnings"] + report["notes"] + report["citations_to_check"]:
            print(f"  Note: {note}")
    except (OSError, ValueError) as exc:
        message = str(exc)
    progress = read_progress(PROGRESS_PATH)
    progress[PROMPT, case_id, MODEL] = {
        "prompt": PROMPT, "case_id": case_id, "model": MODEL, "status": status,
        "message": " ".join(message.split())[:300], "updated": datetime.now().isoformat(timespec="seconds"),
    }
    save_progress(PROGRESS_PATH, progress)
    print(f"{case_id}: {status} {message}")
    return status == "success"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cases", nargs="*", help="Case IDs that have an answer file")
    parser.add_argument("--next", type=int, metavar="N", help="List the next N cases that are not done")
    parser.add_argument("--judgment-date", metavar="YYYY-MM-DD",
                        help="Checked date for one case, when its file also has pages of another case")
    args = parser.parse_args()
    if args.judgment_date and len(args.cases) != 1:
        parser.error("--judgment-date needs exactly one case")
    if args.next:
        progress = read_progress(PROGRESS_PATH)
        paths = sorted(CASE_DIR.glob("*.txt"))
        left = [p for p in paths if progress.get((PROMPT, p.stem, MODEL), {}).get("status") != "success"]
        print(f"Done {len(paths) - len(left)} of {len(paths)}. Next:")
        for path in left[:args.next]:
            print(f"  {path.stem} (about {path.stat().st_size // 4:,} tokens)")
    return int(not all([save_case(case_id, args.judgment_date) for case_id in args.cases]))


if __name__ == "__main__":
    raise SystemExit(main())
