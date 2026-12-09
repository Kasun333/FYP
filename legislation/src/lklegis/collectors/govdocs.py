"""Collector for documents.gov.lk (Department of Government Printing).

The site is a Next.js application without a public REST API. Its own pages load listings by POSTing
to a "server action" whose id is a build hash. We discover that id from the site's JavaScript (the
same code a browser runs) and call it exactly as the page does, with only the endpoints the page
itself uses. If the id cannot be found the collector stops with a clear error instead of guessing.
"""
from __future__ import annotations

import json
import logging
import re
from urllib.parse import quote

from ..models import SourceRecord
from ..utils.config import STATE_DIR, load_config
from ..utils.http import HttpError, PoliteSession
from ..utils.io import read_json, utc_now, write_json

log = logging.getLogger(__name__)
SOURCE = "documents_gov_lk"
ACTION_CACHE = STATE_DIR / "govdocs_server_actions.json"


class SourceChangedError(RuntimeError):
    """The website changed in a way the collector does not understand."""


def _cfg() -> dict:
    return load_config("sources")["sources"][SOURCE]


def detect_action_id(http: PoliteSession, force: bool = False) -> str:
    cfg = _cfg()
    cache = read_json(ACTION_CACHE, {})
    if cache.get("action_id") and not force:
        return cache["action_id"]
    page = http.get(cfg["base_url"] + cfg["action_page"]).text
    chunks = sorted(set(re.findall(r"/_next/static/chunks/[\w\-]+\.js", page)))
    pat = re.compile(r'createServerReference\)\(\s*"([0-9a-f]{40,})"[^)]*?"' + re.escape(cfg["action_name"]) + r'"\)')
    for c in chunks:
        m = pat.search(http.get(cfg["base_url"] + c).text)
        if m:
            write_json(ACTION_CACHE, {"action_id": m.group(1), "chunk": c, "detected_at": utc_now()})
            log.info("documents.gov.lk %s id = %s (from %s)", cfg["action_name"], m.group(1), c)
            return m.group(1)
    raise SourceChangedError(f"could not find server action {cfg['action_name']} in {len(chunks)} JS chunks")


def _parse_rsc(text: str) -> dict:
    """React Server Component response: line '1:' holds the JSON payload (may contain newlines)."""
    i = text.find("\n1:")
    if i < 0:
        raise SourceChangedError("unexpected server action response (no '1:' row)")
    payload, _ = json.JSONDecoder().raw_decode(text[i + 3:])
    if not isinstance(payload, dict) or "data" not in payload:
        raise SourceChangedError(f"unexpected payload shape: {str(payload)[:200]}")
    return payload


def list_records(http: PoliteSession, kind: str, *, date_from: str | None = None, date_to: str | None = None,
                 search: str = "") -> list[dict]:
    cfg = _cfg()
    ep = cfg["endpoints"][kind]
    out, page, retried = [], 1, False
    while True:
        body = [{"apiEndpoint": ep["api"], "page": page, "limit": cfg["page_size"], "q": "", "search": search,
                 "forwarded": ({"dateFrom": date_from, "dateTo": date_to} if date_from else {})}]
        headers = {"Next-Action": detect_action_id(http, force=retried), "Accept": "text/x-component",
                   "Content-Type": "text/plain;charset=UTF-8"}
        try:
            payload = _parse_rsc(http.post(cfg["base_url"] + ep["page"], data=json.dumps(body), headers=headers).text)
        except (SourceChangedError, HttpError):
            if retried:
                raise
            log.warning("server action call failed; re-detecting action id once")
            retried = True
            continue
        out.extend(payload["data"])
        pag = payload.get("pagination", {})
        if page >= int(pag.get("totalPages") or 1):
            return out
        page += 1


def file_url(uploaded_file: str) -> str:
    cfg = _cfg()
    return cfg["base_url"] + cfg["file_proxy"] + quote(uploaded_file.lstrip("/"), safe="/()_-.")


def _record(kind: str, rec: dict, sample_key: str | None, number_field: str) -> SourceRecord:
    # The API returns language versions in random order; sort so unchanged records compare equal.
    rec = dict(rec, contents=sorted(rec.get("contents") or [], key=lambda c: (c.get("language", ""), c.get("uploadedFile", ""))))
    eng =[c for c in rec.get("contents") or [] if c.get("language") == "ENGLISH"]
    content = eng[0] if eng else None
    cfg = _cfg()
    return SourceRecord(
        record_key=f"{SOURCE}:{kind}:{rec['id']}:ENGLISH", source_name=SOURCE, sample_key=sample_key,
        discovered_at=utc_now(), source_page_url=cfg["base_url"] + cfg["endpoints"][kind]["page"],
        document_url=file_url(content["uploadedFile"]) if content else None,
        original_filename=content.get("originalFileName") if content else None,
        listing_title=(rec.get("descriptionEnglish") or "").strip() or None,
        listing_number=rec.get(number_field), listing_year=int(rec["date"][:4]) if rec.get("date") else None,
        listing_date=rec.get("date", "")[:10] or None,
        category_hint={"acts": "ACT", "extra_gazettes": "EXTRAORDINARY_GAZETTE"}[kind], raw=rec,
    )


def find_act(http: PoliteSession, sample: dict) -> list[SourceRecord]:
    y = sample["year"]
    rows = list_records(http, "acts", date_from=f"{y}-01-01", date_to=f"{y}-12-31")
    hits = [r for r in rows if r.get("actNo") == sample["act_no"] and r.get("actSubNo") == y]
    return [_record("acts", r, sample["key"], "actNoText") for r in hits]


def find_extra_gazette(http: PoliteSession, sample: dict) -> list[SourceRecord]:
    d = sample["date"]
    rows = list_records(http, "extra_gazettes", date_from=d, date_to=d)
    hits = [r for r in rows if (r.get("gazetteNoText") or "").strip() == sample["gazette_no"]]
    return [_record("extra_gazettes", r, sample["key"], "gazetteNoText") for r in hits]
