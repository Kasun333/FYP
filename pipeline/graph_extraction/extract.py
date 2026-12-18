"""Call local Ollama sequentially and preserve each raw response."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from .chunking import SENTENCE_GAP
from .common import Case, digest, fingerprint, read_json, write_json
from .fact_labels import fact_label_issues
from .qualifications import preserve_unproved_conditions
from .schema import QUOTE_ID, SCHEMA_VERSION, array, choice, citation, entity, fact, graph_fields, obj, relationship, schema_issues
from .validate import EvidenceLocationError, evidence_records, ground_quote, validate_references

PROMPT_DIR = Path(__file__).with_name("prompts")
EXTRACT_PROMPT = PROMPT_DIR / "extract_passages_v1.txt"
LINK_PROMPT = PROMPT_DIR / "verify_links_v1.txt"
RECOVERY_PROMPT = PROMPT_DIR / "extract_by_record_v1.txt"
COVERAGE_PROMPT = PROMPT_DIR / "review_coverage_v1.txt"
FACT_LABEL_PROMPT = PROMPT_DIR / "fact_labels_v3.txt"
EXPORT_LABEL_PROMPT = PROMPT_DIR / "final_json_labels_v5.txt"
RELATIONSHIP_PROMPT = PROMPT_DIR / "relationship_rules_v6.txt"
API_ROOT = "http://127.0.0.1:11434"
RECORD_RETRY_HINT = (
    "The previous reply exceeded the budget. Return only the requested record type. "
    "Use short descriptions and passage IDs only for evidence. Preserve distinct propositions."
)
PASSAGE_SOURCE = {**array(QUOTE_ID, minimum=1), "uniqueItems": True}
PASSAGE_GRAPH_SCHEMA = obj(**graph_fields(PASSAGE_SOURCE))
COVERAGE_SCHEMA = obj(entities=array(entity(PASSAGE_SOURCE)), facts=array(fact(PASSAGE_SOURCE)))
TARGET_PASSAGE_SCHEMA = obj(**graph_fields(PASSAGE_SOURCE, target_labels=True))
TARGET_COVERAGE_SCHEMA = obj(
    entities=array(entity(PASSAGE_SOURCE, target_labels=True)),
    facts=array(fact(PASSAGE_SOURCE, target_labels=True)),
)
COVERAGE_CUES = re.compile(
    r"\b(?:if|unless|provided that|subject to|except|might have been different|"
    r"no (?:material|evidence)|leave (?:the|that) question|"
    r"did not deal with|decline to decide|dismiss(?:ed|al)?|costs|"
    r"we (?:hold|find|conclude|are of the view)|it appears to us)\b",
    re.IGNORECASE,
)


class OllamaUnavailableError(RuntimeError):
    """The local server or requested model is unavailable."""


class OllamaNotReady(OllamaUnavailableError):
    """A transient failure while checking the local server."""

    def __init__(self, reason: OSError):
        self.connection_refused = isinstance(reason, ConnectionRefusedError)
        super().__init__(f"Cannot reach local Ollama at {API_ROOT}: {reason}. Check that Ollama is running.")


class PassageRecoveryNeeded(RuntimeError):
    """The full-graph reply needs a retry using indexed source passages."""


class EvidenceReferenceError(ValueError):
    """The model's evidence table contains missing or ambiguous IDs."""


class GraphReferenceError(ValueError):
    """The graph contains a duplicate ID or an invalid reference."""


class RepeatedFactsError(ValueError):
    """The response is repeating a sequence of propositions."""


class FactLabelError(ValueError):
    """Fact labels conflict with the wording of the claim or its evidence."""


def read_fact_prompt(path: Path, settings: OllamaSettings) -> str:
    prompt = path.read_text(encoding="utf-8")
    if settings.target_labels:
        prompt += "\n\n" + EXPORT_LABEL_PROMPT.read_text(encoding="utf-8")
        if settings.review_relationships and not settings.refine_relationships and path != COVERAGE_PROMPT:
            prompt += "\n\n" + RELATIONSHIP_PROMPT.read_text(encoding="utf-8")
    elif settings.check_fact_labels:
        prompt += "\n\n" + FACT_LABEL_PROMPT.read_text(encoding="utf-8")
    return prompt


