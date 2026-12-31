"""Take temporary IDs, such as E1, out of the fact descriptions before the chunks are merged.

A small model sometimes writes "the petitioner (E1)" or "the arrest of E1". Each chunk numbers its own entities, and the
merge gives them new numbers, so an ID left in a sentence would point to another entity in the final graph.
"""

import re

ID = r"[EFQ]\d{1,3}"
# "(E1)", "[E1, E2]" and "(E1 and E2)". The name is already in the sentence, so the brackets can go.
BRACKETS = re.compile(rf"\s*[(\[]\s*{ID}(?:\s*(?:,|;|/|&|and)\s*{ID})*\s*[)\]]")
SINGLE = re.compile(rf"(?<![\w./-]){ID}(?![\w/-]|\.\d)")


def clean_description(text: str, names: dict[str, str], printed: str) -> tuple[str, list[str]]:
    """Return the text with names in place of IDs, and the IDs that need a manual check.

    names maps the entity IDs the model used to entity names. An ID that is also printed in the judgment can be an
    exhibit, such as "the letter marked E1", so it is kept."""
    if not SINGLE.search(text):
        return text, []
    exhibits = set(SINGLE.findall(printed))
    checks = []

    def drop(match: re.Match) -> str:
        return match[0] if exhibits.intersection(re.findall(ID, match[0])) else ""

    def rename(match: re.Match) -> str:
        name = names.get(match[0])
        if match[0] in exhibits or not name:
            checks.append(match[0])
            return match[0]
        return name

    text = BRACKETS.sub(drop, text)
    for identifier in set(SINGLE.findall(text)) - exhibits:
        if name := names.get(identifier):  # The name can already be there: "Danny, E1", "E1 Danny" or "E1 (Danny)".
            name = re.escape(name)
            text = re.sub(rf"(?<!\w)({name}),?\s+{identifier}(?!\w)|(?<![\w./-]){identifier}\s+(?:({name})(?!\w)|\(({name})\))",
                          lambda match: match[1] or match[2] or match[3], text, flags=re.I)
    return SINGLE.sub(rename, text).strip(), list(dict.fromkeys(checks))


def clean_chunks(chunks: list[dict], reviews: list[dict], texts: dict[str, str]) -> tuple[list[dict], int, list[str]]:
    """Return copies of the chunks with clean text, the number of facts changed, and the IDs to check.

    Descriptions, attributions and roles are cleaned. Quotes from the judgment are never changed."""
    cleaned, changed, checks = [], 0, []
    for chunk, review in zip(chunks, reviews, strict=True):
        printed = texts[chunk["chunk_id"]]
        exhibits = set(SINGLE.findall(printed))
        saved = {row["entity_id"]: row["name"] for row in chunk["entities"]}
        # The saved chunk can have other numbers than the model reply that the sentences came from.
        renumbered = review.get("temporary_ids", {}).get("entities", {})
        first = {old: saved[new] for old, new in renumbered.items() if new in saved} or saved
        added = set(review.get("added_fact_ids", []))  # These replies already used the saved numbers.

        def clean(record: dict, fields: tuple, names: dict, label: str) -> dict:
            result = dict(record)
            for field in fields:
                if result.get(field):
                    result[field], unclear = clean_description(result[field], names, printed)
                    checks.extend(f"{chunk['chunk_id']} {label}: {identifier} was kept in {field}" for identifier in unclear)
            return result

        entities = []
        for row in chunk["entities"]:
            aliases = [alias for alias in row["aliases"] if not re.fullmatch(ID, alias.strip()) or alias.strip() in exhibits]
            entities.append({**clean(row, ("description",), first, row["entity_id"]), "aliases": aliases})
        facts = []
        for row in chunk["facts"]:
            identifier = row["fact_id"]
            names = saved if identifier in added else first
            fact = clean(row, ("description", "attribution"), names, identifier)
            fact["predicate"] = clean(row["predicate"], ("predicate_description",), names, identifier)
            fact["participants"] = [clean(party, ("role_description",), names, identifier) for party in row["participants"]]
            changed += fact != row
            facts.append(fact)
        cleaned.append({**chunk, "entities": entities, "facts": facts})
    return cleaned, changed, checks
