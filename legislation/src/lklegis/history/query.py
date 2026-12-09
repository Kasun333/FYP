"""Point-in-time queries and the precomputed version timeline.

    provision_at("LK-ACT-2006-10", "7", date(2015, 6, 15))
    case_lookup("LK-ACT-2006-10", "7", event_date=..., filing_date=..., decision_date=...)
"""
from __future__ import annotations

import csv
import re
from dataclasses import asdict
from datetime import date, timedelta

from ..utils.config import DATA_DIR, REL_DIR, load_config
from ..utils.io import read_json, utc_now, write_json
from . import textops as T
from .engine import TEMPORAL_RE, load_chain, section_keys, text_at

HISTORY_DIR = DATA_DIR / "history"
RELEVANT_DATE_NOTE = ("This tool compares reconstructed text at the supplied event, filing and decision dates. "
                      "It does not decide which date governs the case or interpret transitional/savings conditions.")


def _key(section: str) -> str:
    """'7' / 's7' -> 's7';  'Second Schedule' -> 'sch:Second Schedule'."""
    s = section.strip()
    if s.startswith("sch:"):
        return s
    if s.lower().endswith("schedule"):
        return f"sch:{s.title()}"
    s = re.sub(r"^(?:article|art\.?|section)\s+", "", s, flags=re.I)
    return f"s{s[1:] if s[:1] in ('s', 'a') else s}"


def _sub_text(text: str | None, sub: list[str] | None) -> tuple[str | None, str | None]:
    if not text or not sub:
        return text, None
    span = T.find_span(text, sub)
    if span is None:
        return None, f"sub-provision {sub} not found in the reconstructed text"
    return text[span[0]:span[1]].strip(), None


