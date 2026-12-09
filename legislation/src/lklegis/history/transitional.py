"""Transitional / savings provisions and amendment-chain completeness."""
from __future__ import annotations

import re

from ..ids import parse_citation
from ..parsers.layout import joined_for_matching
from ..parsers.structure import iter_sections, load_structure
from ..registry import iter_instruments, load_instrument, load_source_records
from ..utils.config import load_config


def _classify(heading: str, text: str) -> str:
    h = f"{heading} {text[:300]}".lower()
    if "retrospect" in h or "deemed to have come into operation" in h:
        return "RETROSPECTIVE"
    if "validat" in h:
        return "VALIDATION"
    if "transitional" in h:
        return "TRANSITIONAL"
    return "SAVING"


def transitional_for(chain) -> list[dict]:
    """Sections of the amending/repealing Acts that say how the change applies to past events,
    pending matters, appointments etc. They are reported verbatim - never interpreted."""
    cfg = load_config("history")["transitional_patterns"]
    head_rx = re.compile(cfg["headings"], re.I)
    text_rx = re.compile("|".join(cfg["text"]), re.I)
    sources = sorted({chain.principal_id} | {e.instrument_id for e in chain.events} | ({chain.repeal["by"]} if chain.repeal else set()))
    out = []
    for sid in sources:
        doc = load_structure(sid)
        if doc is None:
            continue
        for s in iter_sections(doc.body):
            heading = (s.heading or "").replace("\n", " ")
            flat = joined_for_matching(s.text.split("\n"))
            if re.search(r"may\s+be\s+cited\s+as", flat[:200], re.I):
                # the short-title section may itself contain a retrospective commencement
                if re.search(r"deemed\s+.{0,40}come\s+into\s+operation", flat, re.I):
                    out.append({"source_id": sid, "section": s.label, "heading": heading, "kind": "RETROSPECTIVE",
                                "text": s.text, "page": s.page_start, "provenance_level": "MACHINE_EXTRACTED"})
                continue
            if head_rx.search(heading) or (text_rx.search(flat) and not re.match(
                    r"^\s*\d+[A-Z]*\s*\.\s*(?:Section|Article)s?\s+\S+\s+of\s+the\s+principal", flat)):
                out.append({"source_id": sid, "section": s.label, "heading": heading, "kind": _classify(heading, flat),
                            "text": s.text, "page": s.page_start, "provenance_level": "MACHINE_EXTRACTED",
                            "applies_to": chain.principal_id})
    return out


def completeness_report(chain, rels: list[dict]) -> dict:
    """Is every known amending Act of the principal in the dataset?
    Evidence of an amendment: (a) an AMENDS relationship found in a collected Act's text,
    (b) 'as last amended by Act No. X' statements anywhere, (c) chain-discovery listing candidates."""
    pid = chain.principal_id
    in_dataset = {e.instrument_id for e in chain.events}
    referenced: dict[str, set] = {}
    for r in rels:
        if r["target_id"] == pid and r["relationship_type"] == "AMENDS":
            referenced.setdefault(r["source_id"], set()).add(r["extractor"])
    # 'as last amended by' statements in every collected document
    for inst in iter_instruments():
        doc = load_structure(inst.legislation_id)
        if doc is None:
            continue
        txt = joined_for_matching("\n".join(s.text for s in iter_sections(doc.body)).split("\n"))
        for m in re.finditer(r"as\s+(?:last\s+)?amended\s+by\s+((?:the\s+)?(?:[A-Z][\w()'’\-]*\s+){0,6}?Act\s*,?\s*No\.?\s*\d{1,3}\s*,?\s*of\s*\d{4})", txt, re.I):
            c = parse_citation(m.group(1))
            if c and c["id"] and c["id"] != pid:
                # only references made in the context of this principal enactment
                ctx = txt[max(0, m.start() - 250):m.start()]
                explicit_principal = re.search(re.escape(chain.principal_citation.split(",")[0]), ctx, re.I)
                own_principal = inst.legislation_id in in_dataset and re.search(r"principal\s+enactment", ctx, re.I)
                if explicit_principal or own_principal:
                    referenced.setdefault(c["id"], set()).add(f"stated in {inst.legislation_id}")
    candidates = [r for r in load_source_records().values() if r.sample_key == f"chain:{pid}"]
    collected_records = {key for inst in iter_instruments() for key in inst.source_record_keys}
    # Match duplicate listing records through number/year when only one publisher's copy was built.
    collected_ids = {inst.legislation_id for inst in iter_instruments()}
    uncollected = []
    for r in candidates:
        m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d{4})\s*", r.listing_number or "")
        candidate_id = f"LK-ACT-{m[2]}-{int(m[1]):02d}" if m else None
        if r.record_key not in collected_records and candidate_id not in collected_ids:
            uncollected.append(r.record_key)
    missing = sorted(k for k in referenced if not load_instrument(k))
    no_text = sorted(k for k in referenced if load_instrument(k) and k not in in_dataset)
    return {
        "principal": pid,
        "amending_acts_in_dataset": sorted(in_dataset),
        "amending_acts_referenced": {k: sorted(v) for k, v in sorted(referenced.items())},
        "referenced_but_missing": missing,
        "in_dataset_but_no_instructions_extracted": no_text,
        "chain_discovery_configured": bool(candidates),
        "uncollected_discovery_candidates": sorted(uncollected),
        "complete": not missing and not no_text and not uncollected,
        "completeness_scope": "known references and recorded discovery candidates only; not proof of exhaustive legal coverage",
        "residual_risk": "Amendments made by Acts with unrelated titles (e.g. Finance Acts) are detected only if "
                         "another collected Act refers to them; they cannot be ruled out automatically.",
    }
