"""Ollama extraction client for Sri Lankan legal judgments."""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import ollama

from .prompt import SYSTEM_PROMPT, build_user_prompt, prepare_judgment_text
from .schema import LegalExtraction

DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:14b-q4_K_M")
DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_NUM_CTX = 16384

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


@dataclass
class ExtractionResult:
    case_id: str
    source_file: str
    model: str
    elapsed_seconds: float
    input_chars: int
    data: dict[str, Any]
    prompt_eval_count: int | None = None
    eval_count: int | None = None


def _clean_json_text(raw: str) -> str:
    """Strip any accidental <think> blocks or markdown fences before JSON parsing."""
    cleaned = _THINK_BLOCK_RE.sub("", raw).strip()
    cleaned = _CODE_FENCE_RE.sub("", cleaned).strip()
    return cleaned


def extract_from_text(
    raw_text: str,
    case_id: str,
    source_file: str = "",
    *,
    model: str = DEFAULT_MODEL,
    host: str = DEFAULT_HOST,
    num_ctx: int = DEFAULT_NUM_CTX,
    temperature: float = 0.0,
    think: bool = False,
    keep_markers: bool = False,
) -> ExtractionResult:
    """Send a single judgment text to Ollama and return validated 4-key JSON data."""
    judgment_text = prepare_judgment_text(raw_text, strip_markers=not keep_markers)
    user_prompt = build_user_prompt(judgment_text)

    client = ollama.Client(host=host)
    t0 = time.perf_counter()
    response = client.chat(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        format=LegalExtraction.model_json_schema(),
        think=think,
        options={
            "temperature": temperature,
            "num_ctx": num_ctx,
        },
    )
    elapsed = time.perf_counter() - t0

    raw_content = response.message.content or ""
    cleaned = _clean_json_text(raw_content)

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Model output was not valid JSON for {case_id}: {exc}\nRaw output:\n{raw_content[:1000]}"
        ) from exc

    validated = LegalExtraction.model_validate(parsed)

    return ExtractionResult(
        case_id=case_id,
        source_file=source_file,
        model=model,
        elapsed_seconds=round(elapsed, 2),
        input_chars=len(judgment_text),
        data=validated.model_dump(),
        prompt_eval_count=getattr(response, "prompt_eval_count", None),
        eval_count=getattr(response, "eval_count", None),
    )


def extract_from_file(
    file_path: Path,
    *,
    model: str = DEFAULT_MODEL,
    host: str = DEFAULT_HOST,
    num_ctx: int = DEFAULT_NUM_CTX,
    temperature: float = 0.0,
    think: bool = False,
    keep_markers: bool = False,
) -> ExtractionResult:
    """Read a cleaned .txt judgment file and run structured extraction on it."""
    path = Path(file_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Judgment file not found: {path}")

    raw_text = path.read_text(encoding="utf-8")
    return extract_from_text(
        raw_text=raw_text,
        case_id=path.stem,
        source_file=str(path),
        model=model,
        host=host,
        num_ctx=num_ctx,
        temperature=temperature,
        think=think,
        keep_markers=keep_markers,
    )
