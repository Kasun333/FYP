"""Configure and run one cleaned judgment."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter, sleep

# Make the package available when Python or VS Code launches this file directly.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from . import v17, v18, v19
from .chunking import write_chunks
from .common import (
    Case, OUTPUT_ROOT, case_workspace, fingerprint, load_case, merged_graph_path, read_json, read_manifest, write_json,
)
from .export_case import write_final_graph
from .extract import (
    API_ROOT, COVERAGE_CUES, EXPORT_LABEL_PROMPT, EXTRACT_PROMPT, RECORD_RETRY_HINT, RECOVERY_PROMPT, TARGET_PASSAGE_SCHEMA,
    EvidenceReferenceError, Ollama, OllamaNotReady, OllamaSettings, OllamaUnavailableError, PassageRecoveryNeeded, cached_stage,
    extract_chunks, ground_passages, needs_passage_recovery, passage_index, read_cached, read_chunk_blocks,
    read_fact_prompt, recover_chunk, save_cached, start_extraction,
)
from .fact_labels import COURT_STATEMENT, NEGATIVE_WORDING, PARTY_STATEMENT, fact_label_issues
from .merge import (
    combine_sources, cross_chunk_candidates, merge_case, normalized, participant_key, span_key, title_key,
)
from .qualifications import UNPROVED_CONDITION, preserve_unproved_conditions
from .relationship_review import (
    CAUSAL_LABELS, PART_WHOLE_CLAIM, SCOPED_FACT_ID, cite_for_fact, final_description_ids,
    scope_description_ids, states_outcome,
)
from .schema import TARGET_GROUNDED_SCHEMA, array, choice, fact, graph_fields, obj, schema_issues
from .staged import ENTITY_PROMPT, extract_staged_chunks
from .validate import validate_references

# Edit this one path to switch cases. Relative paths start at the repository root.
CASE_PATH = Path("dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt")
STOP_AFTER = "merge"  # "chunks", "extract" or "merge"
CASE_OUTPUT_ROOT = OUTPUT_ROOT
RUN_VERSION = "v19"  # Qwen Q4. Each case has its own resumable folder.

CHUNK_TOKENS = 1250
OVERLAP_TOKENS = 200
VERIFY_CROSS_CHUNK_LINKS = False
OLLAMA_STARTUP_SECONDS = 30
# In v11 the three chunks above 1,000 estimated tokens exhausted the combined budget.
DIRECT_RECORD_TOKENS = 900


class V10Settings(OllamaSettings):
    @property
    def extraction_revision(self) -> int:
        return 10


class V11Settings(OllamaSettings):
    @property
    def extraction_revision(self) -> int:
        return 11


class V12Settings(OllamaSettings):
    @property
    def extraction_revision(self) -> int:
        return 12


class V14Settings(OllamaSettings):
    @property
    def extraction_revision(self) -> int:
        return 14


class V15Settings(OllamaSettings):
    @property
    def extraction_revision(self) -> int:
        return 15


class V16Settings(OllamaSettings):
    @property
    def extraction_revision(self) -> int:
        return 16


class V17Settings(OllamaSettings):
    @property
    def extraction_revision(self) -> int:
        return 17


class V18Settings(OllamaSettings):
    @property
    def extraction_revision(self) -> int:
        return 18


class V19Settings(OllamaSettings):
    @property
    def extraction_revision(self) -> int:
        return 19


def ollama_settings(version: str) -> OllamaSettings:
    revision, *labels = re.split("[-_]", version)
    if "nemotron" in labels:
        model = "nemotron:e4b"
    elif "q6" in labels:
        model = "hf.co/unsloth/Qwen3.5-9B-GGUF:Q6_K"
    else:
        model = "qwen3.5:9b-q4_K_M"
    settings_type = {
        "v10": V10Settings, "v11": V11Settings, "v12": V12Settings, "v14": V14Settings,
        "v15": V15Settings, "v16": V16Settings, "v17": V17Settings, "v18": V18Settings,
        "v19": V19Settings,
    }.get(revision, OllamaSettings)
    return settings_type(
        model=model, context_tokens=16384, output_tokens=8192,
        think=None if "nemotron" in labels else False,
        check_fact_labels=(version == "v3"),
        target_labels=(version not in {"v1", "v2", "v3", "v4"}),
        review_relationships=(version not in {"v1", "v2", "v3", "v4", "v5"}),
        refine_relationships=(version not in {"v1", "v2", "v3", "v4", "v5", "v6"}),
        preserve_qualifications=(version not in {"v1", "v2", "v3", "v4", "v5", "v6", "v7"}),
        staged_extraction=(version == "v9" or version.startswith(("v9-", "v9_"))),
    )


OLLAMA = ollama_settings(RUN_VERSION)

V10_RULES = """Use temporary E and F IDs for references. Write names in descriptions.
Identify each numbered respondent by name or office. Check the ordinal and role against the cited
passage before assigning a participant. Keep dates, amounts and docket numbers in facts. Distinguish
languages from legal provisions. Exclude this judgment from prior-case citations.
Report arguments under the speaker even when recited by the court. Label the court's own holdings
as DECISION, COURT_FINDING and FOUND. Preserve conditional reasoning as UNCERTAIN and record any
finding of absent evidence separately. Never complete a sentence by guessing beyond the text."""

V11_RULES = """Use short E/F IDs. Include the court and judges. Keep dates and amounts in facts.
Read a date on the preceding line with its filing. Keep approximations. Distinguish each named
adviser from the person acting on advice. Identify numbered parties in their own role descriptions.
Keep party arguments distinct from findings. Use UNCERTAIN for hypotheses. Skip incomplete fragments.
Check both endpoints. Agreement is not opposition. A reason SUPPORTS a ruling. Use PRECEDES only
for explicit chronology. Omit speculative links, including assumed causes and costs dependencies."""

GAP_PROMPT = """Review only the target passages against the supplied facts. For each target return
one value. Return an existing fact ID when the material point is covered, NONE when the passage has
no material point, or MISSING when a distinct finding, condition, exception, absence of proof,
open question, disposition or costs order is missing. Check both the condition and whether it was
proved. A shared passage ID alone does not establish coverage. Ignore differences in wording."""

ADD_PROMPT = """Extract only missing material facts established by the one target passage.
Use surrounding passages only for context. Cite the target first. Skip paraphrases of existing facts.
Use only the supplied participant IDs, checking names, descriptions and numbered roles. If a needed
participant is absent, name them in the description and set needs_participant_review to true.
Python assigns IDs. Keep explanations concise. Return an empty facts array if already covered.
Preserve the speaker, denials and conditions. A submission is a CONTENTION with ALLEGED / ARGUED.
Judicial reasoning uses COURT_FINDING and FOUND / COURT_INTERPRETATION. An order uses PROCEDURAL /
ORDERED. A dismissal that occurred is AFFIRMED. A hypothetical is UNCERTAIN."""

GAP_TOKENS = 384
ADD_TOKENS = 1536
TARGETS_PER_CHECK = 8

# V14 keeps the v8 ontology and passage-grounded JSON. Each stage receives only
# the instructions for the records it can produce, including on the fallback path.
V14_BASE = """Extract a compact graph from a Sri Lankan judgment. Treat the supplied passages
as evidence only. Read in order across line breaks and cite every necessary Q ID in source.
Use only the requested JSON fields. Never invent missing names, dates, conclusions or citations.
Return empty arrays for absent categories. Use short descriptions. No commentary."""

V14_ENTITIES = """Assign E1, E2, ... once per distinct entity. Cover the parties, named officials,
advisers, court, judges, relevant organizations, locations, disputed objects, documents and laws.
Give each cited numbered article, section or subsection its own LEGAL_PROVISION node, even if
the court leaves it undecided. Keep the parent enactment separate. Include the instrument in
dispute as an OBJECT or LEGAL_INSTRUMENT. Verify candidate names against the passages.
Use names or offices, with explicit numbered party roles as aliases. Separate officers, their
institutions and their counsel. Distinguish separate instruments when the text identifies them.
Put dates, sums and docket numbers in facts. Keep descriptions and role labels brief."""

V14_FACTS = """Assign F1, F2, ... in reading order. Use one fact per material event, submission,
reason, condition, holding or disposition. Include each side's alternative submissions, what was
left open and why, provisos, the presence or absence of proof, dismissal, costs and concurrences.
Read a split date or sentence with its continuation. Preserve approximate dates, amounts, timing,
offers and their conditions, even where a party refused. Link participants by E ID, including the
specific provision and object when involved. Distinguish sender, adviser, filer and recipient.
Use short verb predicates. Preserve the actual speaker. Never turn quoted argument into a ruling.
Use NEUTRAL / RECORDED for narrated background, NEUTRAL / FILED for filings, and the appropriate
party source for the contents of an affidavit. An interpretation is COURT_INTERPRETATION.
Reserve ORDERED for actual orders. A hypothetical stays UNCERTAIN. Keep a cited case's holding
separate from this court's decision. Avoid duplicate headnote restatements."""

V14_LINKS = """Review the final fact inventory and all passages for relationships and prior judgments.
Use only supplied F IDs for endpoints. Check every reason, response, disposition and costs decision.
Cite the passages establishing both endpoints and the connection. Write the reason in words without
IDs. Preserve conditions. A stated ground SUPPORTS a ruling. A rebuttal OPPOSED_BY another position
starts at the disputed claim. CONTRADICTS requires incompatible propositions on the same issue.
An express earlier event PRECEDES the later one. A dependent proposition DEPENDS_ON its premise.
Use LEADS_TO, CAUSES or RESULTS_IN only when the text states that one event produced another.
Use canonical LEADS_TO for those three and RELATES_TO otherwise. Never chain facts by paragraph
order, assume costs follow dismissal, or treat a judge's bare concurrence as a reason for dismissal.
Scan the entire text for each earlier decision, including numbered lists, footnotes and body citations.
Give the prior case title, printed reporter reference if present, supported treatment and passage IDs.
Use REFERRED_TO for mere mention. Exclude the current caption, statutes and article numbers.
Do not infer precedents from the parties' names or the case ID."""

V14_GAP = GAP_PROMPT + """
Check whether the cited facts actually preserve each party's position, any separate alternative
argument, timing, immediate or conditional offer, reason for declining to decide and exception.
Use MISSING if these are only in the evidence and absent from the facts. Read adjacent fragments."""
V14_ADD = ADD_PROMPT + """
Capture the exact missing condition, speaker, action and timing. Separate an affidavit's contents
from the act of filing. Cite both halves of a split statement. Preserve the direction of denials."""
V14_CUES = re.compile(
    r"\b(?:further (?:submitted|argued|contended)|in any event|immediately|in the meanwhile|"
    r"on condition|proviso|on a par with|not (?:relied|relying)|without prejudice|"
    r"(?:respondent|petitioner|counsel) (?:submitted|argued|contended|denied))\b", re.I,
)


def number_records(graph: dict) -> dict:
    """Replace temporary model IDs together with every structured reference."""
    maps = {}
    for collection, field, prefix in (("entities", "entity_id", "E"), ("facts", "fact_id", "F")):
        mapping = {}
        for index, record in enumerate(graph[collection], 1):
            identifier = f"{prefix}{index}"
            mapping[record[field]] = identifier
            record[field] = identifier
        maps[collection] = mapping
    for record in graph["facts"]:
        for participant in record["participants"]:
            participant["entity_id"] = maps["entities"][participant["entity_id"]]
    for link in graph["fact_relationships"]:
        for field in ("source_fact_id", "target_fact_id"):
            link[field] = maps["facts"][link[field]]
        link["description"], _ = scope_description_ids(link["description"], maps["facts"])
    return maps


def coverage_request(client: Ollama, key: str, prompt: str, payload: dict, schema: dict, budget: int, check) -> dict:
    """Use a small, fixed budget on this sequential call, including on resume."""
    settings = client.settings
    client.settings = replace(
        settings, output_tokens=min(budget, settings.output_tokens), retries=min(1, settings.retries),
    )
    try:
        return cached_stage(
            client, key, prompt, payload, schema, check, cache_context=budget, allow_passage_recovery=True,
        )
    finally:
        client.settings = settings


def coverage_payload(graph: dict, quotes: dict, targets: list[str]) -> dict:
    keys = list(quotes)
    context = set()
    for key in targets:
        index = keys.index(key)
        context.update(keys[max(0, index - 1):index + 2])
    by_offset = {quote["start_char"]: key for key, quote in quotes.items()}
    return {
        "case_id": graph["case_id"], "chunk_id": graph["chunk_id"], "targets": targets,
        "passages": {key: quotes[key]["evidence_text"] for key in keys if key in context},
        "facts": [
            {
                "fact_id": row["fact_id"], "description": row["description"],
                "source_type": row["source_type"], "polarity": row["polarity"],
                "passage_ids": [by_offset[q["start_char"]] for q in row["source"]],
            }
            for row in graph["facts"]
        ],
    }


def missing_facts(client: Ollama, graph: dict, quotes: dict, target: str) -> dict:
    payload = coverage_payload(graph, quotes, [target])
    if client.settings.extraction_revision == 19:
        v19.add_context(payload, quotes)
    entities = {
        row["entity_id"]: {k: row[k] for k in ("name", "aliases", "description")}
        for row in graph["entities"]
    }
    payload["entities"] = entities
    available = {key: quotes[key] for key in payload["passages"]}
    sources = {**array(choice(*available), minimum=1), "uniqueItems": True}
    fields = fact(sources, target_labels=True)["properties"]
    del fields["fact_id"]
    if entities:
        fields["participants"]["items"]["properties"]["entity_id"] = choice(*entities)
    else:
        fields["participants"]["maxItems"] = 0
    schema = obj(facts={**array(obj(**fields)), "maxItems": 3}, needs_participant_review={"type": "boolean"})

    def check(result):
        for index, row in enumerate(result["facts"], len(graph["facts"]) + 1):
            if target not in row["source"]:
                raise EvidenceReferenceError(f"Missing primary evidence {target}.")
            row["source"].remove(target)
            row["source"].insert(0, target)
            row["fact_id"] = f"F{index}"
        combined = {**graph, "facts": graph["facts"] + result["facts"]}
        return ground_passages(result, available, combined, check_labels=False)

    return coverage_request(
        client, f"{graph['chunk_id']}_missing_{target}",
        V14_ADD if client.settings.extraction_revision in (14, 15) else
        ADD_PROMPT + (v19.FACTS if client.settings.extraction_revision == 19 else ""),
        payload, schema, ADD_TOKENS, check,
    )


MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
DAY = r"\d{1,2}(?:st|nd|rd|th)?"
DATE = re.compile(rf"\b(?:{DAY}\s+{MONTH}|{MONTH}\s+{DAY}),?\s+\d{{4}}\b", re.I)
DATED = re.compile(rf"\b(?:(?:on|in)(?: or about)? |about )?(?:the )?{DATE.pattern}", re.I)
FILING = re.compile(
    r"\b(?:filed|lodged|instituted|presented)\s+(?:(?:this|the|an?|his|her|their|present)\s+)*"
    r"(?P<document>application|petition|appeal)\b", re.I,
)


