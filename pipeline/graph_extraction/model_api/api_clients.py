"""Gemini, ChatGPT, Claude and Groq clients for graph extraction."""

from __future__ import annotations

import json
from email.message import Message
from io import BytesIO
from pathlib import Path
from threading import Event
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from ..common import fingerprint
from ..extract import ChatClient, OllamaSettings

# Reasoning counts towards the reply limit on these APIs. Without this allowance, a model
# could spend a small coverage budget on reasoning and return no JSON.
REASONING_TOKENS = 16_000
BUSY_STATUSES = frozenset({429, 500, 502, 503, 504, 529})
BUSY_WAITS = (10, 30, 60)
ACCOUNT_ERRORS = ("insufficient_quota", "billing", "credit balance", "spend limit")


class RunStopped(RuntimeError):
    """The user interrupted the run."""


class AccountError(RuntimeError):
    """The account needs credit or a billing change, so retrying cannot help."""


def error_text(error: HTTPError) -> str:
    """Return the provider's message. The body stays readable for the next caller."""
    if not hasattr(error, "saved_body"):
        try:
            error.saved_body = error.read().decode("utf-8", "replace")
        except (OSError, ValueError):
            error.saved_body = ""
    try:
        detail = json.loads(error.saved_body)
        if isinstance(detail, list):
            detail = detail[0]
        detail = detail["error"]
        if isinstance(detail, dict):
            return " ".join(str(detail[k]) for k in ("code", "type", "status", "message") if detail.get(k))
        return str(detail)
    except (ValueError, KeyError, IndexError, TypeError):
        return ""


class PatientConnection:
    """Wait when a provider is busy, and stop between requests after Ctrl+C."""

    def __init__(self, connection, service_name: str, stop: Event | None = None):
        self.connection = connection
        self.service_name = service_name
        self.stop = stop or Event()

    def open(self, request, timeout):
        for wait in (*BUSY_WAITS, None):
            if self.stop.is_set():
                raise RunStopped("Stopped before the next request.")
            try:
                return self.connection.open(request, timeout=timeout)
            except HTTPError as exc:
                detail = error_text(exc)
                # Groq rate limit messages link to its billing page, but waiting does help with those.
                if exc.code in (402, 429) and "rate_limit_exceeded" not in detail and any(term in detail.casefold() for term in ACCOUNT_ERRORS):
                    exc.close()
                    raise AccountError(f"{self.service_name} HTTP {exc.code}: check the account's credit and billing.") from None
                if exc.code not in BUSY_STATUSES or wait is None:
                    raise
                try:
                    wait = min(max(wait, float((exc.headers or {}).get("Retry-After") or 0)), 120)
                except ValueError:
                    pass
                exc.close()
                print(f"{self.service_name} is busy (HTTP {exc.code}). Waiting {wait:.0f}s.", flush=True)
                self.stop.wait(wait)


def portable_schema(schema: dict, *, keep_minimums: bool) -> dict:
    """Drop constraints that a provider rejects or ignores. Python checks replies against the full schema."""
    dropped = {"minLength", "maxLength", "pattern", "uniqueItems"}
    if not keep_minimums:
        dropped |= {"minItems", "minimum"}
    result = {}
    for key, value in schema.items():
        if key in dropped or (key == "minItems" and value == 0):
            continue
        if key == "properties":
            value = {name: portable_schema(child, keep_minimums=keep_minimums) for name, child in value.items()}
        elif key == "items":
            value = portable_schema(value, keep_minimums=keep_minimums)
        result[key] = value
    if "enum" in result and "type" not in result:
        result["type"] = "string"
    if not keep_minimums and schema.get("minItems"):
        result["description"] = f"Give at least {schema['minItems']}."
    return result


class KeyedClient(ChatClient):
    """Shared setup for providers that use an API key and choose their own temperature."""

    temperature = None
    request_format: str

    def __init__(self, settings: OllamaSettings, case_dir: Path, *, api_key: str):
        super().__init__(settings, case_dir)
        self._api_key = api_key
        self.model_digest = fingerprint([self.request_format, settings.model, REASONING_TOKENS])
        self.connection = build_opener()

    def describe_http_error(self, error: HTTPError) -> str:
        if error.code in (401, 403):
            return ": the API key was rejected"
        detail = error_text(error).replace(self._api_key, "[key]")
        return f": {detail[:300]}" if detail else ""

    def json_request(self, url: str, body: dict, header: str, value: str) -> Request:
        request = Request(url, json.dumps(body, ensure_ascii=False).encode("utf-8"), {"Content-Type": "application/json"})
        # An unredirected header is not passed on if the server redirects the request.
        request.add_unredirected_header(header, value)
        return request


