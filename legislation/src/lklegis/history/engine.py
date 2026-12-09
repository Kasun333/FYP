"""Point-in-time engine: which text of a provision applied on a given date?

How it works (in plain terms)
  1. Start from the ORIGINAL text of the principal Act (each section, verbatim, re-flowed).
  2. Collect every amending instruction that targets it (from the amending Acts' own text).
  3. Give each instruction an effective date:
        a date stated in the instruction itself  >  the amending Act's commencement clause  >
        an Order still to be made (=> pending, never assumed)  >  default rule: date of the Speaker's
        certificate (flagged REQUIRES_VERIFICATION).
  4. To reconstruct date D, apply every eligible instruction in ENACTMENT order. This is the
     prototype's replay policy; conflicting amendment dependencies still require review.
     Optional `known_on` (second time axis) also drops Acts certified after that date, so
     retrospective amendments can be seen both "as later deemed" and "as known at the time".
  5. Every instruction must find its target in the reconstructed text (the quoted old words, or
     the labelled sub-provision). Failures are recorded and lower the confidence of that provision.

Nothing here is legally verified; results carry confidence levels and caveats.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache

from ..models import AffectedProvision
from ..parsers.structure import iter_sections, load_structure
from ..registry import load_instrument
from ..utils.config import DATA_DIR, REL_DIR, load_config
from ..utils.io import read_json
from . import textops as T

CONF_ORDER = ["HIGH", "MEDIUM", "LOW"]
TEMPORAL_RE = re.compile(r"(?:year|period) of assessment (?:commencing|ending) (?:on or )?(?:after|before|prior to)|"
                         r"(?:on or after|prior to|before) (?:the )?[A-Z][a-z]+ \d{1,2}, \d{4}", re.I)


def worse(a: str, b: str) -> str:
    return CONF_ORDER[max(CONF_ORDER.index(a), CONF_ORDER.index(b))]


@dataclass
class Event:
    event_id: str
    instrument_id: str
    instrument_citation: str
    enacted_on: date | None                 # certification date of the amending Act
    effective_from: date | None             # None => pending (commencement depends on an Order not collected)
    effective_basis: str
    default_rule: bool
    seq: int
    ap: AffectedProvision
    key: str                                # 's7', 'sch:Second Schedule', '*' (Act-wide)
    group: str                              # instrument + source section (Act-wide substitutions apply together)

    @property
    def order(self):
        return (self.enacted_on or date.max, self.instrument_id, self.seq)


@dataclass
class Applied:
    event_id: str
    instrument_id: str
    instruction_label: str | None
    operation: str
    effective_from: str | None
    effective_basis: str
    status: str
    detail: str = ""


@dataclass
class Chain:
    principal_id: str
    principal_citation: str
    enacted_on: date | None
    commenced_on: date | None
    commencement_basis: str
    base: dict[str, str]                    # key -> original text
    headings: dict[str, str]
    events: list[Event]
    repeal: dict | None
    transitional: list[dict]
    completeness: dict
    base_text_layer: str
    warnings: list[str] = field(default_factory=list)
    commencement_default_rule: bool = False
    provision_commencements: dict[str, tuple[date | None, str, bool, bool]] = field(default_factory=dict)
    snapshots: list[dict] = field(default_factory=list)
    require_snapshot: bool = False
    coverage_checked_on: date | None = None


def _cert(inst) -> date | None:
    return next((d.value for d in inst.dates if d.date_type == "CERTIFICATION" and d.value), None)


def _provision_label(ref: str) -> str:
    return re.sub(r"^(?:section|article|s)\s*\.?\s*(?=\d)", "", ref.strip(), flags=re.I)


def _commence(inst, provision_ref: str | None = None) -> tuple[date | None, str, bool, bool]:
    """(date, basis, is_default_rule, unresolved). Specific records override general ones.

    Only exact provision labels are resolved here; ranges and conditional clauses need review.
    An explicit but unresolved clause must never fall through to certification.
    """
    cert = _cert(inst)
    specific = [d for d in inst.dates if d.date_type in ("PROVISION_COMMENCEMENT", "COMMENCEMENT")
                and d.provision_ref and provision_ref
                and _provision_label(d.provision_ref) == _provision_label(provision_ref)]
    records = specific or [d for d in inst.dates if d.date_type == "COMMENCEMENT" and not d.provision_ref]
    resolved = []
    for d in records:
        if d.value:
            resolved.append((d.value, f"commencement clause: {d.raw_text!r}", False, False))
        elif d.depends_on and "speaker" in d.depends_on.lower() and cert:
            resolved.append((cert, f"comes into operation on certification: {d.raw_text!r}", False, False))
        else:
            resolved.append((None, f"unresolved commencement: {d.raw_text!r}; {d.depends_on or 'date not extracted'}", False, True))
    if resolved:
        if len({r[0] for r in resolved}) > 1:
            return None, "conflicting commencement records; requires review", False, True
        return resolved[0]
    if any(d.date_type == "PROVISION_COMMENCEMENT" or
           (d.date_type == "COMMENCEMENT" and d.provision_ref) for d in inst.dates):
        return None, "only provision-specific commencement recorded; no general date established", False, True
    if inst.classification is None or inst.classification.value not in ("PRINCIPAL_ACT", "AMENDMENT_ACT"):
        return None, "no commencement date established for this instrument type", False, True
    rule = load_config("history")["default_commencement"]
    return cert, rule["basis"], True, False


def _key_for(ap: AffectedProvision) -> str | None:
    if ap.scope == "ACT_WIDE":
        return "*"
    if ap.unit == "SCHEDULE" or (ap.section or "").endswith("Schedule"):
        return f"sch:{ap.section}"
    if ap.section and re.fullmatch(r"\d+[A-Z]*", ap.section):
        return f"s{ap.section}"
    if ap.operation == "INSERTION" and ap.new_wording:
        m = re.search(r"\b(\d+[A-Z]+)\.\s", ap.new_wording[:300])        # e.g. '... 48D. Notwithstanding ...'
        if m:
            return f"s{m.group(1)}"
    return None


def _relationship_commence(inst, relationship: dict, provision_ref: str | None = None):
    """Preserve explicit relationship dates/dependencies as well as instrument metadata."""
    if provision_ref and any(d.provision_ref and d.date_type in ("PROVISION_COMMENCEMENT", "COMMENCEMENT")
                             and _provision_label(d.provision_ref) == _provision_label(provision_ref) for d in inst.dates):
        return _commence(inst, provision_ref)
    if relationship.get("effective_date"):
        value = relationship["effective_date"]
        return (date.fromisoformat(value) if isinstance(value, str) else value,
                "effective date recorded on relationship (see relationship evidence)", False, False)
    if relationship.get("commencement_dependency"):
        return None, f"unresolved relationship commencement: {relationship['commencement_dependency']}", False, True
    return _commence(inst, provision_ref)


@lru_cache(maxsize=8)
def load_chain(principal_id: str) -> Chain:
    pinst = load_instrument(principal_id)
    pdoc = load_structure(principal_id)
    if pinst is None or pdoc is None:
        raise KeyError(f"{principal_id} not in dataset or not parsed")
    base, headings = {}, {}
    for s in iter_sections(pdoc.body):
        k = f"s{s.label}"
        if k in base:
            continue
        base[k] = T.reflow(s.text)
        headings[k] = (s.heading or "").replace("\n", " ")
    for s in pdoc.schedules:
        k = f"sch:{(s.label or '').title()} Schedule" if s.label else f"sch:{s.heading}"
        base.setdefault(k, T.reflow(s.text))
    rels = (read_json(REL_DIR / "legislation_relationships.json", {}) or {}).get("relationships", [])
    events, repeal, seq = [], None, 0
    for r in rels:
        if r["target_id"] != principal_id:
            continue
        src = load_instrument(r["source_id"])
        if r["relationship_type"] == "REPEALS" and src:
            d, basis, dflt, pending = _relationship_commence(src, r)
            repeal = {"by": r["source_id"], "citation": src.official_citation or src.title, "effective_from": d,
                      "basis": basis, "default_rule": dflt, "pending": pending, "evidence": r["evidence"],
                      "enacted_on": _cert(src)}
            continue
        if r["relationship_type"] != "AMENDS" or src is None:
            continue
        for ap_raw in r["affected_provisions"]:
            ap = AffectedProvision(**ap_raw)
            act_d, act_basis, act_dflt, act_pending = _relationship_commence(src, r, ap.source_section)
            seq += 1
            if ap.effective_date:
                d, basis, dflt = ap.effective_date, ap.effective_date_basis or "stated in the instruction", False
            elif act_pending:
                d, basis, dflt = None, act_basis, False
            else:
                d, basis, dflt = act_d, act_basis, act_dflt
            events.append(Event(f"{r['source_id']}#{ap.instruction_label or seq}", r["source_id"],
                                src.official_citation or src.title or r["source_id"], _cert(src), d, basis, dflt, seq,
                                ap, _key_for(ap) or "?", f"{r['source_id']}:{ap.source_section}"))
    events.sort(key=lambda e: e.order)
    p_d, p_basis, p_dflt, _ = _commence(pinst)
    from .transitional import completeness_report, transitional_for
    chain = Chain(principal_id, pinst.official_citation or pinst.title or principal_id, _cert(pinst), p_d, p_basis,
                  base, headings, events, repeal, [], {}, pdoc.body[0].extraction_method if pdoc.body else "?")
    chain.commencement_default_rule = p_dflt
    chain.provision_commencements = {k: _commence(pinst, k[1:]) for k in base if k.startswith("s") and not k.startswith("sch:")}
    chain.transitional = transitional_for(chain)
    chain.completeness = completeness_report(chain, rels)
    if principal_id == "LK-CONST-1978":
        manifest = read_json(DATA_DIR / "constitution/manifest.json", {})
        chain.require_snapshot = True
        chain.coverage_checked_on = date.fromisoformat(manifest["discovered_at"][:10]) if manifest.get("discovered_at") else None
        for entry in manifest.get("snapshots", []):
            doc = load_structure(entry["instrument_id"])
            if doc is None:
                continue
            from ..parsers.constitution_snapshot import replay_text
            texts = {f"s{s.label}": T.reflow(replay_text(s.text)) for s in iter_sections(doc.body)}
            texts.update({f"sch:{s.label.title()} Schedule": T.reflow(replay_text(s.text)) for s in doc.schedules if s.label})
            tombstones = [k for k, t in texts.items() if re.match(r"^\d+[A-Z]*\.\s*(?:Repealed|Renumbered as Article)\b", t)]
            for key in tombstones:
                texts.pop(key)
            snap = {**entry, "as_of": date.fromisoformat(entry["as_of"]), "texts": texts,
                    "pages": {f"s{s.label}": s.page_start for s in iter_sections(doc.body)},
                    "methods": {f"s{s.label}": s.extraction_method for s in iter_sections(doc.body)},
                    "headings": {f"s{s.label}": s.heading for s in iter_sections(doc.body)},
                    "parse_warnings": doc.parse_warnings, "tombstones": tombstones,
                    "normalization": "Editorial footnote numbers, square-bracket wrappers and asterisk markers removed for replay; source structure retains printed text.",
                    "temporal_cautions": [c for c in manifest.get("temporal_cautions", []) if c["snapshot_through_amendment"] == entry["through_amendment"]]}
            chain.snapshots.append(snap)
            chain.headings.update({k: v for k, v in snap["headings"].items() if v})
        chain.snapshots.sort(key=lambda s: s["as_of"])
        catalog = manifest.get("amendment_catalog", [])
        missing = [f"LK-CONST-1978-AMD-{r['number']}" for r in catalog
                   if r["status"] == "ENACTED" and not r.get("original_collected")]
        chain.completeness.update({"complete": not missing and chain.completeness["complete"],
                                   "missing_original_amendments": missing,
                                   "snapshot_dates": [str(s["as_of"]) for s in chain.snapshots],
                                   "coverage_checked_on": str(chain.coverage_checked_on) if chain.coverage_checked_on else None})
        # The base has a printed commencement date, but no Speaker's certification field.
        # Keep enactment unknown rather than fabricate certification from commencement.
    return chain


# ----------------------------------------------------------------------------- applying instructions
COMPOUND_OLD_RE = re.compile(r"[”\"]\s*,?\s*and\s+for\s+the\s+words?(?:\s+and\s+(?:figures?|letters?))?\s*[“\"]", re.I)
COMPOUND_NEW_RE = re.compile(r"[”\"]\s*,?\s*and\s+(?:of\s+the\s+words?(?:\s+and\s+(?:figures?|letters?))?\s*)?[“\"]", re.I)


def _compound_pairs(old: str, new: str | None) -> list[tuple[str, str]] | None:
    if not COMPOUND_OLD_RE.search(old or ""):
        return None
    olds = COMPOUND_OLD_RE.split(old)
    news = COMPOUND_NEW_RE.split(re.sub(r"[”\"]?\s*,?\s*respectively\s*$", "", new or "", flags=re.I))
    if len(olds) != len(news):
        return None
    return [(o.strip(" “”\""), n.strip(" “”\"")) for o, n in zip(olds, news)]


def _substitute(text: str, ow: str, new: str | None, span, located: bool, ap) -> tuple[str, str, str]:
    """Replace old words: exact (within sub-provision, then whole section), then punctuation-insensitive."""
    note = ""
    for fuzzy in (False, True):
        hits = T.find_all(text, ow, *span, fuzzy=fuzzy)
        if not hits and located:
            hits = T.find_all(text, ow, fuzzy=fuzzy)
            note = "old wording found outside the stated sub-provision" if hits else ""
        if hits:
            break
    else:
        return text, "FAILED_OLD_WORDING_NOT_FOUND", f"old wording not found: {ow[:80]!r}"
    everywhere = re.search(r"wherever", ap.instruction_text or "", re.I)
    targets = hits if everywhere else hits[:1]
    for s, e in sorted(targets, reverse=True):
        text = text[:s] + (new or "") + text[e:]
    if fuzzy:
        status = "APPLIED_FUZZY"
        note = (note + "; " if note else "") + "matched ignoring punctuation differences"
    else:
        status = "APPLIED_EXACT" if (len(hits) == 1 or everywhere) else "APPLIED_FIRST_OF_SEVERAL"
    return text, status, note


def _apply_one(text: str | None, ap: AffectedProvision, key: str) -> tuple[str | None, str, str]:
    """Apply one instruction to the current text of a section. Returns (text, status, detail)."""
    op = ap.operation
    if op in ("OTHER", "MODIFICATION"):
        if re.search(r"\bmarginal\s+note\b", (ap.instruction_text or "")[:300], re.I):
            return text, "SKIPPED_MARGINAL_NOTE", "changes the marginal note (heading) only, not the enacted text"
        return text, "NOT_APPLIED_UNRECOGNISED", "instruction not machine-readable"
    labels = [ap.subsection, ap.paragraph, ap.subparagraph]
    new = T.reflow(ap.new_wording or "") if ap.new_wording else None
    if op == "RENUMBERING" and text is not None:
        if re.match(r"^\d+[A-Z]*\s*\.\s*\(\s?\d+\s?\)", text):
            return text, "APPLIED_EXACT", "already numbered"
        t2, n = re.subn(r"^(\d+[A-Z]*\s*\.\s*)", lambda m: m.group(1) + (ap.new_wording or "(1)") + " ", text, count=1)
        return (t2, "APPLIED_EXACT", "section renumbered as subsection") if n else (text, "FAILED_LOCATION_NOT_FOUND", "section number not found")
    if op == "INSERTION" and ap.unit in ("SECTION", "ARTICLE") and (ap.context_text or "").startswith("inserted immediately after"):
        if text is not None:
            return text, "FAILED_TARGET_EXISTS", "a section with this number already exists"
        body = new or ""
        detail = ap.context_text
        m_no = re.search(r"(?<![\w.])" + re.escape(ap.section or "@@") + r"\s*\.\s", body, re.I) if ap.section else None
        if m_no and m_no.start() > 0:                 # words before the number are the inserted section's marginal note
            detail += f"; marginal note moved out of the text: {body[:m_no.start()].strip()[:80]!r}"
            body = body[m_no.start():]
        return body, "APPLIED_NEW_PROVISION", detail
    if text is None:
        return text, "FAILED_TARGET_ABSENT", "target section does not exist (yet) in the reconstructed text"

    span = T.find_span(text, labels) if any(labels) else (0, len(text))
    if span is None:
        span_note = f"sub-provision {labels} not found; searched whole section"
        span = (0, len(text))
        located = False
    else:
        span_note, located = "", True

    if op == "SUBSTITUTION" and getattr(ap, "original_wording", None):
        ow = ap.original_wording
        m_end = re.match(r"from “(.+)” to the end$", ow, re.S)
        if m_end:                                     # 'for the words from "X" to the end of that subsection'
            a = T.find_all(text, m_end.group(1), *span) or T.find_all(text, m_end.group(1), *span, fuzzy=True)
            if not a:
                return text, "FAILED_OLD_WORDING_NOT_FOUND", f"range start not found: {m_end.group(1)[:60]!r}"
            s = a[0][0]
            if located and any(labels):
                e, how = span[1], "to the end of the stated sub-provision"
            else:
                nl = text.find("\n", s)
                e, how = (nl if nl >= 0 else len(text)), "to the end of the logical line (sub-provision not located)"
            return text[:s] + (new or "") + text[e:], ("APPLIED_EXACT" if located and any(labels) else "APPLIED_BY_LOCATION"), \
                f"words replaced {how}"
        m_range = re.match(r"from “(.+)” to “(.+)”$", ow, re.S)
        if m_range:
            a = T.find_all(text, m_range.group(1), *span) or T.find_all(text, m_range.group(1))
            if not a:
                return text, "FAILED_OLD_WORDING_NOT_FOUND", f"range start not found: {m_range.group(1)[:60]!r}"
            b = [x for x in T.find_all(text, m_range.group(2)) if x[0] >= a[0][0]]
            if not b:
                return text, "FAILED_OLD_WORDING_NOT_FOUND", f"range end not found: {m_range.group(2)[:60]!r}"
            s, e = a[0][0], b[0][1]
            return text[:s] + (new or "") + text[e:], "APPLIED_EXACT", "word range replaced" + (f"; {span_note}" if span_note else "")
        pairs = _compound_pairs(ow, ap.new_wording)
        if pairs:                                      # 'for the words "A", and for the words "B", of ... "A'" and "B'" respectively'
            original = text
            statuses = []
            for o, n in pairs:
                current_span = T.find_span(text, labels) if any(labels) else (0, len(text))
                text, st, _ = _substitute(text, o, T.reflow(n), current_span or (0, len(text)), bool(current_span), ap)
                statuses.append(st)
                if st.startswith("FAILED"):
                    return original, st, "compound instruction rolled back: not all old wording matched"
            worst = "FAILED_OLD_WORDING_NOT_FOUND" if any(s.startswith("FAILED") for s in statuses) else \
                "APPLIED_FUZZY" if "APPLIED_FUZZY" in statuses else "APPLIED_EXACT"
            return text, worst, f"compound instruction: {len(pairs)} substitutions ({', '.join(statuses)})"
        return _substitute(text, ow, new, span, located, ap)
    if op in ("REPEAL", "DELETION") and not ap.original_wording and \
            re.search(r"(?:omission|deletion|repeal)\s+of\s+the\s+(?:first\s+|second\s+)?proviso", ap.instruction_text or "", re.I):
        s0, e0 = span
        m_p = re.search(r"(?m)^Provided\b", text[s0:e0])
        if not m_p:
            return text, "FAILED_LOCATION_NOT_FOUND", "proviso not found in the stated provision"
        ps = s0 + m_p.start()
        pe = text.find("\n", ps)
        pe = e0 if pe < 0 or pe > e0 else pe
        # proviso items "(i) ...", "(A) ..." that follow belong to the proviso
        while pe < e0:
            nxt = text.find("\n", pe + 1)
            line = text[pe + 1:(nxt if nxt >= 0 else len(text))]
            if re.match(r"\((?:[ivxl]+|[A-Z])\)", line):
                pe = nxt if nxt >= 0 else len(text)
            else:
                break
        return text[:ps] + text[pe:].lstrip("\n"), "APPLIED_BY_LOCATION", "proviso removed"
    if op == "DELETION" and ap.original_wording:
        hits = T.find_all(text, ap.original_wording, *span)
        if not hits:
            return text, "FAILED_OLD_WORDING_NOT_FOUND", f"words to delete not found: {ap.original_wording[:80]!r}"
        s, e = hits[0]
        return text[:s] + text[e:], "APPLIED_EXACT", span_note
    if op == "SUBSTITUTION":                                   # whole provision replaced
        if not new:
            return text, "FAILED_NO_NEW_WORDING", "replacement wording not extracted"
        if not any(labels):
            return (new or ""), "APPLIED_WHOLE_PROVISION", "whole section replaced"
        if not located:
            return text, "FAILED_LOCATION_NOT_FOUND", span_note
        s, e = span
        return text[:s] + (new or "") + ("\n" if not (new or "").endswith("\n") else "") + text[e:].lstrip("\n"), \
            "APPLIED_BY_LOCATION", f"sub-provision {[l for l in labels if l]} replaced"
    if op == "REPEAL":
        if not any(labels):
            return None, "APPLIED_REPEAL", "section repealed"
        if not located:
            return text, "FAILED_LOCATION_NOT_FOUND", span_note
        s, e = span
        return text[:s] + text[e:].lstrip("\n"), "APPLIED_BY_LOCATION", f"sub-provision {[l for l in labels if l]} repealed"
    if op in ("INSERTION", "ADDITION"):
        if not new:
            return text, "FAILED_NO_NEW_WORDING", "new wording not extracted"
        position = (re.search(r"(before|beginning|end|after)", (ap.instruction_text or "")[:200], re.I) or [None, "after"])[1].lower()
        if any(labels) and not located:
            return text, "FAILED_LOCATION_NOT_FOUND", span_note
        s, e = span
        if position in ("before", "beginning"):
            return text[:s] + new + "\n" + text[s:], "APPLIED_BY_LOCATION", f"inserted before {labels}"
        ins = e
        return text[:ins].rstrip("\n") + "\n" + new + "\n" + text[ins:].lstrip("\n"), "APPLIED_BY_LOCATION", \
            f"inserted after {[l for l in labels if l] or 'end of section'}"
    return text, "NOT_APPLIED_UNRECOGNISED", f"operation {op} not supported"


def _apply_act_wide(texts: dict[str, str | None], events: list[Event]) -> dict[str, int]:
    """Apply a group of Act-wide term substitutions SIMULTANEOUSLY, whole terms only (so that
    'Commissioner' does not change inside 'Commissioner-General')."""
    pairs = [(e.ap.original_wording, T.reflow(e.ap.new_wording or ""), e.event_id) for e in events if e.ap.original_wording]
    pairs.sort(key=lambda p: -len(p[0]))
    pats = [(re.compile(r"(?<![\w-])" + r"[\s-]+".join(map(re.escape, re.sub(r"[“”\"]", "", o).split())) + r"(?![\w-])"), n)
            for o, n, _ in pairs]
    counts = {}
    for k, t in list(texts.items()):
        if t is None:
            continue
        holders = {}
        for i, (rx, new) in enumerate(pats):
            def sub(m, i=i, new=new):
                holders[f"\x00{i}\x00"] = new
                counts[i] = counts.get(i, 0) + 1
                return f"\x00{i}\x00"
            t = rx.sub(sub, t)
        for h, new in holders.items():
            t = t.replace(h, new)
        texts[k] = t
    return {eid: counts.get(i, 0) for i, (_, _, eid) in enumerate(pairs)}


def select_snapshot(chain: Chain, as_of: date, known_on: date | None = None) -> dict | None:
    eligible = [s for s in chain.snapshots if s["as_of"] <= as_of and (known_on is None or s["as_of"] <= known_on)]
    return max(eligible, key=lambda s: s["as_of"], default=None)


def text_at(chain: Chain, key: str, as_of: date, known_on: date | None = None) -> dict:
    """Reconstruct one section as in force on `as_of` (optionally only with Acts certified by `known_on`)."""
    snapshot = select_snapshot(chain, as_of, known_on)
    baseline = {k: str(v) if isinstance(v, date) else v for k, v in snapshot.items()
                if k not in ("texts", "headings", "parse_warnings", "tombstones", "temporal_cautions", "pages", "methods")} if snapshot else None
    if baseline:
        baseline["provision_page"] = snapshot.get("pages", {}).get(key)
        baseline["extraction_method"] = snapshot.get("methods", {}).get(key)
    if chain.require_snapshot and snapshot is None:
        return {"exists": False, "text": None, "applied": [], "pending": [], "confidence": "LOW",
                "confidence_reasons": ["No eligible consolidated snapshot; earlier original amendment chain is incomplete."],
                "coverage_gap": True, "baseline": None, "snapshot_coverage_complete": False}
    base = snapshot["texts"] if snapshot else chain.base
    exists = key in base
    text = base.get(key)
    included = {f"LK-CONST-1978-AMD-{n}" for n in range(1, snapshot["through_amendment"] + 1)} if snapshot else set()
    events = [event for event in chain.events if event.instrument_id not in included]
    missing_after = (set(chain.completeness.get("missing_original_amendments", [])) |
                     set(chain.completeness.get("in_dataset_but_no_instructions_extracted", []))) - included
    snapshot_coverage_complete = bool(snapshot) and not missing_after
    applied: list[Applied] = []
    pending: list[Applied] = []
    confidence = "HIGH" if chain.base_text_layer == "pymupdf_text_layer" else "MEDIUM"
    reasons: list[str] = []
    temporal_cautions = [c for c in snapshot.get("temporal_cautions", []) if key in c["provisions"]] if snapshot else []
    if temporal_cautions:
        confidence = "LOW"
        reasons.extend(c["reason"] for c in temporal_cautions)
    provision_gap = False
    if snapshot and key not in base and key not in snapshot.get("tombstones", []):
        # Absence alone is not evidence of repeal. A later explicit insertion can establish non-existence.
        later_insert = any(e.key == key and e.ap.operation == "INSERTION" and e.effective_from and e.effective_from > as_of for e in events)
        provision_gap = not later_insert
        if provision_gap:
            reasons.append("Provision is missing from this snapshot extraction; absence is not treated as proof of repeal.")
            confidence = "LOW"
    if not chain.completeness.get("complete") and not snapshot_coverage_complete:
        confidence = "LOW"
        reasons.append("amendment chain incomplete - text may omit amendments")
    if snapshot:
        confidence = worse(confidence, "MEDIUM")
        reasons.append("Parliament-published consolidated snapshot; publisher describes the edition as unofficial; not legally verified")
        if snapshot["parse_warnings"]:
            reasons.append("snapshot parsing has review flags; see source structure")
            confidence = "LOW"
    if chain.coverage_checked_on and as_of > chain.coverage_checked_on:
        confidence = "LOW"
        reasons.append(f"amendment discovery was last checked on {chain.coverage_checked_on}; later changes are unknown")
    if snapshot and text and "\ufffd" in text:
        confidence = "LOW"
        reasons.append("PDF text contains undecoded glyphs; check the source PDF for the affected wording or punctuation")
    if chain.commencement_default_rule:
        confidence = worse(confidence, "MEDIUM")
        reasons.append("principal commencement uses the unverified default certification-date rule")
    if any(e.key == "?" and (e.effective_from is None or e.effective_from <= as_of)
           and (known_on is None or e.enacted_on is None or e.enacted_on <= known_on) for e in events):
        confidence = "LOW"
        reasons.append("amendment instruction has an unresolved target; this provision may be affected")
    if chain.repeal and (not chain.repeal["effective_from"] or (known_on and not chain.repeal.get("enacted_on"))) and (
            known_on is None or chain.repeal.get("enacted_on") is None or chain.repeal["enacted_on"] <= known_on):
        confidence = "LOW"
        reasons.append("repeal commencement or enactment unresolved")
    handled: set[str] = set()
    relevant = [e for e in events if e.key in (key, "*")]
    i = 0
    while i < len(relevant):
        e = relevant[i]
        if e.event_id in handled or (known_on and e.enacted_on and e.enacted_on > known_on):
            i += 1
            continue
        a = Applied(e.event_id, e.instrument_id, e.ap.instruction_label, e.ap.operation,
                    str(e.effective_from) if e.effective_from else None, e.effective_basis, "")
        if known_on and e.enacted_on is None:
            a.status = "PENDING_ENACTMENT_DATE"
            pending.append(a)
            confidence = "LOW"
            reasons.append(f"{e.event_id}: enactment date unknown; cannot establish known_on visibility")
            i += 1
            continue
        if e.effective_from is None:
            a.status = "PENDING_COMMENCEMENT"
            pending.append(a)
            confidence = "LOW"
            reasons.append(f"{e.event_id}: unresolved commencement")
            i += 1
            continue
        if e.effective_from > as_of or (known_on and e.enacted_on and e.enacted_on > known_on):
            i += 1
            continue
        if e.key == "*":
            group = [x for x in relevant[i:] if x.group == e.group and x.key == "*"
                     and x.effective_from is not None and x.effective_from <= as_of
                     and (known_on is None or (x.enacted_on is not None and x.enacted_on <= known_on))]
            handled.update(x.event_id for x in group)
            if text is not None:
                tmp = {key: text}
                counts = _apply_act_wide(tmp, group)
                text = tmp[key]
                for g in group:
                    applied.append(Applied(g.event_id, g.instrument_id, g.ap.instruction_label, "SUBSTITUTION (Act-wide)",
                                           str(g.effective_from), g.effective_basis,
                                           "APPLIED_ACT_WIDE" if counts.get(g.event_id) else "ACT_WIDE_NO_OCCURRENCE",
                                           f"{counts.get(g.event_id, 0)} occurrence(s) in this section"))
                    if counts.get(g.event_id):
                        confidence = worse(confidence, "MEDIUM")
                        reasons.append("Act-wide term substitution applied mechanically (whole-term matching)")
            i += 1
            continue
        new_text, status, detail = _apply_one(text, e.ap, key)
        if status == "APPLIED_NEW_PROVISION":
            exists = True
        a.status, a.detail = status, detail
        applied.append(a)
        text = new_text
        if status.startswith("FAILED") or status.startswith("NOT_APPLIED"):
            confidence = "LOW"
            reasons.append(f"{e.event_id}: {status}")
        elif status in ("APPLIED_FIRST_OF_SEVERAL", "APPLIED_BY_LOCATION", "APPLIED_FUZZY") or "outside" in detail or "not found" in detail:
            confidence = worse(confidence, "MEDIUM")
            reasons.append(f"{e.event_id}: {status} {detail}".strip())
        if e.default_rule:
            confidence = worse(confidence, "MEDIUM")
            reasons.append(f"{e.instrument_id}: effective date from default rule (no commencement clause found)")
        i += 1
    return {"exists": exists and text is not None, "text": text, "applied": applied, "pending": pending,
            "confidence": confidence, "confidence_reasons": sorted(set(reasons)), "baseline": baseline,
            "snapshot_coverage_complete": snapshot_coverage_complete, "provision_gap": provision_gap and text is None,
            "temporal_cautions": temporal_cautions}


def section_keys(chain: Chain) -> list[str]:
    keys = list(chain.base)
    for snapshot in chain.snapshots:
        keys.extend(k for k in snapshot["texts"] if k not in keys)
        keys.extend(k for k in snapshot.get("tombstones", []) if k not in keys)
    for e in chain.events:
        if e.key not in keys and e.key not in ("*", "?"):
            keys.append(e.key)
    return keys