def preserve_filing_dates(graph: dict, quotes: dict, review: dict) -> set[str]:
    """Join an explicit date prefix to its filing, retaining the two original source spans."""
    targets = set()
    previous = None
    for key, quote in quotes.items():
        text = quote["evidence_text"]
        prefix, previous = previous, (key, quote)
        filing = FILING.search(text)
        if not filing:
            continue
        evidence = [quote]
        if (prefix and prefix[1]["source_line"] + 1 == quote["source_line"]
                and DATED.fullmatch(prefix[1]["evidence_text"].strip(" ,"))):
            evidence.insert(0, prefix[1])
        sentence = " ".join(q["evidence_text"] for q in evidence)
        match = re.match(
            rf"(?P<date>{DATED.pattern})[,\s]+"
            r"(?P<actor>(?:the )?(?:petitioner|appellant|applicant|respondent)) (?:has |had )?"
            + FILING.pattern, sentence, re.I,
        )
        if not match:
            continue
        targets.add(key)
        if len(evidence) == 2:
            targets.add(prefix[0])
        actor = normalized(match["actor"]).removeprefix("the ")
        candidates = [
            row for row in graph["facts"] if quote in row["source"]
            and (action := FILING.search(row["description"]))
            and normalized(action["document"]) == normalized(match["document"])
            and set(re.findall(r"\b(?:petitioner|appellant|applicant|respondent)\b",
                               normalized(row["description"][:action.start()]))) <= {actor}
            and not re.search(r"\b(?:after|before|denied|alleged|if|never|not)\b", row["description"][:action.start()], re.I)
        ]
        if len(candidates) > 1:
            review["unresolved"].append({"stage": "ambiguous filing date", "passage_id": key})
            continue
        if candidates:
            row = candidates[0]
            description = row["description"]
            if DATED.search(description):
                # Never silently replace a conflicting date supplied by the model.
                if date_key(description) != date_key(match["date"]):
                    review["unresolved"].append({"stage": "conflicting filing date", "passage_id": key})
                    continue
                description = DATED.sub(match["date"], description, count=1)
            else:
                description = f"{match['date']}, {re.sub(r'^The ', 'the ', description)}"
            review["corrections"].append({"fact_id": row["fact_id"], "filing_date": match["date"],
                                          "original_description": row["description"]})
            row["description"] = description
            combine_sources(row, {"source": evidence})
        else:
            identifier = f"F{len(graph['facts']) + 1}"
            parties = [e for e in graph["entities"] if normalized(e["name"]) == actor]
            participants = []
            if len(parties) == 1:
                participants.append({"entity_id": parties[0]["entity_id"], "raw_role": actor,
                                     "role_description": "Filed the document.", "source": [quote]})
            row = {"fact_id": identifier, "description": match[0] + ".", "source": evidence,
                   "predicate": {"raw_predicate": "filed", "predicate_description": "Filed the stated document."},
                   "participants": participants}
            graph["facts"].append(row)
            review["corrections"].append({"fact_id": identifier, "added_filing": match[0]})
        row.update(fact_type="LEGAL_ACTION", source_type="NEUTRAL", polarity="AFFIRMED",
                   legal_status="PROCEDURAL", export_legal_status="FILED", attribution=None)
    return targets


def date_key(text: str) -> tuple:
    match = DATE.search(text)
    if not match:
        return ()
    month = re.search(MONTH, match[0], re.I)[0].lower()
    day, year = re.findall(r"\d+", match[0])
    return int(year), month, int(day)


def restore_context(graph: dict, quotes: dict, review: dict) -> set[str]:
    """Keep dates, conditions and the speaker when an account crosses passage boundaries."""
    targets = set()
    passages = list(quotes.items())
    for index, (key, quote) in enumerate(passages):
        text = normalized(quote["evidence_text"])
        rows = [r for r in graph["facts"] if quote in r["source"]]
        following = passages[index + 1] if index + 1 < len(passages) else None
        if following and following[1]["source_line"] > quote["source_line"] + 1:
            following = None

        def amend(row, reason, **fields):
            review["corrections"].append({"fact_id": row["fact_id"], "reason": reason,
                                          "original": {k: row[k] for k in fields}})
            row.update(fields)

        # A line ending in "received a" leaves the object in the next passage.
        month = re.match(rf"((?:in (?:or about )?|about ){MONTH} \d{{4}}),? .{{0,50}}\breceived (?:a|an)$",
                         quote["evidence_text"], re.I)
        if month and following and re.match(r"^(?:communication|letter|notice|reply)\b", following[1]["evidence_text"], re.I):
            targets.update((key, following[0]))
            related = [r for r in graph["facts"] if following[1] in r["source"]
                       and re.search(r"\b(?:communicat\w*|letter|notice|reply)\b", r["description"], re.I)]
            if len(related) == 1:
                row = related[0]
                if not re.search(rf"\b{MONTH}\b|\b\d{{4}}\b", row["description"], re.I):
                    amend(row, "Dated communication continued on the next line",
                          description=f"{month[1]}, {row['description']}",
                          source_type="NEUTRAL", legal_status="REPORTED", export_legal_status="RECORDED",
                          fact_type="EVENT", attribution=None)
                    combine_sources(row, {"source": [quote]})
        if "proviso" in text:
            targets.add(key)
            for row in rows:
                if (row["source_type"] == "RESPONDENT_ARGUMENT" and "for the respondent" in text
                        and "proviso" not in normalized(row["description"]) and following
                        and following[1] in row["source"] and "submitted that if" in normalized(following[1]["evidence_text"])):
                    # Preserve the actual scope and hypothetical, including geographic limits.
                    lead = "Counsel " if text.startswith("for the respondent") else ""
                    amend(row, "Restored counsel's proviso and conditional submission",
                          description=lead + quote["evidence_text"] + " " + following[1]["evidence_text"],
                          polarity="UNCERTAIN", export_legal_status="ARGUED")
        if "affidavit" in text and re.search(r"\brespondent\b.{0,60}\bfiled\b", text):
            for row in rows:
                desc = normalized(row["description"])
                if not re.search(r"\bfiled (?:an? |the )?affidavit\b", desc):
                    continue
                reported = bool(re.search(r"\b(?:stating|states?|stated|advice|sent)\b", desc))
                amend(row, "Respondent's affidavit", source_type="RESPONDENT_ARGUMENT",
                      attribution="Respondent", fact_type="CONTENTION" if reported else "LEGAL_ACTION",
                      legal_status="REPORTED" if reported else "PROCEDURAL",
                      export_legal_status="RECORDED" if reported else "FILED")
                if following and "after" in desc and re.search(r"\bafter\b.+\bfiled\b", following[1]["evidence_text"], re.I):
                    combine_sources(row, {"source": [following[1]]})
        if following and "did not deal with" in normalized(following[1]["evidence_text"]):
            for row in rows:
                if "did not deal with" in normalized(row["description"]) and "question" in text:
                    combine_sources(row, {"source": [following[1]]})
    return targets


def focused_coverage(client: Ollama, graph: dict, quotes: dict, review: dict) -> list[dict]:
    """Ask for one decision per passage, and generate only the identified gaps."""
    chunk_id = graph["chunk_id"]
    revision = client.settings.extraction_revision
    extra_targets = preserve_filing_dates(graph, quotes, review) if revision in (11, 12, 14, 15, 16, 17, 18, 19) else set()
    if revision in (12, 14, 15, 16, 17, 18, 19):
        extra_targets.update(restore_context(graph, quotes, review))
    if revision in (14, 15):
        extra_targets.update(key for key, q in quotes.items() if V14_CUES.search(q["evidence_text"]))
    gaps = v19.coverage_gaps(graph, quotes) if revision == 19 else set()
    extra_targets.update(gaps)
    targets = [key for key, quote in quotes.items() if key in extra_targets or COVERAGE_CUES.search(quote["evidence_text"])]
    cited = {q["start_char"] for row in graph["facts"] for q in row["source"]}
    review["targets"] = [
        {"passage_id": k, **quotes[k], "previously_cited_by_fact": quotes[k]["start_char"] in cited}
        for k in targets
    ]
    decisions = {}
    responses = []
    options = choice("NONE", "MISSING", *(row["fact_id"] for row in graph["facts"]))

    def decide(group):
        key = f"{chunk_id}_coverage_{group[0]}_{group[-1]}"
        payload = coverage_payload(graph, quotes, group)
        gap_prompt = V14_GAP if revision in (14, 15) else GAP_PROMPT
        if revision == 19:
            v19.add_context(payload, quotes)
            gap_prompt += v19.GAPS
        try:
            reply = coverage_request(
                client, key, gap_prompt, payload,
                obj(**{target: options for target in group}), GAP_TOKENS, lambda result: result,
            )
        except PassageRecoveryNeeded:
            if len(group) == 1:
                review["unresolved"].append({"passage_id": group[0], "stage": "decision"})
            else:
                for target in group:
                    decide([target])
            return
        responses.append(reply)
        decisions.update(reply["result"])

    if targets:
        print(f"Checking coverage for {chunk_id} ({len(targets)} target passages)", flush=True)
    for start in range(0, len(targets), TARGETS_PER_CHECK):
        decide(targets[start:start + TARGETS_PER_CHECK])
    review["decisions"] = decisions
    if revision in (11, 12, 14, 15, 16, 17, 18, 19):
        by_id = {row["fact_id"]: row for row in graph["facts"]}
        for target, decision in decisions.items():
            if decision in by_id and quotes[target] not in by_id[decision]["source"]:
                review["unresolved"].append({"stage": "fact cites a different passage",
                                             "passage_id": target, "fact_id": decision})
    review["added_fact_ids"] = []
    for target in targets:
        decision = decisions.get(target)
        evidence = quotes[target]["evidence_text"]
        if revision in (14, 15) and UNPROVED_CONDITION.search(evidence) and not PARTY_STATEMENT.search(evidence):
            continue  # preserve_unproved_conditions restores both parts verbatim below.
        # A nearby fact can look similar while omitting the actual condition in this passage.
        missed = (revision in (14, 15) and decision is not None and (target in extra_targets or decision != "NONE")
                  and not any(quotes[target] in row["source"] for row in graph["facts"]))
        if decision != "MISSING" and not missed and target not in gaps:
            continue
        try:
            reply = missing_facts(client, graph, quotes, target)
        except PassageRecoveryNeeded:
            review["unresolved"].append({"passage_id": target, "stage": "missing facts"})
            continue
        responses.append(reply)
        if reply["result"]["needs_participant_review"]:
            review["unresolved"].append({"passage_id": target, "stage": "participant"})
        if not reply["result"]["facts"]:
            review["unresolved"].append({"passage_id": target, "stage": "gap flagged but no fact returned"})
        # Only suppress identical repeats. Different evidence or roles warrant preservation.
        existing = [dict(old, fact_id=None) for old in graph["facts"]]
        for row in reply["result"]["facts"]:
            candidate = dict(row, fact_id=None)
            if candidate in existing:
                continue
            existing.append(candidate)
            row["fact_id"] = f"F{len(graph['facts']) + 1}"
            graph["facts"].append(row)
            review["added_fact_ids"].append(row["fact_id"])
    review["status"] = "reviewed" if targets else "no_targets"
    if review["unresolved"]:
        review["status"] = "needs_review"
    return responses


RESPONDENT = re.compile(r"\b(first|second|third|fourth|fifth|\d+(?:st|nd|rd|th))\s+respondent\b", re.I)
HYPOTHETICAL = re.compile(r"\b(?:if|unless|had it been shown)\b.*?\b(?:would|might|could)\b", re.I)


def respondent_numbers(text: str) -> set[int]:
    words = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
    return {words[word] if word in words else int(word[:-2]) for word in RESPONDENT.findall(text.lower())}


def resolve_participant(party: dict, entities: list[dict], roles: dict, identifier: str, review: dict) -> None:
    """An ordinal in a shared quote does not identify every participant in that quote."""
    current = party["entity_id"]
    role = party["raw_role"].replace("_", " ")
    detail = party["role_description"]
    evidence = title_key(" ".join(q["evidence_text"] for q in party["source"]))
    numbers = respondent_numbers(f"{role} {detail}")
    named, advisers = set(), set()
    for entity in entities:
        for name in (entity["name"], *entity["aliases"]):
            key = title_key(name)
            if not key or key in {"petitioner", "respondent", "applicant"} or RESPONDENT.fullmatch(key):
                continue
            if key in {title_key(detail), title_key(role)} and f" {key} " in f" {evidence} ":
                named.add(entity["entity_id"])
            if re.search(rf"\badvice of (?:the )?{re.escape(key)}\b", evidence):
                advisers.add(entity["entity_id"])
                if re.search(r"\badvis(?:er|or|ed)\b", role, re.I):
                    named.add(entity["entity_id"])
    matches = named
    if not matches and len(numbers) == 1 and numbers <= respondent_numbers(evidence):
        if (normalized(role) == "respondent" or RESPONDENT.fullmatch(role)) and not re.search(
            r"\b(?:counsel|lawyer|attorney) for\b", detail, re.I
        ):
            matches = {key for key, values in roles.items() if values == numbers}
    if len(matches) == 1 and current not in matches:
        new = next(iter(matches))
        if numbers and roles.get(new) and roles[new] != numbers:
            review["warnings"].append(f"{identifier}: conflicting participant name and ordinal.")
            return
        party["entity_id"] = new
        review["corrections"].append({"fact_id": identifier, "old_participant": current,
                                      "new_participant": new, "role_description": detail})
    elif len(matches) > 1 or (numbers and roles.get(current) and numbers != roles[current]):
        review["warnings"].append(f"{identifier}: ambiguous participant identity.")
    if (len(advisers) == 1 and named == advisers and party["entity_id"] in advisers
            and normalized(role) == "respondent" and title_key(detail) in {
                title_key(e["name"]) for e in entities if e["entity_id"] in advisers
            }):
        party["role_description"] = f"{detail} (adviser)"
        review["corrections"].append({"fact_id": identifier, "adviser": party["entity_id"], "original_role": detail})


def own_ordinals(entity: dict) -> set[int]:
    """Only a name, alias or leading designation identifies the party itself."""
    names = [entity["name"], *entity["aliases"]]
    designation = re.sub(r"^the\s+", "", normalized(entity["description"]))
    leading = RESPONDENT.match(designation)
    if leading:
        names.append(leading[0])
    return set().union(*(respondent_numbers(name) for name in names))


def filter_self_citations(case: Case, graph: dict, review: dict) -> None:
    prior_cases = []
    for citation in graph["citations"]:
        reference = citation["citation_reference"]
        same_title = title_key(citation["cited_case_title"]) == title_key(case.title)
        if reference == case.case_id or (same_title and not reference):
            review["corrections"].append({"excluded_self_citation": citation})
        else:
            if same_title:
                review["warnings"].append(f"Check citation {reference} with the same title as this judgment.")
            prior_cases.append(citation)
    graph["citations"] = prior_cases