def unique_json_keys(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON property: {key}")
        result[key] = value
    return result


def token_summary(response: dict) -> str:
    counts = []
    for field, label in (("prompt_eval_count", "prompt"), ("eval_count", "generated")):
        count = response.get(field)
        if isinstance(count, int):
            counts.append(f"{count:,} {label} tokens")
    return " | " + ", ".join(counts) if counts else ""


@dataclass(frozen=True)
class OllamaSettings:
    model: str
    context_tokens: int = 8192
    output_tokens: int = 4096
    retries: int = 2
    timeout_seconds: int = 600
    check_fact_labels: bool = False
    target_labels: bool = False
    review_relationships: bool = False
    refine_relationships: bool = False
    preserve_qualifications: bool = False
    staged_extraction: bool = False
    think: bool | None = False  # Omit the option for models without a thinking mode.

    @property
    def raw_output_group(self) -> str:
        return "nemotron" if self.model.startswith("nemotron:") else "qwen"

    @property
    def extraction_revision(self) -> int | None:
        if self.staged_extraction:
            return 9
        if self.target_labels:
            if self.preserve_qualifications:
                return 8
            if self.refine_relationships:
                return 7
            return 6 if self.review_relationships else 5
        return 3 if self.check_fact_labels else None


def read_fact_stream(response) -> bytes:
    """Assemble an Ollama chat reply, closing a looping fact array before its token limit."""
    content = ""
    offset = None
    decoder = json.JSONDecoder()
    seen = set()
    repeats = 0
    for line in response:
        if not line.strip():
            continue
        packet = json.loads(line)
        if "error" in packet:
            raise ValueError(packet["error"])
        fragment = packet.get("message", {}).get("content", "")
        content += fragment
        if offset is None and "[" in fragment:
            match = re.search(r'"facts"\s*:\s*\[', content)
            if match:
                offset = match.end()
        if offset is not None and "}" in fragment:
            while True:
                boundary = re.match(r"[\s,]*", content[offset:]).end() + offset
                try:
                    row, offset = decoder.raw_decode(content, boundary)
                except json.JSONDecodeError:
                    break  # A participant or predicate closed before the enclosing fact.
                if not isinstance(row, dict) or "description" not in row:
                    break
                key = (" ".join(row["description"].casefold().split()), row.get("source_type"),
                       row.get("polarity"), tuple(sorted(p["entity_id"] for p in row.get("participants", []))))
                if key in seen:
                    repeats += 1
                seen.add(key)
                if repeats >= 2:
                    packet.update(done=False, done_reason="repeated_facts")
                    break
        if packet.get("done") or repeats >= 2:
            packet.setdefault("message", {})["content"] = content
            return json.dumps(packet, ensure_ascii=False).encode("utf-8")
    raise ValueError("Ollama ended the fact stream before the final packet.")


class Ollama:
    def __init__(self, settings: OllamaSettings, case_dir: Path, *, probe_timeout: float = 10):
        if not 0 < settings.output_tokens < settings.context_tokens:
            raise ValueError("Ollama's output budget must be greater than zero and smaller than context.")
        if settings.retries < 0 or settings.timeout_seconds <= 0:
            raise ValueError("Ollama needs a positive timeout and nonnegative retries.")
        self.settings = settings
        self.case_dir = case_dir
        self.requests_sent = 0
        self.failed_attempts = 0
        self.connection = build_opener(ProxyHandler({}))
        try:
            with self.connection.open(f"{API_ROOT}/api/tags", timeout=probe_timeout) as response:
                installed = {entry["name"]: entry["digest"] for entry in json.load(response)["models"]}
        except OSError as exc:
            # urllib wraps socket errors in URLError.
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, (ConnectionRefusedError, TimeoutError)):
                raise OllamaNotReady(reason) from exc
            raise OllamaUnavailableError(f"Cannot query Ollama at {API_ROOT}: {exc}") from exc
        except (HTTPException, ValueError, KeyError, TypeError) as exc:
            raise OllamaUnavailableError(f"Invalid model list from {API_ROOT}/api/tags: {exc}") from exc
        if settings.model not in installed:
            raise OllamaUnavailableError(
                f"Ollama model {settings.model!r} is unavailable. Installed tags: {', '.join(sorted(installed))}"
            )
        self.model_digest = installed[settings.model]

    def generate(self, key: str, prompt: str, payload: dict, schema: dict, check, *,
                 allow_passage_recovery=False, length_retry_hint: str | None = None) -> dict:
        raw_dir = self.case_dir / "raw_outputs" / self.settings.raw_output_group / key
        raw_dir.mkdir(parents=True, exist_ok=True)
        error = ""
        retried_length = False
        output_budget = self.settings.output_tokens
        for attempt in range(1, self.settings.retries + 2):
            prefix = raw_dir / uuid4().hex
            separators = (",", ":") if self.settings.staged_extraction else None
            content = json.dumps(payload, ensure_ascii=False, separators=separators)
            if error:
                content += f"\nCorrect the previous validation failure in your new answer: {error[:500]}"
            request_body = {
                "model": self.settings.model,
                "stream": self.settings.extraction_revision in (18, 19) and "facts" in schema.get("properties", {}),
                **({"think": self.settings.think} if self.settings.think is not None else {}),
                "format": schema,
                "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": content}],
                "options": {
                    "temperature": 0,
                    "num_ctx": self.settings.context_tokens,
                    "num_predict": output_budget,
                },
            }
            request = Request(
                f"{API_ROOT}/api/chat",
                json.dumps(request_body, ensure_ascii=False).encode("utf-8"),
                {"Content-Type": "application/json"},
            )
            label = f"{key} attempt {attempt}/{self.settings.retries + 1}"
            api_result = {}
            recovery_reason = None
            try:
                self.requests_sent += 1
                with self.connection.open(request, timeout=self.settings.timeout_seconds) as response:
                    raw = read_fact_stream(response) if request_body["stream"] else response.read()
                raw_path = prefix.with_suffix(".json")
                with raw_path.open("xb") as stream:
                    stream.write(raw)
                decoded = json.loads(raw)
                if not isinstance(decoded, dict):
                    raise ValueError("Ollama response is not a JSON object.")
                api_result = decoded
                if api_result.get("done_reason") == "repeated_facts":
                    raise RepeatedFactsError("Stopped the stream after repeated fact descriptions")
                if not api_result.get("done") or api_result.get("done_reason") not in (None, "stop"):
                    raise ValueError(f"Ollama did not finish normally: {api_result.get('done_reason')}")
                result = json.loads(api_result["message"]["content"], object_pairs_hook=unique_json_keys)
                issues = schema_issues(result, schema)
                if issues:
                    raise ValueError(issues[0])
                checked_result = check(result)
                print(f"{key} accepted{token_summary(api_result)}", flush=True)
                return {
                    "result": checked_result,
                    "raw_file": raw_path.relative_to(self.case_dir).as_posix(),
                    "raw_sha256": digest(raw),
                    "output_budget": output_budget,
                }
            except HTTPError as exc:
                with prefix.with_suffix(".http-error").open("xb") as stream:
                    stream.write(exc.read())
                error = f"Ollama HTTP {exc.code}; see the archived response."
            except RepeatedFactsError as exc:
                error = str(exc)
                recovery_reason = "repeated_facts"
            except EvidenceLocationError as exc:
                error = str(exc)
                recovery_reason = "evidence_location"
            except EvidenceReferenceError as exc:
                error = str(exc)
                recovery_reason = "evidence_reference"
            except GraphReferenceError as exc:
                error = str(exc)
                if self.settings.review_relationships:
                    recovery_reason = "invalid_graph_reference"
            except FactLabelError as exc:
                error = str(exc)
                recovery_reason = "fact_labels"
            except (OSError, HTTPException, ValueError, KeyError, TypeError) as exc:
                error = str(exc)
            self.failed_attempts += 1
            failure = {"attempt": attempt, "error": error, "output_budget": output_budget}
            if api_result.get("done_reason") == "length":
                recovery_reason = "output_limit"
            if allow_passage_recovery and recovery_reason:
                failure["passage_recovery"] = recovery_reason
            write_json(prefix.with_suffix(".error.json"), failure)
            print(f"{label} failed: {error}{token_summary(api_result)}", flush=True)
            if allow_passage_recovery and recovery_reason:
                raise PassageRecoveryNeeded(error)
            if length_retry_hint and api_result.get("done_reason") == "length":
                if retried_length or attempt > self.settings.retries:
                    raise RuntimeError(f"{key} exceeded the output budget. See the saved replies in {raw_dir}.")
                retried_length = True
                error = length_retry_hint
                count = api_result.get("prompt_eval_count")
                if isinstance(count, int) and count > 0:
                    # Leave room for chat framing and the retry instruction.
                    output_budget = self.settings.context_tokens - count - 256
                    if output_budget <= 0:
                        raise RuntimeError(f"{key} has insufficient context for another reply. See {raw_dir}.")
                    print(f"Retrying {key} with up to {output_budget:,} output tokens.", flush=True)
            if attempt <= self.settings.retries:
                time.sleep(min(2 ** (attempt - 1), 8))
        raise RuntimeError(f"{key} failed after {self.settings.retries + 1} attempts: {error}")


