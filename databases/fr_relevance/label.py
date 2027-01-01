"""Report Neon progress. Use --send with an explicit limit to label pairs using Groq or Gemini."""
import argparse
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass
from http.client import HTTPSConnection, HTTPException
import json
import math
import os
import re
from threading import Event, Lock

from . import gemini, work_queue
from .judgment import INSTRUCTIONS, OversizedPair, RateLimited, TemporaryFailure, evidence, judgment
from .store import CONFIG, ENV_FILE, connect, digest


OPTIONS = {
    "model": "openai/gpt-oss-120b",
    "temperature": 0,
    "max_completion_tokens": 2048,
    "response_format": {"type": "json_schema", "json_schema": {
        "name": "case_relevance", "strict": True, "schema": {
            "type": "object", "additionalProperties": False,
            "properties": {"grade": {"type": "integer", "enum": [0, 1, 2, 3]},
                           "justification": {"type": "string"}},
            "required": ["grade", "justification"]}}},
}
SETTINGS = {"instructions": INSTRUCTIONS, "options": OPTIONS, "input_fields": ["query_facts", "result_facts"]}
PROTOCOL = digest(SETTINGS)
WORKER_LIMITS = {"groq": 24, "gemini": 10}


def payload(query, result):
    return {**OPTIONS, "messages": [{"role": "system", "content": INSTRUCTIONS},
                                    {"role": "user", "content": evidence(query, result)}]}


def parse_response(raw):
    try:
        obj = json.loads(raw)
        choice = obj["choices"][0]
        if choice["finish_reason"] != "stop":
            raise ValueError
        return judgment(choice["message"]["content"], obj["id"], obj.get("usage"))
    except (KeyError, TypeError, IndexError, ValueError):
        raise ValueError("Invalid or incomplete Groq response. Pair remains unjudged.") from None


def request(query, result, key):
    body = json.dumps(payload(query, result), ensure_ascii=False).encode()
    conn = HTTPSConnection("api.groq.com", timeout=120)
    try:
        conn.request("POST", "/openai/v1/chat/completions", body,
                     {"Content-Type": "application/json", "Authorization": "Bearer " + key})
        response = conn.getresponse()
        if response.status == 200:
            return parse_response(response.read())
        if response.status == 413:
            raise OversizedPair("Groq HTTP 413. Pair remains unjudged. Use --skip-oversized to defer it.")
        if response.status == 429:
            # Never print the provider error body. It may contain account details.
            message = response.read().decode(errors="replace")
            kind = re.search(r"\b(TPM|RPM|RPD|TPD|ITPM|OTPM)\b", message, re.I)
            try:
                seconds = max(1, math.ceil(float(response.getheader("Retry-After", "60"))))
            except (TypeError, ValueError, OverflowError):
                seconds = 60
            raise RateLimited(seconds, kind[0].upper() if kind else "quota")
        if response.status in (408, 500, 502, 503, 504):
            raise TemporaryFailure(f"Groq HTTP {response.status}")
        raise RuntimeError(f"Groq HTTP {response.status}. Pair remains unjudged.")
    finally:
        conn.close()


def worker_keys(count):
    """Assign a unique credential to each worker for the entire invocation."""
    values = {}
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            match = re.fullmatch(
                r"""\s*(?:export\s+)?(GROQ_API_KEY(?:_\d+)?)\s*[:=]\s*['"]?(gsk_[\w-]+)['"]?\s*(?:#.*)?""",
                line)
            if match:
                values[match[1]] = match[2]
    values.update({k: v.strip() for k, v in os.environ.items()
                   if re.fullmatch(r"GROQ_API_KEY(?:_\d+)?", k) and v.strip()})
    # Keep the same organization in slot 1 across single and parallel runs,
    # even when PowerShell still has an old unnumbered key in its environment.
    if count == 1 and not values.get("GROQ_API_KEY_1") and values.get("GROQ_API_KEY"):
        return [values["GROQ_API_KEY"]]
    slots = {}
    for i in range(1, count + 1):
        name = f"GROQ_API_KEY_{i}"
        key = values.get(name)
        if not key:
            raise ValueError(f"Missing or invalid {name}. Configure one distinct key per worker.")
        if key in slots:
            raise ValueError(f"{slots[key]} and {name} contain the same key. "
                             "Configure one distinct key per worker.")
        slots[key] = name
    return list(slots)


@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    protocol: str
    settings: dict
    worker_keys: Callable
    request: Callable


def provider_for(name):
    if name == "groq":
        # Preserve the original protocol hash so all previous labels still count.
        return Provider("Groq", OPTIONS["model"], PROTOCOL, SETTINGS, worker_keys, request)
    if name == "gemini":
        return Provider("Gemini", gemini.MODEL, gemini.PROTOCOL, gemini.SETTINGS,
                        gemini.worker_keys, gemini.request)
    raise ValueError("Unknown provider")


def deferred_path(dataset_id, protocol):
    return CONFIG.parent / f"fr_relevance_413_{dataset_id}_{protocol}.jsonl"