def review_focused_records(case: Case, graph: dict, review: dict, *, v11: bool = False, v12: bool = False) -> None:
    """Record source-based corrections and leave ambiguous identities for review."""
    changes = review["corrections"]
    warnings = review["warnings"]
    filter_self_citations(case, graph, review)
    roles = {
        e["entity_id"]: own_ordinals(e) if v12 else respondent_numbers(" ".join([e["name"], e["description"], *e["aliases"]]))
        for e in graph["entities"]
        if not re.search(r"\b(?:counsel|lawyer|attorney) for\b", e["description"], re.I)
    }
    for row in graph["facts"]:
        identifier = row["fact_id"]
        for party in row["participants"]:
            if v11:
                resolve_participant(party, graph["entities"], roles, identifier, review)
                continue
            role = party["raw_role"].lower().replace("_", " ").strip()
            if role != "respondent" and not RESPONDENT.fullmatch(role):
                continue
            numbers = respondent_numbers(" ".join(q["evidence_text"] for q in party["source"]))
            current = party["entity_id"]
            if current not in roles or len(numbers) != 1 or roles[current] == numbers:
                continue
            matches = [key for key, role in roles.items() if role == numbers]
            if len(matches) == 1 and len(roles[current]) == 1:
                party["entity_id"] = matches[0]
                changes.append({"fact_id": identifier, "old_respondent": current, "new_respondent": matches[0]})
            elif roles[current] or matches:
                warnings.append(f"{identifier}: check respondent identity against the numbered party.")

        description = row["description"]
        evidence = " ".join(q["evidence_text"] for q in row["source"])
        updates = {}
        if row["source_type"] == "COURT_FINDING":
            if PARTY_STATEMENT.search(evidence) and not COURT_STATEMENT.search(evidence):
                warnings.append(f"{identifier}: check the speaker against the party submission.")
            elif (row["legal_status"] == "ALLEGED" and COURT_STATEMENT.search(description)
                  and COURT_STATEMENT.search(evidence)):
                updates.update(fact_type="DECISION", legal_status="FOUND", export_legal_status="COURT_FINDING")
            elif row["legal_status"] == "ALLEGED" or row["export_legal_status"] == "ALLEGED":
                warnings.append(f"{identifier}: court finding also labeled ALLEGED.")
        if v11 and UNPROVED_CONDITION.search(description) and UNPROVED_CONDITION.search(evidence):
            updates["polarity"] = "UNCERTAIN"
        elif HYPOTHETICAL.search(description) and HYPOTHETICAL.search(evidence) and row["polarity"] == "AFFIRMED":
            updates["polarity"] = "UNCERTAIN"
        elif row["polarity"] == "NEGATED" and not NEGATIVE_WORDING.search(description + " " + evidence):
            if re.search(r"\b(?:filed|received|dismissed)\b", description, re.I):
                updates["polarity"] = "AFFIRMED"
        if updates:
            changes.append({"fact_id": identifier, "original": {k: row[k] for k in updates}, "updated": updates})
            row.update(updates)
    warnings.extend(fact_label_issues(graph["facts"]))
    issues = validate_references(graph)
    if issues:
        raise ValueError(issues[0])


PROVISION_MENTION = re.compile(
    r"\b(article|section|regulation|rule)s?\s+(\d{1,3}[a-z]?\b(?:\s*\(\s*[a-z0-9]+\s*\))*)", re.I,
)
INSTRUMENT_MENTION = re.compile(
    r"\b(?:cheque|passport|driving licen[cs]e|identity card|arrest warrant|detention order|"
    r"termination letter|dismissal letter|eviction notice|lease agreement)\b", re.I,
)


def entity_hints(quotes: dict, *, reject_partial: bool = False) -> dict:
    """Index explicit mentions. Never infer a missing subsection from nearby numbering."""
    mentions = defaultdict(list)
    for key, quote in quotes.items():
        text = quote["evidence_text"]
        for match in PROVISION_MENTION.finditer(text):
            if re.match(r"\s+\d", text[match.end():]):  # Possible split OCR number.
                continue
            if reject_partial and re.match(r"\s*[a-z]{1,2}\s*\)", text[match.end():], re.I):
                continue  # A damaged subsection such as "fa )" does not identify the parent alone.
            number = re.sub(r"\s+", "", match[2]).lower()
            mentions[f"{match[1].title()} {number}"].append(key)
        for match in INSTRUMENT_MENTION.finditer(text):
            mentions[match[0].lower()].append(key)
    return {name: list(dict.fromkeys(keys)) for name, keys in mentions.items()}


def complete_entities(graph: dict, quotes: dict, hints: dict, review: dict) -> None:
    entities = graph["entities"]
    review["added_entities"] = []
    for name, keys in hints.items():
        provision = bool(PROVISION_MENTION.fullmatch(name))
        if not provision and len(keys) < 2:
            continue
        # A specific named instrument takes priority over a new generic node.
        def matches(value):
            if provision:
                return any(title_key(m[0]) == title_key(name) for m in PROVISION_MENTION.finditer(value))
            return bool(re.search(rf"\b{re.escape(name)}\b", value, re.I))

        if any(matches(label) for row in entities for label in (row["name"], *row["aliases"])):
            continue
        kind = "LEGAL_PROVISION" if provision else "OBJECT"
        identifier = f"E{len(entities) + 1}"
        description = (f"{name} as cited in the judgment." if provision else
                       f"Instrument type mentioned in the judgment ({name}).")
        entities.append({"entity_id": identifier, "name": name, "aliases": [], "description": description,
                         "raw_entity_type": kind, "canonical_entity_type": kind,
                         "source": [quotes[key] for key in keys]})
        review["added_entities"].append({"entity_id": identifier, "name": name, "passages": keys})


def link_explicit_provisions(graph: dict, review: dict) -> None:
    """Attach a uniquely identified provision only when the fact and its own evidence name it."""
    provisions = defaultdict(set)
    for entity in graph["entities"]:
        if entity["canonical_entity_type"] not in {"STATUTE", "LEGAL_PROVISION", "LEGAL_INSTRUMENT"}:
            continue
        match = PROVISION_MENTION.match(entity["name"])
        if match:
            provisions[title_key(match[0])].add(entity["entity_id"])
    for row in graph["facts"]:
        used = {p["entity_id"] for p in row["participants"]}
        for mention in PROVISION_MENTION.finditer(row["description"]):
            key = title_key(mention[0])
            if len(provisions[key]) != 1:
                continue
            identifier = next(iter(provisions[key]))
            if identifier in used:
                continue
            sources = [q for q in row["source"] if any(
                title_key(m[0]) == key for m in PROVISION_MENTION.finditer(q["evidence_text"])
            )]
            if sources:
                row["participants"].append({"entity_id": identifier, "raw_role": "provision",
                                            "role_description": "Provision mentioned in this fact.", "source": sources})
                used.add(identifier)
                review["corrections"].append({"fact_id": row["fact_id"], "linked_provision": identifier})


def refine_v14_facts(graph: dict, review: dict) -> None:
    """Reserve order labels for dispositions. Preserve uncertain interpretations and party statements."""
    for row in graph["facts"]:
        if row["export_legal_status"] != "ORDERED":
            continue
        text = normalized(row["description"])
        evidence = normalized(" ".join(q["evidence_text"] for q in row["source"]))
        if re.search(r"\b(?:dismiss\w*|allow\w*|grant\w*|order\w*|costs|award\w*|directed|quash\w*)\b", text):
            continue
        if re.search(r"\b(?:sent|received|returned|paid|wrote)\b", text) and not (
            PARTY_STATEMENT.search(evidence) or COURT_STATEMENT.search(evidence)
        ):
            updates = dict(fact_type="EVENT", source_type="NEUTRAL", attribution=None,
                           legal_status="REPORTED", export_legal_status="RECORDED")
        elif row["source_type"] == "COURT_FINDING" and not PARTY_STATEMENT.search(evidence):
            conditional = bool(re.search(r"\b(?:if|unless|might|could|may|had it been shown)\b", text))
            interpretation = conditional or bool(re.search(r"\b(?:refer[s]? to|means|interprets?|provides)\b", text))
            updates = dict(legal_status="FOUND", export_legal_status=(
                "COURT_INTERPRETATION" if interpretation else "COURT_FINDING"))
            if conditional and row["polarity"] == "AFFIRMED":
                updates["polarity"] = "UNCERTAIN"
        else:
            review["warnings"].append(f"{row['fact_id']}: check basis for ORDERED against the cited passage.")
            continue
        review["corrections"].append({"fact_id": row["fact_id"], "original": {k: row[k] for k in updates},
                                      "updated": updates})
        row.update(updates)


def finalize_v14_coverage(graph: dict, quotes: dict, review: dict) -> None:
    """Keep the original decisions and distinguish unresolved gaps from later repairs."""
    by_start = defaultdict(list)
    for row in graph["facts"]:
        for quote in row["source"]:
            by_start[quote["start_char"]].append(row["fact_id"])
    review["resolved_after_check"] = []
    pending = []
    repaired = set(review["added_fact_ids"]) | {
        change["fact_id"] for change in review["grounded_qualifications"]
    }
    for item in review["unresolved"]:
        key = item["passage_id"]
        if item["stage"] != "participant" and repaired.intersection(by_start[quotes[key]["start_char"]]):
            review["resolved_after_check"].append(item)
        else:
            pending.append(item)
    for target in review["targets"]:
        key = target["passage_id"]
        target["final_fact_ids"] = by_start[target["start_char"]]
        if not target["final_fact_ids"] and not any(item["passage_id"] == key for item in pending):
            pending.append({"passage_id": key, "stage": "no fact cites target", "decision": review["decisions"].get(key)})
    review["unresolved"] = pending
    review["status"] = "needs_review" if pending else "reviewed" if review["targets"] else "no_targets"


NUMBERED_AUTHORITY = re.compile(
    r"^\s*(?:\(\d+\)|\d+[.)])\s*(?P<title>.+?)\s*,?\s+"
    r"(?P<ref>(?:A\.?\s*I\.?\s*R\.?\s+)?[\[(]?(?:18|19|20)\d{2}(?:[-/]\d{2,4})?[\])]?"
    r"\s+.+)$", re.I,
)
CASE_SEPARATOR = re.compile(r"(?:\bv(?:s)?\.?\s+|\bRv\.\s*|\bversus\s+)", re.I)


def complete_citations(case: Case, graph: dict, quotes: dict, review: dict) -> None:
    """Recover a clearly printed numbered authority even when 'v.' split the title across Q IDs."""
    citations = graph["citations"]
    grouped = defaultdict(list)
    for quote in quotes.values():
        grouped[quote["block_id"]].append(quote)
    review["listed_authorities"] = []
    for block_id, parts in grouped.items():
        start, end = parts[0]["start_char"], parts[-1]["end_char"]
        line = case.text[start:end]
        if not re.match(r"^\s*(?:\(\d+\)|\d+[.)])", line) or not CASE_SEPARATOR.search(line):
            continue
        entry = re.split(r"\s+(?=(?:APPLICATION|APPEAL|PETITION)\s+(?:under|from|for)\b)",
                         line, maxsplit=1, flags=re.I)[0].rstrip()
        match = NUMBERED_AUTHORITY.fullmatch(entry)
        if not match or not CASE_SEPARATOR.search(match["title"]) or not re.search(r"[a-z].*\d", match["ref"], re.I):
            review["warnings"].append(f"{block_id}: check possible numbered case citation.")
            continue
        title = match["title"].rstrip(" ,")
        reference = match["ref"].rstrip(" .")
        if title_key(title) == title_key(case.title):
            review["warnings"].append(f"{block_id}: check authority with the current case title.")
            continue
        # The entry starts at the original block offset. Do not include the next procedural heading.
        source = {**parts[0], "evidence_text": entry, "end_char": start + len(entry)}
        found = []
        for row in citations:
            same_title = title_key(row["cited_case_title"]) == title_key(title)
            same_reference = title_key(row["citation_reference"]) == title_key(reference)
            same_block = any(q["block_id"] == block_id for q in row["source"])
            if same_title and row["citation_reference"] and not same_reference:
                review["warnings"].append(f"{block_id}: conflicting reporter references for {title}.")
            elif same_title or (same_reference and same_block):
                found.append(row)
        status = "matched"
        if not found:
            citations.append({"cited_case_title": title, "citation_reference": reference,
                              "citation_treatment": "REFERRED_TO", "source": [source]})
            status = "added"
        else:
            for row in found:
                row["citation_reference"] = reference
                if row["citation_treatment"] == "REFERRED_TO":
                    old = row["source"]
                    row["source"] = [source]
                    combine_sources(row, {"source": old})
                else:
                    combine_sources(row, {"source": [source]})
        review["listed_authorities"].append({"block_id": block_id, "title": title, "status": status})


def v14_prompts() -> dict[str, str]:
    # Reuse v8's final-format labels for the two stages which assign fact labels.
    labels = "\n\n" + EXPORT_LABEL_PROMPT.read_text(encoding="utf-8")
    return {
        "combined": "\n\n".join((V14_BASE, V14_ENTITIES, V14_FACTS)) + labels,
        "entities": V14_BASE + "\n\n" + V14_ENTITIES,
        "facts": V14_BASE + "\n\n" + V14_FACTS + labels,
        "links": V14_BASE + "\n\n" + V14_LINKS,
    }


FACT_WINDOW_PASSAGES = 16
FACT_WINDOW_CHARS = 2100
FACT_WINDOW_LIMIT = 12
FACT_WINDOW_TOKENS = 4096


def v15_prompts(settings: OllamaSettings) -> dict[str, str]:
    prompts = v14_prompts()
    prompts.pop("combined")
    prompts["entities"] += """
Keep initials with the surname. Offices following a lawyer's name describe that lawyer.
Use COURT for the court. Distinguish an instrument from the benefit it represents."""
    prompts["facts"] = read_fact_prompt(RECOVERY_PROMPT, settings) + """
This chunk is a reading window. Extract only from the target passage IDs in blocks.
Adjacent context is for interpretation only. Cite a target first. For a split sentence
record the proposition where it becomes complete. Work forward once, then close the array.
Combine repeated wording for the same event and speaker. Keep conditions with their event.
Skip counsel appearances and headings unless legally material. Never expand a fact into
restatements of its parts. Verify the participant name for each ID. No entity inventory in output."""
    prompts["links"] += """
Check the speaker and polarity at each endpoint. Link a reason to the disposition it explains,
even if the reason appears later. Independent reasons do not depend on one another.
Do not infer a causal link from a shared participant. Preserve a condition on an offer
when describing a refusal. Return each directed connection once."""
    return prompts


