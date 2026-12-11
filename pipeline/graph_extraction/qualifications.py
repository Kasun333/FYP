"""Preserve an explicit judicial condition and the finding that it was unproved."""

import re

from .fact_labels import PARTY_STATEMENT

UNPROVED_CONDITION = re.compile(
    r"\b(?:position|outcome|result)\s+(?:might|may|could)\s+(?:have been|be)\s+different\b"
    r".*?\b(?:if|had it been shown|had there been)\b"
    r".*?\bno (?:material|evidence) before (?:us|(?:the )?court)\b",
    re.IGNORECASE | re.DOTALL,
)
ENDORSEMENT = re.compile(r"\bendorse(?:d|ment)\b", re.IGNORECASE)
ABSENT_EVIDENCE = re.compile(r"\bno (?:material|evidence)\b", re.IGNORECASE)
QUALIFICATION_PREDICATE = {
    "raw_predicate": "conditional_qualification",
    "predicate_description": "The court identified a condition that might change the outcome and found no material establishing it.",
}


def preserve_unproved_conditions(graph: dict, quotes: dict) -> list[dict]:
    """Keep both halves of a single, verbatim passage when the model missed one."""
    identifiers = {fact["fact_id"] for fact in graph["facts"]}
    changes = []
    for passage_id, quote in quotes.items():
        evidence = quote["evidence_text"]
        if not UNPROVED_CONDITION.search(evidence) or PARTY_STATEMENT.search(evidence):
            continue
        related = [fact for fact in graph["facts"] if fact["source_type"] == "COURT_FINDING" and quote in fact["source"]]
        if any(UNPROVED_CONDITION.search(fact["description"]) for fact in related):
            continue
        # A partial endorsement finding supported solely by this passage can
        # be restored in place without changing its ID or other references.
        partial = next((
            fact for fact in related if fact["source"] == [quote] and ENDORSEMENT.search(evidence)
            and ENDORSEMENT.search(fact["description"]) and ABSENT_EVIDENCE.search(fact["description"])
        ), None)
        if partial is not None:
            original = {key: partial[key] for key in ("description", "predicate", "polarity")}
            partial.update(description=evidence, predicate=QUALIFICATION_PREDICATE.copy(), polarity="UNCERTAIN")
            changes.append({"fact_id": partial["fact_id"], "passage_id": passage_id,
                            "action": "restored", "original": original})
            continue
        identifier = f"qualification-{quote['start_char']}"
        while identifier in identifiers:
            identifier += "_"
        identifiers.add(identifier)
        graph["facts"].append({
            "fact_id": identifier, "description": evidence,
            "predicate": QUALIFICATION_PREDICATE.copy(),
            "legal_status": "FOUND", "attribution": "Court", "polarity": "UNCERTAIN",
            "participants": [], "source": [quote], "fact_type": "STATE",
            "source_type": "COURT_FINDING", "export_legal_status": "COURT_INTERPRETATION",
        })
        changes.append({"fact_id": identifier, "passage_id": passage_id, "action": "added"})
    return changes
