"""Write the final case graph and support historical exports."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path
from time import perf_counter

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .chunking import PAGE_MARKER
from .common import CASE_ID_FORMAT, case_workspace, digest, load_case, merged_graph_path, read_json, read_manifest, write_json
from .fact_labels import COURT_STATEMENT, NEGATIVE_WORDING, PARTY_STATEMENT, fact_label_issues
from .merge import normalized
from .relationship_review import final_description_ids
from .schema import (
    EXPORT_ENTITY_TYPES as ENTITY_TYPES,
    EXPORT_FACT_TYPES as FACT_TYPES,
    EXPORT_LEGAL_STATUSES as LEGAL_STATUSES,
    EXPORT_RELATION_TYPES as RELATION_TYPES,
    EXPORT_SOURCE_TYPES as SOURCE_TYPES,
    EXPORT_TREATMENTS as TREATMENTS,
    FINAL_SCHEMA, NULLABLE_TEXT, OPTIONAL_PAGE, TARGET_GROUNDED_SCHEMA, TEXT, array, choice, obj, schema_issues,
)
from .validate import validate_references

EXPORT_VERSION = "v4"

EXPORT_SCHEMA = obj(
    case_id=TEXT, case_title=TEXT,
    case_metadata=obj(court=NULLABLE_TEXT, judgment_date=NULLABLE_TEXT, case_number=NULLABLE_TEXT),
    entities=array(obj(entity_id=TEXT, name=TEXT, raw_entity_type=TEXT,
                       canonical_entity_type=choice(*ENTITY_TYPES), description=TEXT)),
    facts=array(obj(
        fact_id=TEXT, fact_type=choice(*FACT_TYPES), description=TEXT, source_type=choice(*SOURCE_TYPES),
        source=obj(paragraph_number=NULLABLE_TEXT, page_number=OPTIONAL_PAGE, evidence_text=TEXT),
        predicate=obj(raw_predicate=TEXT, description=TEXT), legal_status=choice(*LEGAL_STATUSES),
        participants=array(obj(entity_id=TEXT, raw_role=TEXT, role_description=TEXT)),
    )),
    fact_relationships=array(obj(source_fact_id=TEXT, target_fact_id=TEXT,
                                 raw_relationship=choice(*RELATION_TYPES), description=TEXT, evidence_text=TEXT)),
    citations=array(obj(cited_case_id=NULLABLE_TEXT, cited_case_title=TEXT,
                        citation_treatment=choice(*TREATMENTS), evidence_text=TEXT)),
)

PROVISION = re.compile(r"^(?:article|section|regulation|rule)\s+\d", re.IGNORECASE)
STATUTE = re.compile(r"^constitution\b|\b(?:act|ordinance)\s+(?:no\.?\s*)?\d", re.IGNORECASE)
COURT = re.compile(r"\b(?:supreme court|court of appeal|high court|district court)\b", re.IGNORECASE)
FILING = re.compile(r"\b(?:file[ds]?|made|lodged|instituted)\b.{0,90}\b(?:application|petition|affidavit|appeal)\b")
ORDER = re.compile(r"\b(?:dismiss(?:es|ed|al)?|(?:made|make|issued|granted)\s+(?:an?\s+|any\s+)?order|"
                   r"no\s+order\b.{0,60}\bcosts)\b")
JUDICIAL_DESCRIPTION = re.compile(r"\bcourt\s+(?:noted|decided|determined|observed|reasoned)\b")
QUALIFIED = re.compile(r"\b(?:if|unless|might|may|absence of|possible|whether)\b")
CONSEQUENCE = re.compile(r"\b(?:therefore|consequently|accordingly|as a result|because|in the circumstances)\b",
                         re.IGNORECASE)


def export_entity(record: dict, identifier: str) -> dict:
    name = record["name"]
    kind = record["canonical_entity_type"]
    if PROVISION.search(name):
        kind = "LEGAL_PROVISION"
    elif STATUTE.search(name):
        kind = "STATUTE"
    elif kind == "ORGANIZATION" and COURT.fullmatch(name):
        kind = "COURT"
    return {
        "entity_id": identifier, "name": name, "raw_entity_type": record["raw_entity_type"],
        "canonical_entity_type": kind, "description": record["description"],
    }


def fact_labels(record: dict, evidence: str) -> tuple[str, str, str]:
    description = normalized(record["description"])
    speaker = normalized(record["attribution"])
    statement = PARTY_STATEMENT.search(evidence) or PARTY_STATEMENT.search(description)
    if record["legal_status"] in {"ALLEGED", "DISPUTED", "DENIED"} or statement:
        if not COURT_STATEMENT.search(description):
            if "petition" in speaker or "appellant" in speaker or "applicant" in speaker:
                status = "ARGUED" if "counsel" in speaker or "submission" in speaker else "ALLEGED"
                return "CONTENTION", "PETITIONER_ALLEGATION", status
            if "respondent" in speaker:
                return "CONTENTION", "RESPONDENT_ARGUMENT", "ARGUED"
    if FILING.search(description) and FILING.search(normalized(evidence)):
        return "LEGAL_ACTION", "NEUTRAL", "FILED"
    if ORDER.search(description) and ORDER.search(normalized(evidence)) and not QUALIFIED.search(description):
        return "DECISION", "COURT_FINDING", "ORDERED"
    if record["legal_status"] == "FOUND" and (
        COURT_STATEMENT.search(description) or COURT_STATEMENT.search(evidence) or JUDICIAL_DESCRIPTION.search(description)
    ):
        if QUALIFIED.search(description):
            return "STATE", "COURT_FINDING", "COURT_INTERPRETATION"
        return "DECISION", "COURT_FINDING", "COURT_FINDING"
    if record["legal_status"] == "PROCEDURAL":
        return "PROCEDURAL_EVENT", "NEUTRAL", "RECORDED"
    if re.search(r"\b(?:received|sent|returned|wrote|paid|filed)\b", description):
        return "EVENT", "NEUTRAL", "RECORDED"
    return "STATE", "NEUTRAL", "RECORDED"


def best_evidence(fact: dict, source_type: str | None = None) -> tuple[dict, tuple[int, int, int]]:
    words = set(re.findall(r"\w{4,}", normalized(fact["description"])))

    def rank(quote: dict) -> tuple[int, int, int]:
        evidence = quote["evidence_text"]
        speaker_match = False
        if source_type == "COURT_FINDING":
            speaker_match = bool(COURT_STATEMENT.search(evidence))
        elif source_type in {"PETITIONER_ALLEGATION", "RESPONDENT_ARGUMENT"}:
            speaker_match = bool(PARTY_STATEMENT.search(evidence) and not COURT_STATEMENT.search(evidence))
        tokens = re.findall(r"\w{4,}", normalized(evidence))
        return int(speaker_match), len(words.intersection(tokens)), -len(evidence)

    chosen = max(fact["source"], key=rank)
    return chosen, rank(chosen)


def project_fact(record: dict, identifier: str, entity_ids: dict, quote: dict, labels: tuple[str, str, str]) -> dict:
    kind, speaker, status = labels
    return {
        "fact_id": identifier, "fact_type": kind, "description": record["description"], "source_type": speaker,
        "source": {"paragraph_number": quote["paragraph_number"], "page_number": quote["page"],
                   "evidence_text": quote["evidence_text"]},
        "predicate": {"raw_predicate": record["predicate"]["raw_predicate"],
                      "description": record["predicate"]["predicate_description"]},
        "legal_status": status,
        "participants": [{"entity_id": entity_ids[p["entity_id"]], "raw_role": p["raw_role"],
                          "role_description": p["role_description"]} for p in record["participants"]],
    }


LEGAL_STATUS_MAP = {
    "CHALLENGED": "ARGUED",
    "COURT_FINDING": "HELD",
    "COURT_INTERPRETATION": "HELD",
    "VIOLATION_FOUND": "HELD",
    "FILED": "ESTABLISHED",
    "RECORDED": "ESTABLISHED",
    "UNDISPUTED": "ESTABLISHED",
}

MONTHS = {
    name: number
    for number, month in enumerate(
        "january february march april may june july august september october november december".split(), 1
    )
    for name in (month, month[:3])
}
MONTH = r"(?:" + "|".join(MONTHS) + r")\.?"
DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
DELIVERY_LABEL = re.compile(
    r"(?:date of (?:the )?(?:judg[e]?ment|decision)|judg[e]?ment date|"
    r"judg[e]?ment delivered on|decided on)\b[:\-\s]*(.*)",
    re.IGNORECASE,
)
# Older reports may have OCR variants such as "Cur adv. vutt" or "Cur. adv. vu/t.".
RESERVED_LABEL = re.compile(r"cur\.?\s*adv\.?\s*vu[lt/]t\.?\s*(.*)", re.IGNORECASE)


def parse_printed_date(text: str) -> date | None:
    text = text.strip().rstrip(".").lower()
    iso = re.fullmatch(r"\d{4}-\d{2}-\d{2}", text)
    numeric = re.fullmatch(r"(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4})", text)
    month_first = re.fullmatch(rf"({MONTH})\s+{DAY}\s*[,\.]?\s*(\d{{4}})", text)
    day_first = re.fullmatch(rf"{DAY}\s+({MONTH})\s*[,\.]?\s*(\d{{4}})", text)
    try:
        if iso:
            return date.fromisoformat(text)
        if numeric:
            day, month, year = map(int, numeric.groups())
            return date(year, month, day)
        if month_first:
            month, day, year = month_first.groups()
        elif day_first:
            day, month, year = day_first.groups()
        else:
            return None
        return date(int(year), MONTHS[month.rstrip(".")], int(day))
    except ValueError:
        return None


def find_judgment_date(text: str) -> str | None:
    """Read a delivery label or the date immediately after a reserved judgment marker."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    lines = [line for line in lines if not PAGE_MARKER.fullmatch(line)]
    candidates = set()
    for index, line in enumerate(lines):
        label = DELIVERY_LABEL.fullmatch(line) or RESERVED_LABEL.fullmatch(line)
        if not label:
            continue
        following = lines[index + 1] if index + 1 < len(lines) else ""
        candidate = parse_printed_date(label[1] or following)
        if candidate:
            candidates.add(candidate)
    return next(iter(candidates)).isoformat() if len(candidates) == 1 else None



