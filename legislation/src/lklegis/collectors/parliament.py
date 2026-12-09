"""Collector for the Parliament of Sri Lanka website (server-rendered HTML).

Acts listing card markup (observed 2026-12-07):
  <a href='.../act-details/G6282'><h1 class='sub_heading'>45/2022 : Inland Revenue (Amendment)</h1></a>
  <p class='fst-italic'>Endorsed Date: 2022-12-19</p>
  <a href='https://www.parliament.lk/uploads/acts/gbills/english/6282.pdf' ... download>
"""
from __future__ import annotations

import logging
import re
from typing import Iterator
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..models import SourceRecord
from ..utils.config import load_config
from ..utils.http import PoliteSession
from ..utils.io import utc_now

log = logging.getLogger(__name__)
SOURCE = "parliament_lk"


def _cfg() -> dict:
    return load_config("sources")["sources"][SOURCE]


def parse_listing_page(html: str, page_url: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for h in soup.select("h1.sub_heading"):
        box = h.find_parent("div", class_="news_box") or h.parent
        heading = " ".join(h.get_text(" ").split())
        m = re.match(r"^\s*(?P<num>[^:]*?)\s*:\s*(?P<title>.*)$", heading)
        num_raw, title = (m.group("num"), m.group("title")) if m else ("", heading)
        detail = h.find_parent("a")
        endorsed = None
        for p in box.find_all("p"):
            t = p.get_text(" ", strip=True)
            dm = re.search(r"Endorsed Date:\s*(\d{4}-\d{2}-\d{2})", t)
            if dm:
                endorsed = dm.group(1)
        badges = [p.get_text(" ", strip=True) for p in box.find_all("p", class_="fst-italic")
                  if p.get_text(strip=True) and "Endorsed Date" not in p.get_text()]
        pdfs = {}
        for a in box.find_all("a", href=True):
            pm = re.search(r"/uploads/acts/[gp]bills/(english|sinhala|tamil)/[^/]+\.pdf$", a["href"])
            if pm:
                pdfs[pm.group(1).upper()] = urljoin(page_url, a["href"])
        nm = re.fullmatch(r"(\d+)\s*/\s*(\d{4})", num_raw.strip())
        items.append({
            "heading": heading, "number_raw": num_raw.strip(), "title": title.strip(),
            "act_no": nm.group(1) if nm else None, "year": int(nm.group(2)) if nm else None,
            "endorsed_date": endorsed, "badges": badges,
            "detail_url": urljoin(page_url, detail["href"]) if detail else None, "pdfs": pdfs,
        })
    return items


def iter_year(http: PoliteSession, year: int) -> Iterator[dict]:
    cfg = _cfg()
    page = 1
    while True:
        url = f"{cfg['base_url']}{cfg['acts_listing']}?year={year}&itemCount={cfg['items_per_page']}&page={page}"
        html = http.get(url).text
        items = parse_listing_page(html, url)
        for it in items:
            it["listing_url"] = url
            yield it
        last = max([int(x) for x in re.findall(r'data-page="(\d+)"', html)] or [1])
        if page >= last or not items:
            break
        page += 1


def to_source_record(it: dict, sample_key: str | None, year_hint: int) -> SourceRecord:
    url = it["pdfs"].get("ENGLISH")
    ident = (it.get("detail_url") or it["heading"]).rstrip("/").split("/")[-1]
    return SourceRecord(
        record_key=f"{SOURCE}:act:{ident}:ENGLISH", source_name=SOURCE, sample_key=sample_key,
        discovered_at=utc_now(), source_page_url=it["listing_url"], document_url=url,
        original_filename=url.rsplit("/", 1)[-1] if url else None,
        listing_title=it["title"], listing_number=it["number_raw"] or None,
        listing_year=it["year"] or year_hint, listing_date=it["endorsed_date"],
        category_hint="CONSTITUTIONAL_AMENDMENT" if any("Constitutional" in b for b in it["badges"]) else "ACT",
        raw=it,
    )


def find_act(http: PoliteSession, sample: dict) -> list[SourceRecord]:
    rx = re.compile(sample["title_regex"], re.I) if sample.get("title_regex") else None
    out = []
    for it in iter_year(http, sample["year"]):
        if rx and not rx.search(it["title"]):
            continue
        if sample.get("act_no") and str(sample["act_no"]) != str(it["act_no"]):
            continue
        out.append(to_source_record(it, sample["key"], sample["year"]))
    return out


def find_constitution_pdf(http: PoliteSession, sample: dict) -> list[SourceRecord]:
    cfg = _cfg()
    page_url = f"{cfg['base_url']}{cfg['constitution_pages']}{sample['page_slug']}"
    soup = BeautifulSoup(http.get(page_url).text, "html.parser")
    out = []
    for a in soup.find_all("a", href=True):
        href = urljoin(page_url, a["href"])
        if href.lower().endswith(".pdf") and sample["link_contains"].lower() in href.lower():
            out.append(SourceRecord(
                record_key=f"{SOURCE}:constitution:{href.rsplit('/', 1)[-1]}", source_name=SOURCE,
                sample_key=sample["key"], discovered_at=utc_now(), source_page_url=page_url,
                document_url=href, original_filename=href.rsplit("/", 1)[-1],
                listing_title=" ".join(a.get_text(" ").split()) or None, category_hint="CONSTITUTION",
                raw={"link_text": a.get_text(" ", strip=True), "href": href},
            ))
    # de-duplicate identical links on the page
    return list({r.record_key: r for r in out}.values())
