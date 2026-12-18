"""Resume a compatible, interrupted v16 run and bound fact generation in v17."""

from __future__ import annotations

from copy import copy, deepcopy
from functools import partial
from pathlib import Path

from .common import digest, fingerprint, read_json, write_bytes, write_json
from .extract import (
    PASSAGE_SOURCE, RECORD_RETRY_HINT, RECOVERY_PROMPT, PassageRecoveryNeeded, RepeatedFactsError,
    cached_stage, ground_passages, needs_passage_recovery, read_cached, read_fact_prompt,
    recover_chunk, save_cached,
)
from .schema import array, choice, entity, obj

FACT_RULES = """Read the supplied passages once, in order. Emit each distinct proposition once.
Keep different people, examples, dates, speakers, denials and qualifications distinct.
Combine the details of one example where possible. Never restart the list or paraphrase
earlier facts as new records. Do not use fact IDs in descriptions. Finish the JSON as soon
as all supported facts are covered. Use only the supplied passage IDs for evidence."""
WINDOW_RULES = """Only the passages in blocks are extraction targets. The surrounding text
helps identify speakers and pronouns. Never extract a separate fact from surrounding text."""
SINGLE_RULES = """This is one passage. Give a compact account of its material events.
Group related details by actor, preserving all qualifications. Use each participant only
once per role. Stop after covering this passage. No restatements or commentary."""
WINDOW_SIZE = 8
WINDOW_LIMIT = 12
POLICY = fingerprint([FACT_RULES, WINDOW_RULES, SINGLE_RULES, WINDOW_SIZE, WINDOW_LIMIT])


def _copy_checkpoint(client, source, old_path, new_path, old_key, new_key, *, coverage=None):
    """Check the original hashes before publishing a self-contained v17 checkpoint."""
    if new_path.exists():
        read_cached(client, new_path, new_key)
        return
    old = copy(client)
    old.case_dir = source
    cached = read_cached(old, old_path, old_key, include_response=True)
    if cached is None:
        raise ValueError(f"Missing v16 checkpoint: {old_path}")
    for raw in cached.get("raw_responses", [cached]):
        rel = Path(raw["raw_file"])
        if rel.parts[:2] != ("raw_outputs", "qwen") or ".." in rel.parts:
            raise ValueError(f"Invalid archived response path: {rel}")
        data = (source / rel).read_bytes()
        if digest(data) != raw["raw_sha256"]:
            raise ValueError(f"Archived response changed while reading {rel}")
        dest = client.case_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        write_bytes(dest, data)
    if coverage is not None:
        write_json(client.case_dir / "reports" / "coverage" / new_path.name, coverage)
    save_cached(new_path, new_key, {**cached, "imported_from": "v16", "original_input_sha256": old_key})


def resume_v16(client, manifest, run):
    """Import accepted results only from a failed extraction with identical base settings."""
    dest = client.case_dir
    receipt = dest / "reports" / "resume_v16.json"
    if receipt.exists():
        return read_json(receipt)
    source = dest.parent.parent / "v16" / dest.name
    report_path = source / "reports" / "pipeline_report.json"
    result = {"imported_chunks": [], "split_facts": None}
    if (source / ".running").exists():
        raise ValueError(f"Cannot resume while the v16 case is locked: {source}")
    if report_path.exists():
        report = read_json(report_path)
        if report.get("failed_stage") == "extract" and report.get("status") == "failed":
            original = read_json(source / "reports" / "extraction_run.json")
            expected = {**run, "extraction_revision": 16}
            del expected["fact_recovery_sha256"]
            if original != expected or read_json(source / "chunks" / "manifest.json") != manifest:
                raise ValueError("Incompatible v16 input, model or settings. Refusing to mix checkpoints.")
            for entry in manifest["chunks"]:
                chunk = entry["chunk_id"]
                rel = Path("extracted") / f"{chunk}.json"
                if not (source / rel).exists():
                    if report.get("error", "").startswith(f"{chunk}_facts exceeded the output budget"):
                        result["split_facts"] = chunk
                        result["previous_input"] = fingerprint([original, entry])
                    break
                coverage = read_json(source / "reports" / "coverage" / rel.name)
                if coverage["chunk_id"] != chunk:
                    raise ValueError(f"Incorrect v16 coverage report for {chunk}")
                _copy_checkpoint(client, source, source / rel, dest / rel,
                                 fingerprint([original, entry]), fingerprint([run, entry]), coverage=coverage)
                result["imported_chunks"].append(chunk)
            print(f"Resumed {len(result['imported_chunks'])} verified v16 chunks.", flush=True)
    write_json(receipt, result)
    return result


def _reuse_entities(client, identity, blocks, previous, checksum):
    # Reconstruct the exact v16 stage key including the de-duplicated boundary passages.
    source = client.case_dir.parent.parent / "v16" / client.case_dir.name
    payload = {**identity, "task": "entities", "blocks": blocks}
    schema = obj(entities=array(entity(PASSAGE_SOURCE, target_labels=True)))
    prompt = read_fact_prompt(RECOVERY_PROMPT, client.settings)
    args = [payload, prompt, schema, RECORD_RETRY_HINT]
    old_key, new_key = (fingerprint([key, *args]) for key in (previous, checksum))
    prefix = Path("extracted/recovery") / (identity["chunk_id"] + "_entities")
    old_path = source / f"{prefix}.{old_key}.json"
    if old_path.exists():
        new_path = client.case_dir / f"{prefix}.{new_key}.json"
        new_path.parent.mkdir(exist_ok=True)
        _copy_checkpoint(client, source, old_path, new_path, old_key, new_key)


