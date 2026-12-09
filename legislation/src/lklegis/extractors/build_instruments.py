"""Build one metadata record per legal instrument from the stored files.

  * identifiers come from numbers printed in the document; listing data is only a cross-check
  * the same instrument found in several files is ONE instrument with several file references
  * an instrument inside a bound volume references a page range of the volume file
  * legal status is never inferred (always UNKNOWN until verified)
"""
from __future__ import annotations

import logging
from datetime import date

from ..classifiers.classify import classify
from ..ids import constitution_id, constitutional_amendment_id, gazette_instrument_id, numbered_id
from ..models import DateRecord, Evidence, FileRef, Instrument, LanguageVersion
from ..parsers.layout import analyse
from ..registry import iter_files, load_instrument, load_source_records, save_file, save_instrument
from ..utils.config import STATE_DIR, load_config
from ..utils.io import utc_now, write_json
from .metadata import extract_metadata
from .pdf_text import load_extraction
from .segment_volume import segment, trim_to_segment

log = logging.getLogger(__name__)
SEGMENTS_FILE = STATE_DIR / "volume_segments.json"


def _sample_for(f, records) -> dict | None:
    for p in f.provenance:
        rec = records.get(p.source_record_key)
        if rec and rec.sample_key:
            for s in load_config("prototype_sample")["samples"]:
                if s["key"] == rec.sample_key:
                    return s
    return None


def _listing(f, records):
    return [records[p.source_record_key] for p in f.provenance if p.source_record_key in records]


def _assign_id(md: dict, cls_value: str) -> tuple[str | None, str]:
    kind = md["doc_kind"]
    if kind == "constitution" and md.get("year"):
        return constitution_id(md["year"]), "year printed under the title"
    if kind == "constitutional_amendment" and md.get("amendment_number"):
        return (constitutional_amendment_id(md["amendment_number"]),
                f"ordinal '{md['amendment_ordinal_text']}' in the short title; amends the 1978 Constitution")
    if kind == "act" and md.get("number"):
        return numbered_id(cls_value, md["year"], md["number"]), f"number/year from the {md.get('number_source')}"
    if kind == "gazette" and md.get("gazette_no") and md.get("year"):
        return (gazette_instrument_id(cls_value, md["year"], md["gazette_no"]),
                "Gazette Extraordinary number (official publication reference)")
    if kind == "ordinance" and md.get("number"):
        return numbered_id("ORDINANCE", md["year"], md["number"]), "number/year from the ordinance heading (OCR)"
    return None, "unresolved"


def _instrument_from(md: dict, cls, lid: str, id_basis: str, fref: FileRef, f, listings, sample) -> Instrument:
    now = utc_now()
    flags: list[str] = []
    checks: dict = {}
    title = md.get("short_title") or md.get("title") or md.get("cover_title")
    if md["doc_kind"] == "gazette":
        lt = [l.listing_title for l in listings if l.listing_title]
        title = lt[0] if lt else None
        checks["title_source"] = "source listing description (SOURCE_METADATA); no short-title clause in text"
    if md["doc_kind"] == "ordinance":
        title = md.get("long_title")
        checks["title_source"] = "long title (ordinances of this period have no short title)"

    # cross-check with listing metadata (never overrides the document text)
    for rec in listings:
        if md["doc_kind"] == "act" and rec.listing_number:
            nums = [int(x) for x in __import__("re").findall(r"\d+", rec.listing_number)]
            ok = bool(nums) and nums[0] == md.get("number") and (len(nums) < 2 or nums[1] == md.get("year"))
            checks[f"listing_number_matches[{rec.source_name}]"] = ok
            if not ok:
                flags.append(f"number/year in text ({md.get('number')}/{md.get('year')}) differs from listing {rec.listing_number!r}")
        if md["doc_kind"] == "gazette" and rec.listing_number:
            ok = rec.listing_number.strip() == md.get("gazette_no")
            checks[f"listing_gazette_no_matches[{rec.source_name}]"] = ok
            if not ok:
                flags.append(f"gazette no. in text {md.get('gazette_no')} differs from listing {rec.listing_number!r}")
    if sample and sample.get("expected_type") and sample["expected_type"] != cls.value:
        flags.append(f"classified {cls.value} but sample expected {sample['expected_type']}")
    if cls.needs_review:
        flags.append(f"classification needs review (confidence {cls.confidence})")
    if fref.representation != "ORIGINAL":
        flags.append(f"only a {fref.representation} representation is available - the original publication must be "
                     "acquired separately")
    if not title:
        flags.append("no title found")

    dates: list[DateRecord] = list(md.get("dates") or [])
    if md.get("gazette_date"):
        dates.append(DateRecord(date_type="PUBLICATION", value=md["gazette_date"], raw_text=md["evidence"].get("gazette"),
                                evidence=Evidence(file_id=f.file_id, page=1, text=md["evidence"].get("gazette"))))
    if md.get("date_made"):
        dates.append(DateRecord(date_type="ENACTMENT", value=md["date_made"]["value"], raw_text=md["date_made"]["raw"],
                                provision_ref="date made/signed", evidence=Evidence(file_id=f.file_id, text=md["date_made"]["raw"])))

    number = None
    if md["doc_kind"] in ("act", "ordinance") and md.get("number"):
        number = str(md["number"])
    elif md["doc_kind"] == "gazette":
        number = None                                  # subsidiary instruments carry no official number here
    citation = None
    if md["doc_kind"] == "act" and md.get("short_title"):
        citation = md["short_title"]
    elif md["doc_kind"] == "constitutional_amendment":
        citation = md.get("short_title")
    elif md["doc_kind"] == "ordinance" and md.get("number"):
        citation = f"Ordinance No. {md['number']} of {md['year']}"
        checks["citation_basis"] = "standard citation form derived from the heading (MACHINE_INFERRED)"

    return Instrument(
        legislation_id=lid, id_basis=id_basis, title=title, short_title=md.get("short_title"),
        long_title=md.get("long_title"), official_citation=citation, number=number, year=md.get("year"),
        classification=cls, parent_instrument_id=(md.get("parent") or {}).get("id"),
        gazette_reference=(f"Gazette Extraordinary No. {md['gazette_no']}" if md.get("gazette_no") else None),
        language_versions=[LanguageVersion(language="ENGLISH", title_in_language=title, files=[fref])],
        dates=dates, source_record_keys=sorted({p.source_record_key for p in f.provenance}),
        sample_key=sample["key"] if sample else None, review_flags=flags, metadata_checks=checks,
        created_at=now, updated_at=now,
    )