def read_chunk_blocks(case_dir: Path, manifest: dict) -> dict:
    return {
        entry["chunk_id"]: {
            block["block_id"]: block
            for block in read_json(case_dir / "chunks" / entry["meta_file"])["blocks"]
        }
        for entry in manifest["chunks"]
    }


def model_blocks(case: Case, blocks: dict, overlap_ids=()) -> list[dict]:
    return [
        {
            "block_id": key,
            "page": block["page"],
            "printed_page": block["printed_page"],
            "paragraph_number": block["paragraph_number"],
            "kind": block["kind"],
            "overlap": key in overlap_ids,
            "text": case.text[block["start_char"]:block["end_char"]],
        }
        for key, block in blocks.items()
    ]


def read_cached(client: Ollama, path: Path, input_sha256: str, *, include_response=False) -> dict | None:
    if not path.exists():
        return None
    cached = read_json(path)
    if cached["input_sha256"] != input_sha256:
        raise ValueError(f"Cached output belongs to a different run: {path}")
    sources = cached.get("raw_responses", [cached])
    if "recovery_prompt_sha256" in cached:
        prompt = read_fact_prompt(RECOVERY_PROMPT, client.settings)
        if cached["recovery_prompt_sha256"] != digest(prompt.encode("utf-8")):
            raise ValueError(f"Recovery prompt differs from the accepted result: {path}")
    if not sources or any(
        digest((client.case_dir / source["raw_file"]).read_bytes()) != source["raw_sha256"]
        for source in sources
    ) or fingerprint(cached["result"]) != cached["result_sha256"]:
        raise ValueError(f"Cached extraction or its raw response was modified: {path}")
    return cached if include_response else cached["result"]