def check_repetition(part):
    """Detect a loop even when IDs change. Never collapse different witnesses by text alone."""
    seen = set()
    repeats = 0
    for row in part["facts"]:
        key = (" ".join(row["description"].casefold().split()), row["source_type"],
               row["polarity"], tuple(sorted(p["entity_id"] for p in row["participants"])))
        if key in seen:
            repeats += 1
            if repeats >= 2:
                raise RepeatedFactsError("Repeated fact descriptions in one reply")
        seen.add(key)


def recover(client, identity, blocks, quotes, checksum, review, resume, *, instructions="", link_instructions=""):
    split = resume["split_facts"] == identity["chunk_id"]
    if split:
        _reuse_entities(client, identity, blocks, resume["previous_input"], checksum)
    extract = partial(_extract_facts, client, quotes, checksum, review, split)
    return recover_chunk(client, identity, blocks, quotes, checksum, fact_extractor=extract,
                         instructions=instructions, link_instructions=link_instructions)


def _extract_facts(client, quotes, checksum, review, split, graph, payload, schema, prompt):
    """Keep the entity inventory fixed and build one fact list before requesting any links."""
    chunk = graph["chunk_id"]
    passages = [p for block in payload["blocks"] for p in block["passages"]]
    log = review["fact_windows"] = []
    replies = []
    seen = {}

    def collect(start, stop, window, compact=False):
        targets = passages[start:stop]
        keys = [p["id"] for p in targets]
        key = chunk + "_facts"
        body = payload
        instructions = prompt
        if window or client.settings.extraction_revision != 19:
            instructions += "\n\n" + FACT_RULES
        spec = deepcopy(schema)
        items = spec["properties"]["facts"]
        if window:
            key += f"_{keys[0]}_{keys[-1]}"
            blocks = []
            for block in payload["blocks"]:
                subset = [p for p in block["passages"] if p["id"] in keys]
                if subset:
                    blocks.append({**block, "passages": subset})
            body = {**payload, "blocks": blocks,
                    "preceding_text": passages[start - 1]["text"] if start else "",
                    "following_text": passages[stop]["text"] if stop < len(passages) else ""}
            instructions += "\n" + WINDOW_RULES
            if compact:
                key += "_compact"
                instructions += "\n" + SINGLE_RULES
                body.pop("preceding_text")
                body.pop("following_text")
            fields = items["items"]["properties"]
            # Keep neighbouring context out of the enum, including participant citations.
            for field in (fields, fields["participants"]["items"]["properties"]):
                field["source"] = {**field["source"], "items": choice(*keys)}
            if len(keys) > 1:
                items["maxItems"] = WINDOW_LIMIT
            if client.settings.extraction_revision in (18, 19):
                # Do not let descriptions from unrelated examples become new facts.
                body["entities"] = [{k: e[k] for k in ("entity_id", "name")} for e in payload["entities"]]

        def check(part):
            check_repetition(part)
            if (client.settings.extraction_revision in (18, 19) and not compact
                    and len(keys) == 1 and len(part["facts"]) > 5):
                raise RepeatedFactsError("Too many claims for one passage")
            if "maxItems" in items and len(part["facts"]) == WINDOW_LIMIT:
                raise RepeatedFactsError("Fact window reached its safety limit")
            return ground_passages(part, quotes, {**graph, **part}, check_labels=False)

        def smaller(reason):
            if compact:
                raise RuntimeError(f"{key} still failed on one passage. Saved earlier windows for resume.")
            print(f"{key}: {reason}. Retrying with a narrower fact request.", flush=True)
            log.append({"key": key, "split": reason})
            if not window and len(keys) > WINDOW_SIZE:
                for i in range(start, stop, WINDOW_SIZE):
                    collect(i, min(i + WINDOW_SIZE, stop), True)
            elif len(keys) > 1:
                mid = (start + stop) // 2
                collect(start, mid, True)
                collect(mid, stop, True)
            else:
                collect(start, stop, True, compact=True)

        if not window and split:
            return smaller("v16 output limit")
        if not compact and needs_passage_recovery(client, key):
            return smaller("previous failed reply")
        try:
            reply = cached_stage(client, key, instructions, body, spec, check,
                                 cache_context=checksum, allow_passage_recovery=True)
        except PassageRecoveryNeeded as exc:
            return smaller(str(exc))

        replies.append(reply)
        rows = reply["result"]["facts"]
        log.append({"key": key, "targets": keys, "count": len(rows)})
        for original in rows:
            row = dict(original)
            local = row.pop("fact_id")
            signature = fingerprint(row)
            if signature in seen:
                review["corrections"].append({"window": key, "local_id": local, "duplicate_of": seen[signature]})
                continue
            row["fact_id"] = seen[signature] = f"F{len(graph['facts']) + 1}"
            graph["facts"].append(row)

    if passages:
        collect(0, len(passages), False)
    return replies