def write_final_graph(graph: dict, final_path: Path, full_path: Path, report_path: Path, *,
                      remap_description_ids: bool = False, neo4j_source_text: str | None = None,
                      judgment_date: str | None = None) -> None:
    """Project all merged records and validate the final format before writing it."""
    issues = schema_issues(graph, TARGET_GROUNDED_SCHEMA) or validate_references(graph)
    if issues:
        raise ValueError(f"Invalid full graph: {issues[0]}")

    neo4j = neo4j_source_text is not None
    case_id = graph["case_id"]
    prefix = f"{case_id}_" if neo4j else ""
    entity_ids = {row["entity_id"]: f"{prefix}E{i}" for i, row in enumerate(graph["entities"], 1)}
    fact_ids = {row["fact_id"]: f"{prefix}F{i}" for i, row in enumerate(graph["facts"], 1)}
    metadata = {key: graph["case_metadata"].get(key) for key in ("court", "judgment_date", "case_number")}
    if neo4j_source_text is not None:
        metadata["judgment_date"] = judgment_date or metadata["judgment_date"] or find_judgment_date(neo4j_source_text)
        if metadata["judgment_date"] is None:
            raise ValueError(
                f"No unambiguous delivery date found for {case_id}. "
                "Rerun with --judgment-date YYYY-MM-DD using the verified judgment date."
            )

    relationships = []
    for row in graph["fact_relationships"]:
        raw = row["raw_relationship"]
        relationship = {
            "source_fact_id": fact_ids[row["source_fact_id"]],
            "target_fact_id": fact_ids[row["target_fact_id"]],
            "raw_relationship": raw,
            "description": final_description_ids(row["description"], fact_ids)
            if remap_description_ids else row["description"],
            "evidence_text": row["source"][0]["evidence_text"],
        }
        if neo4j:
            relationship["relationship_type"] = "CONTRADICTED_BY" if raw == "OPPOSED_BY" else raw
        relationships.append(relationship)

    projected = {
        "case_id": case_id, "case_title": graph["case_title"],
        "case_metadata": metadata,
        "entities": [export_entity(row, entity_ids[row["entity_id"]]) for row in graph["entities"]],
        "facts": [],
        "fact_relationships": relationships,
        "citations": [
            {key: row[key] for key in ("cited_case_id", "cited_case_title", "citation_treatment", "evidence_text")}
            for row in graph["citations"]
        ],
    }
    fact_evidence = {}
    label_warnings = []
    for row in graph["facts"]:
        identifier = fact_ids[row["fact_id"]]
        quote, _ = best_evidence(row, row["source_type"])
        status = row["export_legal_status"]
        labels = row["fact_type"], row["source_type"], LEGAL_STATUS_MAP.get(status, status) if neo4j else status
        projected["facts"].append(project_fact(row, identifier, entity_ids, quote, labels))
        fact_evidence[identifier] = quote
        # Check the final speaker label too, even if the internal status differs.
        checked = {**row, "legal_status": "FOUND"} if row["source_type"] == "COURT_FINDING" else row
        for issue in fact_label_issues([checked]):
            label_warnings.append({"fact_id": identifier, "message": issue})

    warnings = {}
    if neo4j:
        from knowledge_graph import validator

        config = validator.DEFAULT_DIR
        validation = validator.validate_case(
            projected,
            validator.read_json(config / "schema_V1.json"),
            validator.read_json(config / "samplecase.json"),
            validator.read_json(config / "Vocabulary_V1.json"),
        )
        if not validation.valid:
            raise ValueError("Neo4j validation failed for the merged JSON:\n" + "\n".join(validation.errors))
        warnings["neo4j_validation_warnings"] = validation.warnings
        issues = validate_references(projected)
    else:
        issues = schema_issues(projected, EXPORT_SCHEMA) or validate_references(projected)
    if issues:
        raise ValueError(f"Invalid final graph: {issues[0]}")
    counts = {key: len(projected[key]) for key in ("entities", "facts", "fact_relationships", "citations")}
    if any(count != len(graph[key]) for key, count in counts.items()):
        raise ValueError("Final graph projection changed the merged record counts.")
    write_json(report_path, {
        "case_id": graph["case_id"], "schema_valid": True, "counts": counts,
        "full_graph_sha256": digest(full_path.read_bytes()),
        "entity_ids": entity_ids, "fact_ids": fact_ids, "fact_evidence": fact_evidence,
        "label_warnings": label_warnings, **warnings,
    })
    write_json(final_path, projected)


