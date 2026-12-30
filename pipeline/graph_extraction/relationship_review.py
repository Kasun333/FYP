"""Correct clear relationship mistakes without discarding merged edges."""

import re

CAUSAL_LABELS = {"LEADS_TO", "RESULTS_IN", "CAUSES"}
BACKWARD_REASON = re.compile(r"\b(?:(?:is|was|were) (?:based on|supported by|caused by)|result(?:s|ed) from|because(?: of)?)\b", re.I)
FORWARD_REASON = re.compile(r"\b(?:led to|leads to|result(?:s|ed) in|caused|causes|supports?)\b", re.I)
CONSEQUENCE = re.compile(r"\b(?:therefore|consequently|accordingly|because|as a result|in the circumstances)\b", re.I)
SEQUENCE = re.compile(r"^(?:[\s\"“']*)(?:thereafter|subsequently|later)\b", re.I)
SUPPORT = re.compile(r"\b(?:supports?|corroborates?|confirms?)\b", re.I)
STOP_WORDS = {"that", "this", "from", "with", "which", "would", "could", "finding", "court"}
OUTCOME_FROM_REASON = re.compile(
    r"\b(?:(?:is|was|were) (?:the |a )?(?:consequence|result) of|follows? from)\b", re.I,
)
PART_WHOLE_CLAIM = re.compile(
    r"\b(?P<subject>\w+)\s+(?:forms?|formed|constitutes?|constituted|is|was)\s+"
    r"(?P<negative>not\s+)?part of (?:the\s+)?(?P<whole>\w+)\b", re.I,
)
CHUNK_FACT_ID = re.compile(r"(?<![\w:-])F[-_]?\d+(?![\w:-])")
SCOPED_FACT_ID = re.compile(r"(?<![\w:-])SLLR-[A-Za-z0-9-]+:F-[0-9a-f]{20}(?![\w:-])")


def scope_description_ids(description: str, chunk_facts: dict[str, str]) -> tuple[str, list[str]]:
    unresolved = []

    def replace(match: re.Match) -> str:
        local_id = match[0]
        if local_id in chunk_facts:
            return chunk_facts[local_id]
        unresolved.append(local_id)
        return "unresolved fact"

    return CHUNK_FACT_ID.sub(replace, description), list(dict.fromkeys(unresolved))


def final_description_ids(description: str, final_facts: dict[str, str]) -> str:
    return SCOPED_FACT_ID.sub(lambda match: final_facts.get(match[0], "unresolved fact"), description)


def terms(text: str) -> set[str]:
    # Match common variants such as dismissal/dismissed without matching short words.
    return {word[:5] for word in re.findall(r"\b\w{4,}\b", text.casefold()) if word not in STOP_WORDS}


def cite_for_fact(link: dict, fact: dict) -> list[dict]:
    offsets = {(q["start_char"], q["end_char"]) for q in fact["source"]}
    return [q for q in link["source"] if (q["start_char"], q["end_char"]) in offsets]


def favors(left: str, right: str, first: dict, second: dict) -> bool:
    first_words, second_words = terms(first["description"]), terms(second["description"])
    left_words, right_words = terms(left), terms(right)
    return (
        len(left_words & first_words) > len(left_words & second_words)
        and len(right_words & second_words) > len(right_words & first_words)
    )


def prioritize_evidence(link: dict, reason: dict, outcome: dict) -> None:
    sources = [outcome]
    sources.extend(q for q in link["source"] if q != outcome)
    if reason not in sources:
        sources.append(reason)
    link["source"] = sources


def states_outcome(quote: dict, reason: dict, outcome: dict) -> bool:
    text = quote["evidence_text"]
    marker = CONSEQUENCE.search(text)
    if marker is None:
        return False
    clause = text[:marker.start()] if marker.group().casefold() == "because" else text[marker.end():]
    outcome_terms = terms(outcome["description"]) - terms(reason["description"])
    return bool(outcome_terms & terms(clause))


def opposite_part_whole_claim(
    first: dict, second: dict, first_quotes: list[dict], second_quotes: list[dict],
) -> tuple[dict, dict] | None:
    if (
        first["source_type"] not in {"PETITIONER_ALLEGATION", "RESPONDENT_ARGUMENT"}
        or second["source_type"] != "COURT_FINDING"
    ):
        return None

    def claim(text: str):
        match = PART_WHOLE_CLAIM.search(text)
        if match:
            return match["subject"].casefold(), match["whole"].casefold(), bool(match["negative"])
        return None

    premise, holding = claim(first["description"]), claim(second["description"])
    if not premise or not holding or premise[:2] != holding[:2] or premise[2] == holding[2]:
        return None
    start = next((q for q in first_quotes if claim(q["evidence_text"]) == premise), None)
    end = next((q for q in second_quotes if claim(q["evidence_text"]) == holding), None)
    return (start, end) if start and end else None


