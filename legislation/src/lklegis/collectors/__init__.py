"""Source discovery. Each collector returns SourceRecord objects built only from live source data."""
from __future__ import annotations

import logging

from ..models import SourceRecord
from ..registry import upsert_source_records
from ..utils.config import load_config
from ..utils.http import PoliteSession
from . import archive_org, govdocs, parliament

log = logging.getLogger(__name__)

COLLECTORS = {
    "parliament_constitution": parliament.find_constitution_pdf,
    "parliament_acts": parliament.find_act,
    "govdocs_acts": govdocs.find_act,
    "govdocs_extra_gazettes": govdocs.find_extra_gazette,
    "archive_org": archive_org.find_item_file,
}


def discover_chains(http: PoliteSession | None = None) -> dict:
    """Collect every candidate member of the amendment chains in config/chains.yaml from both
    official listings (title keyword + year range). Whether a candidate really amends the principal
    Act is decided later from its text."""
    import re
    http = http or PoliteSession()
    report: dict = {}
    for chain in load_config("chains")["chains"]:
        if chain.get("collector") == "constitution":
            from ..constitution import discover
            report[chain["principal"]] = discover()
            continue
        kws = [k.lower() for k in chain["title_keywords"]]
        y0, y1 = chain["years"]
        recs: list[SourceRecord] = []
        key = f"chain:{chain['principal']}"
        if "govdocs_acts" in chain["sources"]:
            for kw in chain["title_keywords"]:
                for r in govdocs.list_records(http, "acts", search=kw):
                    title = (r.get("descriptionEnglish") or "").lower()
                    if y0 <= (r.get("actSubNo") or 0) <= y1 and any(k in title for k in kws):
                        recs.append(govdocs._record("acts", r, key, "actNoText"))
        if "parliament_acts" in chain["sources"]:
            for y in range(y0, y1 + 1):
                for it in parliament.iter_year(http, y):
                    if any(k in it["title"].lower() for k in kws):
                        recs.append(parliament.to_source_record(it, key, y))
        recs = list({r.record_key: r for r in recs}.values())
        n = upsert_source_records(recs)
        report[chain["principal"]] = {
            "candidates": len(recs), "new_or_changed": n,
            "by_source": {s: sorted(f"{r.listing_number} {r.listing_title}" for r in recs if r.source_name == s)
                          for s in {r.source_name for r in recs}},
            "without_english_file": [r.record_key for r in recs if not r.document_url],
        }
        nums = {s: {re.sub(r"\s", "", r.listing_number or "") for r in recs if r.source_name == s} for s in {r.source_name for r in recs}}
        if len(nums) == 2:
            a, b = nums.values()
            report[chain["principal"]]["listed_by_only_one_source"] = sorted(a ^ b)
    return report


def discover_samples(http: PoliteSession | None = None, only: list[str] | None = None) -> dict:
    """Run collectors for the prototype sample. Missing targets are reported, never invented."""
    http = http or PoliteSession()
    report = {"found": {}, "not_found": [], "errors": {}}
    all_records: list[SourceRecord] = []
    for sample in load_config("prototype_sample")["samples"]:
        if only and sample["key"] not in only:
            continue
        try:
            recs = COLLECTORS[sample["collector"]](http, sample)
        except Exception as exc:                       # keep going; record the failure
            log.exception("collector failed for %s", sample["key"])
            report["errors"][sample["key"]] = str(exc)
            continue
        if not recs:
            log.warning("sample %s: nothing found at source", sample["key"])
            report["not_found"].append(sample["key"])
            continue
        if len(recs) > 1:
            log.warning("sample %s: %d matching records (all kept; flagged)", sample["key"], len(recs))
        all_records.extend(recs)
        report["found"][sample["key"]] = [r.record_key for r in recs]
    report["new_or_changed_records"] = upsert_source_records(all_records)
    return report