class OpenAIClient(KeyedClient):
    provider = "openai"
    service_name = "ChatGPT"
    raw_subdir = "openai"
    request_format = "openai-chat-completions-v1"

    def request(self, messages: list[dict], schema: dict, output_budget: int) -> Request:
        return self.json_request("https://api.openai.com/v1/chat/completions", {
            "model": self.settings.model,
            "messages": messages,
            "max_completion_tokens": output_budget + REASONING_TOKENS,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "graph_extraction", "strict": True, "schema": portable_schema(schema, keep_minimums=True),
            }},
        }, "Authorization", f"Bearer {self._api_key}")

    def decode_reply(self, reply: dict) -> dict:
        choice = reply["choices"][0]
        message = choice["message"]
        if message.get("refusal"):
            raise ValueError("ChatGPT refused the request.")
        usage = reply.get("usage") or {}
        return {
            "done": choice.get("finish_reason") is not None, "done_reason": choice.get("finish_reason"),
            "message": message,
            "prompt_eval_count": usage.get("prompt_tokens"), "eval_count": usage.get("completion_tokens"),
        }


class GroqClient(OpenAIClient):
    """Groq runs open models behind an OpenAI-style API."""

    provider = "groq"
    service_name = "Groq"
    raw_subdir = "groq"
    request_format = "groq-chat-completions-v1"

    def request(self, messages: list[dict], schema: dict, output_budget: int) -> Request:
        return self.json_request("https://api.groq.com/openai/v1/chat/completions", {
            "model": self.settings.model,
            "messages": messages,
            "max_completion_tokens": min(output_budget + REASONING_TOKENS, 65_536),
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "graph_extraction", "strict": True, "schema": portable_schema(schema, keep_minimums=True),
            }},
        }, "Authorization", f"Bearer {self._api_key}")


class GeminiClient(KeyedClient):
    provider = "gemini"
    service_name = "Gemini"
    raw_subdir = "gemini"
    request_format = "gemini-generate-content-v1"

    def request(self, messages: list[dict], schema: dict, output_budget: int) -> Request:
        system, user = (message["content"] for message in messages)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.settings.model}:generateContent"
        return self.json_request(url, {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": portable_schema(schema, keep_minimums=True),
                "maxOutputTokens": output_budget + REASONING_TOKENS,
            },
        }, "x-goog-api-key", self._api_key)

    def decode_reply(self, reply: dict) -> dict:
        if not reply.get("candidates"):
            raise ValueError(f"Gemini returned no answer: {(reply.get('promptFeedback') or {}).get('blockReason')}")
        candidate = reply["candidates"][0]
        reason = candidate.get("finishReason")
        parts = (candidate.get("content") or {}).get("parts") or []
        usage = reply.get("usageMetadata") or {}
        return {
            "done": reason is not None,
            "done_reason": {"STOP": "stop", "MAX_TOKENS": "length"}.get(reason, reason),
            "message": {"content": "".join(p.get("text", "") for p in parts if not p.get("thought"))},
            "prompt_eval_count": usage.get("promptTokenCount"),
            "eval_count": (usage.get("candidatesTokenCount") or 0) + (usage.get("thoughtsTokenCount") or 0),
        }


class ClaudeConnection:
    """Send requests through the Anthropic SDK and return the reply the way ChatClient reads it."""

    def __init__(self, api_key: str):
        try:
            import anthropic
        except ImportError as exc:
            raise RuntimeError("Install model_api/requirements.txt in the graph extraction virtual environment.") from exc
        self.sdk = anthropic
        self.client = anthropic.Anthropic(
            api_key=api_key, base_url="https://api.anthropic.com",
            max_retries=0,  # PatientConnection does the waiting.
        )

    def open(self, request: dict, timeout):
        try:
            with self.client.messages.stream(**request, timeout=timeout) as stream:
                message = stream.get_final_message()
        except self.sdk.APIStatusError as exc:
            headers = Message()
            if retry_after := exc.response.headers.get("retry-after"):
                headers["Retry-After"] = retry_after
            raise HTTPError(str(exc.request.url), exc.status_code, "Claude API error", headers,
                            BytesIO(json.dumps(exc.body).encode("utf-8"))) from None
        except self.sdk.APIConnectionError as exc:
            raise OSError(f"Cannot reach Claude: {exc}") from exc
        return BytesIO(message.to_json().encode("utf-8"))


class ClaudeClient(KeyedClient):
    """No fallback model is enabled, so every result in a Claude column comes from the model named there."""

    provider = "claude"
    service_name = "Claude"
    raw_subdir = "claude"
    request_format = "claude-messages-medium-effort-v1"

    def __init__(self, settings: OllamaSettings, case_dir: Path, *, api_key: str):
        super().__init__(settings, case_dir, api_key=api_key)
        self.connection = ClaudeConnection(api_key)

    def request(self, messages: list[dict], schema: dict, output_budget: int) -> dict:
        system, user = (message["content"] for message in messages)
        return {
            "model": self.settings.model,
            "max_tokens": output_budget + REASONING_TOKENS,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "thinking": {"type": "adaptive"},
            "output_config": {
                "effort": "medium",
                "format": {"type": "json_schema", "schema": portable_schema(schema, keep_minimums=False)},
            },
        }

    def decode_reply(self, reply: dict) -> dict:
        reason = reply.get("stop_reason")
        text = [block["text"] for block in reply.get("content") or [] if block.get("type") == "text"]
        usage = reply.get("usage") or {}
        return {
            "done": reason is not None,
            "done_reason": {"end_turn": "stop", "max_tokens": "length"}.get(reason, reason),
            "message": {"content": text[-1] if text else ""},
            "prompt_eval_count": usage.get("input_tokens"), "eval_count": usage.get("output_tokens"),
        }
