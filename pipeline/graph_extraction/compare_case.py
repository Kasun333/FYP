"""Compare one merged graph with an independently prepared reference graph."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .common import digest, load_case, merged_graph_path, read_json, read_manifest, write_json
from .merge import normalized, title_key
from .run_case import CASE_OUTPUT_ROOT, CASE_PATH, RUN_VERSION
from .schema import EXPORT_ENTITY_TYPES, EXPORT_RELATION_TYPES, FACT_LINKS, LEGAL_STATUSES, NULLABLE_TEXT, TEXT, array, choice, schema_issues
from .validate import validate_references

def fields(**properties):
    """Require the comparison fields while accepting extra extraction metadata."""
    return {"type": "object", "properties": properties, "required": list(properties)}


COMPARISON_SCHEMA = fields(
    case_id=TEXT,
    entities=array(fields(entity_id=TEXT, name=TEXT, aliases=array(TEXT), canonical_entity_type=choice(*EXPORT_ENTITY_TYPES))),
    facts=array(fields(
        fact_id=TEXT, description=TEXT, legal_status=choice(*LEGAL_STATUSES),
        polarity=choice("AFFIRMED", "NEGATED", "UNCERTAIN"), attribution=NULLABLE_TEXT,
        participants=array(fields(entity_id=TEXT, raw_role=TEXT)),
        source=array(fields(evidence_text=TEXT), minimum=1),
    )),
    fact_relationships=array(fields(source_fact_id=TEXT, target_fact_id=TEXT, canonical_relationship=choice(*FACT_LINKS))),
    citations=array(fields(cited_case_title=TEXT, citation_reference=NULLABLE_TEXT, citation_treatment=NULLABLE_TEXT)),
)


def load_graph(path: Path) -> tuple[dict, str]:
    if not path.is_file():
        raise ValueError(f"Missing input file: {path}")
    raw = path.read_bytes()
    try:
        graph = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError) as exc:
        raise ValueError(f"{path}: {exc}") from exc
    issues = schema_issues(graph, COMPARISON_SCHEMA)
    if not issues:
        issues = validate_references(graph)
    if issues:
        raise ValueError(f"{path}: {issues[0]}")
    return graph, digest(raw)


def metrics(matches: int, local: int, reference: int) -> dict:
    return {
        "matched": matches, "local_count": local, "reference_count": reference,
        "precision": matches / local if local else None,
        "recall": matches / reference if reference else None,
        "f1": 2 * matches / (local + reference) if local + reference else None,
    }


def align(local: list, reference: list, equivalent) -> tuple[dict, dict]:
    candidates = [[j for j, right in enumerate(reference) if equivalent(left, right)] for left in local]
    uses = Counter(j for options in candidates for j in options)
    pairs = {i: options[0] for i, options in enumerate(candidates) if len(options) == 1 and uses[options[0]] == 1}
    taken = set(pairs.values())
    return pairs, {
        **metrics(len(pairs), len(local), len(reference)),
        "matched_pairs": [{"local": i, "reference": j} for i, j in pairs.items()],
        "local_only": [i for i in range(len(local)) if i not in pairs],
        "reference_only": [j for j in range(len(reference)) if j not in taken],
        "ambiguous_pairs": [{"local": i, "reference_candidates": js} for i, js in enumerate(candidates) if js and i not in pairs],
    }


def id_map(local: list, reference: list, pairs: dict, field: str) -> dict:
    return {local[i][field]: reference[j][field] for i, j in pairs.items()}


def entity_names(entity: dict) -> set[str]:
    return {normalized(name) for name in (entity["name"], *entity["aliases"])}


def fact_key(fact: dict, entities: dict):
    roles = []
    for p in fact["participants"]:
        if p["entity_id"] not in entities:
            return None
        roles.append((entities[p["entity_id"]], normalized(p["raw_role"])))
    return (normalized(fact["description"]), fact["legal_status"], fact["polarity"],
            normalized(fact["attribution"]), tuple(sorted(roles)))


def evidence(fact: dict) -> set[str]:
    return {normalized(q["evidence_text"]) for q in fact["source"]}


def compare(local: dict, reference: dict) -> dict:
    if local["case_id"] != reference["case_id"]:
        raise ValueError(f"Case IDs differ: {local['case_id']} and {reference['case_id']}")
    groups = {}
    le, re = local["entities"], reference["entities"]
    pairs, groups["entities"] = align(le, re, lambda a, b: (
        a["canonical_entity_type"] == b["canonical_entity_type"] and bool(entity_names(a) & entity_names(b))
    ))
    entities = id_map(le, re, pairs, "entity_id")
    lf, rf = local["facts"], reference["facts"]
    ref_entities = {e["entity_id"]: e["entity_id"] for e in re}
    pairs, facts_report = align([fact_key(f, entities) for f in lf],
                               [fact_key(f, ref_entities) for f in rf],
                               lambda a, b: a is not None and a == b)
    # Shared quotations can support different claims. Surface these for review.
    facts_report["shared_evidence_for_review"] = [
        {"local": i, "reference": j}
        for i in facts_report["local_only"] for j in facts_report["reference_only"]
        if evidence(lf[i]) & evidence(rf[j])
    ]
    groups["facts"] = facts_report
    facts = id_map(lf, rf, pairs, "fact_id")

    def same_relationship(a: dict, b: dict) -> bool:
        first, second = a.get("raw_relationship"), b.get("raw_relationship")
        if first in EXPORT_RELATION_TYPES and second in EXPORT_RELATION_TYPES:
            return first == second
        return a["canonical_relationship"] == b["canonical_relationship"]

    _, groups["fact_relationships"] = align(local["fact_relationships"], reference["fact_relationships"], lambda a, b: (
        same_relationship(a, b)
        and facts.get(a["source_fact_id"]) == b["source_fact_id"]
        and facts.get(a["target_fact_id"]) == b["target_fact_id"]
    ))

    def citation_key(c: dict) -> tuple:
        return title_key(c["cited_case_title"]), normalized(c["citation_reference"]), normalized(c["citation_treatment"])

    _, groups["citations"] = align([citation_key(c) for c in local["citations"]],
                                   [citation_key(c) for c in reference["citations"]], lambda a, b: a == b)
    overall = metrics(*(sum(g[k] for g in groups.values()) for k in ("matched", "local_count", "reference_count")))
    return {"case_id": local["case_id"], "method": "one-to-one normalized record agreement v1",
            "overall_micro": overall, "categories": groups}


def compare_files(case_dir: Path) -> Path:
    pipeline_report = case_dir / "reports" / "pipeline_report.json"
    run = read_json(pipeline_report) if pipeline_report.is_file() else {}
    case_id = run.get("case_id", case_dir.name)
    local_path = merged_graph_path(case_dir, case_id, run.get("source_file"))
    full_path = local_path.parent / "full" / local_path.name
    if full_path.is_file():
        local_path = full_path
    if not local_path.is_file():
        for previous_name in (f"{case_id}.json", "case_merged.json"):
            previous_path = case_dir / "merged" / previous_name
            if previous_path.is_file():
                local_path = previous_path
                break
    reference_path = case_dir / "reference" / "case_reference.json"
    local, local_hash = load_graph(local_path)
    reference, reference_hash = load_graph(reference_path)
    report = compare(local, reference)
    report["inputs"] = {
        "local": {"file": local_path.relative_to(case_dir).as_posix(), "sha256": local_hash},
        "reference": {"file": reference_path.relative_to(case_dir).as_posix(), "sha256": reference_hash},
    }
    output = case_dir / "reports" / "reference_comparison.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, report)
    for category, counts in {**report["categories"], "overall": report["overall_micro"]}.items():
        score = "n/a" if counts["f1"] is None else f"{counts['f1']:.1%}"
        print(f"{category}: {counts['matched']} matched, {counts['local_count']} local, "
              f"{counts['reference_count']} reference | F1 {score}")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_dir", nargs="?", type=Path,
                        help="Run directory containing merged/ and reference/. Defaults to the configured run.")
    args = parser.parse_args()
    try:
        case_dir = args.case_dir
        if case_dir is None:
            case = load_case(CASE_PATH, read_manifest())
            case_dir = CASE_OUTPUT_ROOT / "runs" / RUN_VERSION / case.case_id
        print(f"Comparison saved to {compare_files(case_dir)}")
    except (OSError, ValueError) as exc:
        print(f"Comparison stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