def provision_at(principal_id: str, section: str, as_of: date, known_on: date | None = None,
                 sub: list[str] | None = None) -> dict:
    chain = load_chain(principal_id)
    key = _key(section)
    out = {"principal": principal_id, "principal_citation": chain.principal_citation, "provision": key,
           "sub_provision": sub, "as_of": str(as_of), "known_on": str(known_on) if known_on else None,
           "heading_original": chain.headings.get(key), "status": None, "text": None, "confidence": None,
           "amendments_applied": [], "pending_amendments": [], "caveats": [], "transitional_provisions": [],
           "chain_completeness": {k: chain.completeness.get(k) for k in ("complete", "referenced_but_missing",
                                                                         "in_dataset_but_no_instructions_extracted",
                                                                         "uncollected_discovery_candidates",
                                                                         "missing_original_amendments", "snapshot_dates", "coverage_checked_on",
                                                                         "completeness_scope", "residual_risk")},
           "provenance_level": "MACHINE_INFERRED", "verification_status": "PENDING"}
    start, basis, default, _ = chain.provision_commencements.get(
        key, (chain.commenced_on, chain.commencement_basis, chain.commencement_default_rule, chain.commenced_on is None))
    out["commencement"] = {"date": str(start) if start else None, "basis": basis, "default_rule": default}
    if known_on and not chain.require_snapshot and (chain.enacted_on is None or known_on < chain.enacted_on):
        out["status"] = "NOT_YET_ENACTED" if chain.enacted_on else "ENACTMENT_UNKNOWN"
        out["caveats"].append(f"principal enactment cannot be established by known_on={known_on}; certification={chain.enacted_on}")
        return out
    if chain.enacted_on and as_of < chain.enacted_on and (start is None or as_of < start):
        out["status"] = "NOT_YET_ENACTED"
        out["caveats"].append(f"{chain.principal_citation} was certified on {chain.enacted_on}")
        return out
    if start is None:
        out["status"] = "COMMENCEMENT_UNKNOWN"
        out["confidence"] = "LOW"
        out["caveats"].append(basis)
        return out
    if start and as_of < start:
        out["status"] = "NOT_YET_IN_FORCE"
        out["caveats"].append(f"in force from {start} ({basis})")
        return out

    if key not in section_keys(chain):
        out["status"] = "PROVISION_NOT_FOUND"
        out["confidence"] = "LOW"
        out["caveats"].append("provision not found in the collected structure or amendment instructions")
        return out

    rep = chain.repeal
    if rep and rep["effective_from"] and as_of >= rep["effective_from"] and \
            (known_on is None or (rep["enacted_on"] and rep["enacted_on"] <= known_on)):
        out["status"] = "REPEALED"
        out["repeal"] = {k: (str(v) if isinstance(v, date) else v) for k, v in rep.items() if k != "evidence"}
        last = text_at(chain, key, rep["effective_from"] - timedelta(days=1), known_on)
        out["last_version_before_repeal"], note = _sub_text(last["text"], sub)
        out["caveats"].append(f"repealed by {rep['citation']} with effect from {rep['effective_from']} ({rep['basis']})")
        out["transitional_provisions"] = [t for t in chain.transitional if t["source_id"] == rep["by"]]
        if out["transitional_provisions"]:
            out["caveats"].append("the repealing Act contains savings/transitional provisions - the repealed text may "
                                  "still govern earlier events or pending matters (see transitional_provisions)")
        out["confidence"] = last["confidence"]
        out["confidence_reasons"] = last["confidence_reasons"]
        out["amendments_applied"] = [asdict(a) for a in last["applied"]]
        out["pending_amendments"] = [asdict(a) for a in last["pending"]]
        if note:
            out["caveats"].append(note)
            out["confidence"] = "LOW"
        if rep["default_rule"] and out["confidence"] == "HIGH":
            out["confidence"] = "MEDIUM"
        if not chain.completeness.get("complete"):
            out["caveats"].append("amendment chain incomplete - last text may omit amendments")
        return out

    deemed = text_at(chain, key, as_of, known_on)
    out["baseline"] = deemed.get("baseline")
    out["snapshot_coverage_complete"] = deemed.get("snapshot_coverage_complete", False)
    if deemed.get("coverage_gap"):
        out["status"] = "HISTORICAL_COVERAGE_GAP"
        out["confidence"] = "LOW"
        out["caveats"] += deemed["confidence_reasons"]
        out["available_snapshot_dates"] = [str(s["as_of"]) for s in chain.snapshots]
        return out
    if out["baseline"]:
        out["caveats"].append(f"Starts from consolidated snapshot {out['baseline']['instrument_id']} as amended up to "
                              f"{out['baseline']['as_of']}; included amendments are not applied a second time. "
                              "The edition may have been printed later than its amendment cutoff.")
    text, note = _sub_text(deemed["text"], sub)
    out["temporal_cautions"] = deemed.get("temporal_cautions", [])
    if out["temporal_cautions"]:
        out["status"] = "APPLICABILITY_REVIEW_REQUIRED"
        out["caveats"].append("Snapshot wording is returned for review, not as a confirmed applicable version: a provision-specific commencement condition remains unresolved.")
    elif deemed.get("provision_gap"):
        out["status"] = "PROVISION_EXTRACTION_GAP"
    elif not deemed["exists"]:
        out["status"] = "NOT_IN_FORCE_ON_THIS_DATE"
        out["caveats"].append("provision did not exist on this date (not yet inserted, or repealed by an amendment)")
    else:
        out["status"] = "IN_FORCE"
    if note:
        out["status"] = "SUB_PROVISION_NOT_FOUND"
        out["caveats"].append(note)
    out["text"] = text
    out["confidence"] = "LOW" if note else deemed["confidence"]
    out["confidence_reasons"] = deemed["confidence_reasons"]
    out["amendments_applied"] = [asdict(a) for a in deemed["applied"]]
    out["pending_amendments"] = [asdict(a) for a in deemed["pending"]]
    if deemed["pending"]:
        out["caveats"].append("some amendment commencement or enactment dates are unresolved; these amendments have not been "
                              "applied, so the returned text may be incomplete")
    if rep and (known_on is None or rep.get("enacted_on") is None or rep["enacted_on"] <= known_on) and (
            not rep["effective_from"] or (known_on and not rep.get("enacted_on"))):
        out["pending_repeal"] = {k: str(v) if isinstance(v, date) else v for k, v in rep.items() if k != "evidence"}
        out["confidence"] = "LOW"
        out["caveats"].append("a repeal is recorded but its commencement or enactment date is unresolved")

    # Retrospective amendments: compare with the law as it was known on that date
    retro = [a for a in deemed["applied"] if a.effective_from and _enacted(chain, a.instrument_id) and
             _enacted(chain, a.instrument_id) > as_of]
    if retro and known_on is None:
        contemporary = text_at(chain, key, as_of, known_on=as_of)
        ctext, _ = _sub_text(contemporary["text"], sub)
        if ctext != text:
            acts = sorted({a.instrument_id for a in retro})
            out["caveats"].append(f"RETROSPECTIVE: on {as_of} the amendment(s) by {acts} had not yet been enacted; they "
                                  "were later deemed to apply from an earlier date. 'text' shows the law as later deemed; "
                                  "'text_as_known_on_that_date' shows the text as it then stood.")
            out["text_as_known_on_that_date"] = ctext
    if text and TEMPORAL_RE.search(T.reflow(text)):
        out["caveats"].append("the provision's own wording contains date conditions (e.g. 'year of assessment commencing "
                              "on or after ...'); apply them to the facts - the engine does not interpret them")
    visible_sources = {chain.principal_id} | {e.instrument_id for e in chain.events
                      if (e.enacted_on and e.enacted_on <= (known_on or as_of))
                      or (known_on is None and e.effective_from and e.effective_from <= as_of)}
    if rep and rep.get("enacted_on") and rep["enacted_on"] <= (known_on or as_of):
        visible_sources.add(rep["by"])
    out["transitional_provisions"] = [t for t in chain.transitional if t["source_id"] in visible_sources]
    if out["transitional_provisions"]:
        out["caveats"].append("transitional/savings clauses are review candidates from related instruments; "
                              "their applicability to the case facts is not determined")
    if any(a["effective_basis"].startswith("no commencement clause") for a in out["amendments_applied"]):
        out["caveats"].append("at least one effective date comes from the default commencement rule (see effective_basis)")
    if not chain.completeness.get("complete") and not out["snapshot_coverage_complete"]:
        out["confidence"] = "LOW"
        out["caveats"].append("amendment chain incomplete - text may omit amendments")
    return out


