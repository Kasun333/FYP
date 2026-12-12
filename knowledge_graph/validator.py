#!/usr/bin/env python3
"""Validate extracted legal case JSON before knowledge graph ingestion.

The repository's schema_V1.json is an example-shaped template rather than a
formal JSON Schema. This validator treats its property layout as the required
shape, infers types from that template, and uses samplecase.json to resolve
fields whose template value is null. Vocabulary values are always loaded from
Vocabulary_V1.json.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_DIR = Path(__file__).resolve().parent
VOCABULARY_FIELDS = {
    "facts[].fact_type": "fact_types",
    "entities[].canonical_entity_type": "entity_types",
    "fact_relationships[].relationship_type": "fact_relationship_types",
    "citations[].citation_treatment": "citation_treatments",
    "facts[].source_type": "source_types",
    "facts[].legal_status": "legal_statuses",
}


@dataclass
class ValidationReport:
    case_id: str = "(unavailable)"
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks: dict[str, bool] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def valid(self) -> bool:
        return not self.errors


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def infer_type(value: Any) -> type | tuple[type, ...] | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return bool
    if isinstance(value, int):
        return int
    if isinstance(value, float):
        return (int, float)
    return type(value)


def template_types(template: Any, sample: Any, path: str = "$") -> Any:
    """Build expected shapes; template keys are required, extra keys allowed."""
    if isinstance(template, dict):
        sample_dict = sample if isinstance(sample, dict) else {}
        return {
            key: template_types(value, sample_dict.get(key), f"{path}.{key}")
            for key, value in template.items()
        }
    if isinstance(template, list):
        template_item = template[0] if template else None
        sample_item = sample[0] if isinstance(sample, list) and sample else None
        if template_item is None:
            return (list, None)
        return (list, template_types(template_item, sample_item, f"{path}[]"))
    expected = infer_type(template)
    if expected is None:
        sample_expected = infer_type(sample)
        if sample_expected is not None:
            if isinstance(sample_expected, tuple):
                expected = (type(None), *sample_expected)
            else:
                expected = (type(None), sample_expected)
    return expected


def type_label(expected: Any) -> str:
    if isinstance(expected, tuple):
        return " or ".join(t.__name__ for t in expected)
    return expected.__name__ if expected else "any JSON value"


def check_shape(value: Any, shape: Any, errors: list[str], path: str = "$"
                ) -> None:
    if isinstance(shape, dict):
        if not isinstance(value, dict):
            errors.append(f"{path}: expected object, found {type(value).__name__}")
            return
        for key, child_shape in shape.items():
            child_path = f"{path}.{key}"
            if key not in value:
                errors.append(f"{child_path}: required property is missing")
            else:
                check_shape(value[key], child_shape, errors, child_path)
        return
    if isinstance(shape, tuple) and shape and shape[0] is list:
        if not isinstance(value, list):
            errors.append(f"{path}: expected array, found {type(value).__name__}")
            return
        item_shape = shape[1]
        if item_shape is not None:
            for index, item in enumerate(value):
                check_shape(item, item_shape, errors, f"{path}[{index}]")
        return
    if shape is not None and not isinstance(value, shape):
        errors.append(f"{path}: expected {type_label(shape)}, found {type(value).__name__}")


def get_at_path(data: dict[str, Any], path: str) -> list[tuple[str, Any]]:
    """Resolve vocabulary paths with [] denoting an array traversal."""
    current: list[tuple[str, Any]] = [("$", data)]
    for segment in path.split("."):
        if segment.endswith("[]"):
            key = segment[:-2]
            next_values: list[tuple[str, Any]] = []
            for parent, obj in current:
                arr = obj.get(key) if isinstance(obj, dict) else None
                if isinstance(arr, list):
                    next_values.extend((f"{parent}.{key}[{i}]", item)
                                       for i, item in enumerate(arr))
            current = next_values
        else:
            current = [(f"{parent}.{segment}", obj.get(segment))
                       for parent, obj in current if isinstance(obj, dict)]
    return current


def validate_vocab(data: dict[str, Any], vocabulary: dict[str, Any],
                   report: ValidationReport) -> None:
    for path, vocab_key in VOCABULARY_FIELDS.items():
        allowed = vocabulary.get(vocab_key)
        if not isinstance(allowed, list) or not all(isinstance(v, str) for v in allowed):
            report.errors.append(f"Vocabulary.{vocab_key}: expected an array of strings")
            continue
        for location, value in get_at_path(data, path):
            if value is None:
                # The example template makes these vocabulary fields non-null.
                report.errors.append(f"{location}: null is not an allowed {vocab_key} value")
            elif not isinstance(value, str) or value not in allowed:
                report.errors.append(
                    f"{location}: invalid vocabulary value {value!r}; allowed values: "
                    + ", ".join(allowed)
                )
    report.checks["Vocabulary Validation"] = not any(
        "vocabulary" in error.lower() or "allowed values" in error.lower()
        for error in report.errors
    )


def validate_ids(items: Any, case_id: str, kind: str, report: ValidationReport) -> set[str]:
    prefix = f"{case_id}_{kind}"
    found: list[tuple[str, int, str]] = []
    ids: set[str] = set()
    if not isinstance(items, list):
        return ids
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        field_name = "entity_id" if kind == "E" else "fact_id"
        value = item.get(field_name)
        location = f"{'entities' if kind == 'E' else 'facts'}[{index}].{field_name}"
        if not isinstance(value, str):
            continue  # Shape validation reports the missing or mistyped property.
        if value in ids:
            report.errors.append(f"{location}: duplicate ID {value!r}")
        ids.add(value)
        match = re.fullmatch(re.escape(prefix) + r"([1-9][0-9]*)", value)
        if not match:
            report.errors.append(
                f"{location}: expected {prefix}<number> (for example {prefix}1); found {value!r}"
            )
            continue
        found.append((value, int(match.group(1)), location))
    for expected_number, (_, actual_number, location) in enumerate(found, start=1):
        if actual_number != expected_number:
            report.errors.append(
                f"{location}: numbering must be sequential from 1; expected "
                f"{prefix}{expected_number}"
            )
    return ids


def validate_references(data: dict[str, Any], entity_ids: set[str], fact_ids: set[str],
                        report: ValidationReport) -> None:
    for fi, fact in enumerate(data.get("facts", [])):
        if not isinstance(fact, dict):
            continue
        for pi, participant in enumerate(fact.get("participants", [])):
            if not isinstance(participant, dict):
                continue
            entity_id = participant.get("entity_id")
            if entity_id not in entity_ids:
                report.errors.append(
                    f"facts[{fi}].participants[{pi}].entity_id: entity ID does not exist: {entity_id!r}"
                )
    relationships = data.get("fact_relationships", [])
    for ri, relation in enumerate(relationships):
        if not isinstance(relation, dict):
            continue
        for key in ("source_fact_id", "target_fact_id"):
            value = relation.get(key)
            if value not in fact_ids:
                report.errors.append(
                    f"fact_relationships[{ri}].{key}: fact ID does not exist: {value!r}"
                )
        if relation.get("source_fact_id") == relation.get("target_fact_id"):
            report.warnings.append(
                f"fact_relationships[{ri}]: self-referencing relationship"
            )


def validate_consistency(data: dict[str, Any], report: ValidationReport) -> None:
    for key in ("case_id", "case_title"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            report.errors.append(f"{key}: must not be empty")
    metadata = data.get("case_metadata")
    if isinstance(metadata, dict):
        judgment_date = metadata.get("judgment_date")
        if isinstance(judgment_date, str) and judgment_date != "YYYY-MM-DD":
            try:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", judgment_date):
                    raise ValueError("not an ISO calendar date")
                date.fromisoformat(judgment_date)
            except ValueError:
                report.errors.append(
                    "case_metadata.judgment_date: expected a valid ISO date (YYYY-MM-DD)"
                )
        elif judgment_date == "YYYY-MM-DD":
            report.errors.append("case_metadata.judgment_date: replace the template placeholder with a real date")
    for i, entity in enumerate(data.get("entities", [])):
        if isinstance(entity, dict) and not str(entity.get("name", "") or "").strip():
            report.errors.append(f"entities[{i}].name: must not be empty")
    for i, fact in enumerate(data.get("facts", [])):
        if isinstance(fact, dict) and not str(fact.get("description", "") or "").strip():
            report.errors.append(f"facts[{i}].description: must not be empty")

    seen_names: dict[str, int] = {}
    for i, entity in enumerate(data.get("entities", [])):
        if not isinstance(entity, dict):
            continue
        name = entity.get("name")
        if isinstance(name, str) and name.strip():
            normalized = " ".join(name.casefold().split())
            if normalized in seen_names:
                report.warnings.append(
                    f"entities[{i}].name: possible duplicate of entities[{seen_names[normalized]}] ({name!r})"
                )
            else:
                seen_names[normalized] = i


def validate_case(data: Any, template: Any, sample: Any,
                  vocabulary: dict[str, Any]) -> ValidationReport:
    report = ValidationReport()
    if not isinstance(data, dict):
        report.errors.append("$: case document must be a JSON object")
        report.checks["Template Structure Validation"] = False
        return report
    report.case_id = str(data.get("case_id") or "(missing)")
    shape_errors: list[str] = []
    check_shape(data, template_types(template, sample), shape_errors)
    report.errors.extend(shape_errors)
    report.checks["Template Structure Validation"] = not shape_errors

    before = len(report.errors)
    validate_vocab(data, vocabulary, report)
    # Compute vocabulary status from errors added by this stage.
    report.checks["Vocabulary Validation"] = len(report.errors) == before

    entity_ids = validate_ids(data.get("entities"), report.case_id, "E", report)
    report.checks["Entity ID Validation"] = not any(
        "entity_id" in error or "entities[" in error and "numbering" in error
        for error in report.errors
    )
    fact_ids = validate_ids(data.get("facts"), report.case_id, "F", report)
    report.checks["Fact ID Validation"] = not any(
        "fact_id" in error or "facts[" in error and "numbering" in error
        for error in report.errors
    )
    before_refs = len(report.errors)
    validate_references(data, entity_ids, fact_ids, report)
    report.checks["Participant Reference Validation"] = not any(
        "participants[" in error for error in report.errors[before_refs:]
    )
    report.checks["Fact Relationship Validation"] = not any(
        "fact_relationships[" in error for error in report.errors[before_refs:]
    )
    report.checks["Citation Validation"] = not any(
        "citations[" in error for error in report.errors
    )
    validate_consistency(data, report)
    report.counts = {
        "Entities": len(data.get("entities", [])) if isinstance(data.get("entities"), list) else 0,
        "Facts": len(data.get("facts", [])) if isinstance(data.get("facts"), list) else 0,
        "Fact Relationships": len(data.get("fact_relationships", [])) if isinstance(data.get("fact_relationships"), list) else 0,
        "Citations": len(data.get("citations", [])) if isinstance(data.get("citations"), list) else 0,
    }
    return report


def print_report(report: ValidationReport) -> None:
    print("=" * 58)
    print("LEGAL CASE JSON VALIDATION REPORT")
    print("=" * 58)
    print(f"\nCase ID: {report.case_id}\n")
    for name, passed in report.checks.items():
        print(f"{name}: {'PASSED' if passed else 'FAILED'}")
    if report.counts:
        print()
        for label, count in report.counts.items():
            print(f"{label}: {count}")
    print(f"\nErrors: {len(report.errors)}")
    if report.errors:
        print("\nERRORS:")
        for index, error in enumerate(report.errors, start=1):
            print(f"\n{index}. {error}")
    print(f"\nWarnings: {len(report.warnings)}")
    if report.warnings:
        print("\nWARNINGS:")
        for index, warning in enumerate(report.warnings, start=1):
            print(f"\n{index}. {warning}")
    print(f"\nRESULT: {'VALID' if report.valid else 'INVALID'}")
    print("=" * 58)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Case JSON file to validate")
    parser.add_argument("--schema", type=Path, default=DEFAULT_DIR / "schema_V1.json",
                        help="Example-shaped schema template (default: knowledge_graph/schema_V1.json)")
    parser.add_argument("--sample", type=Path, default=DEFAULT_DIR / "samplecase.json",
                        help="Representative case used to infer types for null template values")
    parser.add_argument("--vocabulary", type=Path, default=DEFAULT_DIR / "Vocabulary_V1.json",
                        help="Vocabulary configuration file")
    args = parser.parse_args(argv)
    try:
        data = read_json(args.input)
        template = read_json(args.schema)
        sample = read_json(args.sample)
        vocabulary = read_json(args.vocabulary)
    except FileNotFoundError as exc:
        print(f"Configuration/input file not found: {exc.filename}", file=sys.stderr)
        return 2
    except PermissionError as exc:
        print(f"Cannot read file: {exc.filename}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"Invalid JSON in input or configuration file: line {exc.lineno}, column {exc.colno}: {exc.msg}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"File error: {exc}", file=sys.stderr)
        return 2
    if not isinstance(template, dict) or not isinstance(vocabulary, dict) or not isinstance(sample, dict):
        print("Configuration problem: schema template, sample, and vocabulary must be JSON objects", file=sys.stderr)
        return 2
    report = validate_case(data, template, sample, vocabulary)
    print_report(report)
    return 0 if report.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