def windowed_facts(client: Ollama, graph: dict, payload: dict, quotes: dict,
                   prompt: str, fields: dict, review: dict) -> list[dict]:
    """Keep one entity inventory and one link pass across disjoint fact targets."""
    passages = [p for block in payload["blocks"] for p in block["passages"]]
    inventory = [{k: e[k] for k in ("entity_id", "name", "aliases")} for e in graph["entities"]]
    responses = []
    review["fact_windows"] = []
    seen = {}

    def collect(start, stop):
        target = passages[start:stop]
        ids = [p["id"] for p in target]
        key = f"{graph['chunk_id']}_facts_{ids[0]}_{ids[-1]}"
        neighbors = passages[max(0, start - 1):start] + passages[stop:stop + 1]
        allowed = {p["id"]: quotes[p["id"]] for p in target + neighbors}
        blocks = []
        for block in payload["blocks"]:
            selected = [p for p in block["passages"] if p["id"] in ids]
            if selected:
                blocks.append({**block, "passages": selected})
        body = {**payload, "task": "facts", "blocks": blocks, "entities": inventory,
                "context_only": neighbors}
        spec = deepcopy(fields["facts"])
        properties = spec["items"]["properties"]
        properties["source"]["items"] = choice(*allowed)
        properties["participants"]["items"]["properties"]["source"]["items"] = choice(*allowed)
        can_split = len(ids) > 1
        if can_split:
            spec["maxItems"] = FACT_WINDOW_LIMIT

        def check(part):
            for row in part["facts"]:
                if row["source"][0] not in ids:
                    raise EvidenceReferenceError("Cite a target passage first.")
            # Local IDs can restart at F1 in every window. Links are generated later.
            return ground_passages(part, allowed, {**graph, **part}, check_labels=False)

        def split(reason):
            middle = (start + stop) // 2
            print(f"{key}: {reason}. Splitting fact targets.", flush=True)
            review["fact_windows"].append({"key": key, "split": reason})
            collect(start, middle)
            collect(middle, stop)

        if can_split and needs_passage_recovery(client, key):
            return split("previous recovery")
        budget = FACT_WINDOW_TOKENS if can_split else client.settings.output_tokens
        try:
            reply = coverage_request(client, key, prompt, body, obj(facts=spec), budget, check)
        except PassageRecoveryNeeded as exc:
            if can_split:
                return split(str(exc))
            raise RuntimeError(f"{key} failed on a single passage. Check its archived response.") from exc
        rows = reply["result"]["facts"]
        if can_split and len(rows) >= FACT_WINDOW_LIMIT:
            return split("fact limit reached")
        responses.append(reply)
        review["fact_windows"].append({"key": key, "targets": ids, "count": len(rows)})
        for original in rows:
            row = deepcopy(original)
            local = row.pop("fact_id")
            signature = fingerprint(row)
            if signature in seen:
                review["corrections"].append({"window": key, "local_id": local, "duplicate_of": seen[signature]})
                continue
            row["fact_id"] = seen[signature] = f"F{len(graph['facts']) + 1}"
            graph["facts"].append(row)

    start = 0
    while start < len(passages):
        stop = start + 1
        size = len(passages[start]["text"])
        while stop < min(len(passages), start + FACT_WINDOW_PASSAGES):
            size += len(passages[stop]["text"])
            if size > FACT_WINDOW_CHARS:
                break
            stop += 1
        collect(start, stop)
        start = stop
    return responses


def repair_instrument_roles(graph: dict, review: dict) -> None:
    """Only redirect an explicit instrument role to a unique, cited instrument."""
    for fact_row in graph["facts"]:
        for party in fact_row["participants"]:
            role = normalized(party["raw_role"])
            if not INSTRUMENT_MENTION.fullmatch(role):
                continue
            matches = [e["entity_id"] for e in graph["entities"]
                       if e["canonical_entity_type"] in {"OBJECT", "LEGAL_INSTRUMENT"}
                       and any(normalized(n) == role for n in [e["name"], *e["aliases"]])]
            if party["entity_id"] in matches:
                continue
            if len(matches) == 1 and any(re.search(rf"\b{re.escape(role)}\b", q["evidence_text"], re.I)
                                         for q in party["source"]):
                review["corrections"].append({"fact_id": fact_row["fact_id"], "role": role,
                                              "old_entity": party["entity_id"], "new_entity": matches[0]})
                party["entity_id"] = matches[0]
            else:
                review["warnings"].append(f"{fact_row['fact_id']}: check instrument role {role}.")


def passage_records(client: Ollama, case: Case, identity: dict, blocks: list, quotes: dict,
                checksum: str, prompts: dict, direct: bool, review: dict) -> tuple[dict, list]:
    """Run the v8 passage-based extraction, reserving all links for the completed fact inventory."""
    graph = {"case_id": case.case_id, "chunk_id": identity["chunk_id"],
             "entities": [], "facts": [], "fact_relationships": [], "citations": []}
    fields = graph_fields({**array(choice(*quotes), minimum=1), "uniqueItems": True}, target_labels=True)
    payload = {**identity, "blocks": blocks}
    responses = []
    chunk_id = identity["chunk_id"]

    def request(stage, keys, **context):
        combined = stage == "combined"
        key = chunk_id if combined else f"{chunk_id}_{stage}"
        schema = obj(**{k: fields[k] for k in keys})
        result = cached_stage(
            client, key, prompts[stage], {**payload, **context}, schema,
            lambda part: ground_passages(part, quotes, {**graph, **part}, check_labels=False),
            cache_context=checksum, allow_passage_recovery=combined,
            length_retry_hint=None if combined else RECORD_RETRY_HINT,
        )
        responses.append(result)
        graph.update(result["result"])

    hints = entity_hints(quotes)
    windowed = client.settings.extraction_revision == 15
    separate = windowed or direct or needs_passage_recovery(client, chunk_id)
    if not separate:
        try:
            request("combined", ("entities", "facts"), candidates=hints)
        except PassageRecoveryNeeded:
            separate = True
    review["strategy"] = "direct" if direct else "fallback" if separate else "combined"
    if separate:
        request("entities", ("entities",), candidates=hints)
    review["temporary_ids"] = number_records(graph)
    complete_entities(graph, quotes, hints, review)
    if separate:
        inventory = {
            row["entity_id"]: {k: row[k] for k in ("name", "canonical_entity_type", "aliases", "description")}
            for row in graph["entities"]
        }
        participants = fields["facts"]["items"]["properties"]["participants"]
        if inventory:
            participants["items"]["properties"]["entity_id"] = choice(*inventory)
        else:
            participants["maxItems"] = 0
        if windowed:
            review["strategy"] = "windowed"
            responses.extend(windowed_facts(client, graph, payload, quotes, prompts["facts"], fields, review))
        else:
            request("facts", ("facts",), entities=inventory)
        review["temporary_ids"]["facts"] = number_records(graph)["facts"]

    responses.extend(focused_coverage(client, graph, quotes, review))
    review["grounded_qualifications"] = preserve_unproved_conditions(graph, quotes)
    # The qualification helper can append an offset-based ID. Use the same short
    # reference format for every link endpoint and its corresponding audit record.
    ids = number_records(graph)["facts"]
    for change in review["grounded_qualifications"]:
        change["fact_id"] = ids[change["fact_id"]]
    finalize_v14_coverage(graph, quotes, review)
    refine_v14_facts(graph, review)
    review_focused_records(case, graph, review, v11=True, v12=True)
    link_explicit_provisions(graph, review)
    if windowed:
        repair_instrument_roles(graph, review)
    fact_rows = coverage_payload(graph, quotes, [])["facts"]
    for row, original in zip(fact_rows, graph["facts"]):
        row.update(status=original["export_legal_status"], attribution=original["attribution"])
        if windowed:
            row["roles"] = [[p["entity_id"], p["raw_role"]] for p in original["participants"]]
    links = fields["fact_relationships"]
    if len(fact_rows) >= 2:
        endpoints = choice(*(row["fact_id"] for row in fact_rows))
        links["items"]["properties"].update(source_fact_id=endpoints, target_fact_id=endpoints)
    else:
        links["maxItems"] = 0
    request("links", ("fact_relationships", "citations"), facts=fact_rows)
    prior = []
    for citation in graph["citations"]:
        title = citation["cited_case_title"]
        if (PROVISION_MENTION.match(title) and not CASE_SEPARATOR.search(title)) or (
            title_key(title) == title_key(case.title)
            and all(q["source_line"] <= 10 for q in citation["source"])
        ):
            review["corrections"].append({"excluded_caption_or_provision": citation})
        else:
            prior.append(citation)
    graph["citations"] = prior
    complete_citations(case, graph, quotes, review)
    filter_self_citations(case, graph, review)
    issues = validate_references(graph)
    if issues:
        raise ValueError(issues[0])
    return graph, responses


COURT_HEADING = re.compile(r"(?:in the )?(Supreme Court|Court of Appeal|High Court)(?: of Sri Lanka)?\.?", re.I)
FURTHER_SUBMISSION = re.compile(r"^(?:he|she|counsel) further (?:submitted|argued|contended) that\b", re.I)


def enrich_entities(graph: dict, quotes: dict, review: dict) -> None:
    """Fill omissions after the full-chunk calls so the entity list cannot steer fact generation."""
    hints = entity_hints(quotes, reject_partial=True)
    complete_entities(graph, quotes, hints, review)
    entities = graph["entities"]
    for key, quote in quotes.items():
        heading = COURT_HEADING.fullmatch(quote["evidence_text"].strip())
        if not heading:
            continue
        name = heading[1].title()
        matches = [e for e in entities if any(title_key(n) == title_key(name)
                                              for n in [e["name"], *e["aliases"]])]
        if not matches:
            identifier = f"E{len(entities) + 1}"
            entities.append({"entity_id": identifier, "name": name, "aliases": [],
                             "raw_entity_type": "COURT", "canonical_entity_type": "COURT",
                             "description": "Court named in the heading.", "source": [quote]})
            review["added_entities"].append({"entity_id": identifier, "name": name, "passages": [key]})
        elif len(matches) == 1:
            court = matches[0]
            court["canonical_entity_type"] = "COURT"
            if title_key(court["name"]) in {"s c", "sc", "c a", "ca", "h c", "hc"}:
                # The compact schema omits aliases. Keep the printed full name visible there.
                court["aliases"] = list(dict.fromkeys([court["name"], *(
                    a for a in court["aliases"] if title_key(a) != title_key(name)
                )]))
                court["name"] = name
            combine_sources(court, {"source": [quote]})

    repair_instrument_roles(graph, review)
    link_explicit_provisions(graph, review)
    # A generic node represents the instrument type, never a guessed individual serial number.
    for name in hints:
        if not INSTRUMENT_MENTION.fullmatch(name):
            continue
        pattern = re.compile(rf"\b{re.escape(name)}\b", re.I)
        matches = [e for e in entities if e["canonical_entity_type"] in {"OBJECT", "LEGAL_INSTRUMENT"}
                   and any(pattern.search(n) for n in [e["name"], *e["aliases"]])]
        if len(matches) != 1 or normalized(matches[0]["name"]) != name:
            continue
        identifier = matches[0]["entity_id"]
        for row in graph["facts"]:
            if not pattern.search(row["description"]) or any(
                p["entity_id"] == identifier for p in row["participants"]
            ):
                continue
            sources = [q for q in row["source"] if pattern.search(q["evidence_text"])]
            if sources:
                row["participants"].append({"entity_id": identifier, "raw_role": "instrument",
                                            "role_description": f"Instrument mentioned in this fact ({name}).",
                                            "source": sources})
                review["corrections"].append({"fact_id": row["fact_id"], "linked_instrument": identifier})


def recover_context_v16(graph: dict, quotes: dict, review: dict) -> None:
    """Retain explicit adjacent qualifications and attributed submissions with their evidence."""
    passages = list(quotes.values())
    for index, quote in enumerate(passages):
        text = quote["evidence_text"]
        if not index:
            continue
        previous = passages[index - 1]
        if quote["source_line"] - previous["source_line"] > 1:
            continue
        if (quote["block_id"] == previous["block_id"] and re.search(r"\bimmediately\b", text, re.I)
                and re.search(r"\b(?:if|whether)\b.*\bpayment\b", text, re.I)
                and re.search(r"\b(?:paid|payment)\b", previous["evidence_text"], re.I)):
            offers = [f for f in graph["facts"] if previous in f["source"]
                      and re.search(r"\boffer(?:ed)?\b", f["description"], re.I)]
            if len(offers) == 1 and "immediate" not in normalized(offers[0]["description"]):
                row = offers[0]
                review["corrections"].append({"fact_id": row["fact_id"], "original": row["description"],
                                              "reason": "Immediate payment qualification"})
                row["description"] = row["description"].rstrip(". ") + ". " + text
                combine_sources(row, {"source": [quote]})

        if not FURTHER_SUBMISSION.match(text):
            continue
        speaker = re.findall(r"\bcounsel for (?:the )?(petitioner|respondent)\s+"
                             r"(?:submitted|argued|contended)\b", normalized(previous["evidence_text"]))
        if len(speaker) != 1:
            continue
        parts = [quote]
        if not text.endswith((".", "!", "?")) and index + 1 < len(passages):
            following = passages[index + 1]
            if following["source_line"] == quote["source_line"] + 1 and following["evidence_text"][:1].islower():
                parts.append(following)
        if not parts[-1]["evidence_text"].endswith((".", "!", "?")):
            continue
        source_type = "RESPONDENT_ARGUMENT" if speaker[0] == "respondent" else "PETITIONER_ALLEGATION"
        if any(f["source_type"] == source_type and parts[-1] in f["source"] for f in graph["facts"]):
            continue
        statement = " ".join(p["evidence_text"] for p in parts)
        description = re.sub(r"^(?:he|she|counsel)\b", f"Counsel for the {speaker[0]}", statement, flags=re.I)
        identifier = f"submission-{quote['start_char']}"
        graph["facts"].append({
            "fact_id": identifier, "description": description, "source": [*parts, previous],
            "predicate": {"raw_predicate": "further_submission", "predicate_description": "Further submission by counsel."},
            "participants": [], "fact_type": "CONTENTION", "legal_status": "ALLEGED",
            "export_legal_status": "ARGUED", "source_type": source_type,
            "attribution": f"Counsel for the {speaker[0]}",
            "polarity": "UNCERTAIN" if HYPOTHETICAL.search(statement) else
                        "NEGATED" if NEGATIVE_WORDING.search(statement) else "AFFIRMED",
        })
        review["added_fact_ids"].append(identifier)
        review["corrections"].append({"fact_id": identifier, "reason": "Further submission by the same counsel"})


def enrich_v16(case: Case, graph: dict, quotes: dict, review: dict, *, defer_coverage=False) -> None:
    recover_context_v16(graph, quotes, review)
    for row in graph["facts"]:
        if row["source_type"] != "COURT_FINDING":
            continue
        text = normalized(row["description"])
        evidence = normalized(" ".join(q["evidence_text"] for q in row["source"]))
        updates = {}
        if (re.match(r"^(?:the )?(?:petitioner|applicant|appellant) was entitled to (?:receive|payment)", text)
                and "was entitled to payment" in evidence and row["export_legal_status"] == "ORDERED"
                and not (PARTY_STATEMENT.search(evidence) or COURT_STATEMENT.search(evidence))):
            updates = dict(fact_type="STATE", source_type="NEUTRAL", legal_status="REPORTED",
                           export_legal_status="RECORDED", attribution=None)
        elif (re.search(r"\bif\b.*\b(?:wished|wanted|desired)\b", text)
              and re.search(r"\bif\b.*\b(?:wished|wanted|desired)\b", evidence)
              and not re.search(r"\b(?:order(?:ed|s)?|direct(?:ed|s)?)\b", evidence)):
            updates = dict(legal_status="FOUND", export_legal_status="COURT_INTERPRETATION", polarity="UNCERTAIN")
        if updates:
            review["corrections"].append({"fact_id": row["fact_id"], "original": {k: row[k] for k in updates},
                                          "updated": updates})
            row.update(updates)
    refine_v14_facts(graph, review)
    enrich_entities(graph, quotes, review)
    complete_citations(case, graph, quotes, review)
    if not defer_coverage:
        finalize_v14_coverage(graph, quotes, review)


