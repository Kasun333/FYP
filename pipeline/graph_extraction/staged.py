"""Extract one chunk at a time using the v9 prompts and known reference IDs."""

from __future__ import annotations

from .chunking import estimate_tokens
from .common import Case, digest, fingerprint, write_json
from .extract import (
    PROMPT_DIR, RECORD_RETRY_HINT, TARGET_PASSAGE_SCHEMA, Ollama, PassageRecoveryNeeded, cached_stage, ground_passages,
    needs_passage_recovery, passage_index, read_cached, review_coverage, save_cached, start_extraction,
)
from .qualifications import preserve_unproved_conditions
from .relationship_review import CAUSAL_LABELS
from .schema import array, choice, citation, entity, fact, obj, relationship

ENTITY_PROMPT = PROMPT_DIR / "entities_v9.txt"
FACT_PROMPT = PROMPT_DIR / "facts_v9.txt"
COVERAGE_PROMPT = PROMPT_DIR / "coverage_v9.txt"
LINK_PROMPT = PROMPT_DIR / "links_v9.txt"
FACT_WINDOW_TOKENS = 400


def source_ids(quotes: dict) -> dict:
    return {**array(choice(*quotes), minimum=1), "uniqueItems": True}


def extract_entities(client: Ollama, payload: dict, quotes: dict, prompt: str) -> dict:
    sources = source_ids(quotes)
    fields = entity(sources, target_labels=True)["properties"]
    del fields["entity_id"]
    schema = obj(citations=array(citation(sources, target_labels=True)), entities=array(obj(**fields)))

    def check(result: dict) -> dict:
        for number, record in enumerate(result["entities"], 1):
            record["entity_id"] = f"E{number}"
        graph = {**result, "facts": [], "fact_relationships": []}
        return ground_passages(result, quotes, graph, check_labels=False)

    return cached_stage(
        client, f"{payload['chunk_id']}_entities", prompt, payload, schema, check,
        length_retry_hint=RECORD_RETRY_HINT,
    )


