"""Download Supreme Court judgments and maintain a resumable CSV index."""
import argparse
import csv
import hashlib
import re
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin

import requests

LISTING = "https://supremecourt.lk/judgements/"
BASE_FIELDS = ["listed_date", "case_number", "official_url", "filename"]
TRACKING = ["status", "http_status", "last_error"]


def fetch_listing(session):
    from bs4 import BeautifulSoup

    response = session.get(LISTING, timeout=90)
    response.raise_for_status()
    soup = BeautifulSoup(response.content, "html.parser")
    rows = []
    for tr in soup.select("table tr"):
        cells = tr.find_all("td", recursive=False)
        if len(cells) < 4:
            continue
        case = cells[1].get_text(" ", strip=True)
        for link in tr.select("a[href]"):
            if "download" not in link.get_text(" ", strip=True).lower():
                continue
            url = urljoin(response.url, link["href"])
            stem = re.sub(r"[^A-Za-z0-9_-]+", "_", case).strip("_")
            suffix = hashlib.sha256(url.encode()).hexdigest()[:12]
            rows.append(dict(listed_date=cells[0].get_text(" ", strip=True),
                             case_number=case, official_url=url,
                             filename=f"{stem}_{suffix}.pdf"))
    if not rows:
        raise ValueError("No PDF links found on the court listing.")
    return rows


def save_index(index, fields, rows):
    temp = index.with_suffix(".csv.tmp")
    with temp.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(index)


def has_pdf_header(path):
    if not path.is_file():
        return False
    with path.open("rb") as file:
        return b"%PDF-" in file.read(1024)


def download(session, row, target):
    partial = target.with_suffix(".part")
    row.update(http_status="", last_error="")
    try:
        with session.get(row["official_url"], stream=True, timeout=(15, 90)) as resp:
            row["http_status"] = str(resp.status_code)
            resp.raise_for_status()
            with partial.open("wb") as file:
                for chunk in resp.iter_content(65536):
                    file.write(chunk)
        if not has_pdf_header(partial):
            raise ValueError("Response has no PDF header")
        partial.replace(target)
        row["status"] = "downloaded"
    except (requests.RequestException, ValueError) as exc:
        row["status"] = "not_found" if row["http_status"] == "404" else "failed"
        row["last_error"] = str(exc)
    finally:
        partial.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path("supreme_court_judgments"))
    parser.add_argument("--retry-404", action="store_true", help="Try known 404 links again")
    args = parser.parse_args()
    folder = args.folder
    folder.mkdir(parents=True, exist_ok=True)
    index = folder / "index.csv"
    with requests.Session() as session:
        if index.exists():
            with index.open(encoding="utf-8-sig", newline="") as file:
                reader = csv.DictReader(file)
                fields = list(reader.fieldnames or [])
                if not set(BASE_FIELDS).issubset(fields):
                    raise ValueError("Index columns do not match the downloader. Check --folder.")
                rows = list(reader)
        else:
            fields = BASE_FIELDS.copy()
            rows = fetch_listing(session)
        fields.extend(name for name in TRACKING if name not in fields)
        for row in rows:
            name = row["filename"]
            if not name or Path(name).name != name or not name.lower().endswith(".pdf"):
                raise ValueError(f"Unexpected filename in index: {name!r}")
            if has_pdf_header(folder / name):
                if row.get("status") != "downloaded":
                    row.update(status="downloaded", http_status="", last_error="")
            elif row.get("status") not in {"failed", "not_found"}:
                row.update(status="pending", http_status="", last_error="")
        save_index(index, fields, rows)
        print(f"{len(rows)} indexed entries: {dict(Counter(r['status'] for r in rows))}", flush=True)
        for number, row in enumerate(rows, 1):
            if row["status"] == "downloaded" or (row["status"] == "not_found" and not args.retry_404):
                continue
            download(session, row, folder / row["filename"])
            save_index(index, fields, rows)
            print(f"[{number}/{len(rows)}] {row['case_number']} | {row['status']} {row['http_status']}", flush=True)
            if row["http_status"] == "429":
                print("Rate limit reached. Resume later.")
                break
            time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped. Run again to resume.")
