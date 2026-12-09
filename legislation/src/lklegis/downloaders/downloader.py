"""Download originals for discovered source records (restartable, never re-downloads verified files)."""
from __future__ import annotations

import logging

import pymupdf

from ..models import Provenance, SourceRecord
from ..registry import find_file_by_url, load_source_records, raw_path, save_file, store_original
from ..utils.config import STATE_DIR, load_config
from ..utils.http import HttpError, PoliteSession
from ..utils.io import read_json, sha256_file, utc_now, write_json

log = logging.getLogger(__name__)
STATUS_FILE = STATE_DIR / "download_status.json"      # record_key -> status (checkpoint)


def _inspect_pdf(path) -> tuple[int, dict]:
    with pymupdf.open(path) as doc:
        meta = {k: v for k, v in (doc.metadata or {}).items() if v}
        return doc.page_count, meta


def download_record(http: PoliteSession, rec: SourceRecord, status: dict) -> dict:
    if not rec.document_url:
        return {"status": "UNAVAILABLE", "reason": "source lists the document but provides no file", "at": utc_now()}

    existing = find_file_by_url(rec.document_url)
    if existing and sha256_file(raw_path(existing)) == existing.sha256:
        return {"status": "DOWNLOADED", "file_id": existing.file_id, "skipped": "already stored and verified",
                "at": status.get("at", utc_now())}

    cfg = load_config("sources")["sources"][rec.source_name]
    try:
        resp = http.get(rec.document_url)
    except HttpError as exc:
        return {"status": "FAILED", "reason": str(exc), "http_status": exc.status, "at": utc_now()}

    data = resp.content
    ctype = resp.headers.get("Content-Type", "")
    if not data.startswith(b"%PDF"):
        return {"status": "FAILED", "reason": f"not a PDF (content-type {ctype!r}, {len(data)} bytes)",
                "http_status": resp.status_code, "at": utc_now()}

    prov = Provenance(
        source_name=rec.source_name, institution=cfg["institution"], authority=cfg["authority"],
        source_record_key=rec.record_key, source_page_url=rec.source_page_url, document_url=rec.document_url,
        retrieved_at=utc_now(), http_status=resp.status_code, content_type=ctype or None,
    )
    representation = "CONTAINER_VOLUME" if rec.container_volume else "ORIGINAL"
    frec, created = store_original(data, source_name=rec.source_name,
                                   original_filename=rec.original_filename or rec.document_url.rsplit("/", 1)[-1],
                                   provenance=prov, representation=representation, language=rec.language)
    try:
        frec.page_count, frec.pdf_metadata = _inspect_pdf(raw_path(frec))
    except Exception as exc:                      # corrupt PDF: keep the bytes, flag the problem
        save_file(frec)
        return {"status": "FAILED", "reason": f"PDF does not open: {exc}", "file_id": frec.file_id, "at": utc_now()}
    save_file(frec)
    log.info("%s %s -> %s (%d pages, %d bytes)", "stored" if created else "duplicate bytes of",
             rec.record_key, frec.file_id, frec.page_count, frec.size_bytes)
    return {"status": "DOWNLOADED", "file_id": frec.file_id, "new_file": created, "at": utc_now()}


def download_all(http: PoliteSession | None = None, only_samples: list[str] | None = None) -> dict:
    http = http or PoliteSession()
    status = read_json(STATUS_FILE, {})
    for key, rec in load_source_records().items():
        if only_samples and rec.sample_key not in only_samples:
            continue
        status[key] = download_record(http, rec, status.get(key, {}))
        write_json(STATUS_FILE, status)              # checkpoint after every file
    summary: dict[str, int] = {}
    for s in status.values():
        summary[s["status"]] = summary.get(s["status"], 0) + 1
    return {"summary": summary, "status": status}
