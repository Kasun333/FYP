"""Versioned JSON Schemas and shared ontology for extraction and validation."""

from __future__ import annotations

SCHEMA_VERSION = 1
ENTITY_TYPES = ("PERSON", "ORGANIZATION", "LOCATION", "STATUTE", "LEGAL_INSTRUMENT", "OBJECT", "OTHER")
FACT_LINKS = ("LEADS_TO", "RELATES_TO")
LEGAL_STATUSES = (
    "ALLEGED", "DENIED", "DISPUTED", "ADMITTED", "FOUND", "PROCEDURAL", "REPORTED", "UNCERTAIN",
)

TEXT = {"type": "string", "minLength": 1, "pattern": r"\S"}
NULLABLE_TEXT = {"type": ["string", "null"]}
OPTIONAL_PAGE = {"type": ["integer", "null"], "minimum": 1}


def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def array(item, *, minimum=0):
    return {"type": "array", "items": item, "minItems": minimum}


def choice(*values):
    return {"enum": list(values)}


QUOTE = obj(block_id=TEXT, evidence_text=TEXT)
GROUNDED_QUOTE = obj(
    case_id=TEXT, chunk_id=TEXT, block_id=TEXT, evidence_text=TEXT,
    source_line={"type": "integer", "minimum": 1},
    start_char={"type": "integer", "minimum": 0}, end_char={"type": "integer", "minimum": 1},
    page=OPTIONAL_PAGE, printed_page=OPTIONAL_PAGE, paragraph_number=NULLABLE_TEXT,
)


def entity(evidence):
    return obj(
        entity_id=TEXT, name=TEXT, raw_entity_type=TEXT, canonical_entity_type=choice(*ENTITY_TYPES),
        description=TEXT, aliases=array(TEXT), source=evidence,
    )


def fact(evidence):
    return obj(
        fact_id=TEXT, description=TEXT,
        predicate=obj(raw_predicate=TEXT, predicate_description=TEXT),
        legal_status=choice(*LEGAL_STATUSES), attribution=NULLABLE_TEXT,
        polarity=choice("AFFIRMED", "NEGATED", "UNCERTAIN"),
        participants=array(obj(entity_id=TEXT, raw_role=TEXT, role_description=TEXT, source=evidence)),
        source=evidence,
    )


def relationship(evidence):
    return obj(
        source_fact_id=TEXT, target_fact_id=TEXT, canonical_relationship=choice(*FACT_LINKS),
        raw_relationship=TEXT, description=TEXT, source=evidence,
    )


def citation(evidence, **extra_fields):
    return obj(
        cited_case_title=TEXT, citation_reference=NULLABLE_TEXT, citation_treatment=NULLABLE_TEXT,
        source=evidence, **extra_fields,
    )


def graph_fields(evidence, **citation_fields):
    return {
        "entities": array(entity(evidence)),
        "facts": array(fact(evidence)),
        "fact_relationships": array(relationship(evidence)),
        "citations": array(citation(evidence, **citation_fields)),
    }


CHUNK_SCHEMA = obj(case_id=TEXT, chunk_id=TEXT, **graph_fields(array(QUOTE, minimum=1)))
FINAL_SCHEMA = obj(
    case_id=TEXT, case_title=TEXT, case_metadata={"type": "object"},
    **graph_fields(array(GROUNDED_QUOTE, minimum=1), cited_case_id=NULLABLE_TEXT, evidence_text=TEXT),
)
LINK_SCHEMA = obj(fact_relationships=array(relationship(array(QUOTE, minimum=1))))


def schema_issues(instance, schema) -> list[str]:
    from jsonschema import Draft202012Validator

    return [
        f"{'.'.join(map(str, error.absolute_path)) or '<root>'}: {error.message}"
        for error in Draft202012Validator(schema).iter_errors(instance)
    ]
