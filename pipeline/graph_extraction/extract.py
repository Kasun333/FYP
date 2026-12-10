"""Call local Ollama sequentially and preserve each raw response."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from .common import Case, digest, fingerprint, read_json, write_json
from .schema import CHUNK_SCHEMA, SCHEMA_VERSION, schema_issues
from .validate import evidence_records, ground_quote, validate_references

PROMPT_DIR = Path(__file__).with_name("prompts")
EXTRACT_PROMPT = PROMPT_DIR / "extract_v1.txt"
LINK_PROMPT = PROMPT_DIR / "verify_links_v1.txt"
API_ROOT = "http://127.0.0.1:11434"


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


class Ollama:
    def __init__(self, settings: OllamaSettings, case_dir: Path):
        if not 0 < settings.output_tokens < settings.context_tokens:
            raise ValueError("Ollama's output budget must be greater than zero and smaller than context.")
        if settings.retries < 0 or settings.timeout_seconds <= 0:
            raise ValueError("Ollama needs a positive timeout and nonnegative retries.")
        self.settings = settings
        self.case_dir = case_dir
        self.connection = build_opener(ProxyHandler({}))
        try:
            with self.connection.open(f"{API_ROOT}/api/tags", timeout=10) as response:
                installed = {entry["name"]: entry["digest"] for entry in json.load(response)["models"]}
        except OSError as exc:
            raise RuntimeError(f"Cannot reach local Ollama at {API_ROOT}. Start Ollama before extraction.") from exc
        if settings.model not in installed:
            raise ValueError(f"Ollama model {settings.model!r} is unavailable. Installed tags: {', '.join(sorted(installed))}")
        self.model_digest = installed[settings.model]

    def generate(self, key: str, prompt: str, payload: dict, schema: dict, check) -> dict:
        raw_dir = self.case_dir / "raw_outputs" / "qwen" / key
        raw_dir.mkdir(exist_ok=True)
        error = ""
        for attempt in range(1, self.settings.retries + 2):
            prefix = raw_dir / uuid4().hex
            content = json.dumps(payload, ensure_ascii=False)
            if error:
                content += f"\nCorrect the previous validation failure in your new answer: {error[:500]}"
            request_body = {
                "model": self.settings.model,
                "stream": False,
                "think": False,
                "format": schema,
                "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": content}],
                "options": {
                    "temperature": 0,
                    "num_ctx": self.settings.context_tokens,
                    "num_predict": self.settings.output_tokens,
                },
            }
            request = Request(
                f"{API_ROOT}/api/chat",
                json.dumps(request_body, ensure_ascii=False).encode("utf-8"),
                {"Content-Type": "application/json"},
            )
            label = f"{key} attempt {attempt}/{self.settings.retries + 1}"
            api_result = {}
            try:
                with self.connection.open(request, timeout=self.settings.timeout_seconds) as response:
                    raw = response.read()
                raw_path = prefix.with_suffix(".json")
                with raw_path.open("xb") as stream:
                    stream.write(raw)
                decoded = json.loads(raw)
                if not isinstance(decoded, dict):
                    raise ValueError("Ollama response is not a JSON object.")
                api_result = decoded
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
                }
            except HTTPError as exc:
                with prefix.with_suffix(".http-error").open("xb") as stream:
                    stream.write(exc.read())
                error = f"Ollama HTTP {exc.code}; see the archived response."
            except (OSError, HTTPException, ValueError, KeyError, TypeError) as exc:
                error = str(exc)
            write_json(prefix.with_suffix(".error.json"), {"attempt": attempt, "error": error})
            print(f"{label} failed: {error}{token_summary(api_result)}", flush=True)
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


def read_cached(client: Ollama, path: Path, input_sha256: str) -> dict | None:
    if not path.exists():
        return None
    cached = read_json(path)
    raw_path = client.case_dir / cached["raw_file"]
    if cached["input_sha256"] != input_sha256:
        raise ValueError(f"Cached output belongs to a different run: {path}")
    if digest(raw_path.read_bytes()) != cached["raw_sha256"] or fingerprint(cached["result"]) != cached["result_sha256"]:
        raise ValueError(f"Cached extraction or its raw response was modified: {path}")
    return cached["result"]


def save_cached(path: Path, input_sha256: str, response: dict) -> dict:
    write_json(path, {
        **response, "input_sha256": input_sha256, "result_sha256": fingerprint(response["result"]),
    })
    return response["result"]


def extract_chunks(client: Ollama, case: Case, manifest: dict, all_blocks: dict) -> list[dict]:
    try:
        import jsonschema  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("Install pipeline/graph_extraction/requirements.txt before extraction.") from exc
    prompt = EXTRACT_PROMPT.read_text(encoding="utf-8")
    run = {
        "manifest_sha256": manifest["manifest_sha256"],
        "model": client.settings.model,
        "model_digest": client.model_digest,
        "context_tokens": client.settings.context_tokens,
        "output_tokens": client.settings.output_tokens,
        "think": False,
        "temperature": 0,
        "prompt": EXTRACT_PROMPT.name,
        "prompt_sha256": digest(prompt.encode("utf-8")),
        "schema_version": SCHEMA_VERSION,
        "schema_sha256": fingerprint(CHUNK_SCHEMA),
    }
    run_path = client.case_dir / "reports" / "extraction_run.json"
    if run_path.exists() and read_json(run_path) != run:
        raise ValueError("Extraction settings changed. Archive the case folder or choose a different output root.")
    write_json(run_path, run)
    results = []
    chunk_count = len(manifest["chunks"])
    for index, entry in enumerate(manifest["chunks"], 1):
        chunk_id = entry["chunk_id"]
        blocks = all_blocks[chunk_id]
        path = client.case_dir / "extracted" / f"{chunk_id}.json"
        input_sha256 = fingerprint([run, entry])
        cached = read_cached(client, path, input_sha256)
        if cached is not None:
            print(f"Reusing {chunk_id} ({index}/{chunk_count})", flush=True)
            results.append(cached)
            continue
        overlap = read_json(client.case_dir / "chunks" / entry["meta_file"])["overlap_block_ids"]
        payload = {
            "case_id": case.case_id,
            "case_title": case.title,
            "chunk_id": chunk_id,
            "blocks": model_blocks(case, blocks, overlap),
        }

        def check(result: dict) -> dict:
            if result["case_id"] != case.case_id or result["chunk_id"] != chunk_id:
                raise ValueError("Model returned the wrong case or chunk ID.")
            issues = validate_references(result)
            if issues:
                raise ValueError(issues[0])
            for _, record in evidence_records(result):
                record["source"] = [ground_quote(case, chunk_id, blocks, quote) for quote in record["source"]]
            return result

        print(f"Extracting {chunk_id} ({index}/{chunk_count})", flush=True)
        response = client.generate(chunk_id, prompt, payload, CHUNK_SCHEMA, check)
        results.append(save_cached(path, input_sha256, response))
    return results