def save_cached(path: Path, input_sha256: str, response: dict) -> dict:
    write_json(path, {
        **response, "input_sha256": input_sha256, "result_sha256": fingerprint(response["result"]),
    })
    return response["result"]


def cached_stage(client: Ollama, key: str, prompt: str, payload: dict, schema: dict, check, *,
                 cache_context=None, **options) -> dict:
    directory = client.case_dir / "extracted" / "stages"
    directory.mkdir(exist_ok=True)
    path = directory / f"{key}.json"
    checksum = fingerprint([prompt, payload, schema, options, cache_context])
    cached = read_cached(client, path, checksum, include_response=True)
    if cached is not None:
        print(f"Reusing {key}", flush=True)
        return cached
    print(f"Extracting {key}", flush=True)
    response = client.generate(key, prompt, payload, schema, check, **options)
    save_cached(path, checksum, response)
    return response


def ground_passages(result: dict, quotes: dict, graph: dict, *, check_labels: bool) -> dict:
    issues = validate_references(graph)
    if issues:
        raise GraphReferenceError(issues[0])
    for record in result.get("entities", []):
        record["aliases"] = [alias for alias in record["aliases"] if alias.strip()]
    for label, record in evidence_records(result):
        try:
            record["source"] = [quotes[key] for key in record["source"]]
        except KeyError as exc:
            raise EvidenceReferenceError(f"{label} cites unknown passage {exc}") from exc
    if check_labels:
        issues = fact_label_issues(result.get("facts", []))
        if issues:
            raise FactLabelError(" ".join(issues[:3]))
    return result