def refine_evidenced_link(link: dict, first: dict, second: dict) -> list[str]:
    """Prefer the relation supported by the endpoint evidence and the connective."""
    if link["raw_relationship"] not in CAUSAL_LABELS | {"SUPPORTS"}:
        return []

    description = link["description"]
    connective = OUTCOME_FROM_REASON.search(description) or BACKWARD_REASON.search(description)
    first_quotes, second_quotes = cite_for_fact(link, first), cite_for_fact(link, second)
    both_judicial = all(
        f["source_type"] == "COURT_FINDING" and f["export_legal_status"] != "FILED"
        for f in (first, second)
    )

    if (
        connective and second_quotes
        and favors(description[:connective.start()], description[connective.end():], first, second)
    ):
        effect = next((q for q in first_quotes if states_outcome(q, second, first)), None)
        if effect:
            link["source_fact_id"], link["target_fact_id"] = link["target_fact_id"], link["source_fact_id"]
            prioritize_evidence(link, second_quotes[0], effect)
            reasons = ["The description and evidence put the stated reason before the consequence."]
            if both_judicial:
                link["raw_relationship"] = "SUPPORTS"
                reasons.append("The court's stated reason supports the disposition.")
            return reasons

    if link["raw_relationship"] not in CAUSAL_LABELS:
        return []

    contradiction = opposite_part_whole_claim(first, second, first_quotes, second_quotes)
    if contradiction:
        link["raw_relationship"] = "CONTRADICTS"
        link["description"] = "The court's finding contradicts the party's submission."
        prioritize_evidence(link, *contradiction)
        return ["The cited party submission and court finding make opposing claims about the same subject."]

    if both_judicial:
        for end in second_quotes:
            if not states_outcome(end, first, second):
                continue
            distance = 20 if "in the circumstances" in end["evidence_text"].casefold() else 500
            start = next((q for q in first_quotes if 0 <= end["start_char"] - q["end_char"] <= distance), None)
            if start:
                link["raw_relationship"] = "SUPPORTS"
                link["description"] = "The source finding provides a stated reason for the target ruling."
                prioritize_evidence(link, start, end)
                return ["The adjacent judgment passages state legal reasoning in support of a ruling."]

    # A model may cite only the later passage on a chronological link. Recover
    # the immediately preceding evidence from the source fact when present.
    for end in second_quotes:
        if not SEQUENCE.search(end["evidence_text"]) or CONSEQUENCE.search(end["evidence_text"]):
            continue
        start = next((q for q in first["source"] if q["block_id"] == end["block_id"]
                      and 0 <= end["start_char"] - q["end_char"] <= 20), None)
        if start:
            link["raw_relationship"] = "PRECEDES"
            link["description"] = "The event in the source fact preceded the event in the target fact."
            prioritize_evidence(link, start, end)
            return ["The later passage explicitly marks a sequence of events."]
    return []


def review_relationships(facts: list[dict], links: list[dict], *, evidence_based: bool = False) -> list[dict]:
    by_id = {fact["fact_id"]: fact for fact in facts}
    review = []
    for position, link in enumerate(links, 1):
        before = {key: link[key] for key in ("source_fact_id", "target_fact_id", "raw_relationship", "canonical_relationship")}
        first, second = by_id[link["source_fact_id"]], by_id[link["target_fact_id"]]
        description = link["description"]
        reasons = refine_evidenced_link(link, first, second) if evidence_based else []
        first, second = by_id[link["source_fact_id"]], by_id[link["target_fact_id"]]
        first_quotes, second_quotes = cite_for_fact(link, first), cite_for_fact(link, second)
        label = link["raw_relationship"]
        flags = []
        if label == "OPPOSED_BY" and SUPPORT.search(description):
            flags.append("Opposition label conflicts with the supporting description.")

        if label in CAUSAL_LABELS or label == "SUPPORTS":
            backward = OUTCOME_FROM_REASON.search(description) if evidence_based else None
            backward = backward or BACKWARD_REASON.search(description)
            cue = backward or FORWARD_REASON.search(description)
            if cue and first_quotes and second_quotes:
                left, right = description[:cue.start()], description[cue.end():]
                reversed_in_description = favors(left, right, first, second) if backward else favors(left, right, second, first)
                if reversed_in_description:
                    old_source_effect = next((q for q in first_quotes if CONSEQUENCE.search(q["evidence_text"])), None)
                    if old_source_effect and not evidence_based:
                        link["source_fact_id"], link["target_fact_id"] = link["target_fact_id"], link["source_fact_id"]
                        first, second = second, first
                        first_quotes, second_quotes = second_quotes, first_quotes
                        reasons.append("Reversed endpoints to put the stated reason before the consequence.")
                        if all(f["source_type"] == "COURT_FINDING" for f in (first, second)):
                            label = "SUPPORTS"
                            reasons.append("Classified a court's stated reasoning as support.")
                    else:
                        flags.append("Description appears to reverse the endpoints. The cited text needs review.")

            if label in CAUSAL_LABELS:
                grounded_consequence = first_quotes and any(CONSEQUENCE.search(q["evidence_text"]) for q in second_quotes)
                if evidence_based:
                    grounded_consequence = first_quotes and any(
                        states_outcome(q, first, second)
                        and ("in the circumstances" not in q["evidence_text"].casefold() or any(
                            0 <= q["start_char"] - preceding["end_char"] <= 20 for preceding in first_quotes
                        ))
                        for q in second_quotes
                    )
                if not grounded_consequence:
                    sequential = any(
                        SEQUENCE.search(end["evidence_text"]) and any(
                            q["block_id"] == end["block_id"] and 0 <= end["start_char"] - q["end_char"] <= 20
                            for q in first_quotes
                        ) for end in second_quotes
                    )
                    if sequential and not flags:
                        label = "PRECEDES"
                        reasons.append("The cited passages establish a sequence.")
                        # The former causal description would contradict the temporal label.
                        link["description"] = "The event in the source fact preceded the event in the target fact."
                    else:
                        flags.append("The cited passages do not clearly establish the proposed causal connection.")

        link["raw_relationship"] = label
        link["canonical_relationship"] = "LEADS_TO" if label in CAUSAL_LABELS else "RELATES_TO"
        after = {key: link[key] for key in before}
        if reasons or flags or after != before:
            row = {"position": position, "original": {**before, "description": description}, "final": after,
                   "corrections": reasons, "warnings": flags}
            if evidence_based:
                row["final"]["description"] = link["description"]
            review.append(row)
    return review