def export_relation(record: dict, first: dict, second: dict, input_facts: dict) -> tuple[str, str] | None:
    label = record["raw_relationship"].strip().upper()
    if label in RELATION_TYPES:
        return label, record["source"][0]["evidence_text"]
    starts = [q for q in record["source"] if q in input_facts[record["source_fact_id"]]["source"]]
    ends = [q for q in record["source"] if q in input_facts[record["target_fact_id"]]["source"]]
    if not starts or not ends:
        return None
    if (
        "REFUTED_BY" in label and first["fact_type"] == "CONTENTION"
        and second["source_type"] == "COURT_FINDING"
        and bool(NEGATIVE_WORDING.search(first["description"])) != bool(NEGATIVE_WORDING.search(second["description"]))
    ):
        end = next((q for q in ends if NEGATIVE_WORDING.search(q["evidence_text"])), None)
        if end:
            return "CONTRADICTS", end["evidence_text"]
    if record["canonical_relationship"] == "LEADS_TO":
        for end in ends:
            if CONSEQUENCE.search(end["evidence_text"]) and any(
                0 <= end["start_char"] - start["end_char"] <= 600 for start in starts
            ):
                return "LEADS_TO", end["evidence_text"]
    return None


def export_graph(graph: dict) -> tuple[dict, dict]:
    metadata = graph["case_metadata"]
    result = {
        "case_id": graph["case_id"], "case_title": graph["case_title"],
        "case_metadata": {key: metadata.get(key) for key in ("court", "judgment_date", "case_number")},
        "entities": [], "facts": [], "fact_relationships": [], "citations": [],
    }
    audit = {"entity_ids": {}, "fact_ids": {}, "excluded_facts": [], "duplicate_facts": [], "excluded_relationships": [],
             "label_warnings": [], "fact_evidence": {}}
    entity_ids = audit["entity_ids"]
    entity_keys = {}
    for record in graph["entities"]:
        exported = export_entity(record, f"E{len(result['entities']) + 1}")
        key = normalized(exported["name"]), exported["canonical_entity_type"]
        if key not in entity_keys:
            entity_keys[key] = exported["entity_id"]
            result["entities"].append(exported)
        entity_ids[record["entity_id"]] = entity_keys[key]

    fact_ids = audit["fact_ids"]
    groups = {}
    for record in graph["facts"]:
        original_id = record["fact_id"]
        issues = fact_label_issues([record])
        if issues:
            audit["label_warnings"].extend(issues)
        if any("evidence reports a party's position" in issue for issue in issues):
            audit["excluded_facts"].append({
                "fact_id": original_id, "description": record["description"],
                "reason": "Finding cited only party-statement passages",
            })
            continue
        key = (normalized(record["description"]), record["legal_status"],
               normalized(record["attribution"]), record["polarity"])
        quote, rank = best_evidence(record)
        groups.setdefault(key, []).append((record, quote, rank))

    for group in groups.values():
        record, quote, _ = max(group, key=lambda candidate: candidate[2])
        labels = fact_labels(record, quote["evidence_text"])
        identifier = f"F{len(result['facts']) + 1}"
        for duplicate, _, _ in group:
            fact_ids[duplicate["fact_id"]] = identifier
            if duplicate is not record:
                audit["duplicate_facts"].append({
                    "fact_id": duplicate["fact_id"], "retained_fact_id": record["fact_id"], "export_fact_id": identifier,
                })
        audit["fact_evidence"][identifier] = quote
        result["facts"].append(project_fact(record, identifier, entity_ids, quote, labels))

    input_facts = {row["fact_id"]: row for row in graph["facts"]}
    exported_facts = {row["fact_id"]: row for row in result["facts"]}
    for index, record in enumerate(graph["fact_relationships"], 1):
        start = fact_ids.get(record["source_fact_id"])
        end = fact_ids.get(record["target_fact_id"])
        relation = export_relation(record, exported_facts[start], exported_facts[end], input_facts) if start and end else None
        if relation is None or start == end:
            audit["excluded_relationships"].append({
                "input_position": index, "description": record["description"],
                "reason": "Excluded fact endpoint" if not start or not end else
                "Both endpoints describe the same fact" if start == end else "No supported target relation label",
            })
            continue
        label, evidence = relation
        result["fact_relationships"].append({
            "source_fact_id": start, "target_fact_id": end, "raw_relationship": label,
            "description": re.sub(r"\s+(?:\(F\d+\)|in F\d+\b)", "", record["description"]),
            "evidence_text": evidence,
        })
    for citation in graph["citations"]:
        label = (citation["citation_treatment"] or "").strip().upper().replace(" ", "_")
        # A mention with no supported treatment only establishes a reference.
        result["citations"].append({
            "cited_case_id": citation["cited_case_id"], "cited_case_title": citation["cited_case_title"],
            "citation_treatment": label if label in TREATMENTS else "REFERRED_TO",
            "evidence_text": citation["source"][0]["evidence_text"],
        })
    return result, audit