def passage_index(case: Case, chunk_id: str, blocks: dict) -> tuple[list[dict], dict]:
    """Give the model ready-to-cite passages, in original judgment order."""
    indexed = []
    quotes = {}
    for block_id, block in blocks.items():
        text = case.text[block["start_char"]:block["end_char"]]
        sentences = SENTENCE_GAP.split(text)
        # If an excerpt repeats, use the whole block so its location stays unambiguous.
        if any(text.find(part, text.find(part) + 1) != -1 for part in sentences):
            sentences = [text]
        passages = []
        for sentence in sentences:
            key = f"Q{len(quotes) + 1}"
            quotes[key] = ground_quote(case, chunk_id, blocks, {"block_id": block_id, "evidence_text": sentence})
            passages.append({"id": key, "text": sentence})
        indexed.append({"block_id": block_id, "page": block["page"], "passages": passages})
    return indexed, quotes


def recover_chunk(client: Ollama, identity: dict, indexed: list[dict], quotes: dict, input_sha256: str, *,
                  fact_extractor=None, instructions="", link_instructions="") -> dict:
    chunk_id = identity["chunk_id"]
    print(f"Extracting {chunk_id} by record type.", flush=True)
    check_labels = client.settings.check_fact_labels
    target = client.settings.target_labels
    prompt = read_fact_prompt(RECOVERY_PROMPT, client.settings) + instructions
    stages = {
        "entities": obj(entities=array(entity(PASSAGE_SOURCE, target_labels=target))),
        "facts": obj(facts=array(fact(PASSAGE_SOURCE, target_labels=target))),
        "links": obj(fact_relationships=array(relationship(PASSAGE_SOURCE, target_labels=target)),
                     citations=array(citation(PASSAGE_SOURCE, target_labels=target))),
    }
    graph = {"case_id": identity["case_id"], "chunk_id": chunk_id, "entities": [], "facts": [],
             "fact_relationships": [], "citations": []}
    raw_responses = []
    cache_dir = client.case_dir / "extracted" / "recovery"
    cache_dir.mkdir(exist_ok=True)
    for stage, schema in stages.items():
        payload = {**identity, "task": stage, "blocks": indexed}
        if stage == "facts":
            payload["entities"] = [
                {key: item[key] for key in ("entity_id", "name", "aliases", "description")}
                for item in graph["entities"]
            ]
            if client.settings.review_relationships:
                participants = schema["properties"]["facts"]["items"]["properties"]["participants"]
                if graph["entities"]:
                    participants["items"]["properties"]["entity_id"] = choice(*(e["entity_id"] for e in graph["entities"]))
                else:
                    participants["maxItems"] = 0
            if fact_extractor is not None:
                replies = fact_extractor(graph, payload, schema, prompt)
                raw_responses.extend({k: reply[k] for k in ("raw_file", "raw_sha256")} for reply in replies)
                continue
        if stage == "links":
            fact_fields = ("fact_id", "description", "legal_status", "attribution", "polarity")
            if target:
                fact_fields += ("fact_type", "source_type")
            payload["facts"] = [
                {key: item[key] for key in fact_fields}
                for item in graph["facts"]
            ]
            prompt += link_instructions
            if instructions or link_instructions:
                passage_ids = {quote["start_char"]: key for key, quote in quotes.items()}
                for fact_row, original in zip(payload["facts"], graph["facts"]):
                    fact_row["passage_ids"] = [passage_ids[q["start_char"]] for q in original["source"]]
            if client.settings.review_relationships:
                links = schema["properties"]["fact_relationships"]
                if len(graph["facts"]) < 2:
                    links["maxItems"] = 0
                else:
                    endpoints = choice(*(f["fact_id"] for f in graph["facts"]))
                    links["items"]["properties"].update(source_fact_id=endpoints, target_fact_id=endpoints)
        stage_key = fingerprint([input_sha256, payload, prompt, schema, RECORD_RETRY_HINT])
        key = f"{chunk_id}_{stage}"
        path = cache_dir / f"{key}.{stage_key}.json"

        part = read_cached(client, path, stage_key)
        if part is None:
            print(f"Extracting {chunk_id} {stage}", flush=True)
            saved = client.generate(
                key, prompt, payload, schema,
                lambda part: ground_passages(part, quotes, {**graph, **part}, check_labels=check_labels),
                length_retry_hint=RECORD_RETRY_HINT,
            )
            part = save_cached(path, stage_key, saved)
        else:
            print(f"Reusing {chunk_id} {stage}", flush=True)
            saved = read_json(path)
        graph.update(part)
        raw_responses.append({field: saved[field] for field in ("raw_file", "raw_sha256")})
    return {"result": graph, "raw_responses": raw_responses, "recovery_prompt": RECOVERY_PROMPT.name,
            "recovery_prompt_sha256": digest(prompt.encode("utf-8"))}


