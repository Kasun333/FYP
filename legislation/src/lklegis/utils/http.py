"""Polite HTTP client: per-host rate limiting, retries with exponential backoff, Retry-After support.

It never tries to get around access controls: 401/403 responses and CAPTCHA pages are returned to
the caller as failures, not retried with tricks.
"""
from __future__ import annotations

import logging
import time
from urllib.parse import urlparse

import requests

from .config import load_config

log = logging.getLogger(__name__)
RETRY_STATUS = {429, 500, 502, 503, 504}


class HttpError(RuntimeError):
    def __init__(self, url: str, status: int | None, message: str):
        super().__init__(f"{message} [{status}] {url}")
        self.url, self.status = url, status


class PoliteSession:
    def __init__(self) -> None:
        cfg = load_config("sources")["http"]
        self.cfg = cfg
        self.session = requests.Session()
        self.session.headers["User-Agent"] = cfg["user_agent"]
        self._last: dict[str, float] = {}

    def _wait(self, host: str) -> None:
        intervals = self.cfg["min_interval_seconds"]
        gap = intervals.get(host, intervals["default"])
        elapsed = time.monotonic() - self._last.get(host, 0.0)
        if elapsed < gap:
            time.sleep(gap - elapsed)
        self._last[host] = time.monotonic()

    def request(self, method: str, url: str, **kw) -> requests.Response:
        host = urlparse(url).netloc
        backoff = self.cfg["backoff_seconds"]
        last_exc: Exception | None = None
        for attempt in range(1, self.cfg["max_retries"] + 1):
            self._wait(host)
            try:
                resp = self.session.request(method, url, timeout=self.cfg["timeout_seconds"], **kw)
            except requests.RequestException as exc:          # network error -> retry
                last_exc = exc
                log.warning("attempt %d/%d failed for %s: %s", attempt, self.cfg["max_retries"], url, exc)
            else:
                if resp.status_code < 400:
                    return resp
                if resp.status_code not in RETRY_STATUS:
                    raise HttpError(url, resp.status_code, "HTTP error (not retried)")
                last_exc = HttpError(url, resp.status_code, "retryable HTTP error")
                retry_after = resp.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    backoff = max(backoff, int(retry_after))
                log.warning("attempt %d/%d got %d for %s", attempt, self.cfg["max_retries"], resp.status_code, url)
            time.sleep(backoff)
            backoff *= 2
        if isinstance(last_exc, HttpError):
            raise last_exc
        raise HttpError(url, None, f"giving up after retries: {last_exc}")

    def get(self, url: str, **kw) -> requests.Response:
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw) -> requests.Response:
        return self.request("POST", url, **kw)