def export_run(source_dir: Path) -> Path:
    from .run_case import CASE_OUTPUT_ROOT

    started = perf_counter()
    report = read_json(source_dir / "reports" / "pipeline_report.json")
    case_id = report["case_id"]
    if not CASE_ID_FORMAT.fullmatch(case_id):
        raise ValueError(f"{case_id!r} is not a valid dataset ID.")
    source_path = merged_graph_path(source_dir, case_id, report.get("source_file"))
    graph = read_json(source_path)
    if graph.get("case_id") != case_id:
        raise ValueError(f"{source_path} belongs to a different case.")
    issues = schema_issues(graph, FINAL_SCHEMA) or validate_references(graph)
    if issues:
        raise ValueError(f"{source_path}: {issues[0]}")
    exported, audit = export_graph(graph)
    issues = schema_issues(exported, EXPORT_SCHEMA) or validate_references(exported)
    if issues:
        raise ValueError(f"Export validation failed: {issues[0]}")
    if source_dir.resolve().parent.name.casefold() == EXPORT_VERSION:
        raise ValueError("Choose the original extraction version as the export input.")
    with case_workspace(CASE_OUTPUT_ROOT, case_id, version=EXPORT_VERSION) as output_dir:
        target = merged_graph_path(output_dir, case_id, report.get("source_file"))
        write_json(target, exported)
        write_json(output_dir / "reports" / "export_report.json", {
            "case_id": case_id, "source_graph": str(source_path), "source_sha256": digest(source_path.read_bytes()),
            "schema_valid": True, "export_seconds": round(perf_counter() - started, 3), **audit,
        })
    return target


def main() -> int:
    from .run_case import CASE_OUTPUT_ROOT, CASE_PATH

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path, nargs="?", help="Completed extraction folder. Defaults to v2.")
    args = parser.parse_args()
    try:
        source_dir = args.source_dir
        if source_dir is None:
            case = load_case(CASE_PATH, read_manifest())
            source_dir = CASE_OUTPUT_ROOT / "runs" / "v2" / case.case_id
        print(f"Exported {export_run(source_dir.resolve())}")
    except (OSError, ValueError, KeyError) as exc:
        print(f"Export stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