def v16_export_view(graph: dict) -> dict:
    """Keep the speaker context in the full graph and quote the actual argument in the compact file."""
    facts = []
    for row in graph["facts"]:
        if row["predicate"]["raw_predicate"] == "further_submission":
            content = [q for q in row["source"] if len(q["evidence_text"]) > 0
                       and normalized(q["evidence_text"]) in normalized(row["description"])]
            if content:
                row = {**row, "source": [max(content, key=lambda q: len(q["evidence_text"]))]}
        facts.append(row)
    return {**graph, "facts": facts}


def extract_focused_chunks(client: Ollama, case: Case, manifest: dict, all_blocks: dict) -> list[dict]:
    revision = client.settings.extraction_revision
    prompt = read_fact_prompt(EXTRACT_PROMPT, client.settings)
    prompts = {}
    if revision in (14, 15):
        prompts = v15_prompts(client.settings) if revision == 15 else v14_prompts()
    if revision in (10, 11):
        prompt += "\n\n" + (V11_RULES if revision == 11 else V10_RULES)
    instructions = ""
    if revision == 18:
        instructions = "\n\n" + v18.EVIDENCE + "\n" + v18.LINKS
        prompt += instructions
    if revision == 19:
        prompt += v19.FACTS + v19.LINKS
    details = {
        "prompt": EXTRACT_PROMPT.name, "prompt_sha256": fingerprint(prompt),
        "schema_sha256": fingerprint(TARGET_PASSAGE_SCHEMA),
        "recovery_prompt_sha256": fingerprint(read_fact_prompt(RECOVERY_PROMPT, client.settings) + instructions),
        "length_retry_hint_sha256": fingerprint(RECORD_RETRY_HINT),
        "coverage_sha256": fingerprint([GAP_PROMPT, ADD_PROMPT, GAP_TOKENS, ADD_TOKENS, TARGETS_PER_CHECK]),
        **({"direct_record_tokens": DIRECT_RECORD_TOKENS} if revision in (12, 14, 16, 17, 18, 19) else {}),
    }
    if revision in (14, 15):
        details.update(
            prompt=f"run_case.py:v{revision}", prompt_sha256=fingerprint(prompts),
            recovery_prompt_sha256=fingerprint([prompts["entities"], prompts["facts"]]),
            coverage_sha256=fingerprint([V14_GAP, V14_ADD, V14_CUES.pattern, GAP_TOKENS, ADD_TOKENS, TARGETS_PER_CHECK]),
            mention_rules_sha256=fingerprint([PROVISION_MENTION.pattern, INSTRUMENT_MENTION.pattern,
                                              NUMBERED_AUTHORITY.pattern, CASE_SEPARATOR.pattern]),
        )
    if revision == 15:
        details["fact_window"] = [FACT_WINDOW_PASSAGES, FACT_WINDOW_CHARS, FACT_WINDOW_LIMIT, FACT_WINDOW_TOKENS]
    if revision in (16, 17, 18, 19):
        details["enrichment_sha256"] = fingerprint([
            PROVISION_MENTION.pattern, INSTRUMENT_MENTION.pattern, NUMBERED_AUTHORITY.pattern,
            CASE_SEPARATOR.pattern, COURT_HEADING.pattern, FURTHER_SUBMISSION.pattern,
        ])
    if revision in (17, 18, 19):
        details["fact_recovery_sha256"] = v17.POLICY
    if revision == 18:
        details["evidence_review_sha256"] = v18.POLICY
    if revision == 19:
        details["case_policy_sha256"] = v19.POLICY
    run, _ = start_extraction(client, manifest, details)
    coverage_dir = client.case_dir / "reports" / "coverage"
    coverage_dir.mkdir(exist_ok=True)
    resume = v17.resume_v16(client, manifest, run) if revision == 17 else None
    results = []
    chunks = manifest["chunks"]
    for index, entry in enumerate(chunks):
        chunk_id = entry["chunk_id"]
        path = client.case_dir / "extracted" / f"{chunk_id}.json"
        checksum = fingerprint([run, entry])
        cached = read_cached(client, path, checksum)
        if cached is not None:
            print(f"Reusing {chunk_id}", flush=True)
            results.append(cached)
            continue

        print(f"Chunk {index + 1}/{len(chunks)} ({chunk_id})", flush=True)
        blocks, quotes = passage_index(case, chunk_id, all_blocks[chunk_id])
        identity = {"case_id": case.case_id, "case_title": case.title, "chunk_id": chunk_id}
        review = {"chunk_id": chunk_id, "corrections": [], "warnings": [], "unresolved": []}
        # Defer a trailing fragment only when it is repeated with its continuation.
        if index + 1 < len(chunks) and len(quotes) > 1:
            last = blocks[-1]
            tail = last["passages"][-1]
            following = all_blocks[chunks[index + 1]["chunk_id"]]
            if last["block_id"] in following and not re.search(r"""[.!?]["'”’)]*$""", tail["text"]):
                review["deferred_to_next_chunk"] = quotes.pop(tail["id"])
                last["passages"].pop()
                if not last["passages"]:
                    blocks.pop()

        base = None
        estimate = 0
        if revision in (12, 14, 15, 16, 17, 18, 19):
            estimate = read_json(client.case_dir / "chunks" / entry["meta_file"])["estimated_tokens"]
        direct = estimate >= DIRECT_RECORD_TOKENS
        if revision == 19:
            # Keep v16's first pass for ordinary chunks. Give complex passages
            # extra instructions and avoid an expensive all-in-one retry.
            instructions = v19.context_rules(quotes)
            direct = direct or bool(instructions)
        if revision in (14, 15):
            review["estimated_tokens"] = estimate
            graph, sources = passage_records(client, case, identity, blocks, quotes, checksum, prompts, direct, review)
            write_json(coverage_dir / path.name, review)
            results.append(save_cached(path, checksum, {
                "result": graph,
                "raw_responses": [{k: response[k] for k in ("raw_file", "raw_sha256")} for response in sources],
            }))
            continue
        if resume and resume["split_facts"] == chunk_id:
            direct = True
        if direct:
            print(f"{chunk_id}: {estimate} estimated tokens. Starting the recovery stages directly.", flush=True)
        elif not needs_passage_recovery(client, chunk_id):
            def check_combined(result):
                if revision in (17, 18, 19):
                    v17.check_repetition(result)
                return ground_passages(result, quotes, result, check_labels=False)

            try:
                base = cached_stage(
                    client, chunk_id, prompt, {**identity, "blocks": blocks}, TARGET_PASSAGE_SCHEMA,
                    check_combined,
                    cache_context=checksum, allow_passage_recovery=True,
                )
            except PassageRecoveryNeeded:
                pass  # The rejected reply is archived. Reuse v8's record-type recovery.
        if base is None and revision in (17, 18, 19):
            base = v17.recover(client, identity, blocks, quotes, checksum, review,
                               resume or {"split_facts": None}, instructions=instructions,
                               link_instructions=v19.LINKS if revision == 19 else "")
        elif base is None:
            base = recover_chunk(client, identity, blocks, quotes, checksum)
        if revision in (12, 16, 17, 18, 19):
            review["strategy"] = "direct" if direct else "fallback" if "raw_responses" in base else "combined"
            review["estimated_tokens"] = estimate
        graph = {"case_id": case.case_id, "chunk_id": chunk_id, **base["result"]}
        review["temporary_ids"] = number_records(graph)
        sources = base.get("raw_responses", [base])
        sources.extend(focused_coverage(client, graph, quotes, review))
        review["grounded_qualifications"] = preserve_unproved_conditions(graph, quotes)
        if revision in (16, 17, 18, 19):
            enrich_v16(case, graph, quotes, review, defer_coverage=revision in (18, 19))
        review_focused_records(case, graph, review, v11=revision in (11, 12, 16, 17, 18, 19), v12=revision in (12, 16, 17, 18, 19))
        if revision == 18:
            sources.extend(v18.review_chunk(client, graph, review))
        if revision == 19:
            v19.review_chunk(case, graph, quotes, review)
        if revision in (18, 19):
            finalize_v14_coverage(graph, quotes, review)
        write_json(coverage_dir / path.name, review)
        results.append(save_cached(path, checksum, {
            "result": graph,
            "raw_responses": [
                {field: source[field] for field in ("raw_file", "raw_sha256")} for source in sources
            ],
        }))
    if revision in (17, 18, 19) and [row["chunk_id"] for row in results] != [entry["chunk_id"] for entry in chunks]:
        raise ValueError("Incomplete or out-of-order extraction. Merge cancelled.")
    return results


PROVISION_NAME = re.compile(r"^(article|section|rule|regulation)\s*(\d+[a-z]?(?:\s*\(\s*\w+\s*\))*)"
                            r"(?:\s+of (?:the )?(.+))?$", re.I)
PARTY_TYPES = {"PERSON", "ORGANIZATION", "GOVERNMENT_BODY"}


def entity_identity(row: dict, claimant: str) -> tuple | None:
    """Only use a case role when the name or an explicit alias identifies it."""
    kind = row["canonical_entity_type"]
    name = title_key(row["name"])
    forms = [name, *(title_key(alias) for alias in row["aliases"])]
    provision = PROVISION_NAME.fullmatch(normalized(row["name"]))
    if provision and kind in {"STATUTE", "LEGAL_PROVISION", "LEGAL_INSTRUMENT"}:
        # A bare section number is ambiguous across enactments.
        instrument = provision[3] or ""
        if not instrument and provision[1] == "article" and re.search(r"\bconstitution(?:al)?\b", row["description"], re.I):
            instrument = "constitution"
        if instrument:
            return "provision", provision[1], re.sub(r"\s+", "", provision[2]), title_key(instrument)
        return None
    if kind not in PARTY_TYPES:
        return None
    if claimant and (name == claimant or name == "petitioner" and kind == "PERSON"):
        return "petitioner", claimant
    if re.search(r"\b(?:counsel|lawyer|attorney) for\b", row["description"], re.I):
        return None
    ordinals = {num for form in forms if RESPONDENT.fullmatch(form) for num in respondent_numbers(form)}
    if len(ordinals) == 1:
        return "respondent", next(iter(ordinals))
    if name == "attorney general":
        return "office", name
    if len(name.split()) > 1 and not re.search(r"\b(?:petitioner|respondent|applicant|appellant)\b", name):
        return "name", kind, name
    return None


def consolidate_entities(graph: dict, registry: dict, *, v12: bool = False, v14: bool = False,
                         v16: bool = False, enhanced=False, v19_mode=False) -> dict:
    names = re.split(r"\s+v(?:s)?\.?\s+", graph["case_title"], flags=re.I)
    claimant = title_key(names[0]) if len(names) == 2 and not re.search(r"&|,|\band\b", names[0], re.I) else ""
    mentions = {entry["entity_id"]: entry["mentions"] for entry in registry["entities"]}
    groups = defaultdict(list)
    entities = graph["entities"]
    constitution_years = {
        year for e in entities for year in re.findall(r"\b(?:19|20)\d{2}\b", e["name"])
        if "constitution" in normalized(e["name"])
    }
    # Overlapping chunks can cite the same article with different spacing. Propagate
    # the instrument only across the exact same passage and provision number.
    constitutional_spans = set()
    if v16 and len(constitution_years) <= 1:
        for record in entities:
            for mention in mentions[record["entity_id"]]:
                identity = entity_identity(mention, claimant)
                if identity and identity[:2] == ("provision", "article") and identity[3] == "constitution":
                    constitutional_spans.update((identity[2], span_key(q)) for q in mention["source"])
    for row in entities:
        key = entity_identity(row, claimant)
        if v12:
            name = title_key(row["name"])
            if name == "attorney general" and key:
                key = "office", name
            elif re.fullmatch(r"constitution of (?:the democratic socialist republic of )?sri lanka(?: \d{4})?", name):
                key = "statute", name.replace("the democratic socialist republic of ", "")
                if v14 and len(constitution_years) == 1:
                    key = "statute", re.sub(r" \d{4}$", "", key[1])
            if name == "s c" and any(title_key(a) == "supreme court" for a in row["aliases"]):
                row["canonical_entity_type"] = "COURT"
        if v14:
            if INSTRUMENT_MENTION.fullmatch(name) and row["description"].startswith("Instrument type mentioned"):
                key = "instrument type", name
            # Unqualified provisions from unrelated statutes must stay separate.
            provision = PROVISION_NAME.fullmatch(normalized(row["name"]))
            if (provision and provision[1] == "article" and not provision[3] and len(constitution_years) <= 1
                    and any("constitution" in normalized(q["evidence_text"])
                            or (re.sub(r"\s+", "", provision[2]), span_key(q)) in constitutional_spans
                            for q in row["source"])):
                key = "provision", "article", re.sub(r"\s+", "", provision[2]), "constitution"
                row["canonical_entity_type"] = "LEGAL_PROVISION"
        if enhanced:
            key = v18.identity(row, claimant, key)
        if v19_mode:
            key = v19.entity_key(row, key)
        if key:
            groups[key].append(row)
    remap = {row["entity_id"]: row["entity_id"] for row in entities}
    for key, group in groups.items():
        if len(group) < 2:
            continue
        chunks = [m["chunk_id"] for row in group for m in mentions[row["entity_id"]]]
        numbers = set().union(*(own_ordinals(row) if v12 else respondent_numbers(row["description"]) for row in group))
        strong = enhanced and key[0] in {"claimant", "office", "domestic court", "judge", "personal name",
                                         "exhibit", "scheme", "provision"}
        if (not strong and len(set(chunks)) != len(chunks)) or len(numbers) > 1:
            continue  # Multiple people in one chunk or incompatible numbered parties.
        if key[0] == "respondent":
            offices = {title_key(row["name"]) for row in group if not RESPONDENT.fullmatch(row["name"])}
            if len(offices) > 1 or numbers - {key[1]}:
                continue
        keep = max(group, key=lambda e: (
            not RESPONDENT.fullmatch(e["name"]) and normalized(e["name"]) not in (
                {"the petitioner", "petitioner"} if enhanced else {"petitioner"}),
            v12 and key[0] == "office" and e["canonical_entity_type"] == "GOVERNMENT_BODY",
            e["canonical_entity_type"] == "LEGAL_PROVISION", len(e["name"]),
        ))
        for row in group:
            if row is keep:
                continue
            remap[row["entity_id"]] = keep["entity_id"]
            combine_sources(keep, row)
            mentions[keep["entity_id"]].extend(mentions[row["entity_id"]])
            for alias in [row["name"], *row["aliases"]]:
                if alias not in [keep["name"], *keep["aliases"]]:
                    keep["aliases"].append(alias)
    graph["entities"] = [e for e in entities if remap[e["entity_id"]] == e["entity_id"]]
    registry["entities"] = [{"entity_id": e["entity_id"], "mentions": mentions[e["entity_id"]]}
                            for e in graph["entities"]]
    for row in graph["facts"]:
        for participant in row["participants"]:
            participant["entity_id"] = remap[participant["entity_id"]]
    return remap


