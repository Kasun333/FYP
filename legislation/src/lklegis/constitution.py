"""Targeted official Constitution collection, separate from the existing sample pipeline.

python -m lklegis.constitution discover|download|build
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import date
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .collectors import parliament
from .downloaders.downloader import download_record, STATUS_FILE
from .ids import ordinal_to_int, stable_hash
from .models import SourceRecord
from .registry import load_source_records, upsert_source_records
from .utils.config import DATA_DIR
from .utils.http import PoliteSession
from .utils.io import read_json, utc_now, write_json

DIRECTORY = DATA_DIR / "constitution"
MANIFEST = DIRECTORY / "manifest.json"
BASE = "https://www.parliament.lk"


def discover():
    http = PoliteSession()
    root = BASE + "/en/constitution/main"
    pages = {root: http.get(root).text}
    soup = BeautifulSoup(pages[root], "html.parser")
    links = {urljoin(root, a["href"]) for a in soup.select("a[href]")
             if "/en/constitution/" in a["href"]}
    for url in sorted(links - {root}):
        pages[url] = http.get(url).text
    records, catalog, errors = {}, {}, []
    for url, html in pages.items():
        soup = BeautifulSoup(html, "html.parser")
        flat = " ".join(soup.get_text(" ", strip=True).split())
        if "amendments-upto-the-seventeenth" in url:
            for m in re.finditer(r"(\d+)(?:st|nd|rd|th)\s+Amendment\s*\(Not enacted\.\)", flat, re.I):
                catalog[int(m[1])] = {"number": int(m[1]), "status": "NOT_ENACTED", "certified_on": None,
                                      "source_page": url, "evidence": m[0], "original_collected": False}
            for m in re.finditer(r"(\d+)(?:st|nd|rd|th)\s+Amendment\s*[–—-]\s*(.*?)(?=\d+(?:st|nd|rd|th)\s+Amendment|Visit\s+Visit|$)", flat, re.I):
                number, passage = int(m[1]), m[0]
                cert = re.search(r"Certified\s*[–—-]\s*(\d{2})/(\d{2})/(\d{4})", passage, re.I)
                catalog[number] = {"number": number, "source_page": url, "evidence": passage,
                                   "certified_on": date(int(cert[3]), int(cert[2]), int(cert[1])).isoformat() if cert else None,
                                   "status": "ENACTED" if cert else "NOT_ENACTED" if re.search(r"not\s+(?:enacted|passed)", passage, re.I) else "REQUIRES_REVIEW"}
        for a in soup.select("a[href]"):
            href = urljoin(url, a["href"])
            if not urlsplit(href).path.lower().endswith(".pdf"):
                continue
            label = a.get_text(" ", strip=True)
            # Only links from Constitution pages; explicitly exclude Bill downloads and translations.
            if "bill" in label.lower() or "/bills/" in href or re.search(r"/(?:sinhala|tamil)/|(?:_si|_ta|_s|_t)\.pdf$", href, re.I):
                continue
            key = "parliament_lk:constitution-chain:" + stable_hash(href)
            if key not in records:
                records[key] = SourceRecord(record_key=key, source_name="parliament_lk", sample_key="constitution_chain",
                    discovered_at=utc_now(), source_page_url=url, document_url=href,
                    original_filename=href.rsplit("/", 1)[-1], listing_title=label,
                    category_hint="CONSTITUTION", raw={"link_text": label, "page": url, "href": href})
    # Search the certified years on the official Acts listing for separate early originals.
    for year in sorted({int(c["certified_on"][:4]) for c in catalog.values() if c["certified_on"]}):
        try:
            for item in parliament.iter_year(http, year):
                if re.search(r"amendment.*constitution|constitution.*amendment", item["title"], re.I):
                    rec = parliament.to_source_record(item, "constitution_chain", year)
                    records.setdefault(rec.record_key, rec)
        except Exception as exc:
            errors.append({"year": year, "error": str(exc)})
    upsert_source_records(list(records.values()))
    manifest = read_json(MANIFEST, {})
    previous_catalog = {r["number"]: r for r in manifest.get("amendment_catalog", [])}
    for number, row in catalog.items():
        previous_catalog[number] = {**previous_catalog.get(number, {}), **row}
    manifest.update({"discovered_at": utc_now(), "source_pages": sorted(pages),
                     "amendment_catalog": list(sorted(previous_catalog.values(), key=lambda c: c["number"])),
                     "record_keys": sorted(set(manifest.get("record_keys", [])) | set(records)), "discovery_errors": errors})
    write_json(MANIFEST, manifest)
    write_json(DIRECTORY / "source_pages.json", {"retrieved_at": utc_now(), "pages": pages})
    return {"records": [{"key": r.record_key, "title": r.listing_title, "url": r.document_url} for r in records.values()],
            "amendment_catalog": manifest["amendment_catalog"], "errors": errors}


def supplement():
    """Check the second official publisher and recover explicit non-enactment catalogue entries."""
    from .collectors import govdocs
    manifest = read_json(MANIFEST)
    catalog = {r["number"]: r for r in manifest["amendment_catalog"]}
    for url, html in read_json(DIRECTORY / "source_pages.json")["pages"].items():
        flat = " ".join(BeautifulSoup(html, "html.parser").get_text(" ", strip=True).split())
        for m in re.finditer(r"(\d+)(?:st|nd|rd|th)\s+Amendment\s*\(Not enacted\.\)", flat, re.I):
            catalog[int(m[1])] = {"number": int(m[1]), "status": "NOT_ENACTED", "certified_on": None,
                                  "source_page": url, "evidence": m[0], "original_collected": False}
    records = [govdocs._record("acts", r, "constitution_chain", "actNoText")
               for r in govdocs.list_records(PoliteSession(), "acts", search="Constitution")
               if "constitution" in (r.get("descriptionEnglish") or "").lower()]
    upsert_source_records(records)
    manifest["record_keys"] = sorted(set(manifest["record_keys"]) | {r.record_key for r in records})
    manifest["amendment_catalog"] = sorted(catalog.values(), key=lambda r: r["number"])
    manifest["government_printing_checked_at"] = utc_now()
    write_json(MANIFEST, manifest)
    return {"records": len(records), "with_download": sum(bool(r.document_url) for r in records)}


def download():
    http = PoliteSession()
    manifest = read_json(MANIFEST, {})
    records = load_source_records()
    statuses = read_json(STATUS_FILE, {})
    result = {}
    for key in manifest["record_keys"]:
        status = download_record(http, records[key], statuses.get(key, {}))
        statuses[key] = result[key] = status
        write_json(STATUS_FILE, statuses)
        print(json.dumps({"record": key, **status}), flush=True)
    manifest["downloads"] = result
    write_json(MANIFEST, manifest)
    return {"downloaded": sum(s["status"] == "DOWNLOADED" for s in result.values()), "records": len(result)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["discover", "supplement", "download", "build", "audit", "lankalaw", "import-summary"])
    parser.add_argument("--input", help="UTF-8 text attachment for import-summary")
    args = parser.parse_args()
    stage = args.stage
    if stage == "import-summary":
        if not args.input:
            parser.error("import-summary requires --input")
        from .constitution_summaries import import_summaries
        result = import_summaries(args.input)
    elif stage == "lankalaw":
        from .constitution_lankalaw import collect
        result = collect()
    elif stage == "audit":
        from .constitution_audit import compare_snapshots
        result = compare_snapshots()
    elif stage == "build":
        from .constitution_build import build
        result = build()
    else:
        result = {"discover": discover, "supplement": supplement, "download": download}[stage]()
    print(json.dumps(result, ensure_ascii=True, indent=2, default=str))


if __name__ == "__main__":
    main()
