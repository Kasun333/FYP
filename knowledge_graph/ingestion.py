#!/usr/bin/env python3
"""Ingest embedded legal-case arrays into Neo4j idempotently.

The embedding file supplies the facts and entities (including their vectors).
The validated source file supplies case metadata, fact relationships, and
citations, which are intentionally absent from the embedding artifact.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


BASE_DIR = Path(__file__).resolve().parent

CONSTRAINTS = (
    "CREATE CONSTRAINT case_case_id_unique IF NOT EXISTS "
    "FOR (n:Case) REQUIRE n.case_id IS UNIQUE",
    "CREATE CONSTRAINT fact_id_unique IF NOT EXISTS "
    "FOR (n:Fact) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT entity_id_unique IF NOT EXISTS "
    "FOR (n:Entity) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT case_reference_unique_id IF NOT EXISTS "
    "FOR (n:CaseReference) REQUIRE n.unique_id IS UNIQUE",
)


def read_json(path: Path) -> Any:
    if not path.is_file():
        raise ValueError(f"Required JSON file does not exist: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"Required JSON file is empty: {path}")
    try:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in {path} at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc


def load_env_file(path: Path) -> None:
    if not path.exists():
        raise ValueError(f"Environment file not found: {path}")
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


def require_nonempty_string(value: Any, location: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{location} must be a non-empty string")
    return value.strip()


def validate_embedding(value: Any, location: str) -> list[float]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{location} must be a non-empty numeric array")
    result: list[float] = []
    for index, number in enumerate(value):
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            raise ValueError(f"{location}[{index}] must be numeric")
        number = float(number)
        if not math.isfinite(number):
            raise ValueError(f"{location}[{index}] must be finite")
        result.append(number)
    return result


def normalize_title(title: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", title.casefold(), flags=re.UNICODE))


def stable_hash(value: Any) -> str:
    serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def prepare_rows(embedded: dict[str, Any], source: dict[str, Any],
                 vocabulary: dict[str, Any]) -> dict[str, Any]:
    case_id = require_nonempty_string(source.get("case_id"), "case_id")
    case_title = require_nonempty_string(source.get("case_title"), "case_title")
    metadata = source.get("case_metadata")
    if not isinstance(metadata, dict):
        raise ValueError("case_metadata must be an object in the validated source file")

    for key in ("facts", "entities"):
        if not isinstance(embedded.get(key), list):
            raise ValueError(f"Embedded file must contain a '{key}' array")
    for key in ("fact_relationships", "citations"):
        if not isinstance(source.get(key), list):
            raise ValueError(f"Validated source file must contain a '{key}' array")

    allowed_relationships = vocabulary.get("fact_relationship_types")
    allowed_citation_treatments = vocabulary.get("citation_treatments")
    if not isinstance(allowed_relationships, list) or not all(
        isinstance(item, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", item)
        for item in allowed_relationships
    ):
        raise ValueError("Vocabulary fact_relationship_types must contain valid uppercase relationship names")
    if not isinstance(allowed_citation_treatments, list):
        raise ValueError("Vocabulary citation_treatments must be an array")

    entities: list[dict[str, Any]] = []
    entity_ids: set[str] = set()
    for index, item in enumerate(embedded["entities"]):
        if not isinstance(item, dict):
            raise ValueError(f"entities[{index}] must be an object")
        entity_id = require_nonempty_string(item.get("entity_id"), f"entities[{index}].entity_id")
        if entity_id in entity_ids:
            raise ValueError(f"Duplicate entity ID: {entity_id}")
        entity_ids.add(entity_id)
        entities.append({
            "id": entity_id,
            "properties": {
                "case_id": case_id,
                "name": require_nonempty_string(item.get("name"), f"entities[{index}].name"),
                "raw_entity_type": item.get("raw_entity_type"),
                "canonical_entity_type": item.get("canonical_entity_type"),
                "description": require_nonempty_string(item.get("description"), f"entities[{index}].description"),
                "embedding": validate_embedding(item.get("entity_embedding"), f"entities[{index}].entity_embedding"),
            },
        })

    facts: list[dict[str, Any]] = []
    fact_ids: set[str] = set()
    participants: list[dict[str, Any]] = []
    for index, item in enumerate(embedded["facts"]):
        if not isinstance(item, dict):
            raise ValueError(f"facts[{index}] must be an object")
        fact_id = require_nonempty_string(item.get("fact_id"), f"facts[{index}].fact_id")
        if fact_id in fact_ids:
            raise ValueError(f"Duplicate fact ID: {fact_id}")
        fact_ids.add(fact_id)
        source_info = item.get("source") if isinstance(item.get("source"), dict) else {}
        predicate = item.get("predicate") if isinstance(item.get("predicate"), dict) else {}
        facts.append({
            "id": fact_id,
            "properties": {
                "case_id": case_id,
                "fact_type": item.get("fact_type"),
                "description": require_nonempty_string(item.get("description"), f"facts[{index}].description"),
                "source_type": item.get("source_type"),
                "legal_status": item.get("legal_status"),
                "source_paragraph_number": source_info.get("paragraph_number"),
                "source_page_number": source_info.get("page_number"),
                "source_evidence_text": source_info.get("evidence_text"),
                "raw_predicate": predicate.get("raw_predicate"),
                "predicate_description": predicate.get("description"),
                "embedding": validate_embedding(item.get("fact_embedding"), f"facts[{index}].fact_embedding"),
            },
        })
        participant_list = item.get("participants", [])
        if not isinstance(participant_list, list):
            raise ValueError(f"facts[{index}].participants must be an array")
        for participant_index, participant in enumerate(participant_list):
            if not isinstance(participant, dict):
                raise ValueError(f"facts[{index}].participants[{participant_index}] must be an object")
            entity_id = require_nonempty_string(
                participant.get("entity_id"), f"facts[{index}].participants[{participant_index}].entity_id"
            )
            if entity_id not in entity_ids:
                raise ValueError(f"Fact {fact_id} refers to missing entity {entity_id}")
            participants.append({
                "participant_id": f"{fact_id}:{participant_index}",
                "fact_id": fact_id,
                "entity_id": entity_id,
                "properties": {
                    "entity_id": entity_id,
                    "raw_role": participant.get("raw_role"),
                    "role_description": require_nonempty_string(
                        participant.get("role_description"),
                        f"facts[{index}].participants[{participant_index}].role_description",
                    ),
                    "role_embedding": validate_embedding(
                        participant.get("role_embedding"),
                        f"facts[{index}].participants[{participant_index}].role_embedding",
                    ),
                },
            })

    fact_relationships: list[dict[str, Any]] = []
    for index, item in enumerate(source["fact_relationships"]):
        if not isinstance(item, dict):
            raise ValueError(f"fact_relationships[{index}] must be an object")
        source_id = require_nonempty_string(item.get("source_fact_id"), f"fact_relationships[{index}].source_fact_id")
        target_id = require_nonempty_string(item.get("target_fact_id"), f"fact_relationships[{index}].target_fact_id")
        if source_id not in fact_ids or target_id not in fact_ids:
            raise ValueError(f"fact_relationships[{index}] refers to a fact outside the embedded case arrays")
        rel_type = require_nonempty_string(item.get("relationship_type"), f"fact_relationships[{index}].relationship_type")
        if rel_type not in allowed_relationships:
            raise ValueError(
                f"fact_relationships[{index}].relationship_type {rel_type!r} is not in Vocabulary_V1.json"
            )
        fact_relationships.append({
            "relationship_id": f"{source_id}:{index}:{target_id}",
            "source_id": source_id,
            "target_id": target_id,
            "type": rel_type,
            "properties": {
                "relationship_id": f"{source_id}:{index}:{target_id}",
                "relationship_type": rel_type,
                "raw_relationship": item.get("raw_relationship"),
                "description": item.get("description"),
                "evidence_text": item.get("evidence_text"),
            },
        })

    citations: list[dict[str, Any]] = []
    for index, item in enumerate(source["citations"]):
        if not isinstance(item, dict):
            raise ValueError(f"citations[{index}] must be an object")
        cited_id = item.get("cited_case_id")
        if cited_id is not None:
            cited_id = require_nonempty_string(cited_id, f"citations[{index}].cited_case_id")
        treatment = require_nonempty_string(item.get("citation_treatment"), f"citations[{index}].citation_treatment")
        if treatment not in allowed_citation_treatments:
            raise ValueError(f"citations[{index}].citation_treatment {treatment!r} is not in Vocabulary_V1.json")
        title = require_nonempty_string(item.get("cited_case_title"), f"citations[{index}].cited_case_title")
        normalized = normalize_title(title)
        evidence = item.get("evidence_text")
        citation_key = "CITE-" + stable_hash([
            case_id, index, cited_id, normalized, treatment, evidence,
        ])[:32]
        if cited_id:
            citations.append({
                "citation_key": citation_key,
                "cited_case_id": cited_id,
                "properties": {
                    "citation_key": citation_key,
                    "citation_treatment": treatment,
                    "evidence_text": evidence,
                },
            })
        else:
            # The key is based on normalized content, so re-ingestion reuses the
            # same CaseReference node instead of creating a new random node.
            unique_id = "REF-" + stable_hash(normalized or [case_id, index])[:32]
            citations.append({
                "citation_key": citation_key,
                "unique_id": unique_id,
                "properties": {
                    "citation_key": citation_key,
                    "citation_treatment": treatment,
                    "evidence_text": evidence,
                },
                "reference_properties": {
                    "unique_id": unique_id,
                    "reference_id": unique_id,
                    "cited_case_title": title,
                    "normalized_title": normalized,
                    "resolution_status": "UNRESOLVED",
                },
            })

    return {
        "case_id": case_id,
        "case_title": case_title,
        "case_metadata": metadata,
        "entities": entities,
        "facts": facts,
        "participants": participants,
        "fact_relationships": fact_relationships,
        "citations": citations,
    }


def check_environment() -> tuple[str, str, str, str]:
    uri = os.getenv("NEO4J_URI", "").strip()
    username = os.getenv("NEO4J_USERNAME", "").strip()
    password = os.getenv("NEO4J_PASSWORD", "").strip()
    database = os.getenv("NEO4J_DATABASE", "neo4j").strip() or "neo4j"
    if not uri or not username or not password:
        raise ValueError("Set NEO4J_URI, NEO4J_USERNAME, and NEO4J_PASSWORD in .env")
    if any(marker in uri.lower() for marker in ("your-instance", "replace", "placeholder")):
        raise ValueError("Replace the placeholder NEO4J_URI in .env with your database URI")
    if any(marker in password.lower() for marker in ("replace", "your-password", "placeholder")):
        raise ValueError("Replace the placeholder NEO4J_PASSWORD in .env with your database password")
    if not uri.startswith(("neo4j://", "neo4j+s://", "neo4j+ssc://", "bolt://", "bolt+s://", "bolt+ssc://")):
        raise ValueError("NEO4J_URI must use a supported neo4j:// or bolt:// scheme")
    return uri, username, password, database


def run_ingestion(tx: Any, payload: dict[str, Any]) -> None:
    metadata = payload["case_metadata"]
    tx.run(
        """
        MERGE (c:Case {case_id: $case_id})
        ON CREATE SET c.ingestion_status = 'PLACEHOLDER'
        SET c.case_title = $case_title,
            c.court = $court,
            c.judgment_date = $judgment_date,
            c.case_number = $case_number,
            c.case_metadata_json = $case_metadata_json,
            c.ingestion_status = 'INGESTED'
        """,
        case_id=payload["case_id"],
        case_title=payload["case_title"],
        court=metadata.get("court"),
        judgment_date=metadata.get("judgment_date"),
        case_number=metadata.get("case_number"),
        case_metadata_json=json.dumps(metadata, ensure_ascii=False, sort_keys=True),
    ).consume()

    if payload["entities"]:
        tx.run(
            """
            UNWIND $rows AS row
            MERGE (e:Entity {id: row.id})
            SET e += row.properties
            """,
            rows=payload["entities"],
        ).consume()

    if payload["facts"]:
        tx.run(
            """
            UNWIND $rows AS row
            MATCH (c:Case {case_id: $case_id})
            MERGE (f:Fact {id: row.id})
            SET f += row.properties
            MERGE (c)-[:HAS_FACT]->(f)
            """,
            rows=payload["facts"],
            case_id=payload["case_id"],
        ).consume()

    if payload["participants"]:
        tx.run(
            """
            UNWIND $rows AS row
            MATCH (f:Fact {id: row.fact_id})
            MATCH (e:Entity {id: row.entity_id})
            MERGE (f)-[r:PARTICIPATES_IN {participant_id: row.participant_id}]->(e)
            SET r += row.properties
            """,
            rows=payload["participants"],
        ).consume()

    # Relationship type names are interpolated only after exact vocabulary
    # membership and uppercase-identifier validation in prepare_rows().
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in payload["fact_relationships"]:
        grouped.setdefault(item["type"], []).append(item)
    for rel_type, rows in grouped.items():
        tx.run(
            f"""
            UNWIND $rows AS row
            MATCH (source:Fact {{id: row.source_id}})
            MATCH (target:Fact {{id: row.target_id}})
            MERGE (source)-[r:`{rel_type}` {{relationship_id: row.relationship_id}}]->(target)
            SET r += row.properties
            """,
            rows=rows,
        ).consume()

    known_case_citations = [item for item in payload["citations"] if "cited_case_id" in item]
    if known_case_citations:
        tx.run(
            """
            UNWIND $rows AS row
            MATCH (source:Case {case_id: $source_case_id})
            MERGE (target:Case {case_id: row.cited_case_id})
            ON CREATE SET target.ingestion_status = 'PLACEHOLDER'
            MERGE (source)-[r:CITES {citation_key: row.citation_key}]->(target)
            SET r += row.properties
            """,
            rows=known_case_citations,
            source_case_id=payload["case_id"],
        ).consume()

    case_reference_citations = [item for item in payload["citations"] if "unique_id" in item]
    if case_reference_citations:
        tx.run(
            """
            UNWIND $rows AS row
            MATCH (source:Case {case_id: $source_case_id})
            MERGE (reference:CaseReference {unique_id: row.unique_id})
            SET reference += row.reference_properties
            MERGE (source)-[r:CITES {citation_key: row.citation_key}]->(reference)
            SET r += row.properties
            """,
            rows=case_reference_citations,
            source_case_id=payload["case_id"],
        ).consume()


def create_neo4j_driver(uri: str, username: str, password: str):
    """Use verified TLS with the public CA bundle for standard Aura connections."""
    try:
        from neo4j import GraphDatabase, TrustCustomCAs
    except ImportError as exc:
        raise RuntimeError(
            "Neo4j driver is missing. Install dependencies with: "
            "python -m pip install -r requirements.txt"
        ) from exc
    address = urlsplit(uri)
    if address.scheme == "neo4j+s" and (address.hostname or "").endswith(".databases.neo4j.io"):
        try:
            import certifi
        except ImportError as exc:
            raise RuntimeError(
                "Aura connections require the public CA bundle. Install dependencies with: "
                "python -m pip install -r requirements.txt"
            ) from exc
        # The driver requires the base scheme when TLS options are supplied explicitly.
        return GraphDatabase.driver(
            address._replace(scheme="neo4j").geturl(),
            auth=(username, password),
            encrypted=True,
            trusted_certificates=TrustCustomCAs(certifi.where()),
        )
    return GraphDatabase.driver(uri, auth=(username, password))


def ingest_case(embedded: dict[str, Any], source: dict[str, Any],
                vocabulary: dict[str, Any], env_file: Path) -> dict[str, Any]:
    """Receive embedding arrays in memory and write the complete graph data."""
    load_env_file(env_file)
    uri, username, password, database = check_environment()
    payload = prepare_rows(embedded, source, vocabulary)
    with create_neo4j_driver(uri, username, password) as driver:
        driver.verify_connectivity()
        with driver.session(database=database) as session:
            # Schema changes cannot share a transaction with graph writes.
            # Run and commit each idempotent constraint statement first.
            for statement in CONSTRAINTS:
                session.run(statement).consume()
            session.execute_write(run_ingestion, payload)
    payload["database"] = database
    return payload


def main(argv: list[str] | None = None) -> int:
    # The embedding stage is the pipeline entry point. Keep this command as a
    # convenience alias while ensuring data is passed in memory, not via JSON.
    from embedding_pipeline import main as pipeline_main
    return pipeline_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