def process(db, job, texts, key, stop, worker, *, send=None):
    send = send or request
    throttles = failures = 0
    while not stop.is_set():
        try:
            result = send(*texts, key)
        except RateLimited as exc:
            throttles += 1
            if throttles >= 4:
                raise
            print(f"Worker {worker}: {exc}.", flush=True)
            # Keep long Groq waits interruptible and retain ownership of this pair.
            remaining = exc.seconds
            while remaining > 0:
                delay = min(remaining, 60)
                if stop.wait(delay):
                    return False
                work_queue.renew(db, job)
                remaining -= delay
            continue
        except (TemporaryFailure, OSError, HTTPException):
            failures += 1
            if failures >= 3:
                raise
            delay = 2 ** failures
            print(f"Worker {worker}: temporary failure. Retrying in {delay}s.", flush=True)
            if stop.wait(delay):
                return False
            work_queue.renew(db, job)
            continue
        work_queue.complete(db, job, result)
        return True
    return False


def run(db, dataset_id, limit, keys, *, skip_oversized=False, provider=None):
    provider = provider or provider_for("groq")
    work_queue.setup(db, dataset_id, provider.protocol, provider.model, provider.settings,
                     deferred_path(dataset_id, provider.protocol))
    stop, counter = Event(), Lock()
    tickets = iter(range(limit))
    saved = deferred = throttled = 0

    def worker(number, key):
        nonlocal saved, deferred, throttled
        try:
            # The first worker reuses the CLI connection. No connection is shared.
            with (nullcontext(db) if number == 1 else connect()) as session:
                while not stop.is_set():
                    with counter:
                        if next(tickets, None) is None:
                            return
                    item = work_queue.claim(session, dataset_id, provider.protocol, skip_oversized)
                    if item is None:
                        return
                    job, texts = item
                    try:
                        ok = process(session, job, texts, key, stop, number, send=provider.request)
                    except RateLimited as exc:
                        # Do not cancel other organizations or hand the request
                        # straight to another credential after repeated 429s.
                        work_queue.defer_retry(session, job, exc.seconds)
                        with counter:
                            throttled += 1
                            print(f"Worker {number} stopped after four 429s. {exc}. "
                                  "Pair remains pending.", flush=True)
                        return
                    except OversizedPair:
                        work_queue.release(session, job, oversized=True)
                        if not skip_oversized:
                            raise
                        with counter:
                            deferred += 1
                            print(f"Worker {number}: HTTP 413, deferred {deferred}", flush=True)
                        continue
                    except BaseException:
                        work_queue.release(session, job)
                        raise
                    if not ok:
                        work_queue.release(session, job)
                        return
                    with counter:
                        saved += 1
                        print(f"Worker {number}: {saved} saved | {deferred} deferred | limit {limit}",
                              flush=True)
        except BaseException:
            stop.set()
            raise

    with ThreadPoolExecutor(max_workers=min(len(keys), limit)) as pool:
        futures = [pool.submit(worker, i, key) for i, key in enumerate(keys[:limit], 1)]
        try:
            for future in futures:
                future.result()
        finally:
            stop.set()
    print(f"Batch finished: {saved} saved, {deferred} oversized, {throttled} rate-limited.", flush=True)
    if throttled:
        raise RuntimeError("Rate-limited pairs remain pending. Resume after their cooldowns.")
    return saved, deferred


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=tuple(WORKER_LIMITS), default="groq",
                        help="Select independent model progress and labels (default groq)")
    parser.add_argument("--dataset", help="Full dataset ID, required when multiple snapshots exist")
    parser.add_argument("--send", action="store_true", help="Send both facts sections per pair to the selected provider")
    parser.add_argument("--limit", type=int, help="Maximum number of pairs to label this run")
    parser.add_argument("--workers", type=int, default=1,
                        help="Parallel workers with fixed numbered keys (default 1). Maximum " +
                             ", ".join(f"{n} for {name}" for name, n in WORKER_LIMITS.items()))
    parser.add_argument("--skip-oversized", action="store_true",
                        help="Defer HTTP 413 pairs in Neon and skip them in later flagged batches")
    args = parser.parse_args()
    maximum = WORKER_LIMITS[args.provider]
    if not 1 <= args.workers <= maximum:
        parser.error(f"--workers must be between 1 and {maximum} for {args.provider}")
    if args.send and (not args.limit or args.limit < 1):
        parser.error("--send requires a positive --limit")
    provider = provider_for(args.provider)
    keys = provider.worker_keys(args.workers) if args.send else []
    with connect() as db:
        ids = [r[0] for r in db.execute("SELECT dataset_id FROM fr_relevance.dataset")]
        dataset = args.dataset or (ids[0] if len(ids) == 1 else None)
        if dataset not in ids:
            parser.error("Select --dataset from " + ", ".join(ids))
        total = db.execute("SELECT count(hybrid_rank) FROM fr_relevance.result WHERE dataset_id=%s",
                           (dataset,)).fetchone()[0]
        done = db.execute("""SELECT count(*) FROM fr_relevance.label l
                          JOIN fr_relevance.result r USING (dataset_id,query_id,result_id)
                          WHERE r.dataset_id=%s AND l.protocol_id=%s AND r.hybrid_rank IS NOT NULL""",
                          (dataset, provider.protocol)).fetchone()[0]
        print(f"Neon dataset {dataset}\nModel {provider.model} | {done} labeled | {total-done} pending")
        if args.send and total > done:
            print(f"{args.workers} workers | rate limits from {provider.name}", flush=True)
            run(db, dataset, args.limit, keys, skip_oversized=args.skip_oversized, provider=provider)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("Stopped. Completed labels are retained.") from None
    except (OSError, HTTPException, RuntimeError, ValueError) as exc:
        raise SystemExit(f"Stopped. Saved labels are retained. {exc}") from None
