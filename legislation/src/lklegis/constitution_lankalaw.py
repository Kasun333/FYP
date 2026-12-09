"""Collect the direct PDFs on the user-nominated LankaLaw Constitution page.

Early amendment summaries are recorded as listings, never promoted to enacted text.
Existing immutable files are deduplicated by checksum by the normal downloader.
"""
from urllib.parse import urljoin, urlsplit
import re

from bs4 import BeautifulSoup

from .constitution import DIRECTORY, MANIFEST
from .downloaders.downloader import download_record, STATUS_FILE
from .ids import stable_hash
from .models import SourceRecord
from .registry import load_file, iter_instruments, save_instrument, upsert_source_records
from .utils.config import load_config
from .utils.http import PoliteSession
from .utils.io import utc_now, write_json, read_json

SOURCE = "lankalaw_constitution"


def direct_pdfs(html, page_url):
    """Use only actual links on the nominated page, deduplicating View/Download anchors."""
    links = {}
    soup = BeautifulSoup(html, "html.parser")
    for anchor in soup.select("a[href]"):
        url = urljoin(page_url, anchor["href"])
        if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).path.lower().endswith(".pdf"):
            continue
        label = anchor.get_text(" ", strip=True)
        if re.search(r"\bbill\b", label, re.I):
            continue
        links.setdefault(url, label)
    return links


def collect():
    cfg = load_config("sources")["sources"][SOURCE]
    url = cfg["entry_page"]
    http = PoliteSession()
    html = http.get(url).text
    links = direct_pdfs(html, url)
    records = [SourceRecord(record_key=f"{SOURCE}:{stable_hash(href)}", source_name=SOURCE,
                  sample_key="constitution_chain", discovered_at=utc_now(), source_page_url=url,
                  document_url=href, original_filename=urlsplit(href).path.rsplit("/", 1)[-1],
                  listing_title=label, category_hint="CONSTITUTION",
                  raw={"link_text": label, "discovery": "direct PDF anchor on user-nominated page"})
               for href, label in links.items()]
    upsert_source_records(records)
    statuses = read_json(STATUS_FILE, {})
    manifest = read_json(MANIFEST, {})
    downloads = manifest.setdefault("downloads", {})
    result = []
    for rec in records:
        status = download_record(http, rec, statuses.get(rec.record_key, {}))
        statuses[rec.record_key] = downloads[rec.record_key] = status
        write_json(STATUS_FILE, statuses)
        result.append({"record_key": rec.record_key, "label": rec.listing_title, "url": rec.document_url, **status})
        print(f"{rec.listing_title}: {status['status']} {status.get('file_id', '')}", flush=True)
    # Attach mirror provenance to the existing instruments, without rebuilding their text or dates.
    file_keys = {}
    for item in result:
        if item["status"] == "DOWNLOADED":
            file_keys.setdefault(item["file_id"], []).append(item["record_key"])
    matched = {}
    for inst in iter_instruments():
        added = {key for lv in inst.language_versions for ref in lv.files for key in file_keys.get(ref.file_id, [])}
        if added:
            inst.source_record_keys = sorted(set(inst.source_record_keys) | added)
            inst.updated_at = utc_now()
            save_instrument(inst)
            matched[inst.legislation_id] = sorted(added)
    for item in result:
        item["matching_instruments"] = [lid for lid, keys in matched.items() if item["record_key"] in keys]
        if item.get("file_id"):
            file = load_file(item["file_id"])
            item["sha256"] = file.sha256
            item["page_count"] = file.page_count
    # Record the listing headings separately: they are not separate original documents.
    flat = " ".join(BeautifulSoup(html, "html.parser").get_text(" ", strip=True).split())
    summaries = [{"number": int(m[1]), "certification_date_as_listed": m[2],
                  "representation": "SUMMARY_ONLY", "original_collected_from_this_heading": False}
                 for m in re.finditer(r"(\d+)(?:st|nd|rd|th)\s+Amendment\s*[–—-]\s*Certified\s*[–—-]\s*(\d{2}/\d{2}/\d{4})", flat)]
    if re.search(r"12th Amendment\s*\(Not enacted\.\)", flat, re.I):
        summaries.append({"number": 12, "representation": "NOT_ENACTED", "original_collected_from_this_heading": False})
    report = {"source_page": url, "checked_at": utc_now(), "authority": cfg["authority"],
              "scope": cfg["scope"], "linked_pdfs": result,
              "early_amendment_listings": sorted(summaries, key=lambda r: r["number"]),
              "note": "Early amendment headings are summaries, not links to individual Amendment Act PDFs. This collection does not by itself extend historical coverage."}
    write_json(DIRECTORY / "lankalaw_source_page.json", {"url": url, "retrieved_at": utc_now(), "html": html})
    write_json(DIRECTORY / "lankalaw_collection.json", report)
    manifest["record_keys"] = sorted(set(manifest.get("record_keys", [])) | {r.record_key for r in records})
    manifest.setdefault("supplemental_sources", {})[SOURCE] = {"source_page": url, "checked_at": report["checked_at"],
        "report": "lankalaw_collection.json", "linked_pdf_count": len(result), "note": report["note"]}
    write_json(MANIFEST, manifest)
    return {"linked_pdfs": len(result), "downloaded": sum(r["status"] == "DOWNLOADED" for r in result),
            "new_files": sum(bool(r.get("new_file")) for r in result), "matched_instruments": sorted(matched),
            "unmatched_downloads": [r["file_id"] for r in result if r["status"] == "DOWNLOADED" and not r["matching_instruments"]],
            "summary_only_amendments": [r["number"] for r in summaries if r["representation"] == "SUMMARY_ONLY"]}
