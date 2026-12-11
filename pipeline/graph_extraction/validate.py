"""Ground model quotes and validate the consolidated case graph."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .common import Case, write_json
from .schema import FINAL_SCHEMA, schema_issues


def evidence_records(graph: dict):
    for collection in ("entities", "facts", "fact_relationships", "citations"):
        for index, record in enumerate(graph.get(collection, [])):
            label = f"{collection}[{index}]"
            yield label, record
            for participant_index, participant in enumerate(record.get("participants", [])):
                yield f"{label}.participants[{participant_index}]", participant


def validate_references(graph: dict, scope: str = "") -> list[str]:
    issues = []
    ids = {}
    for collection, id_key in (("entities", "entity_id"), ("facts", "fact_id")):
        counter = Counter(record[id_key] for record in graph[collection])
        ids[collection] = counter.keys()
        for identifier, count in counter.items():
            if count > 1:
                issues.append(f"Duplicate {id_key}: {identifier}")
            if scope and (not identifier.startswith(scope) or identifier == scope):
                issues.append(f"ID is outside this case: {identifier}")
    for fact in graph["facts"]:
        for participant in fact["participants"]:
            if participant["entity_id"] not in ids["entities"]:
                issues.append(f"{fact['fact_id']} references missing entity {participant['entity_id']}")
    for link in graph["fact_relationships"]:
        source, target = link["source_fact_id"], link["target_fact_id"]
        if source not in ids["facts"] or target not in ids["facts"]:
            issues.append(f"Missing fact relationship endpoint: {source} -> {target}")
        elif source == target:
            issues.append(f"Self-referential fact relationship: {source}")
    return issues


class EvidenceLocationError(ValueError):
    """A quoted excerpt could not be located uniquely in its cited block."""


def ground_quote(case: Case, chunk_id: str, blocks: dict, quote: dict, *, allow_outer_quotes=False) -> dict:
    block = blocks.get(quote["block_id"])
    if block is None:
        raise EvidenceLocationError(f"Unknown evidence block {quote['block_id']} in {chunk_id}")
    text = case.text[block["start_char"]:block["end_char"]]
    evidence = quote["evidence_text"]
    offset = text.find(evidence)
    if offset < 0 and allow_outer_quotes and (evidence[:1], evidence[-1:]) in {('"', '"'), ('“', '”')}:
        # A model may put quotation marks around an otherwise verbatim excerpt.
        inner = evidence[1:-1]
        if inner.strip():
            evidence = inner
            offset = text.find(evidence)
    if offset < 0 or text.find(evidence, offset + 1) >= 0:
        raise EvidenceLocationError(f"Evidence must be a unique exact quote in {quote['block_id']}: {evidence[:120]!r}")
    start = block["start_char"] + offset
    return {
        **quote,
        "evidence_text": evidence,
        "case_id": case.case_id,
        "chunk_id": chunk_id,
        "source_line": block["source_line"],
        "start_char": start,
        "end_char": start + len(evidence),
        "page": block["page"],
        "printed_page": block["printed_page"],
        "paragraph_number": block["paragraph_number"],
    }


def validate_case(
    case: Case, graph: dict, chunk_blocks: dict, known_cases: set[str], case_dir: Path, review: dict,
) -> dict:
    errors = schema_issues(graph, FINAL_SCHEMA)
    warnings = []
    if not errors:
        if (
            graph["case_id"] != case.case_id
            or graph["case_title"] != case.title
            or graph["case_metadata"] != case.metadata
        ):
            errors.append("Graph case identity or metadata differs from the selected judgment.")
        errors.extend(validate_references(graph, f"{case.case_id}:"))
        for label, record in evidence_records(graph):
            for quote in record["source"]:
                try:
                    grounded = ground_quote(
                        case, quote["chunk_id"], chunk_blocks.get(quote["chunk_id"], {}),
                        {"block_id": quote["block_id"], "evidence_text": quote["evidence_text"]},
                    )
                    if grounded != quote:
                        errors.append(f"{label}: Source coordinates or case identity differ from the text.")
                except ValueError as exc:
                    errors.append(f"{label}: {exc}")
        for record in graph["citations"]:
            cited = record["cited_case_id"]
            if cited is None:
                warnings.append(f"Unresolved citation: {record['cited_case_title']}")
            elif cited == case.case_id or cited not in known_cases:
                errors.append(f"Invalid cited case ID: {cited}")
            if record["evidence_text"] != record["source"][0]["evidence_text"]:
                errors.append(f"Citation evidence differs from its first source: {record['cited_case_title']}")
        if not graph["facts"]:
            warnings.append("No facts were extracted. Review the source and the raw responses.")
    if review["entity_identity_candidates"]:
        warnings.append("Some entity identities need review.")
    if review["fact_duplicate_candidates"]:
        warnings.append("Some facts may be duplicates across overlapping chunks.")
    if review["cross_chunk_candidates"]:
        warnings.append("Cross-chunk fact relationship candidates are recorded in review/merge_review.json.")
    report = {
        "case_id": case.case_id,
        "valid": not errors,
        "errors": errors,
        "warnings": list(dict.fromkeys(warnings)),
        "counts": {
            key: len(graph[key])
            for key in ("entities", "facts", "fact_relationships", "citations")
            if isinstance(graph.get(key), list)
        },
    }
    final_path = case_dir / "validated" / "case_final.json"
    if errors:
        final_path.unlink(missing_ok=True)
    else:
        write_json(final_path, graph)
    write_json(case_dir / "validated" / "validation_report.json", report)
    return report
