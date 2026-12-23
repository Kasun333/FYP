"""Resolve repeated extractions conservatively within a single judgment."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from itertools import combinations, product
from pathlib import Path

from .common import Case, fingerprint, merged_graph_path, write_json
from .extract import LINK_PROMPT, ChatClient, model_blocks, read_cached, read_fact_prompt, save_cached
from .relationship_review import review_relationships, scope_description_ids
from .schema import LINK_SCHEMA, TARGET_LINK_SCHEMA
from .validate import ground_quote


def normalized(text: str | None) -> str:
    return " ".join(unicodedata.normalize("NFKC", text or "").casefold().split())


def title_key(title: str) -> str:
    return " ".join(re.findall(r"\w+", normalized(title)))


def span_key(quote: dict) -> tuple:
    return quote["block_id"], quote["start_char"], quote["end_char"]


def same_occurrence(first: dict, second: dict, *, text: str = "", mention: str = "") -> bool:
    for left, right in product(first["source"], second["source"]):
        if left["block_id"] != right["block_id"]:
            continue
        start = max(left["start_char"], right["start_char"])
        end = min(left["end_char"], right["end_char"])
        if start >= end:
            continue
        if mention:
            if re.search(rf"(?<!\w){re.escape(mention)}(?!\w)", normalized(text[start:end])):
                return True
        elif span_key(left) == span_key(right):
            return True
    return False


def combine_sources(record: dict, addition: dict) -> None:
    known = {span_key(quote) for quote in record["source"]}
    for quote in addition["source"]:
        key = span_key(quote)
        if key not in known:
            record["source"].append(quote)
            known.add(key)


def stable_id(case_id: str, kind: str, chunk_id: str, temporary_id: str) -> str:
    return f"{case_id}:{kind}-{fingerprint([chunk_id, temporary_id])[:20]}"


def merge_entities(case: Case, chunks: list[dict], mapping: dict) -> tuple[dict, dict, list[dict]]:
    entities = {}
    mentions = defaultdict(list)
    by_name = defaultdict(list)
    for chunk in chunks:
        chunk_id = chunk["chunk_id"]
        used = set()
        local_names = defaultdict(list)
        for entity in chunk["entities"]:
            local_names[normalized(entity["name"])].append(entity)
        for entity in chunk["entities"]:
            name = normalized(entity["name"])
            ambiguous = any(
                other is not entity and same_occurrence(entity, other, text=case.text, mention=name)
                for other in local_names[name]
            )
            matches = [
                identifier for identifier in by_name[name]
                if not ambiguous and identifier not in used
                and entities[identifier]["canonical_entity_type"] == entity["canonical_entity_type"]
                and same_occurrence(entities[identifier], entity, text=case.text, mention=name)
            ]
            temporary_id = entity["entity_id"]
            if len(matches) == 1:
                identifier = matches[0]
                existing = entities[identifier]
                aliases = [*existing["aliases"], entity["name"], *entity["aliases"]]
                existing["aliases"] = list(dict.fromkeys(alias for alias in aliases if alias != existing["name"]))
                combine_sources(existing, entity)
            else:
                identifier = stable_id(case.case_id, "E", chunk_id, temporary_id)
                entities[identifier] = {**entity, "entity_id": identifier, "source": list(entity["source"])}
                by_name[name].append(identifier)
            used.add(identifier)
            mapping[chunk_id]["entities"][temporary_id] = identifier
            mentions[identifier].append({"chunk_id": chunk_id, **entity})

    by_surface_form = defaultdict(set)
    for identifier, entity in entities.items():
        for name in (entity["name"], *entity["aliases"]):
            by_surface_form[normalized(name)].add(identifier)
    review = [
        {"shared_name_or_alias": name, "entity_ids": sorted(ids)}
        for name, ids in sorted(by_surface_form.items()) if name and len(ids) > 1
    ]
    return entities, mentions, review


def participant_key(participant: dict) -> tuple:
    return (
        participant["entity_id"], normalized(participant["raw_role"]),
        normalized(participant["role_description"]),
    )


def fact_key(fact: dict) -> tuple:
    return (
        normalized(fact["description"]), normalized(fact["predicate"]["raw_predicate"]),
        fact["legal_status"], normalized(fact["attribution"]), fact["polarity"],
        tuple(sorted({participant_key(p) for p in fact["participants"]})),
        fact.get("fact_type"), fact.get("source_type"), fact.get("export_legal_status"),
    )


def merge_facts(case: Case, chunks: list[dict], mapping: dict) -> tuple[dict, dict, list[dict]]:
    facts = {}
    chunks_for_fact = defaultdict(set)
    by_signature = defaultdict(list)
    facts_by_block = defaultdict(set)
    for chunk in chunks:
        chunk_id = chunk["chunk_id"]
        candidates = []
        for fact in chunk["facts"]:
            candidate = {
                **fact,
                "source": list(fact["source"]),
                "participants": [
                    {**p, "entity_id": mapping[chunk_id]["entities"][p["entity_id"]], "source": list(p["source"])}
                    for p in fact["participants"]
                ],
            }
            candidates.append(candidate)
        local_signatures = defaultdict(list)
        for candidate in candidates:
            local_signatures[fact_key(candidate)].append(candidate)
        for candidate in candidates:
            signature = fact_key(candidate)
            ambiguous = any(
                other is not candidate and same_occurrence(candidate, other)
                for other in local_signatures[signature]
            )
            matches = [
                identifier for identifier in by_signature[signature]
                if not ambiguous and chunk_id not in chunks_for_fact[identifier]
                and same_occurrence(facts[identifier], candidate)
            ]
            temporary_id = candidate["fact_id"]
            if len(matches) == 1:
                identifier = matches[0]
                existing = facts[identifier]
                combine_sources(existing, candidate)
                participants = {participant_key(p): p for p in existing["participants"]}
                for participant in candidate["participants"]:
                    combine_sources(participants[participant_key(participant)], participant)
            else:
                identifier = stable_id(case.case_id, "F", chunk_id, temporary_id)
                facts[identifier] = {**candidate, "fact_id": identifier}
                by_signature[signature].append(identifier)
            chunks_for_fact[identifier].add(chunk_id)
            mapping[chunk_id]["facts"][temporary_id] = identifier
            for quote in candidate["source"]:
                facts_by_block[quote["block_id"]].add(identifier)

    review_pairs = set()
    for ids in facts_by_block.values():
        for first, second in combinations(sorted(ids), 2):
            if (
                chunks_for_fact[first].isdisjoint(chunks_for_fact[second])
                and same_occurrence(facts[first], facts[second])
                and facts[first]["legal_status"] == facts[second]["legal_status"]
                and facts[first]["polarity"] == facts[second]["polarity"]
                and (
                    normalized(facts[first]["description"]) == normalized(facts[second]["description"])
                    or normalized(facts[first]["predicate"]["raw_predicate"])
                    == normalized(facts[second]["predicate"]["raw_predicate"])
                )
            ):
                review_pairs.add((first, second))
    return facts, chunks_for_fact, [{"fact_ids": list(pair)} for pair in sorted(review_pairs)]


def add_relationship(links: dict, relation: dict, *, description_facts: dict | None = None) -> dict | None:
    key = (
        relation["source_fact_id"], relation["target_fact_id"], relation["canonical_relationship"],
        normalized(relation["raw_relationship"]), normalized(relation["description"]),
    )
    if key in links:
        combine_sources(links[key], relation)
        return None

    links[key] = {**relation, "source": list(relation["source"])}
    if description_facts is not None:
        original = relation["description"]
        scoped, unresolved = scope_description_ids(original, description_facts)
        if scoped != original:
            links[key]["description"] = scoped
            return {"position": len(links), "original_description": original,
                    "merged_description": scoped, "unresolved_chunk_fact_ids": unresolved}
    return None


def merge_citations(chunks: list[dict], case: Case, rows: list[dict]) -> list[dict]:
    cases_by_title = defaultdict(set)
    for row in rows:
        cases_by_title[title_key(row["case_name"])].add(row["case_id"])
    citations = {}
    for chunk in chunks:
        for citation in chunk["citations"]:
            title = title_key(citation["cited_case_title"])
            matches = cases_by_title[title] if title else set()
            cited_case_id = next(iter(matches)) if len(matches) == 1 and case.case_id not in matches else None
            key = (
                cited_case_id or title or citation["cited_case_title"],
                normalized(citation["citation_reference"]), normalized(citation["citation_treatment"]),
            )
            if key in citations:
                combine_sources(citations[key], citation)
            else:
                citations[key] = {
                    **citation, "cited_case_id": cited_case_id, "source": list(citation["source"]),
                    "evidence_text": citation["source"][0]["evidence_text"],
                }
    return list(citations.values())


def cross_chunk_candidates(
    facts: dict, chunks_for_fact: dict, chunk_blocks: dict, links: dict,
) -> list[dict]:
    already_linked = {frozenset(key[:2]) for key in links}
    positions = {identifier: min(q["start_char"] for q in f["source"]) for identifier, f in facts.items()}
    groups = []
    for left, right in zip(chunk_blocks, list(chunk_blocks)[1:]):
        left_ids = sorted(
            (identifier for identifier, chunks in chunks_for_fact.items() if left in chunks and right not in chunks),
            key=lambda identifier: (positions[identifier], identifier),
        )[-4:]
        right_ids = sorted(
            (identifier for identifier, chunks in chunks_for_fact.items() if right in chunks and left not in chunks),
            key=lambda identifier: (positions[identifier], identifier),
        )[:4]
        pairs = [
            [first, second] for first, second in product(left_ids, right_ids)
            if chunks_for_fact[first].isdisjoint(chunks_for_fact[second])
            and frozenset((first, second)) not in already_linked
        ]
        if pairs:
            groups.append({"chunk_ids": [left, right], "fact_pairs": pairs})
    return groups


def verify_cross_chunk_links(
    client: ChatClient, case: Case, facts: dict, chunk_blocks: dict, group: dict,
) -> list[dict]:
    left, right = group["chunk_ids"]
    block_owners = {block_id: chunk for chunk in (right, left) for block_id in chunk_blocks[chunk]}
    blocks = {block_id: chunk_blocks[owner][block_id] for block_id, owner in block_owners.items()}
    ordered_blocks = dict(sorted(blocks.items(), key=lambda item: item[1]["start_char"]))
    ids = dict.fromkeys(identifier for pair in group["fact_pairs"] for identifier in pair)
    payload = {
        "case_id": case.case_id,
        "chunk_ids": [left, right],
        "fact_pairs": group["fact_pairs"],
        "facts": [
            {
                key: facts[identifier][key]
                for key in ("fact_id", "description", "legal_status", "attribution", "polarity")
            }
            for identifier in ids
        ],
        "blocks": model_blocks(case, ordered_blocks),
    }
    target_labels = client.settings.target_labels
    schema = TARGET_LINK_SCHEMA if target_labels else LINK_SCHEMA
    prompt = read_fact_prompt(LINK_PROMPT, client.settings) if target_labels else LINK_PROMPT.read_text(encoding="utf-8")
    input_sha256 = fingerprint([client.model_digest, prompt, schema, payload])
    label = f"links_{left}_{right}"
    cache_path = client.case_dir / "extracted" / f"{label}.{input_sha256}.json"
    cached = read_cached(client, cache_path, input_sha256)
    if cached is not None:
        return cached["fact_relationships"]

    allowed = {frozenset(pair) for pair in group["fact_pairs"]}

    def check(response: dict) -> dict:
        for link in response["fact_relationships"]:
            if frozenset((link["source_fact_id"], link["target_fact_id"])) not in allowed:
                raise ValueError("Relationship endpoints were not a supplied candidate pair.")
            for quote in link["source"]:
                if quote["block_id"] not in block_owners:
                    raise ValueError(f"Unknown evidence block: {quote['block_id']}")
            link["source"] = [
                ground_quote(case, block_owners[q["block_id"]], blocks, q) for q in link["source"]
            ]
        return response

    print(f"Checking fact relationships across {left} and {right}", flush=True)
    response = client.generate(label, prompt, payload, schema, check)
    return save_cached(cache_path, input_sha256, response)["fact_relationships"]


def merge_case(
    case: Case, chunks: list[dict], chunk_blocks: dict, rows: list[dict], case_dir: Path,
    verifier: ChatClient | None = None, *, graph_path: Path | None = None, refine_links: bool = False,
    evidence_based_links: bool = False, remap_description_ids: bool = False,
) -> tuple[dict, dict]:
    if [(chunk["case_id"], chunk["chunk_id"]) for chunk in chunks] != [
        (case.case_id, chunk_id) for chunk_id in chunk_blocks
    ]:
        raise ValueError("Merge expects every extracted chunk for the selected case, in manifest order.")
    mapping = {chunk["chunk_id"]: {"entities": {}, "facts": {}} for chunk in chunks}
    entities, mentions, entity_review = merge_entities(case, chunks, mapping)
    facts, chunks_for_fact, fact_review = merge_facts(case, chunks, mapping)
    relationships = {}
    description_id_changes = []
    for chunk in chunks:
        chunk_id = chunk["chunk_id"]
        chunk_facts = mapping[chunk_id]["facts"]
        for link in chunk["fact_relationships"]:
            change = add_relationship(relationships, {
                **link,
                **{key: chunk_facts[link[key]] for key in ("source_fact_id", "target_fact_id")},
            }, description_facts=chunk_facts if remap_description_ids else None)
            if change:
                description_id_changes.append({"chunk_id": chunk_id, **change})
    groups = cross_chunk_candidates(facts, chunks_for_fact, chunk_blocks, relationships)
    for group in groups:
        group["status"] = "needs_review"
        if verifier is not None:
            accepted = verify_cross_chunk_links(verifier, case, facts, chunk_blocks, group)
            for link in accepted:
                change = add_relationship(relationships, link, description_facts={} if remap_description_ids else None)
                if change:
                    description_id_changes.append(change)
            group["status"] = "model_checked"
            group["accepted_relationships"] = accepted
    review = {
        "case_id": case.case_id,
        "entity_identity_candidates": entity_review,
        "fact_duplicate_candidates": fact_review,
        "cross_chunk_candidates": groups,
    }
    graph = {
        "case_id": case.case_id,
        "case_title": case.title,
        "case_metadata": case.metadata,
        "entities": list(entities.values()),
        "facts": list(facts.values()),
        "fact_relationships": list(relationships.values()),
        "citations": merge_citations(chunks, case, rows),
    }
    if refine_links:
        relationship_review = review_relationships(
            graph["facts"], graph["fact_relationships"], evidence_based=evidence_based_links,
        )
        report = {
            "case_id": case.case_id, "relationships_reviewed": len(graph["fact_relationships"]),
            "entries": relationship_review,
        }
        if remap_description_ids:
            report["description_id_changes"] = description_id_changes
        write_json(case_dir / "review" / "relationship_review.json", report)
    write_json(case_dir / "merged" / "entity_registry.json", {
        "case_id": case.case_id,
        "entities": [{"entity_id": key, "mentions": values} for key, values in mentions.items()],
    })
    write_json(case_dir / "merged" / "id_mapping.json", {"case_id": case.case_id, "chunks": mapping})
    write_json(case_dir / "review" / "merge_review.json", review)
    if graph_path is None:
        graph_path = merged_graph_path(case_dir, case.case_id, case.metadata.get("source_file"))
    write_json(graph_path, graph)
    return graph, review
