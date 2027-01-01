"""Gemini Developer API adapter. Credentials never enter the stored protocol."""
from http.client import HTTPSConnection
import json
import math
import os
import re

from .judgment import INSTRUCTIONS, OversizedPair, RateLimited, TemporaryFailure, evidence, judgment
from .store import ENV_FILE, digest

MODEL = "gemini-3.1-flash-lite"
GENERATION = {
    "maxOutputTokens": 2048,
    "responseMimeType": "application/json",
    "responseJsonSchema": {
        "type": "object",
        "properties": {
            "grade": {"type": "integer", "minimum": 0, "maximum": 3},
            "justification": {"type": "string"},
        },
        "required": ["grade", "justification"],
        "additionalProperties": False,
    },
}
SETTINGS = {
    "provider": "gemini", "model": MODEL, "instructions": INSTRUCTIONS,
    "generationConfig": GENERATION, "input_fields": ["query_facts", "result_facts"],
}
PROTOCOL = digest(SETTINGS)


def worker_keys(count):
    values = {}
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            match = re.fullmatch(
                r"""\s*(?:export\s+)?(GEMINI(?:_API_KEY)?|GOOGLE_API_KEY|GEMINI_API_KEY_\d+)\s*[:=]\s*"""
                r"""['"]?([A-Za-z0-9._-]+)['"]?\s*(?:#.*)?""", line, re.I)
            if match:
                values[match[1].upper()] = match[2]
    names = ["GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI"]
    for i in range(1, count + 1):
        name = f"GEMINI_API_KEY_{i}"
        if os.getenv(name, "").strip():
            values[name] = os.environ[name].strip()
    first = (next((os.environ[n].strip() for n in names if os.getenv(n, "").strip()), None)
             or values.get("GEMINI_API_KEY_1")
             or next((values[n] for n in names if n in values), None))
    keys = [first] + [values.get(f"GEMINI_API_KEY_{i}") for i in range(2, count + 1)]
    if not all(keys) or len(set(keys)) != count:
        raise ValueError("Set GEMINI_API_KEY for one worker or distinct GEMINI_API_KEY_1 through "
                         f"GEMINI_API_KEY_{count} for multiple workers")
    return keys


def payload(query, result):
    return {
        "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
        "contents": [{"role": "user", "parts": [{"text": evidence(query, result)}]}],
        "generationConfig": GENERATION,
    }


def parse_response(raw):
    try:
        obj = json.loads(raw)
        candidate = obj["candidates"][0]
        if candidate["finishReason"] != "STOP":
            raise ValueError
        parts = candidate["content"]["parts"]
        text = "".join(p["text"] for p in parts if not p.get("thought"))
        return judgment(text, obj["responseId"], obj.get("usageMetadata"))
    except (KeyError, IndexError, AttributeError, TypeError, ValueError):
        raise ValueError("Blocked, incomplete or invalid Gemini response. Pair remains unjudged.") from None


def retry_delay(response):
    # A Google RPC RetryInfo duration can accompany or replace the HTTP header.
    delays = []
    try:
        delays.append(math.ceil(float(response.getheader("Retry-After"))))
    except (ValueError, TypeError, OverflowError):
        pass
    try:
        for detail in json.loads(response.read())["error"].get("details", []):
            delay = detail.get("retryDelay", "")
            if re.fullmatch(r"\d+(?:\.\d+)?s", delay):
                delays.append(math.ceil(float(delay[:-1])))
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        pass
    return max(1, max(delays, default=60))


def request(query, result, key):
    body = json.dumps(payload(query, result), ensure_ascii=False).encode()
    conn = HTTPSConnection("generativelanguage.googleapis.com", timeout=120)
    try:
        conn.request("POST", f"/v1beta/models/{MODEL}:generateContent", body,
                     {"Content-Type": "application/json", "x-goog-api-key": key})
        response = conn.getresponse()
        if response.status == 200:
            return parse_response(response.read())
        if response.status == 429:
            raise RateLimited(retry_delay(response), "quota", provider="Gemini")
        if response.status == 413:
            raise OversizedPair("Gemini HTTP 413. Use --skip-oversized to defer this pair.")
        if response.status in (408, 500, 502, 503, 504):
            raise TemporaryFailure(f"Gemini HTTP {response.status}")
        # Avoid logging returned messages containing facts or credentials.
        raise RuntimeError(f"Gemini HTTP {response.status}. Pair remains unjudged.")
    finally:
        conn.close()
