"""Keep knowledge_graph/graph_extraction/extraction_scores.csv up to date."""

from __future__ import annotations

import csv
from io import StringIO
from pathlib import Path

from .common import FYP_DIR, write_bytes

SCORES_PATH = FYP_DIR / "knowledge_graph" / "graph_extraction" / "extraction_scores.csv"
KEYS = ["version", "case_id", "score"]
REFERENCE = "trusted_reference"
COUNT_ROWS = ("entities", "facts", "relationships", "citations", "relationships_supported", "minutes")
# These rows are calculated from the graphs, so a new comparison replaces them.
CALCULATED_ROWS = ("entities_f1", "facts_f1", "relationships_f1", "citations_f1")


def column_for(fieldnames: list[str], rows: list[dict], column: str, family: str) -> str:
    """Find the model's column, name an unused "claude (model name)" column, or add one."""
    if column in fieldnames:
        return column
    placeholder = f"{family} (model name)"
    if placeholder in fieldnames and not any(row.get(placeholder) for row in rows):
        fieldnames[fieldnames.index(placeholder)] = column
        for row in rows:
            row.pop(placeholder, None)
    else:
        fieldnames.insert(fieldnames.index(REFERENCE), column)
    return column


def save_scores(path: Path, version: str, case_id: str, results: list[dict]) -> list[str]:
    """Add results to the sheet. Filled cells are kept, and any difference is returned as a note."""
    raw = path.read_bytes().decode("utf-8-sig") if path.is_file() else ""
    reader = csv.DictReader(StringIO(raw, newline=""))
    rows = list(reader)
    fieldnames = list(reader.fieldnames or [*KEYS, REFERENCE])
    if not {*KEYS, REFERENCE} <= set(fieldnames):
        raise ValueError(f"{path} needs the columns {', '.join([*KEYS, REFERENCE])}.")
    notes = []

    def row_for(score: str) -> dict:
        group = [i for i, row in enumerate(rows) if (row["version"], row["case_id"]) == (version, case_id)]
        for i in group:
            if rows[i]["score"] == score:
                return rows[i]
        row = {"version": version, "case_id": case_id, "score": score}
        rows.insert(group[-1] + 1 if group else len(rows), row)
        return row

    for score in COUNT_ROWS:
        row_for(score)
    for result in results:
        column = column_for(fieldnames, rows, result["column"], result["family"])
        cells = [(score, column, value) for score, value in result["scores"].items()]
        cells += [(score, REFERENCE, value) for score, value in result.get("reference", {}).items()]
        for score, name, value in cells:
            if value is None:
                continue
            row, value = row_for(score), str(value)
            if row.get(name) and row[name] != value and score not in CALCULATED_ROWS:
                notes.append(f"{version} {case_id} {score}, {name}: kept {row[name]}, this run gave {value}")
            else:
                row[name] = value

    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames, restval="", lineterminator="\r\n" if "\r\n" in raw else "\n")
    writer.writeheader()
    writer.writerows(rows)
    if output.getvalue() != raw:
        write_bytes(path, output.getvalue().encode("utf-8"))
    return notes