def needs_passage_recovery(client: Ollama, chunk_id: str) -> bool:
    directory = client.case_dir / "raw_outputs" / client.settings.raw_output_group / chunk_id
    for error_path in directory.glob("*.error.json"):
        failure = read_json(error_path)
        # Runs archived before recovery reasons were recorded only contain the message.
        message = failure.get("error", "")
        if failure.get("passage_recovery") or message.startswith((
            "Evidence must be a unique exact quote in ", "Unknown evidence block ",
            "Duplicate evidence ID: ", "Ollama did not finish normally: length",
        )) or " references missing evidence ID " in message:
            reply = read_json(error_path.with_suffix("").with_suffix(".json"))
            if reply.get("model") == client.settings.model:
                return True
    return False


def review_coverage(client: Ollama, identity: dict, indexed: list[dict], quotes: dict, graph: dict,
                    prompt: str) -> tuple[dict, list[dict]]:
    passages = [p for block in indexed for p in block["passages"]]
    target_positions = [i for i, passage in enumerate(passages) if COVERAGE_CUES.search(passage["text"])]
    targets = {passages[i]["id"] for i in target_positions}
    cited_spans = {(q["start_char"], q["end_char"]) for fact in graph["facts"] for q in fact["source"]}
    summary = {
        "chunk_id": identity["chunk_id"],
        "status": "no_targets",
        "targets": [
            {"passage_id": key, **quote,
             "previously_cited_by_fact": (quote["start_char"], quote["end_char"]) in cited_spans}
            for key, quote in quotes.items() if key in targets
        ],
        "added_fact_ids": [],
    }
    if not targets:
        return summary, []

    context = {j for i in target_positions for j in range(max(0, i - 1), min(len(passages), i + 2))}
    payload = {
        **identity,
        "passages": [{**passages[i], "target": passages[i]["id"] in targets} for i in sorted(context)],
        "entities": [{k: e[k] for k in ("entity_id", "name", "aliases")} for e in graph["entities"]],
        "facts": [
            {k: f[k] for k in ("fact_id", "description", "legal_status", "attribution", "polarity")}
            for f in graph["facts"]
        ],
    }
    available_quotes = {passages[i]["id"]: quotes[passages[i]["id"]] for i in context}
    if client.settings.target_labels:
        # Show where existing facts are grounded so the review can focus on gaps.
        ids_by_span = {
            (quote["start_char"], quote["end_char"]): key for key, quote in available_quotes.items()
        }
        for existing, record in zip(payload["facts"], graph["facts"]):
            existing["passage_ids"] = [
                ids_by_span[span] for quote in record["source"]
                if (span := (quote["start_char"], quote["end_char"])) in ids_by_span
            ]

    def check(additions: dict) -> dict:
        for number, record in enumerate(additions["facts"], start=len(graph["facts"]) + 1):
            if client.settings.staged_extraction:
                record["fact_id"] = f"F{number}"
            if client.settings.review_relationships:
                target_id = record.pop("target_passage")
                if target_id not in record["source"]:
                    record["source"].insert(0, target_id)
            if targets.isdisjoint(record["source"]):
                raise ValueError(f"{record['fact_id']} must cite a target passage.")
        combined = {**graph, "entities": graph["entities"] + additions["entities"],
                    "facts": graph["facts"] + additions["facts"]}
        return ground_passages(additions, available_quotes, combined, check_labels=client.settings.check_fact_labels)

    chunk_id = identity["chunk_id"]
    print(f"Checking coverage for {chunk_id} ({len(targets)} target passages)", flush=True)
    schema = TARGET_COVERAGE_SCHEMA if client.settings.target_labels else COVERAGE_SCHEMA
    if client.settings.review_relationships:
        context_id = choice(*available_quotes)
        context_sources = {**array(context_id, minimum=1), "uniqueItems": True}
        fields = fact(context_sources, target_labels=True)["properties"]
        fields["source"] = {**array(context_id), "uniqueItems": True}
        new_entity = entity(context_sources, target_labels=True)
        if client.settings.staged_extraction:
            del fields["fact_id"]
            new_id = {"type": "string", "pattern": "^N[1-9][0-9]*$"}
            new_entity["properties"]["entity_id"] = new_id
            known_ids = [row["entity_id"] for row in graph["entities"]]
            participant = fields["participants"]["items"]["properties"]
            participant["entity_id"] = {"anyOf": [choice(*known_ids), new_id]} if known_ids else new_id
        schema = obj(entities=array(new_entity),
                     facts=array(obj(**fields, target_passage=choice(*sorted(targets)))))
        prompt += (
            "\n\nFor each added fact choose one target_passage from the schema. "
            "Use its other source IDs for any additional context that supports the same proposition."
        )
    key = f"{chunk_id}_coverage"
    if client.settings.staged_extraction:
        response = cached_stage(client, key, prompt, payload, schema, check, length_retry_hint=RECORD_RETRY_HINT)
    else:
        response = client.generate(key, prompt, payload, schema, check)
    additions = response["result"]
    graph["entities"] += additions["entities"]
    graph["facts"] += additions["facts"]
    summary.update(status="reviewed", added_fact_ids=[f["fact_id"] for f in additions["facts"]])
    return summary, [response]


