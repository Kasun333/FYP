"""Versioned JSON Schemas and shared ontology for extraction and validation."""

from __future__ import annotations

SCHEMA_VERSION = 2
ENTITY_TYPES = ("PERSON", "ORGANIZATION", "LOCATION", "STATUTE", "LEGAL_INSTRUMENT", "OBJECT", "OTHER")
FACT_LINKS = ("LEADS_TO", "RELATES_TO")
LEGAL_STATUSES = (
    "ALLEGED", "DENIED", "DISPUTED", "ADMITTED", "FOUND", "PROCEDURAL", "REPORTED", "UNCERTAIN",
)
EXPORT_ENTITY_TYPES = (*ENTITY_TYPES, "LEGAL_PROVISION", "GOVERNMENT_BODY", "COURT", "GROUP")
EXPORT_FACT_TYPES = ("DECISION", "CONTENTION", "STATE", "EVENT", "ACTION", "PROCEDURAL_EVENT", "LEGAL_ACTION", "OTHER")
EXPORT_SOURCE_TYPES = ("PETITIONER_ALLEGATION", "RESPONDENT_ARGUMENT", "COURT_FINDING", "NEUTRAL")
EXPORT_RELATION_TYPES = (
    "SUPPORTS", "PRECEDES", "LEADS_TO", "CONTRADICTS", "RESULTS_IN", "DEPENDS_ON", "CAUSES", "OPPOSED_BY",
)
EXPORT_TREATMENTS = ("RELIED_ON", "REFERRED_TO", "DISTINGUISHED", "FOLLOWED", "APPROVED", "CRITICISED", "DEPARTED_FROM", "OTHER")
EXPORT_LEGAL_STATUSES = ("ALLEGED", "ARGUED", "CHALLENGED", "COURT_FINDING", "COURT_INTERPRETATION",
                         "ESTABLISHED", "FILED", "ORDERED", "RECORDED", "UNDISPUTED", "VIOLATION_FOUND")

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


def entity(evidence, *, target_labels=False):
    return obj(
        entity_id=TEXT, name=TEXT, raw_entity_type=TEXT,
        canonical_entity_type=choice(*(EXPORT_ENTITY_TYPES if target_labels else ENTITY_TYPES)),
        description=TEXT, aliases=array({"type": "string"} if target_labels else TEXT), source=evidence,
    )


def fact(evidence, *, target_labels=False):
    labels = {
        "fact_type": choice(*EXPORT_FACT_TYPES),
        "source_type": choice(*EXPORT_SOURCE_TYPES),
        "export_legal_status": choice(*EXPORT_LEGAL_STATUSES),
    } if target_labels else {}
    return obj(
        fact_id=TEXT, description=TEXT,
        predicate=obj(raw_predicate=TEXT, predicate_description=TEXT),
        legal_status=choice(*LEGAL_STATUSES), attribution=NULLABLE_TEXT,
        polarity=choice("AFFIRMED", "NEGATED", "UNCERTAIN"),
        participants=array(obj(entity_id=TEXT, raw_role=TEXT, role_description=TEXT, source=evidence)),
        source=evidence, **labels,
    )


def relationship(evidence, *, target_labels=False):
    return obj(
        source_fact_id=TEXT, target_fact_id=TEXT, canonical_relationship=choice(*FACT_LINKS),
        raw_relationship=choice(*EXPORT_RELATION_TYPES) if target_labels else TEXT,
        description=TEXT, source=evidence,
    )


def citation(evidence, *, target_labels=False, **extra_fields):
    return obj(
        cited_case_title=TEXT, citation_reference=NULLABLE_TEXT,
        citation_treatment=choice(*EXPORT_TREATMENTS) if target_labels else NULLABLE_TEXT,
        source=evidence, **extra_fields,
    )


def graph_fields(evidence, *, target_labels=False, **citation_fields):
    return {
        "entities": array(entity(evidence, target_labels=target_labels)),
        "facts": array(fact(evidence, target_labels=target_labels)),
        "fact_relationships": array(relationship(evidence, target_labels=target_labels)),
        "citations": array(citation(evidence, target_labels=target_labels, **citation_fields)),
    }


QUOTE_ID = {"type": "string", "pattern": "^Q[1-9][0-9]*$"}
CHUNK_SCHEMA = obj(
    case_id=TEXT, chunk_id=TEXT,
    evidence=array(obj(quote_id=QUOTE_ID, block_id=TEXT, evidence_text=TEXT)),
    **graph_fields({**array(QUOTE_ID, minimum=1), "uniqueItems": True}),
)
FINAL_SCHEMA = obj(
    case_id=TEXT, case_title=TEXT, case_metadata={"type": "object"},
    **graph_fields(array(GROUNDED_QUOTE, minimum=1), cited_case_id=NULLABLE_TEXT, evidence_text=TEXT),
)
LINK_SCHEMA = obj(fact_relationships=array(relationship(array(QUOTE, minimum=1))))
TARGET_LINK_SCHEMA = obj(fact_relationships=array(relationship(array(QUOTE, minimum=1), target_labels=True)))
TARGET_GROUNDED_SCHEMA = obj(
    case_id=TEXT, case_title=TEXT, case_metadata={"type": "object"},
    **graph_fields(array(GROUNDED_QUOTE, minimum=1), target_labels=True, cited_case_id=NULLABLE_TEXT, evidence_text=TEXT),
)


def schema_issues(instance, schema) -> list[str]:
    from jsonschema import Draft202012Validator

    return [
        f"{'.'.join(map(str, error.absolute_path)) or '<root>'}: {error.message}"
        for error in Draft202012Validator(schema).iter_errors(instance)
    ]