DISMISSAL = re.compile(r"(?:(?:the )?petitioner's |the )?(application|petition|appeal) "
                       r"(?:fails and )?(?:(?:is|was) )?dismissed(?: by the court)?[.]?", re.I)
NO_COSTS = re.compile(r"\b(?:no order (?:for (?:payment of )?|as to )costs|"
                      r"(?:not|never) (?:to )?make (?:an|any) order for (?:payment of )?costs)\b", re.I)


def proposition(row: dict) -> tuple:
    """Normalize reporting phrases only within the same evidence and speaker."""
    text = normalized(row["description"]).replace("’", "'")
    evidence = " ".join(q["evidence_text"] for q in row["source"])
    speaker = row["source_type"]
    # A directly narrated, dated receipt can be repeated with inconsistent model labels.
    # Match the whole event apart from the position and formatting of the date.
    if (row["polarity"] == "AFFIRMED" and len(row["source"]) == 1
            and re.match(r"^(?:the )?(?:petitioner|applicant|appellant) received\b", text)
            and len(DATE.findall(text)) == 1 and date_key(text) == date_key(evidence)
            and re.search(r"\breceived\b", evidence, re.I)
            and not re.search(r"\b(?:said|states?|stated|claims?|alleged|submitted|found|held|denied|not)\b",
                              evidence, re.I)):
        return ("receipt", date_key(text), "about" in text, title_key(DATED.sub("", text)),
                tuple(sorted({p["entity_id"] for p in row["participants"]})))
    if speaker == "COURT_FINDING" and row["export_legal_status"] == "ORDERED" and row["polarity"] == "AFFIRMED":
        ruling = re.sub(r"^(?:the )?court (?:found|held|ordered) that ", "", text)
        dismissal = DISMISSAL.fullmatch(ruling)
        if dismissal and re.search(r"\bdismissed\b", evidence, re.I):
            return "dismissal", dismissal[1]
        if (NO_COSTS.search(text) and NO_COSTS.search(evidence)
                and not re.search(r"\b(?:but|unless|if|and|respondent|appeal)\b|\d", text)):
            return "no costs", "petitioner" if re.search(r"\b(?:him|petitioner)\b", text) else text
    if speaker in {"PETITIONER_ALLEGATION", "RESPONDENT_ARGUMENT"}:
        text = re.sub(r"^(?:learned counsel for )?the (?:petitioner|respondent) (?:further )?"
                      r"(?:submitted|argued) that ", "", text)
        if speaker == "PETITIONER_ALLEGATION" and "the provision" in normalized(evidence):
            text = re.sub(r"^(?:article \d+(?:\(\w+\))*|the provision) entitled (?:the petitioner|him|her) to ",
                          "the provision entitled the petitioner to ", text)
    return (speaker, normalized(row["attribution"]), row["legal_status"], row["export_legal_status"],
            row["polarity"], text.rstrip("."))


def overlap_signature(row: dict, meaning: tuple, spans: tuple, parties: set[str]) -> tuple:
    """Match paraphrases only within one source occurrence and with compatible speakers."""
    text = normalized(row["description"])
    evidence = normalized(" ".join(q["evidence_text"] for q in row["source"]))
    actors = tuple(sorted({p["entity_id"] for p in row["participants"]} & parties))
    if not actors:
        return meaning, spans
    if meaning[0] == "receipt" and len(DATE.findall(evidence)) == 1:
        # The same receipt can cite an explicit sum or "the due amount".
        amounts = re.findall(r"\brs\.?\s*[\d,]+(?:\.\d+)?", evidence)
        text = re.sub(r"^the ", "", DATED.sub("", text))
        if len(amounts) == 1 and evidence.count("received") == 1:
            text = text.replace(amounts[0], "the due amount")
        return ("receipt", meaning[1], meaning[2], title_key(text), actors), spans
    if (row["source_type"] != "PETITIONER_ALLEGATION"
            or row["legal_status"] != "ALLEGED" or row["export_legal_status"] not in {"ALLEGED", "ARGUED"}):
        return meaning, spans
    # Keep different named speakers, negation, conditions, amounts and provisions distinct.
    speaker = normalized(row["attribution"])
    if speaker not in {"petitioner_allegation", "petitioner's counsel", "petitioner"}:
        return meaning, spans
    text = re.sub(r"^the ", "", text)
    text = re.sub(r"\bentitled (him|her|the petitioner) to obtain\b", r"entitled \1 to receive", text)
    if "returned" in evidence and "requested" in evidence and "returned" in text:
        text = text.replace("could not read", "cannot read").replace("and returned", "returned")
        text = re.sub(r"\b(?:and requested|requesting) a cheque (?:drawn |written )?in (\w+)\b",
                      r"requesting a \1 one", text)
    return (row["source_type"], row["polarity"], actors, text.replace(", ", " ").rstrip(" .")), spans


def consolidate_facts(graph: dict, *, v12: bool = False, enhanced=False, v19_mode=False) -> tuple[dict, list[dict]]:
    by_key = {}
    retained = {}
    remap = {}
    candidates = []
    by_span = defaultdict(list)
    # A closing "Application dismissed" can refer back to a single earlier order.
    orders = defaultdict(set)
    parties = {e["entity_id"] for e in graph["entities"]
               if any(title_key(name) in {"petitioner", "appellant", "applicant"}
                      for name in [e["name"], *e["aliases"]])} if v12 else set()
    if v12 and not parties:
        named = [e["entity_id"] for e in graph["entities"]
                 if re.match(r"^(?:the )?petitioner\b", normalized(e["description"]))]
        if len(named) == 1:
            parties.add(named[0])
    for row in graph["facts"]:
        key = proposition(row)
        if key[0] == "dismissal":
            for quote in row["source"]:
                if not DISMISSAL.fullmatch(quote["evidence_text"]):
                    orders[key].add(span_key(quote))
    for row in graph["facts"]:
        identifier = row["fact_id"]
        meaning = proposition(row)
        spans = tuple(sorted(span_key(q) for q in row["source"]))
        if meaning[0] == "dismissal" and len(orders[meaning]) == 1 and len(spans) == 1:
            order = next(iter(orders[meaning]))
            if spans[0][1] > order[2] and DISMISSAL.fullmatch(row["source"][0]["evidence_text"]):
                spans = (order,)
        signature = overlap_signature(row, meaning, spans, parties) if v12 else (meaning, spans)
        if enhanced:
            signature = v18.fact_signature(row, signature)
        if v19_mode:
            signature = v19.fact_key(row, signature, spans, meaning)
        existing = by_key.get(signature)
        if existing is None:
            words = set(title_key(row["description"]).split())
            for other, previous_words in by_span[spans]:
                if len(words & previous_words) >= 0.7 * len(words | previous_words):
                    candidates.append({"fact_ids": [other, identifier], "reason": "Similar wording in shared evidence."})
            by_span[spans].append((identifier, words))
            by_key[signature] = retained[identifier] = row
            remap[identifier] = identifier
        else:
            remap[identifier] = existing["fact_id"]
            combine_sources(existing, row)
            existing["participants"].extend(row["participants"])
            if v12 and row["export_legal_status"] == "ARGUED" and existing["legal_status"] == "ALLEGED":
                existing["export_legal_status"] = "ARGUED"
            if meaning[0] == "receipt" and existing["source_type"] != row["source_type"]:
                existing.update(fact_type="EVENT", source_type="NEUTRAL", attribution=None,
                                legal_status="REPORTED", export_legal_status="RECORDED")
    for row in retained.values():
        participants = {}
        for party in row["participants"]:
            key = participant_key(party)
            if v12 and (key[1] in {"petitioner", "applicant", "appellant"} or RESPONDENT.fullmatch(key[1])):
                key = key[:2]
            if key in participants:
                combine_sources(participants[key], party)
                if v12 and len(party["role_description"]) > len(participants[key]["role_description"]):
                    participants[key]["role_description"] = party["role_description"]
            else:
                participants[key] = party
        # Prefer a specific role to a duplicate generic mention of the same participant.
        grouped = defaultdict(list)
        for party in participants.values():
            grouped[party["entity_id"]].append(party)
        row["participants"] = []
        for group in grouped.values():
            specific = [p for p in group if normalized(p["raw_role"]) not in {"participant", "person"}]
            if len(specific) == 1:
                for other in group:
                    if other is not specific[0] and normalized(other["role_description"]) in {
                        normalized(specific[0]["role_description"]), normalized(specific[0]["raw_role"]),
                    }:
                        combine_sources(specific[0], other)
                        continue
                    row["participants"].append(other)
            else:
                row["participants"].extend(group)
    if v12:
        # A headnote and a court passage may summarize one holding differently.
        # Keep both where spans differ, with an explicit comparison for the reviewer.
        claims = defaultdict(list)
        for row in retained.values():
            if row["source_type"] != "COURT_FINDING":
                continue
            for quote in row["source"]:
                match = PART_WHOLE_CLAIM.search(normalized(quote["evidence_text"]))
                if not match:
                    continue
                subject, whole = match["subject"], match["whole"]
                text = normalized(row["description"])
                if subject in text and whole in text and "part of" in text:
                    claims[subject, whole, bool(match["negative"])].append(row["fact_id"])
                    break
        for ids in claims.values():
            if len(ids) > 1:
                candidates.append({"fact_ids": ids, "reason": "Repeated part-whole holding in separate passages."})
    graph["facts"] = list(retained.values())
    return remap, candidates


def grounded_claim(row: dict) -> tuple | None:
    """Match the subject, whole and negation in both wording and cited text."""
    def claim(text):
        match = PART_WHOLE_CLAIM.search(normalized(text))
        if match:
            return match["subject"], match["whole"], bool(match["negative"])
        return None

    value = claim(row["description"])
    if value and any(claim(q["evidence_text"]) == value for q in row["source"]):
        return value
    return None


def filing_sequence(link: dict, first: dict, second: dict, facts: dict) -> bool:
    """Resolve 'this was done after filing' to the filing and action, not two mentions of the action."""
    for action, timing in ((first, second), (second, first)):
        if not re.search(r"\bafter\b", timing["description"], re.I) or not FILING.search(timing["description"]):
            continue
        if not re.search(r"\b(?:sent|issued|paid|delivered|served)\b", action["description"], re.I):
            continue
        for quote in cite_for_fact(link, timing):
            text = quote["evidence_text"]
            filed = FILING.search(text)
            if not filed or not re.search(r"\bafter\b", text[:filed.start()], re.I):
                continue
            if not any(p["block_id"] == quote["block_id"] and 0 <= quote["start_char"] - p["end_char"] <= 10
                       for p in cite_for_fact(link, action)):
                continue
            filings = [
                row for row in facts.values() if row["export_legal_status"] == "FILED"
                and (match := FILING.search(row["description"]))
                and normalized(match["document"]) == normalized(filed["document"])
                and all(q["end_char"] <= quote["start_char"] for q in row["source"])
            ]
            if len(filings) == 1 and filings[0] is not action:
                link.update(source_fact_id=filings[0]["fact_id"], target_fact_id=action["fact_id"],
                            raw_relationship="PRECEDES", canonical_relationship="RELATES_TO",
                            description="The cited action took place after the filing.")
                link["source"] = [quote, *(q for q in link["source"] if q != quote)]
                combine_sources(link, filings[0])
                return True
    return False


def check_link(link: dict, facts: dict, *, v14: bool = False) -> str | None:
    """Return a review reason for edges that lack support for an allowed label."""
    first = facts[link["source_fact_id"]]
    second = facts[link["target_fact_id"]]
    if first is second:
        return "Both endpoints resolve to the same proposition."
    label = link["raw_relationship"]
    description = link["description"]
    left = cite_for_fact(link, first)
    right = cite_for_fact(link, second)
    evidence = normalized(" ".join(q["evidence_text"] for q in link["source"]))

    if v14:
        if label in CAUSAL_LABELS | {"SUPPORTS"} and any(
            re.search(r"\bi (?:agree|concur)[.\s]*$", normalized(q["evidence_text"])) for q in first["source"]
        ) and re.search(r"\b(?:agree[ds]?|concur(?:s|red)?|concurrence)\b", first["description"], re.I):
            return "A bare concurrence records agreement without giving a reason for the ruling."
        if "unresolved fact" in description or set(SCOPED_FACT_ID.findall(description)) - {
            first["fact_id"], second["fact_id"],
        }:
            return "Description refers to a fact outside this pair."
        if label == "SUPPORTS" and second["polarity"] == "UNCERTAIN" and re.search(
            r"\b(?:specific order|ordered|unconditionally)\b", description, re.I
        ):
            return "An unconditional order would overstate the cited conditional reasoning."
        if label in {"SUPPORTS", "DEPENDS_ON"} and not (left and right):
            return "One or both endpoint passages are absent from the stated justification."

    def revise(kind, wording, reverse=False):
        if reverse:
            link.update(source_fact_id=second["fact_id"], target_fact_id=first["fact_id"])
        link.update(raw_relationship=kind, canonical_relationship="RELATES_TO", description=wording)

    if label in CAUSAL_LABELS | {"PRECEDES"} and filing_sequence(link, first, second, facts):
        return None
    if label in {"CONTRADICTS", "OPPOSED_BY"}:
        a, b = grounded_claim(first), grounded_claim(second)
        if a and b and a[:2] == b[:2] and a[2] == b[2]:
            if {first["source_type"], second["source_type"]} in (
                {"RESPONDENT_ARGUMENT", "COURT_FINDING"}, {"PETITIONER_ALLEGATION", "COURT_FINDING"},
            ):
                revise("SUPPORTS", "The court's finding confirms the party's position on the same point.",
                       reverse=first["source_type"] != "COURT_FINDING")
                return None
            return "Both passages assert the same proposition."
        if not left or not right or re.search(r"\b(?:relates to|supports?|agrees? with|supported by)\b", description, re.I):
            return "The cited passages or description do not establish opposing positions."
        if re.search(r"\b(?:provides|states|reads) that\b", first["description"], re.I) and label == "OPPOSED_BY":
            return "Distinguish statutory text from an opposing submission."
    elif label in CAUSAL_LABELS:
        if (left and right and second["source_type"] == "COURT_FINDING"
                and re.search(r"\b(?:not (?:relying|relied)|non-reliance)\b", first["description"], re.I)
                and re.search(r"\b(?:not|no)\b.*\bview\b", second["description"], re.I)
                and re.search(r"\bview\b.{0,100}\bnot relied upon\b", evidence)):
            revise("SUPPORTS", "Counsel's non-reliance explains why the court declined to express a view.")
            return None
        if left and any(states_outcome(q, first, second) and any(
            0 <= q["start_char"] - p["end_char"] <= 500 for p in left
        ) for q in right):
            return None
        if any(re.match(r"^(?:thereafter|subsequently|later)\b", normalized(q["evidence_text"]))
               and any(0 <= q["start_char"] - p["end_char"] <= 20 for p in left) for q in right):
            revise("PRECEDES", "The source event occurred before the target event.")
            return None
        if (left and right and re.search(r"\boffer(?:ed)?\b", first["description"], re.I)
                and re.search(r"\b(?:refused|not prepared to accept|declined)\b", second["description"], re.I)
                and re.search(r"\b(?:refused|not prepared to accept|declined)\b", evidence)
                and any(0 <= end["start_char"] - start["end_char"] <= 200 for start in left for end in right)):
            revise("PRECEDES", "The offer preceded the reported refusal.")
            return None
        return "No explicit cause and effect between these endpoints."
    elif label == "DEPENDS_ON" and NO_COSTS.search(first["description"]) and "dismiss" in normalized(second["description"]):
        if not re.search(r"\b(?:because|due to|as a result of|consequent upon)\b.{0,80}\bdismiss", evidence):
            return "The costs decision has no stated dependency on dismissal."
    elif label == "SUPPORTS":
        if proposition(first)[0] == "dismissal" and re.search(
            r"\b(?:cannot be sustained|unsustainable|no merit|not entitled to relief)\b", second["description"], re.I
        ):
            if left and right and any(states_outcome(q, second, first) for q in left):
                revise("SUPPORTS", "The stated reason supports the dismissal.", reverse=True)
                return None
            return "Check whether the proposed reason supports dismissal."
        if re.search(r"\b(?:agrees?|concur(?:s|red)?)\b", first["description"], re.I) and not right:
            return "Concurrence alone supplies no independent reason for the order."
        if re.search(r"\b(?:is|was) (?:supported by|based on)\b", description, re.I):
            ids = SCOPED_FACT_ID.findall(description)
            if ids == [first["fact_id"], second["fact_id"]] and left and right:
                revise("SUPPORTS", "The source gives the reasoning for the target proposition.", reverse=True)
    return None