def start_extraction(client: Ollama, manifest: dict, details: dict) -> tuple[dict, bool]:
    try:
        import jsonschema  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("Install pipeline/graph_extraction/requirements.txt before extraction.") from exc
    run = {
        "manifest_sha256": manifest["manifest_sha256"],
        "model": client.settings.model,
        "model_digest": client.model_digest,
        "context_tokens": client.settings.context_tokens,
        "output_tokens": client.settings.output_tokens,
        "think": client.settings.think,
        "temperature": 0,
        "schema_version": SCHEMA_VERSION,
        "coverage_cues_sha256": fingerprint(COVERAGE_CUES.pattern),
        **details,
    }
    if client.settings.extraction_revision is not None:
        run["extraction_revision"] = client.settings.extraction_revision
    run_path = client.case_dir / "reports" / "extraction_run.json"
    resuming = run_path.exists()
    if resuming and read_json(run_path) != run:
        raise ValueError("Extraction settings changed. Set a new RUN_VERSION for this case.")
    write_json(run_path, run)
    return run, resuming


def extract_chunks(client: Ollama, case: Case, manifest: dict, all_blocks: dict) -> list[dict]:
    check_labels = client.settings.check_fact_labels
    target = client.settings.target_labels
    schema = TARGET_PASSAGE_SCHEMA if target else PASSAGE_GRAPH_SCHEMA
    coverage_schema = TARGET_COVERAGE_SCHEMA if target else COVERAGE_SCHEMA
    prompt = read_fact_prompt(EXTRACT_PROMPT, client.settings)
    coverage_prompt = read_fact_prompt(COVERAGE_PROMPT, client.settings)
    recovery_prompt_bytes = RECOVERY_PROMPT.read_bytes()
    if client.settings.extraction_revision is not None:
        recovery_prompt_bytes = read_fact_prompt(RECOVERY_PROMPT, client.settings).encode("utf-8")
    run, resuming = start_extraction(client, manifest, {
        "prompt": EXTRACT_PROMPT.name,
        "prompt_sha256": digest(prompt.encode("utf-8")),
        "schema_sha256": fingerprint(schema),
        "recovery_prompt_sha256": digest(recovery_prompt_bytes),
        "length_retry_hint_sha256": fingerprint(RECORD_RETRY_HINT),
        "coverage_prompt": COVERAGE_PROMPT.name,
        "coverage_prompt_sha256": digest(coverage_prompt.encode("utf-8")),
        "coverage_schema_sha256": fingerprint(coverage_schema),
    })
    results = []
    base_dir = client.case_dir / "extracted" / "before_coverage"
    base_dir.mkdir(exist_ok=True)
    coverage_dir = client.case_dir / "reports" / "coverage"
    coverage_dir.mkdir(exist_ok=True)
    chunk_count = len(manifest["chunks"])
    for index, entry in enumerate(manifest["chunks"], 1):
        chunk_id = entry["chunk_id"]
        path = client.case_dir / "extracted" / f"{chunk_id}.json"
        input_sha256 = fingerprint([run, entry])
        cached = read_cached(client, path, input_sha256)
        if cached is not None:
            print(f"Reusing {chunk_id} ({index}/{chunk_count})", flush=True)
            results.append(cached)
            continue

        indexed, quotes = passage_index(case, chunk_id, all_blocks[chunk_id])
        identity = {"case_id": case.case_id, "case_title": case.title, "chunk_id": chunk_id}
        base_path = base_dir / path.name
        graph = read_cached(client, base_path, input_sha256)
        if graph is None:
            print(f"Extracting {chunk_id} ({index}/{chunk_count})", flush=True)
            response = None
            if not (resuming and needs_passage_recovery(client, chunk_id)):
                try:
                    response = client.generate(
                        chunk_id, prompt, {**identity, "blocks": indexed}, schema,
                        lambda result: {
                            "case_id": case.case_id, "chunk_id": chunk_id,
                            **ground_passages(result, quotes, result, check_labels=check_labels),
                        },
                        allow_passage_recovery=True,
                    )
                except PassageRecoveryNeeded:
                    pass  # The raw response and error are archived before recovery starts.
            if response is None:
                response = recover_chunk(client, identity, indexed, quotes, input_sha256)
            graph = save_cached(base_path, input_sha256, response)
            sources = response.get("raw_responses", [response])
        else:
            print(f"Reusing initial extraction for {chunk_id}", flush=True)
            base = read_json(base_path)
            sources = base.get("raw_responses", [base])
        summary, coverage_sources = review_coverage(client, identity, indexed, quotes, graph, coverage_prompt)
        if client.settings.preserve_qualifications:
            summary["grounded_qualifications"] = preserve_unproved_conditions(graph, quotes)
        write_json(coverage_dir / path.name, summary)
        results.append(save_cached(path, input_sha256, {
            "result": graph,
            "raw_responses": [
                {field: source[field] for field in ("raw_file", "raw_sha256")}
                for source in [*sources, *coverage_sources]
            ],
        }))
    return results
