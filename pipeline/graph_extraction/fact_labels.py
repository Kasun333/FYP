"""Check clear attribution and polarity errors against grounded fact text."""

import re

PARTY_STATEMENT = re.compile(
    r"\b(?:submitted|argued|contended|on (?:his|her|their) behalf|"
    r"counsel\s+(?:for\b.{0,80}?\s+)?(?:referred|stated|submitted)|"
    r"(?:petitioner|respondent|appellant|applicant)\s+(?:states?|allege[sd]?|claimed|denied)|"
    r"affidavit\b.{0,100}?\b(?:stat(?:e[sd]?|ing)|alleg(?:es?|ed|ing)))\b",
    re.IGNORECASE | re.DOTALL,
)
COURT_STATEMENT = re.compile(
    r"\b(?:held(?=\s*:)|it appears to us|in our view|we\s+(?:find|hold|conclude|"
    r"are of the view|accept|agree|reject|do not)|(?:the )?court\s+(?:finds?|found|held|holds|"
    r"concludes?|concluded|orders?|ordered|accepted|rejected))\b",
    re.IGNORECASE,
)
NEGATIVE_WORDING = re.compile(
    r"\b(?:no|not|never|neither|nor|cannot|unable|without|absence|absent|lack(?:ed|s|ing)?|"
    r"fail(?:ed|s)?\s+to|refus(?:e[sd]?|ing)\s+to|den(?:y|ies|ied)\s+(?:that|having)|"
    r"non[- ](?:payment|compliance|receipt|attendance))\b|n['’]t\b",
    re.IGNORECASE,
)
COURT_ATTRIBUTION = re.compile(r"^(?:the\s+)?court[ _]+(?:finding|holding|conclusion)\b", re.IGNORECASE)


def fact_label_issues(facts: list[dict]) -> list[str]:
    issues = []
    for fact in facts:
        identifier = fact["fact_id"]
        description = fact["description"]
        evidence = [quote["evidence_text"] for quote in fact["source"]]
        claims_court_finding = (
            fact["legal_status"] == "FOUND"
            or COURT_STATEMENT.search(description)
            or COURT_ATTRIBUTION.match(fact["attribution"] or "")
        )
        if claims_court_finding and all(
            PARTY_STATEMENT.search(text) and not COURT_STATEMENT.search(text) for text in evidence
        ):
            issues.append(
                f"{identifier}: evidence reports a party's position. Use the party as attribution and "
                "describe what they submitted, or cite the court's own ruling."
            )
        if fact["polarity"] == "NEGATED" and not NEGATIVE_WORDING.search(description):
            issues.append(
                f"{identifier}: NEGATED needs an explicit denial, absence or non-occurrence in the "
                "central proposition. Use AFFIRMED for a filing, receipt or dismissal that occurred."
            )
    return issues