def _merge(new: Instrument, old: Instrument | None) -> Instrument:
    if old is None:
        return new
    new.created_at = old.created_at
    known = {(r.file_id, r.page_start, r.page_end) for r in new.language_versions[0].files}
    for lv in old.language_versions:
        for r in lv.files:
            if (r.file_id, r.page_start, r.page_end) not in known:
                new.language_versions[0].files.append(r)
    new.source_record_keys = sorted(set(new.source_record_keys) | set(old.source_record_keys))
    # human verification survives rebuilds
    if old.legal_status and any(s.provenance_level == "HUMAN_VERIFIED" for s in old.legal_status):
        new.legal_status = old.legal_status
    return new


def build_all() -> dict:
    records = load_source_records()
    built, problems, seg_report = [], [], {}
    from ..registry import iter_instruments
    pending: dict[str, Instrument] = {i.legislation_id: i for i in iter_instruments()
                                      if i.metadata_checks.get("constitution_managed")}
    managed_files = {r.file_id for i in pending.values() for lv in i.language_versions for r in lv.files}
    for f in iter_files():
        if f.file_id in managed_files:
            continue
        ext = load_extraction(f.file_id)
        if ext is None:
            problems.append({"file_id": f.file_id, "problem": "not extracted yet"})
            continue
        sample = _sample_for(f, records)
        listings = _listing(f, records)
        layouts = analyse(ext)

        if f.representation == "CONTAINER_VOLUME":
            year = (sample or {}).get("volume_year")
            wanted = (sample or {}).get("select_ordinances") or []
            segs, warns = segment(layouts, year, wanted)
            seg_report[f.file_id] = {"segments": segs, "warnings": warns}
            for seg in segs:
                part = trim_to_segment(layouts, seg)
                md = extract_metadata(part, f.file_id, kind_hint="ordinance")
                md["number"], md["year"] = seg["number"], seg["year"]
                cls = classify(md | {"listing_hint": None})
                lid, basis = _assign_id(md, cls.value)
                fref = FileRef(file_id=f.file_id, page_start=seg["page_start"], page_end=seg["page_end"],
                               representation="ORIGINAL", segmentation=seg)
                inst = _instrument_from(md, cls, lid, basis, fref, f, listings, sample)
                inst.review_flags.append("page range inside a bound volume was located automatically - verify")
                inst.review_flags += warns
                pending[lid] = _merge(inst, pending.get(lid))
            continue

        md = extract_metadata(layouts[:25], f.file_id)
        hint = next((r.category_hint for r in listings if r.category_hint), None)
        cls = classify(md | {"listing_hint": "ACT" if hint == "CONSTITUTIONAL_AMENDMENT" else hint,
                             "amends_other_instrument": bool(md.get("amends_gazette"))})
        lid, basis = _assign_id(md, cls.value)
        if lid is None:
            lid, basis = f"LK-UNRESOLVED-{f.file_id}", "no identifier could be read from the document"
        representation = "ORIGINAL"
        if md["revised_edition_marker_pages"] >= 3:
            representation = "REVISED_EDITION"
            if f.representation != "REVISED_EDITION":
                f.representation = "REVISED_EDITION"       # metadata about the file, the bytes are untouched
                save_file(f)
        fref = FileRef(file_id=f.file_id, page_start=None, page_end=None, representation=representation)
        inst = _instrument_from(md, cls, lid, basis, fref, f, listings, sample)
        if representation == "REVISED_EDITION":
            inst.review_flags.append(
                f"'[Cap. N]' revised-edition page headers on {md['revised_edition_marker_pages']} pages: this file is a "
                "Revised Legislative Enactments reproduction (may contain editorial notes), not the original print")
        if md.get("amends_gazette"):
            inst.metadata_checks["amends_gazette"] = md["amends_gazette"]
        if lid.startswith("LK-UNRESOLVED"):
            inst.review_flags.append("identifier unresolved")
        pending[lid] = _merge(inst, pending.get(lid))

    from ..utils.config import META_DIR, STRUCT_DIR
    from ..ids import fs_name
    keep = {f"{fs_name(l)}.json" for l in pending}
    for p in META_DIR.glob("*.json"):
        if p.name not in keep:                       # e.g. an id that was unresolved in an earlier run
            stem = p.stem
            p.unlink()
            for q in STRUCT_DIR.glob(f"{stem}.en.*.json"):
                q.unlink()
    for lid, inst in pending.items():
        save_instrument(_merge(inst, load_instrument(lid)))
        built.append({"legislation_id": lid, "type": inst.classification.value if inst.classification else None,
                      "title": inst.title, "review_flags": len(inst.review_flags)})
    write_json(SEGMENTS_FILE, seg_report)
    return {"instruments": built, "problems": problems, "volume_segmentation": seg_report}