def _enacted(chain, instrument_id: str):
    return next((e.enacted_on for e in chain.events if e.instrument_id == instrument_id), None)


def case_lookup(principal_id: str, section: str, *, event_date: date | None = None, filing_date: date | None = None,
                decision_date: date | None = None, sub: list[str] | None = None) -> dict:
    """Text of a provision for each date relevant to a court case (events, filing, decision)."""
    dates = {"event_date": event_date, "filing_date": filing_date, "decision_date": decision_date}
    if not any(dates.values()):
        raise ValueError("supply at least one event, filing or decision date")
    res = {"principal": principal_id, "provision": _key(section), "note": RELEVANT_DATE_NOTE, "by_date": {}}
    texts = {}
    for name, d in dates.items():
        if d:
            r = provision_at(principal_id, section, d, sub=sub)
            res["by_date"][name] = r
            texts[name] = (r["status"], r.get("text"))
    res["different_versions_across_dates"] = len(set(texts.values())) > 1
    if res["different_versions_across_dates"]:
        res["different_versions_across_dates"] = True
        res["note"] += " The supplied dates fall under DIFFERENT versions of this provision."
    chain = load_chain(principal_id)
    if chain.repeal and event_date and chain.repeal["effective_from"] and event_date < chain.repeal["effective_from"] and \
            any(d and d >= chain.repeal["effective_from"] for d in (filing_date, decision_date)):
        res["savings_alert"] = ("The events occurred before the repeal but the case was filed/decided after it: check the "
                                "repealing Act's savings provisions (included under transitional_provisions).")
    return res