def supported_connections(facts: dict, parties: set[str], *, v14: bool = False):
    """Propose only unique, evidence-backed pairs. IDs and chunk boundaries may change between runs."""
    def find(description, evidence, speakers):
        for row in facts.values():
            if row["source_type"] in speakers and re.search(description, row["description"], re.I):
                for quote in row["source"]:
                    if re.search(evidence, quote["evidence_text"], re.I):
                        yield row, quote

    court = {"COURT_FINDING"}
    submissions = {"PETITIONER_ALLEGATION", "RESPONDENT_ARGUMENT"}
    non_reliance = r"\b(?:not (?:relying|relied)|non[- ]reliance|did not rely)\b"
    deferred = r"\b(?:left|deferred|future determination|not (?:to )?express|declined to decide)\b"
    unsupported = r"\b(?:cannot be sustained|could not be sustained|unsustainable)\b"
    grievance = r"\b(?:sense of grievance|legitimate grievance)\b"
    rules = [
        ("non_reliance", find(non_reliance, non_reliance, submissions),
         find(deferred, r"\b(?:leave|express any view)\b", court),
         "SUPPORTS", "Counsel's non-reliance explains why the court left the issue open."),
        ("dismissal", find(unsupported, unsupported, court),
         find(r"\bdismissed\b", r"\b(?:therefore|accordingly|consequently)\b.{0,80}\bdismissed\b", court),
         "SUPPORTS", "The complaint could not be sustained, supporting dismissal."),
        ("costs", find(grievance, grievance, court),
         find(NO_COSTS.pattern, r"\bin the circumstances\b.{0,100}\bcosts\b", court),
         "SUPPORTS", "The court acknowledged the grievance when declining to award costs."),
        ("filing", find(FILING.pattern, FILING.pattern, {"NEUTRAL"}),
         find(r"\b(?:sent|paid|issued|served|delivered)\b.{0,160}\bafter\b",
              r"\bafter\b.{0,60}\bfiled\b", submissions | {"NEUTRAL"}),
         "PRECEDES", "The reported action occurred after the filing."),
    ]
    if v14:
        speakers = court | submissions | {"NEUTRAL"}
        rules.append(("return", find(r"\breceived\b", r"\breceived\b", speakers),
                      find(r"\breturned\b", r"\breturned\b", speakers),
                      "PRECEDES", "Receipt of the instrument preceded its return."))
    for rule, sources, targets, label, description in rules:
        matches = defaultdict(dict)
        sources = list(sources)
        for target, end in targets:
            for source, start in sources:
                if source is target:
                    continue
                left_ids, right_ids = (
                    {p["entity_id"] for p in row["participants"]} & parties for row in (source, target)
                )
                if left_ids and right_ids and left_ids.isdisjoint(right_ids):
                    continue
                distance = end["start_char"] - start["end_char"]
                same_block = start["block_id"] == end["block_id"]
                if rule == "return":
                    if not same_block or not 0 <= distance <= 10 or not left_ids & right_ids:
                        continue
                    texts = [source["description"], target["description"], start["evidence_text"], end["evidence_text"]]
                    common = set.intersection(*(set(INSTRUMENT_MENTION.findall(normalized(t))) for t in texts))
                    if (len(common) != 1 or any(f["polarity"] != "AFFIRMED" for f in (source, target))
                            or any(re.search(r"\b(?:another|different|other|second|never|not)\s+(?:received|returned|cheque)\b",
                                             t, re.I) for t in texts)):
                        continue
                elif rule == "non_reliance":
                    if not same_block or not re.search(
                        r"\b(?:not relied upon|not relying on)\b.{0,180}\b(?:accordingly|leave|decide)\b",
                        end["evidence_text"], re.I,
                    ):
                        continue
                elif rule == "dismissal":
                    # The court can state its reason immediately before or after the order.
                    reason_after_order = 0 <= start["start_char"] - end["end_char"] <= 10
                    if not same_block or not (reason_after_order or (v14 and 0 <= distance <= 10)):
                        continue
                elif rule == "costs":
                    if not same_block or not 0 <= distance <= 10:
                        continue
                else:
                    filed = FILING.search(start["evidence_text"])
                    later = FILING.search(end["evidence_text"])
                    if (source["export_legal_status"] != "FILED" or not 0 <= distance <= 1500 or not later
                            or normalized(filed["document"]) != normalized(later["document"])):
                        continue
                matches[target["fact_id"]][source["fact_id"]] = (start, end)
        for target_id, candidates in matches.items():
            if len(candidates) != 1:
                continue
            source_id, (start, end) = next(iter(candidates.items()))
            link = {"source_fact_id": source_id, "target_fact_id": target_id,
                    "raw_relationship": label, "canonical_relationship": "RELATES_TO",
                    "description": description, "source": [end]}
            combine_sources(link, {"source": [start]})
            yield rule, link


def v15_link_issue(link: dict, facts: dict) -> str | None:
    """Check the final endpoints after any direction or label correction."""
    first = facts[link["source_fact_id"]]
    second = facts[link["target_fact_id"]]
    label = link["raw_relationship"]
    if not all(cite_for_fact(link, row) for row in (first, second)):
        return "Check evidence for both endpoints of this connection."
    if label == "PRECEDES" and any(row["polarity"] == "NEGATED" for row in (first, second)):
        return "Confirm chronology involving a denied event."
    if label == "DEPENDS_ON":
        evidence = " ".join(q["evidence_text"] for q in link["source"])
        if not re.search(r"\b(?:if|unless|only|depends?|dependent|requires?|subject to|provided that|"
                         r"prerequisite|condition|without|necessary|contingent|in the absence of)\b", evidence, re.I):
            return "Check whether the passages establish a dependency or independent grounds."
    link["canonical_relationship"] = "LEADS_TO" if label in CAUSAL_LABELS else "RELATES_TO"
    return None


def judicial_connections(facts: dict):
    """Recover an explicit judicial consequence only when its adjacent premise is unambiguous."""
    findings = [f for f in facts.values() if f["source_type"] == "COURT_FINDING"]
    by_block = defaultdict(list)
    for fact_row in findings:
        for quote in fact_row["source"]:
            by_block[quote["block_id"]].append((fact_row, quote))
    for target in findings:
        for end in target["source"]:
            text = end["evidence_text"]
            if not re.match(r"^(?:consequently|therefore|accordingly)\b", text, re.I):
                continue
            if not re.search(r"\b(?:relief|remedy|entitled|entitlement|jurisdiction)\b", text, re.I):
                continue
            nearby = [(row, q) for row, q in by_block[end["block_id"]]
                      if row is not target and 0 <= end["start_char"] - q["end_char"] <= 10]
            if len(nearby) != 1:
                continue
            reason, start = nearby[0]
            if not states_outcome(end, reason, target) or not re.search(
                r"\b(?:right|entitled|entitlement|law|jurisdiction|provision)\b", start["evidence_text"], re.I
            ):
                continue
            if PARTY_STATEMENT.search(start["evidence_text"]) or PARTY_STATEMENT.search(text):
                continue
            yield "judicial_consequence", {
                "source_fact_id": reason["fact_id"], "target_fact_id": target["fact_id"],
                "raw_relationship": "SUPPORTS", "canonical_relationship": "RELATES_TO",
                "description": "The court draws this legal conclusion from the preceding reasoning.",
                "source": [end, start],
            }


def review_v16_support(link: dict, facts: dict) -> str | None:
    """Check the wording against the actual conditions and grounds before the usual link review."""
    if link["raw_relationship"] != "SUPPORTS":
        return None
    first, second = (facts[link[key]] for key in ("source_fact_id", "target_fact_id"))
    if first is second or any(f["source_type"] != "COURT_FINDING" for f in (first, second)):
        return None
    left, right = cite_for_fact(link, first), cite_for_fact(link, second)
    if not left or not right:
        return None
    if (second["export_legal_status"] == "COURT_INTERPRETATION" and second["polarity"] == "UNCERTAIN"
            and re.search(r"\bif\b", second["description"], re.I)
            and any(re.match(r"^if\b", q["evidence_text"], re.I) for q in right)):
        link["description"] = "The stated rule supports this conditional interpretation. " + second["description"]
    # A move to another limb of a provision does not itself establish support.
    if (any(re.match(r"^(?:the )?(?:latter|other|second) (?:part|limb) of\b", q["evidence_text"], re.I)
            for q in right)
            and not any(states_outcome(q, first, second) for q in right)
            and max(q["end_char"] for q in left) <= min(q["start_char"] for q in right)):
        return "Separate statutory grounds without an explicit reasoning link."
    return None


def reconcile_links(graph: dict, facts: dict, remap: dict, *, v12: bool = False, v14: bool = False,
                    v15: bool = False, v16: bool = False, enhanced=False, v19_mode=False) -> tuple[dict, dict]:
    links, entries, positions = {}, [], {}
    parties = {e["entity_id"] for e in graph["entities"] if e["canonical_entity_type"] in PARTY_TYPES}
    proposals = list(supported_connections(facts, parties, v14=v14)) if v12 else []
    if v16:
        proposals.extend(judicial_connections(facts))
    if v19_mode:
        proposals.extend(v19.explicit_connections(facts))
    if enhanced:
        proposals = [(rule, link) for rule, link in proposals if not v18.edge_issue(link, facts)]
    preferred = defaultdict(set)
    if v14:
        for _, proposed in proposals:
            endpoints = proposed["source_fact_id"], proposed["target_fact_id"]
            preferred[frozenset(endpoints)].add((*endpoints, proposed["raw_relationship"]))
    for pos, original in enumerate(graph["fact_relationships"], 1):
        link = deepcopy(original)
        for field in ("source_fact_id", "target_fact_id"):
            link[field] = remap[link[field]]
        link["description"] = final_description_ids(link["description"], remap)
        reason = review_v16_support(link, facts) if v16 else None
        reason = reason or check_link(link, facts, v14=v14)
        if (v15 or v16) and not reason:
            reason = v15_link_issue(link, facts)
        if enhanced and not reason:
            reason = v18.edge_issue(link, facts)
        if v19_mode and not reason:
            reason = v19.relationship_issue(link, facts)
        key = (link["source_fact_id"], link["target_fact_id"], link["raw_relationship"])
        alternatives = preferred.get(frozenset(key[:2]), set())
        if len(alternatives) == 1 and key not in alternatives:
            reason = "The cited passages support a different direction or label for this pair."
        entry = {"input_position": pos, "warnings": [], "corrections": []}
        if reason:
            entry.update(status="needs_review", reason=reason, candidate=link)
            entry["warnings"].append(reason)
        else:
            if key in links:
                combine_sources(links[key], link)
                entry["status"] = "duplicate"
            else:
                entry["status"] = "corrected" if link != original else "retained"
                links[key] = link
                positions[key] = len(links)
            entry["position"] = positions[key]
            if entry["status"] == "corrected":
                entry["corrections"] = [field for field in link if link[field] != original[field]]
        entries.append(entry)
    report = {"case_id": graph["case_id"], "relationships_reviewed": len(entries), "entries": entries}
    if v12:
        existing = {frozenset(key[:2]) for key in links}
        report["restored"] = []
        for rule, link in proposals:
            key = link["source_fact_id"], link["target_fact_id"], link["raw_relationship"]
            pair = frozenset(key[:2])
            if pair in existing or len(preferred.get(pair, set())) > 1:
                continue
            existing.add(pair)
            links[key] = link
            report["restored"].append({"rule": rule, "position": len(links), "link": link})
            for entry in entries:
                old = entry.get("candidate")
                if old and {old["source_fact_id"], old["target_fact_id"]} == pair:
                    entry.update(status="replaced", position=len(links))
    graph["fact_relationships"] = list(links.values())
    return links, report