def fact_windows(quotes: dict) -> list[list[str]]:
    """Partition only the extraction targets. Each request retains the full context."""
    costs = {key: estimate_tokens(quote["evidence_text"]) for key, quote in quotes.items()}
    limit = min(FACT_WINDOW_TOKENS, sum(costs.values()) // 2)
    windows = []
    current = []
    used = 0
    for key, cost in costs.items():
        if current and used + cost > limit:
            windows.append(current)
            current = []
            used = 0
        current.append(key)
        used += cost
    if current:
        windows.append(current)
    return windows


def extract_facts(client: Ollama, payload: dict, quotes: dict, graph: dict, prompt: str) -> list[dict]:
    key = f"{payload['chunk_id']}_facts"
    entities = [
        {field: record[field] for field in ("entity_id", "name", "aliases", "canonical_entity_type")}
        for record in graph["entities"]
    ]
    fields = fact(source_ids(quotes), target_labels=True)["properties"]
    del fields["fact_id"]
    participants = fields["participants"]
    if entities:
        participants["items"]["properties"]["entity_id"] = choice(*(row["entity_id"] for row in entities))
    else:
        participants["maxItems"] = 0
    schema = obj(facts=array(obj(**fields)))

    def request(name: str, targets: list[str], *, can_split: bool) -> dict:
        start = len(graph["facts"]) + 1
        data = {**payload, "entities": entities, "target_passages": targets}

        def check(result: dict) -> dict:
            for number, record in enumerate(result["facts"], start):
                if record["source"][0] not in targets:
                    raise ValueError("Start each fact's source with its primary target passage ID.")
                record["fact_id"] = f"F{number}"
            combined = {**graph, "facts": graph["facts"] + result["facts"]}
            return ground_passages(result, quotes, combined, check_labels=False)

        # A later group's local IDs depend on the number of facts accepted before it.
        response = cached_stage(
            client, name, prompt, data, schema, check, cache_context=start, allow_passage_recovery=can_split,
            length_retry_hint=None if can_split else RECORD_RETRY_HINT,
        )
        graph["facts"].extend(response["result"]["facts"])
        return response

    if len(quotes) < 2 or not needs_passage_recovery(client, key):
        try:
            return [request(key, list(quotes), can_split=len(quotes) > 1)]
        except PassageRecoveryNeeded:
            pass

    windows = fact_windows(quotes)
    print(f"Recovering {key} in {len(windows)} passage groups with the same entities.", flush=True)
    return [
        request(f"{key}_{index:02d}", targets, can_split=False)
        for index, targets in enumerate(windows, 1)
    ]


def extract_links(client: Ollama, payload: dict, quotes: dict, graph: dict, prompt: str) -> dict:
    by_offset = {quote["start_char"]: key for key, quote in quotes.items()}
    facts = [
        {
            **{field: row[field] for field in ("fact_id", "description", "source_type", "polarity", "attribution")},
            "passage_ids": [by_offset[quote["start_char"]] for quote in row["source"]],
        }
        for row in graph["facts"]
    ]
    endpoints = choice(*(row["fact_id"] for row in facts))
    fields = relationship(source_ids(quotes), target_labels=True)["properties"]
    del fields["canonical_relationship"]
    fields.update(source_fact_id=endpoints, target_fact_id=endpoints)
    schema = obj(fact_relationships=array(obj(**fields)))

    def check(result: dict) -> dict:
        for link in result["fact_relationships"]:
            causal = link["raw_relationship"] in CAUSAL_LABELS
            link["canonical_relationship"] = "LEADS_TO" if causal else "RELATES_TO"
        return ground_passages(result, quotes, {**graph, **result}, check_labels=False)

    return cached_stage(
        client, f"{payload['chunk_id']}_links", prompt, {**payload, "facts": facts},
        schema, check, length_retry_hint=RECORD_RETRY_HINT,
    )


def extract_staged_chunks(client: Ollama, case: Case, manifest: dict, all_blocks: dict) -> list[dict]:
    prompts = {
        path: path.read_text(encoding="utf-8")
        for path in (ENTITY_PROMPT, FACT_PROMPT, COVERAGE_PROMPT, LINK_PROMPT)
    }
    run, _ = start_extraction(client, manifest, {
        "prompt": ENTITY_PROMPT.name,
        "prompt_hashes": {path.name: digest(text.encode("utf-8")) for path, text in prompts.items()},
        "base_schema_sha256": fingerprint(TARGET_PASSAGE_SCHEMA),
        "fact_window_tokens": FACT_WINDOW_TOKENS,
        "length_retry_hint_sha256": fingerprint(RECORD_RETRY_HINT),
    })
    coverage_dir = client.case_dir / "reports" / "coverage"
    coverage_dir.mkdir(exist_ok=True)
    results = []
    for index, entry in enumerate(manifest["chunks"], 1):
        chunk_id = entry["chunk_id"]
        path = client.case_dir / "extracted" / f"{chunk_id}.json"
        checksum = fingerprint([run, entry])
        cached = read_cached(client, path, checksum)
        progress = f"{chunk_id} ({index}/{len(manifest['chunks'])})"
        if cached is not None:
            print(f"Reusing {progress}", flush=True)
            results.append(cached)
            continue

        print(f"Extracting {progress}", flush=True)
        blocks, quotes = passage_index(case, chunk_id, all_blocks[chunk_id])
        identity = {"case_id": case.case_id, "case_title": case.title, "chunk_id": chunk_id}
        payload = {**identity, "blocks": blocks}
        first = extract_entities(client, payload, quotes, prompts[ENTITY_PROMPT])
        graph = {
            "case_id": case.case_id, "chunk_id": chunk_id, **first["result"],
            "facts": [], "fact_relationships": [],
        }
        responses = [first]
        responses.extend(extract_facts(client, payload, quotes, graph, prompts[FACT_PROMPT]))
        review, additions = review_coverage(client, identity, blocks, quotes, graph, prompts[COVERAGE_PROMPT])
        responses.extend(additions)
        review["grounded_qualifications"] = preserve_unproved_conditions(graph, quotes)
        write_json(coverage_dir / path.name, review)
        if len(graph["facts"]) >= 2:
            links = extract_links(client, payload, quotes, graph, prompts[LINK_PROMPT])
            responses.append(links)
            graph.update(links["result"])
        results.append(save_cached(path, checksum, {
            "result": graph,
            "raw_responses": [
                {field: response[field] for field in ("raw_file", "raw_sha256")} for response in responses
            ],
        }))
    return results