# ----------------------------------------------------------------------------- precomputed dataset files
def build_history(principal_id: str | None = None) -> dict:
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    load_chain.cache_clear()
    summary = read_json(HISTORY_DIR / "history_summary.json", {}) if principal_id else {}
    all_trans = [t for t in read_json(REL_DIR / "transitional_provisions.json", {}).get("provisions", [])
                 if t.get("applies_to") != principal_id] if principal_id else []
    for cfg in load_config("chains")["chains"]:
        pid = cfg["principal"]
        if principal_id and pid != principal_id:
            continue
        chain = load_chain(pid)
        end = chain.repeal["effective_from"] if chain.repeal and chain.repeal["effective_from"] else date.max
        start = chain.commenced_on
        sections, statuses, act_wide = {}, {}, {}
        for key in section_keys(chain):
            if key == "?":
                continue
            section_start, section_basis, _, _ = chain.provision_commencements.get(
                key, (start, chain.commencement_basis, False, start is None))
            if section_start is None:
                sections[key] = {"heading_original": chain.headings.get(key), "versions": [{
                    "version_id": f"{pid}/{key}@unknown", "valid_from": None, "valid_to": None,
                    "status": "COMMENCEMENT_UNKNOWN", "text": None, "confidence": "LOW",
                    "confidence_reasons": [section_basis], "changed_by": [], "retrospective": False}]}
                continue
            bps = sorted({section_start} | {e.effective_from for e in chain.events if e.key in (key, "*") and e.effective_from
                                     and section_start <= e.effective_from < end}
                         | {s["as_of"] for s in chain.snapshots if section_start <= s["as_of"] < end})
            bps = [bp for bp in bps if bp < end]
            versions = []
            for i, bp in enumerate(bps):
                r = text_at(chain, key, bp)
                valid_to = (bps[i + 1] - timedelta(days=1)) if i + 1 < len(bps) else (end - timedelta(days=1) if end != date.max else None)
                applied_here = [a for a in r["applied"] if a.effective_from == str(bp)]
                versions.append({
                    "version_id": f"{pid}/{key}@{bp}", "valid_from": str(bp), "valid_to": str(valid_to) if valid_to else None,
                    "status": "HISTORICAL_COVERAGE_GAP" if r.get("coverage_gap") else "APPLICABILITY_REVIEW_REQUIRED" if r.get("temporal_cautions") else "PROVISION_EXTRACTION_GAP" if r.get("provision_gap") else "IN_FORCE" if r["exists"] else "NOT_IN_FORCE", "text": r["text"],
                    "baseline": r.get("baseline"),
                    "confidence": r["confidence"], "confidence_reasons": r["confidence_reasons"],
                    "changed_by": [asdict(a) for a in applied_here],
                    "amendments_applied": [asdict(a) for a in r["applied"]],
                    "pending_amendments": [asdict(a) for a in r["pending"]],
                    "retrospective": any(_enacted(chain, a.instrument_id) and _enacted(chain, a.instrument_id) > bp
                                         for a in applied_here),
                })
            if chain.repeal and chain.repeal["effective_from"]:
                versions.append({"version_id": f"{pid}/{key}@{end}", "valid_from": str(end), "valid_to": None,
                                 "status": "REPEALED", "text": None, "confidence": None,
                                 "changed_by": [{"instrument_id": chain.repeal["by"], "operation": "REPEAL (whole Act)",
                                                 "effective_basis": chain.repeal["basis"]}], "retrospective": False})
            sections[key] = {"heading_original": chain.headings.get(key), "versions": versions}
            final = text_at(chain, key, end - timedelta(days=1))
            for a in final["applied"]:
                if "ACT_WIDE" in a.status:                 # Act-wide: aggregate over all sections
                    n = int(re.match(r"(\d+)", a.detail).group(1)) if re.match(r"(\d+)", a.detail) else 0
                    agg = act_wide.setdefault(a.event_id, {"row": asdict(a), "n": 0, "sections": []})
                    agg["n"] += n
                    if n:
                        agg["sections"].append(key)
                    continue
                statuses[a.event_id] = asdict(a) | {"section_key": key}
            for a in final["pending"]:
                statuses[a.event_id] = asdict(a) | {"section_key": key}
        for eid, agg in act_wide.items():
            row = agg["row"] | {"section_key": "*", "status": "APPLIED_ACT_WIDE" if agg["n"] else "ACT_WIDE_NO_OCCURRENCE",
                                "detail": f"{agg['n']} occurrence(s) in {len(agg['sections'])} section(s): {agg['sections'][:12]}"}
            statuses[eid] = row
        unplaced = [e for e in chain.events if e.key == "?"]
        for e in unplaced:
            statuses[e.event_id] = {"event_id": e.event_id, "instrument_id": e.instrument_id,
                                    "instruction_label": e.ap.instruction_label, "operation": e.ap.operation,
                                    "effective_from": str(e.effective_from) if e.effective_from else None, "effective_basis": e.effective_basis,
                                    "status": "FAILED_TARGET_UNKNOWN", "detail": "target provision could not be identified",
                                    "section_key": None}
        if chain.snapshots:
            through = chain.snapshots[-1]["through_amendment"]
            incorporated = {f"LK-CONST-1978-AMD-{n}" for n in range(1, through + 1)}
            for e in chain.events:
                if e.instrument_id in incorporated:
                    statuses[e.event_id] = {"event_id": e.event_id, "instrument_id": e.instrument_id,
                        "instruction_label": e.ap.instruction_label, "operation": e.ap.operation, "section_key": e.key,
                        "effective_from": str(e.effective_from) if e.effective_from else None, "effective_basis": e.effective_basis,
                        "status": "INCORPORATED_IN_SNAPSHOT", "detail": "Included in the latest snapshot cutoff; not evidence of successful instruction replay."}
        rows = sorted(statuses.values(), key=lambda r: (r["instrument_id"], str(r["instruction_label"])))
        with open(HISTORY_DIR / f"{pid}.application_log.csv", "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=["event_id", "instrument_id", "instruction_label", "operation", "section_key",
                                               "effective_from", "effective_basis", "status", "detail"], extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        from collections import Counter
        st = Counter(r["status"] for r in rows)
        n_changed = sum(1 for s in sections.values() if len([v for v in s["versions"] if v["status"] != "REPEALED"]) > 1)
        n_text_changed = sum(len({v["text"] for v in s["versions"] if v["status"] != "REPEALED"
                                 and (not chain.require_snapshot or v["text"] is not None)}) > 1
                             for s in sections.values())
        conf = Counter(v["confidence"] for s in sections.values() for v in s["versions"] if v["confidence"])
        write_json(HISTORY_DIR / f"{pid}.versions.json", {
            "principal": pid, "principal_citation": chain.principal_citation, "generated_at": utc_now(),
            "in_force_from": str(start) if start else None, "in_force_basis": chain.commencement_basis,
            "repeal": {k: (str(v) if isinstance(v, date) else v) for k, v in (chain.repeal or {}).items()} or None,
            "completeness": chain.completeness, "note": "MACHINE_INFERRED reconstruction - not legally verified. Date intervals are inclusive; null valid_to means no known end. Each effective-date boundary retains its audit evidence, even if the text did not change.",
            "provenance_level": "MACHINE_INFERRED", "verification_status": "PENDING",
            "sections": sections})
        all_trans.extend(chain.transitional)
        verified = st.get("APPLIED_EXACT", 0) + st.get("APPLIED_WHOLE_PROVISION", 0) + st.get("APPLIED_REPEAL", 0) + \
            st.get("APPLIED_NEW_PROVISION", 0)
        total = len(rows)
        summary[pid] = {"instructions": total, "status_counts": dict(st),
                        "applied_with_text_verification": verified,
                        "applied_by_location_only": st.get("APPLIED_BY_LOCATION", 0) + st.get("APPLIED_FIRST_OF_SEVERAL", 0),
                        "applied_fuzzy_match": st.get("APPLIED_FUZZY", 0),
                        "act_wide": st.get("APPLIED_ACT_WIDE", 0) + st.get("ACT_WIDE_NO_OCCURRENCE", 0),
                        "failed_or_unrecognised": sum(v for k, v in st.items() if k.startswith(("FAILED", "NOT_APPLIED"))),
                        "sections": len(sections), "sections_with_more_than_one_version": n_changed,
                        "sections_with_text_changes": n_text_changed,
                        "version_confidence": dict(conf), "chain_complete": chain.completeness["complete"],
                        "repeal": str(chain.repeal["effective_from"]) if chain.repeal and chain.repeal["effective_from"] else None,
                        "transitional_provisions": len(chain.transitional)}
    write_json(REL_DIR / "transitional_provisions.json", {"generated_at": utc_now(), "provenance_level": "MACHINE_EXTRACTED",
                                                          "note": "Verbatim; not interpreted.", "provisions": all_trans})
    write_json(HISTORY_DIR / "history_summary.json", summary)
    return summary