def reconcile_v11(graph: dict, review: dict, case_dir: Path, blocks: dict, *,
                  v12: bool = False, v14: bool = False, v15: bool = False, v16: bool = False,
                  opinion_case: Case | None = None, v19_mode: bool = False) -> None:
    """Consolidate after the v8 merge, before projection. Preserve the original records for audit."""
    merged = case_dir / "merged"
    audits = case_dir / "review"
    mapping = read_json(merged / "id_mapping.json")
    registry = read_json(merged / "entity_registry.json")
    write_json(audits / "before_reconciliation.json", {
        "graph": graph, "mapping": mapping, "merge_review": review,
        "relationship_review": read_json(audits / "relationship_review.json"),
    })
    enhanced = opinion_case is not None
    if v19_mode:
        v19.prepare_merge(opinion_case, blocks, graph, registry, review)
    elif enhanced:
        v18.attach_authors(opinion_case, blocks, graph, registry, review)
        v18.consolidate_citations(graph)
    entity_ids = consolidate_entities(graph, registry, v12=v12, v14=v14, v16=v16, enhanced=enhanced,
                                      v19_mode=v19_mode)
    fact_ids, candidates = consolidate_facts(graph, v12=v12, enhanced=enhanced, v19_mode=v19_mode)
    facts = {row["fact_id"]: row for row in graph["facts"]}
    links, link_review = reconcile_links(graph, facts, fact_ids, v12=v12, v14=v14, v15=v15, v16=v16,
                                         enhanced=enhanced, v19_mode=v19_mode)
    if v12:
        review["relationships_restored"] = len(link_review["restored"])
        print(f"Restored {review['relationships_restored']} relationships from cited passages.", flush=True)
    chunks_for_fact = defaultdict(set)
    for chunk_id, chunk in mapping["chunks"].items():
        for collection, remap in (("entities", entity_ids), ("facts", fact_ids)):
            chunk[collection] = {local: remap[old] for local, old in chunk[collection].items()}
        for identifier in chunk["facts"].values():
            chunks_for_fact[identifier].add(chunk_id)
    issues = validate_references(graph)
    if issues:
        raise ValueError(issues[0])
    aliases = defaultdict(set)
    for entity in graph["entities"]:
        for name in (entity["name"], *entity["aliases"]):
            aliases[normalized(name)].add(entity["entity_id"])
    review["entity_identity_candidates"] = [
        {"shared_name_or_alias": name, "entity_ids": sorted(ids)}
        for name, ids in aliases.items() if name and len(ids) > 1
    ]
    reported = {tuple(sorted(pair["fact_ids"])) for pair in candidates}
    for pair in review["fact_duplicate_candidates"]:
        mapped = tuple(sorted({fact_ids[value] for value in pair["fact_ids"]}))
        if len(mapped) > 1 and mapped not in reported:
            candidates.append({"fact_ids": list(mapped)})
            reported.add(mapped)
    review["fact_duplicate_candidates"] = candidates
    if v19_mode:
        v19.remap_overlaps(review, fact_ids)
    review["cross_chunk_candidates"] = cross_chunk_candidates(facts, chunks_for_fact, blocks, links)
    for group in review["cross_chunk_candidates"]:
        group["status"] = "needs_review"
    review["consolidated_entities"] = {k: v for k, v in entity_ids.items() if k != v}
    review["consolidated_facts"] = {k: v for k, v in fact_ids.items() if k != v}
    pending = sum(entry["status"] == "needs_review" for entry in link_review["entries"])
    review["relationships_pending_review"] = pending
    print(f"Consolidated {len(review['consolidated_entities'])} entities and {len(review['consolidated_facts'])} facts. "
          f"Relationships held for review: {pending} | See review/relationship_review.json", flush=True)
    write_json(merged / "id_mapping.json", mapping)
    write_json(merged / "entity_registry.json", registry)
    write_json(audits / "relationship_review.json", link_review)
    write_json(audits / "merge_review.json", review)


def start_ollama_server(case_dir: Path) -> subprocess.Popen:
    executable = shutil.which("ollama")
    if not executable and os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        installed = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Ollama" / "ollama.exe"
        if installed.is_file():
            executable = str(installed)
    if not executable:
        raise OllamaUnavailableError("Ollama is offline and its executable was not found. Open Ollama and retry.")

    print(f"Starting a temporary Ollama server at {API_ROOT}...", flush=True)
    try:
        with (case_dir / "reports" / "ollama_server.log").open("ab") as log:
            return subprocess.Popen(
                [executable, "serve"],
                env={**os.environ, "OLLAMA_HOST": API_ROOT.removeprefix("http://")},
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
    except OSError as exc:
        raise OllamaUnavailableError(f"Could not start Ollama: {exc}. Open Ollama and retry.") from exc


@contextmanager
def single_case_ollama(settings: OllamaSettings, case_dir: Path):
    """Reuse the user's server or own a temporary one for this run."""
    print(f"Checking local Ollama for {settings.model}...", flush=True)
    deadline = perf_counter() + OLLAMA_STARTUP_SECONDS
    server = None
    try:
        while (remaining := deadline - perf_counter()) > 0:
            try:
                client = Ollama(settings, case_dir, probe_timeout=min(5, remaining))
                break
            except OllamaNotReady as exc:
                # A timeout can mean an existing server is still initializing.
                if server is None and exc.connection_refused:
                    server = start_ollama_server(case_dir)
                if server is not None and server.poll() is not None:
                    log = case_dir / "reports" / "ollama_server.log"
                    raise OllamaUnavailableError(f"Ollama exited during startup. See {log}") from None
                sleep(0.5)
        else:
            detail = f"See {case_dir / 'reports' / 'ollama_server.log'}" if server else "Open Ollama and retry."
            raise OllamaUnavailableError(f"Ollama did not respond at {API_ROOT} within {OLLAMA_STARTUP_SECONDS}s. {detail}")
        print(f"Ollama ready. Found {settings.model}.", flush=True)
        yield client
    finally:
        if server is not None and server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


@contextmanager
def measure_stage(stage_seconds: dict[str, float], stage: str):
    started = perf_counter()
    try:
        yield
    finally:
        stage_seconds[stage] = round(perf_counter() - started, 3)


def format_duration(seconds: float) -> str:
    minutes, remainder = divmod(round(seconds, 2), 60)
    if minutes:
        return f"{int(minutes)}m {remainder:05.2f}s"
    return f"{remainder:.2f}s"


def print_case_summary(final_path: Path, export: dict, review: dict) -> None:
    counts = export["counts"]
    print(f"Final JSON: {final_path}", flush=True)
    print(
        f"Schema and counts verified | Entities {counts['entities']} | Facts {counts['facts']} | "
        f"Relationships {counts['fact_relationships']} | Citations {counts['citations']}", flush=True,
    )
    print(
        f"For review | Shared names or aliases {len(review['entity_identity_candidates'])} | "
        f"Possible duplicate fact pairs {len(review['fact_duplicate_candidates'])} | "
        f"Label warnings {len(export['label_warnings'])}", flush=True,
    )


def run_case() -> None:
    rows = read_manifest()
    run_loaded_case(
        load_case(CASE_PATH, rows), rows, version=RUN_VERSION, settings=OLLAMA, output_root=CASE_OUTPUT_ROOT,
        stop_after=STOP_AFTER, verify_cross_chunk_links=VERIFY_CROSS_CHUNK_LINKS, auto_start_ollama=True,
    )


def run_loaded_case(
    case: Case, rows: list[dict], *, version: str, settings: OllamaSettings, output_root: Path,
    stop_after: str = "merge", verify_cross_chunk_links: bool = False, auto_start_ollama: bool = False,
) -> Path:
    started = perf_counter()
    if stop_after not in {"chunks", "extract", "merge"}:
        raise ValueError(f"Unrecognized STOP_AFTER: {stop_after}")
    if version == "v4":
        raise ValueError("v4 is reserved for the offline export. Use v18 or a fresh run label.")
    revision = settings.extraction_revision
    focused = revision in (10, 11, 12, 14, 15, 16, 17, 18, 19)
    with case_workspace(output_root, case.case_id, version=version) as case_dir, ExitStack() as services:
        extraction_report = case_dir / "reports" / "extraction_run.json"
        if extraction_report.exists():
            previous = read_json(extraction_report)
            expected_revision = settings.extraction_revision
            expected_prompt = ENTITY_PROMPT.name if settings.staged_extraction else EXTRACT_PROMPT.name
            if revision in (14, 15):
                expected_prompt = f"run_case.py:v{revision}"
            if previous.get("extraction_revision") != expected_revision or previous.get("prompt") != expected_prompt:
                raise ValueError("This folder uses a different extraction revision. Set a new RUN_VERSION.")
        report_path = case_dir / "reports" / "pipeline_report.json"
        history_dir = report_path.parent / "invocations"
        history_dir.mkdir(exist_ok=True)
        invocation = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
        stage_seconds: dict[str, float] = {}
        report = {
            "case_id": case.case_id,
            "run_version": version,
            "invocation": invocation,
            "source_file": case.metadata["source_file"],
            "source_sha256": case.source_sha256,
            "stop_after": stop_after,
            "last_completed_stage": None,
            "status": "running",
            "stage_seconds": stage_seconds,
        }
        write_json(report_path, report)
        stage = "chunks"
        client = None
        try:
            with measure_stage(stage_seconds, stage):
                manifest = write_chunks(case, case_dir / "chunks", CHUNK_TOKENS, OVERLAP_TOKENS)
            report["last_completed_stage"] = stage
            report["chunk_count"] = len(manifest["chunks"])
            print(f"{case.case_id}: {report['chunk_count']} chunks at {case_dir / 'chunks'}", flush=True)
            if stop_after != "chunks":
                if auto_start_ollama:
                    stage = "ollama"
                    with measure_stage(stage_seconds, stage):
                        client = services.enter_context(single_case_ollama(settings, case_dir))
                stage = "extract"
                write_json(report_path, report)
                with measure_stage(stage_seconds, stage):
                    blocks = read_chunk_blocks(case_dir, manifest)
                    if client is None:
                        client = Ollama(settings, case_dir)
                    if focused:
                        extractions = extract_focused_chunks(client, case, manifest, blocks)
                        if revision == 17:
                            resume = read_json(case_dir / "reports" / "resume_v16.json")
                            report["v16_chunks_imported"] = len(resume["imported_chunks"])
                        reviews = [
                            read_json(case_dir / "reports" / "coverage" / f"{chunk['chunk_id']}.json")
                            for chunk in extractions
                        ]
                        report["unresolved_coverage"] = sum(len(r["unresolved"]) for r in reviews)
                        report["record_warnings"] = sum(len(r["warnings"]) for r in reviews)
                        if revision == 18:
                            report["held_facts"] = sum(len(r["held_facts"]) for r in reviews)
                            report["held_links"] = sum(len(r["held_links"]) for r in reviews)
                            print(f"Evidence review held {report['held_facts']} facts and "
                                  f"{report['held_links']} links. See reports/coverage/", flush=True)
                        if revision in (12, 14, 15, 16, 17, 18, 19):
                            report["chunk_strategies"] = {r["chunk_id"]: r["strategy"] for r in reviews}
                        print(
                            f"Coverage items needing review: {report['unresolved_coverage']} | "
                            f"Record warnings: {report['record_warnings']} | See reports/coverage/", flush=True,
                        )
                    else:
                        extract = extract_staged_chunks if settings.staged_extraction else extract_chunks
                        extractions = extract(client, case, manifest, blocks)
                report["last_completed_stage"] = stage
            if stop_after == "merge":
                stage = "merge"
                write_json(report_path, report)
                print(f"Merging {case.case_id}", flush=True)
                with measure_stage(stage_seconds, stage):
                    merge_config = case_dir / "reports" / "merge_config.json"
                    config = {"verify_cross_chunk_links": verify_cross_chunk_links}
                    if revision in (11, 12, 14, 15, 16, 17, 18, 19):
                        config["reconciliation_revision"] = revision
                    if settings.review_relationships:
                        config["review_relationships"] = True
                    if settings.refine_relationships:
                        config["evidence_based_links"] = True
                    remap_ids = settings.preserve_qualifications
                    if remap_ids:
                        config["remap_description_ids"] = True
                    if merge_config.exists() and read_json(merge_config) != config:
                        raise ValueError("Merge settings changed. Set a new RUN_VERSION for this case.")
                    write_json(merge_config, config)
                    verifier = client if verify_cross_chunk_links else None
                    final_path = merged_graph_path(case_dir, case.case_id, case.metadata["source_file"])
                    full_path = None
                    if settings.target_labels:
                        full_path = final_path.parent / "full" / final_path.name
                        full_path.parent.mkdir(exist_ok=True)
                    graph, review = merge_case(
                        case, extractions, blocks, rows, case_dir, verifier,
                        graph_path=full_path, refine_links=settings.review_relationships,
                        evidence_based_links=settings.refine_relationships, remap_description_ids=remap_ids,
                    )
                    if full_path is not None:
                        if revision in (11, 12, 14, 15, 16, 17, 18, 19):
                            reconcile_v11(graph, review, case_dir, blocks, v12=revision in (12, 14, 15, 16, 17, 18, 19),
                                          v14=revision in (14, 15, 16, 17, 18, 19), v15=revision == 15, v16=revision in (16, 17, 18, 19),
                                          opinion_case=case if revision in (18, 19) else None, v19_mode=revision == 19)
                            if revision in (12, 14, 15, 16, 17, 18, 19):
                                report["relationships_restored"] = review["relationships_restored"]
                                report["relationships_pending_review"] = review["relationships_pending_review"]
                            write_json(full_path, graph)
                        export_path = case_dir / "reports" / "export_report.json"
                        if revision in (16, 17, 18, 19):
                            issues = schema_issues(graph, TARGET_GROUNDED_SCHEMA) or validate_references(graph)
                            if issues:
                                raise ValueError(f"Invalid full graph: {issues[0]}")
                            if revision == 19:
                                graph = v19.export_view(case, graph)
                            elif revision == 18:
                                graph = v18.export_view(case, graph)
                            graph = v16_export_view(graph)
                        write_final_graph(
                            graph, final_path, full_path, export_path,
                            remap_description_ids=remap_ids,
                        )
                        report["merged_graph"] = final_path.relative_to(case_dir).as_posix()
                        report["full_graph"] = full_path.relative_to(case_dir).as_posix()
                        if focused or settings.staged_extraction:
                            print_case_summary(final_path, read_json(export_path), review)
                report["last_completed_stage"] = stage
        except (Exception, KeyboardInterrupt) as exc:
            report.update(status="failed", failed_stage=stage, error=str(exc) or type(exc).__name__)
            raise
        else:
            report["status"] = "complete"
            print(f"Completed {stop_after}: {case_dir}", flush=True)
        finally:
            total_seconds = round(perf_counter() - started, 3)
            report["total_elapsed_seconds"] = total_seconds
            if (focused or settings.staged_extraction) and client is not None:
                report["ollama_requests"] = client.requests_sent
                report["failed_attempts"] = client.failed_attempts
                print(f"Ollama requests this run: {client.requests_sent}, failed attempts: {client.failed_attempts}")
            write_json(report_path, report)
            write_json(history_dir / f"{invocation}.json", report)
            labels = {"chunks": "Chunking", "ollama": "Ollama startup", "extract": "Extraction", "merge": "Merging"}
            print("\nTiming for this run", flush=True)
            for name, seconds in stage_seconds.items():
                label = labels[name]
                if report.get("failed_stage") == name:
                    label += " (incomplete)"
                print(f"  {label}: {format_duration(seconds)}", flush=True)
            print(f"  Total: {format_duration(total_seconds)}", flush=True)
    return case_dir


def main() -> int:
    if len(sys.argv) > 1:
        print("Set CASE_PATH and STOP_AFTER inside run_case.py. This script takes no arguments.", file=sys.stderr)
        return 2
    try:
        run_case()
    except OllamaUnavailableError as exc:
        print(f"Graph extraction stopped: {exc}", flush=True)
        return 1
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Graph extraction stopped: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Graph extraction interrupted.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
