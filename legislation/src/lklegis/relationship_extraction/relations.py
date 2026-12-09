"""Relationship extraction: AMENDS (with affected provisions), REPEALS, MADE_UNDER.

All relationships are MACHINE_INFERRED with verification_status PENDING. Target identifiers are
derived only from citations printed in the source text; when a citation has no number/year the
target id stays None and the raw citation is kept. Effective dates come only from commencement
provisions - never from the certification date.
"""
from __future__ import annotations

import logging
import re

from ..ids import constitution_id, gazette_instrument_id, parse_citation, stable_hash
from ..models import AffectedProvision, Evidence, Instrument, Provision, Relationship, StructuredDocument
from ..parsers.layout import joined_for_matching
from ..parsers.structure import iter_sections, load_structure
from ..registry import iter_instruments, load_instrument
from ..utils.config import REL_DIR
from ..utils.dates import parse_date
from ..utils.io import utc_now, write_json
from . import instructions as instr

log = logging.getLogger(__name__)
EXTRACTOR = "rules-v0.1"

Q = r"[“\"‘']{1,2}"            # opening quote (OCR may give '' or ‘‘)
QC = r"[”\"’']{1,2}"           # closing quote
CITE = r"(?:[A-Z][\w'’(),&\-]*\s+){0,12}?(?:Act|Ordinance|Law)\s*[,.]?\s*(?:\(\s*Chapter\s*\d+\s*\)\s*,?\s*)?No\.?\s*\d{1,3}\s*,?\s*of\s*\d{4}"

PRINCIPAL_RE = re.compile(r"(?P<cite>" + CITE + r")\s*,?\s*(?:\([^()]{0,80}\)\s*)?\(\s*(?:hereinafter|in\s+this\s+Act)\s+referred\s+to\s+as\s+the\s*"
                          + Q + r"?\s*principal\s+enactment", re.I)
CONSTITUTION_REF_RE = re.compile(r"Constitution\s+of\s+the\s+Democratic\s+Socialist\s+Republic\s+of\s+Sri\s+Lanka\s*\(\s*"
                                 r"(?:hereinafter|in\s+this\s+Act)\s+referred\s+to\s+as\s+the\s*" + Q + r"?\s*Constitution", re.I)
LAST_AMENDED_RE = re.compile(r"as\s+last\s+amended\s+by\s+(?P<cite>(?:the\s+)?(?:[A-Z][\w'’()\-]*\s+){0,8}?Act\s*,?\s*No\.?\s*\d{1,3}\s*,?\s*of\s*\d{4})", re.I)

UNIT = r"(?P<unit>Sections?|Articles?|Chapter|Part|regulation|rule)"
TARGET = r"(?P<tgt>principal\s+enactment|Constitution|" + CITE + r"|(?:[A-Z][\w'’()\-]*\s+){1,8}(?:Act|Ordinance|Law))"
HEAD_AMEND_RE = re.compile(r"^\s*(?:\d+[A-Z]*\s*\.\s*)?" + UNIT + r"\s+(?P<num>\d+[A-Z]*|[IVXLC]+[A-Z]?)(?:\s*(?:and|,)\s*(?P<num2>\d+[A-Z]*))?"
                           r"\s+of\s+the\s+" + TARGET + r"(?P<rest>.*)$", re.S)
HEAD_INSERT_RE = re.compile(r"^\s*(?:\d+[A-Z]*\s*\.\s*)?The\s+following\s+new\s+(?P<what>sections?|Articles?|Chapters?|Parts?|Schedules?)\s+"
                            r"(?:is|are)\s+(?:hereby\s+)?inserted\s+immediately\s+(?:after|before)\s+(?P<unit>section|Article|Chapter|Part)\s+"
                            r"(?P<after>\d+[A-Z]*|[IVXLC]+[A-Z]?)\s+of\s+the\s+" + TARGET + r"(?P<rest>.*)$", re.S | re.I)
HEAD_SCHEDULE_RE = re.compile(r"^\s*(?:\d+[A-Z]*\s*\.\s*)?The\s+(?P<ord>\w+)\s+Schedule\s*to\s+the\s+" + TARGET + r"(?P<rest>.*)$", re.S | re.I)

WORDS = r"words?(?:\s+and\s+(?:figures?|letters?))?"
NEW = r"of\s+(?:the\s+)?(?:following\s+(?:new\s+)?)?(?:" + WORDS + r")?\s*(?:following)?\s*[,:;]?[-—–]*\s*" + Q + r"(?P<new>.+?)" + QC
OPS = [
    # for all the words from "X" to "Y", of the words "Z"
    ("SUBSTITUTION", re.compile(r"(?:by\s+the\s+substitution\s*,?\s*(?:in\s+(?P<loc>.+?)\s*,?\s*)?)?for\s+(?:all\s+)?the\s+" + WORDS +
                                r"\s+(?:commencing\s+)?from\s*" + Q + r"(?P<from>.+?)" + QC + r"\s*to\s+the\s+" + WORDS + r"\s*" + Q +
                                r"(?P<to>.+?)" + QC + r"\s*,?\s*" + NEW, re.S | re.I)),
    # (by the substitution[, in X,]) for the words "X"[ wherever it occurs], of the words "Y"
    ("SUBSTITUTION", re.compile(r"(?:by\s+the\s+substitution\s*,?\s*(?:in\s+(?P<loc>.+?)\s*,?\s*)?)?for\s+(?:all\s+)?the\s+" + WORDS +
                                r"(?:\s+commencing\s+from)?\s*" + Q + r"(?P<old>.+?)" + QC + r"\s*,?\s*(?:wherever\s+(?:it|they|that\s+word|those\s+words)\s+occurs?\s+in\s+that\s+[\w-]+\s*,?\s*)?"
                                + NEW, re.S | re.I)),
    ("SUBSTITUTION", re.compile(r"by\s+the\s+repeal\s+of\s+(?P<loc>.+?)\s*(?:thereof|of\s+that\s+\w+)?\s*,?\s*and\s+the\s+substitution\s+therefor", re.S | re.I)),
    ("INSERTION", re.compile(r"by\s+the\s+insertion\s*,?\s*(?:immediately\s+)?(?:after|before|at\s+the\s+(?:beginning|end)\s+of)\s+(?P<loc>.+?)\s*,?\s*of\s+(?:the\s+)?following", re.S | re.I)),
    ("ADDITION", re.compile(r"by\s+the\s+addition\s*,?\s*(?:at\s+the\s+end\s+(?:of\s+)?(?P<loc2>.+?)|immediately\s+after\s+(?P<loc>.+?))\s*,?\s*of\s+(?:the\s+)?following", re.S | re.I)),
    ("DELETION", re.compile(r"by\s+the\s+(?:omission|deletion)\s+of\s+(?:the\s+" + WORDS + r"\s*" + Q + r"(?P<old>.+?)" + QC + r"|(?P<loc>[^;:]+))", re.S | re.I)),
    ("REPEAL", re.compile(r"by\s+the\s+repeal\s+of\s+(?P<loc>[^;:]+)", re.S | re.I)),
]

WHOLE_REPEAL_RE = re.compile(r"(?P<cite>(?:the\s+|THE\s+)?(?:[A-Z][\w'’()&\-]*\s+){0,10}?(?:Act|Ordinance|Law)\s*,?\s*(?:\(Chapter\s*\d+\)\s*,?\s*)?"
                             r"No\.?\s*\d{1,3}\s*,?\s*of\s*\d{4})(?P<mid>\s*,?\s*(?:intituled\s*" + Q + r".{0,200}?" + QC + r"\s*,?\s*)?)"
                             r"(?:is|are)\s+hereby\s+repealed(?P<after>[^.]{0,200})", re.S)


def _norm(text: str) -> str:
    return joined_for_matching(text.split("\n"))


def _loc(text: str | None) -> dict:
    """Location words -> section/subsection/paragraph/subparagraph labels (as printed)."""
    t = text or ""
    out = {}
    m = re.search(r"sub-?\s?paragraph\s*\(\s*(\w+)\s*\)", t, re.I)
    if m:
        out["subparagraph"] = m.group(1)
    m = re.search(r"(?<![-\w])paragraph\s*\(\s*(\w+)\s*\)", t, re.I)
    if m:
        out["paragraph"] = m.group(1)
    m = re.search(r"(?:sub-?\s?section|sub[\s-]?rule|sub-?regulation|paragraph\s+(?=\(\d))\s*\(\s*(\w+)\s*\)", t, re.I)
    if m:
        out["subsection"] = m.group(1)
    m = re.search(r"\b(?:section|Article|Rule|regulation)\s+(\d+[A-Z]*)", t, re.I)
    if m:
        out["section"] = m.group(1)
    return out


def _quoted_block(text: str) -> str | None:
    a = re.search(r"[“\"]|''|‘‘", text)
    if not a:
        return None
    ends = [m.end() for m in re.finditer(r"[”\"]|''|’’", text) if m.start() > a.start()]
    return text[a.start():ends[-1]].strip() if ends else None


def _resolve_target(tgt: str, principal: dict | None, const_alias: bool) -> tuple[str | None, str]:
    t = re.sub(r"\s+", " ", tgt).strip()
    if re.fullmatch(r"principal enactment", t, re.I) and principal:
        return principal["id"], principal["raw"]
    if re.fullmatch(r"Constitution", t, re.I):
        return constitution_id(1978), "Constitution of the Democratic Socialist Republic of Sri Lanka"
    cit = parse_citation(t)
    if cit:
        return cit["id"], cit["raw"]
    return None, t


def _effective(inst: Instrument) -> tuple:
    for d in inst.dates:
        if d.date_type == "COMMENCEMENT":
            return d.value, d.depends_on, d.raw_text
    return None, None, None


def _rel(rtype: str, source: str, target_id: str | None, citation: str, ev: Evidence, extractor: str,
         affected=None, notes=None, eff=None, dep=None) -> Relationship:
    rid = "R-" + stable_hash(rtype, source, target_id or citation, extractor)
    return Relationship(relationship_id=rid, relationship_type=rtype, source_id=source, target_id=target_id,
                        target_citation=citation, target_in_dataset=bool(target_id and load_instrument(target_id)),
                        affected_provisions=affected or [], effective_date=eff, commencement_dependency=dep,
                        evidence=ev, extractor=extractor, notes=notes or [])


def _ap(parsed: dict, text: str, label: str | None, context: str | None, unit: str | None, src_sec: str | None,
        page: int | None) -> AffectedProvision:
    if parsed.get("operation") == "INSERTION" and re.search(r"following\s+new\s+Article", _norm(text), re.I):
        # 'after Article 14 ... new Article 14A' targets the inserted Article, not its anchor.
        inserted = re.search(r"\b(\d+[A-Z]+)\.\s*\(1\)", parsed.get("new_wording") or "")
        if inserted:
            parsed = {**parsed, "section": inserted[1], "subsection": None, "paragraph": None, "subparagraph": None}
            unit = "ARTICLE"
    keys = ("section", "subsection", "paragraph", "subparagraph", "operation", "original_wording", "new_wording",
            "scope", "effective_date", "effective_date_basis")
    return AffectedProvision(instruction_text=text.strip(), instruction_label=label, context_text=context or None,
                             unit=unit, source_section=src_sec, source_page=page,
                             **{k: parsed.get(k) for k in keys} | {"scope": parsed.get("scope") or "PROVISION",
                                                                  "operation": parsed.get("operation") or "OTHER"})


def parse_instruction(text: str, context: dict, source_section: str | None, page: int | None) -> AffectedProvision:
    """Backward-compatible single-instruction parser (used by tests and gazette instruments)."""
    p = instr.parse_instruction(text, "", context)
    return _ap(p, text, None, None, None, source_section, page)


HEAD_ACT_RE = re.compile(r"^\s*(?:\d+[A-Z]*\s*\.\s*)?The\s+" + TARGET + r"(?P<rest>.*)$", re.S)
UNIT_NAMES = {"section": "SECTION", "sections": "SECTION", "article": "ARTICLE", "articles": "ARTICLE",
              "chapter": "CHAPTER", "part": "PART", "regulation": "REGULATION", "rule": "RULE"}


def amending_instructions(sec: Provision, principal: dict | None, const_alias: bool) -> tuple[str | None, str | None, list[AffectedProvision], list]:
    """All instructions in one section of an amending Act -> (target id, citation, instructions, chain refs)."""
    flat = _norm(sec.text)
    if re.search(r"may\s+be\s+cited\s+as", flat, re.I) and len(flat) < 600:
        return None, None, [], []
    head_m = (HEAD_INSERT_RE.match(flat) or HEAD_AMEND_RE.match(flat) or HEAD_SCHEDULE_RE.match(flat))
    act_level = False
    if not head_m:
        m = HEAD_ACT_RE.match(flat)
        if m and re.search(r"is\s+hereby\s+(?:further\s+)?amended", m.group("rest")[:400], re.I):
            head_m, act_level = m, True
    if not head_m:
        return None, None, [], []
    gd = head_m.groupdict()
    tid, tcite = _resolve_target(gd["tgt"], principal, const_alias)
    rest = gd.get("rest") or ""
    rest_head = re.split(r":|as\s+follows", rest, maxsplit=1)[0]
    out: list[AffectedProvision] = []
    page = sec.page_start
    unit = UNIT_NAMES.get((gd.get("unit") or "").lower())

    if head_m.re is HEAD_INSERT_RE:
        as_m = re.search(r"(?:shall\s+)?have\s+effect\s+as\s+((?:(?:sections?|Articles?)\s+)?\d+[A-Z]*(?:\s*(?:,|and)\s*(?:(?:section|Article)\s+)?\d+[A-Z]*)*)",
                         rest, re.I)
        numbers = re.findall(r"\d+[A-Z]+|\d+", as_m.group(1)) if as_m else []
        m_follow = re.search(r"following", sec.text)
        new_all = instr.quoted_after(sec.text, m_follow.end() if m_follow else 0) or ""
        if gd["what"].lower().startswith(("chapter", "part")):
            # a new Chapter/Part: record each section it contains as a new section
            numbers = list(dict.fromkeys(re.findall(r"(?<![\w.])(\d+[A-Z]+)\s*\.\s+(?=[A-Z(“\"])", new_all)))
            gd = dict(gd, unit="section")
        if not numbers:
            m_num = re.search(r"\b(\d+[A-Z]+)\s*\.\s", new_all[:400])
            numbers = [m_num.group(1).upper()] if m_num else [None]
        # several new sections in one quoted block: split at each declared number ("59A.", "59B.")
        cuts, pos = [], 0
        for n in numbers:
            m_n = re.search(r"(?<![\w.])" + re.escape(n or "") + r"\s*\.\s", new_all[pos:], re.I) if n else None
            cuts.append(pos + m_n.start() if m_n else None)
            if m_n:
                pos += m_n.end()
        for i, n in enumerate(numbers):
            if len(numbers) == 1 or cuts[i] is None:
                piece = new_all if len(numbers) == 1 else None
            else:
                start = cuts[i] if i else 0              # keep any marginal-note words before the first number
                nxt = next((c for c in cuts[i + 1:] if c is not None), None)
                end = nxt if nxt is not None else len(new_all)
                if nxt is not None:                      # marginal note of the next section precedes its number
                    back = new_all.rfind("\n", start, end)
                    end = back if back > start else end
                piece = new_all[start:end].strip()
            out.append(AffectedProvision(section=n, operation="INSERTION",
                                         unit=UNIT_NAMES.get(gd["unit"].lower()), instruction_label=f"{sec.label}[{n}]" if len(numbers) > 1 else sec.label,
                                         context_text=f"inserted immediately after {gd['unit']} {gd['after']}",
                                         new_wording=piece, instruction_text=sec.text, source_section=sec.label, source_page=page))
    elif head_m.re is HEAD_SCHEDULE_RE:
        head, items = instr.split_items(sec.text)
        if items:
            for lf in instr.leaves(items):
                p = instr.parse_instruction(lf.full_text(), instr.context_of(lf), {})
                p["section"] = f"{gd['ord'].title()} Schedule"
                out.append(_ap(p, lf.full_text(), f"{sec.label}{instr.item_path(lf)}", instr.context_of(lf), "SCHEDULE", sec.label, page))
        else:
            op = "SUBSTITUTION" if re.search(r"repealed\s+and\s+the\s+following", rest, re.I) else \
                 "REPEAL" if re.search(r"is\s+hereby\s+repealed", rest_head, re.I) else None
            p = instr.parse_instruction(sec.text, "", {}) if op is None else {"operation": op}
            if op == "SUBSTITUTION":
                p["new_wording"] = instr.quoted_after(sec.text, (re.search(r"following", sec.text) or re.search("", "")).end())
            p["section"] = f"{gd['ord'].title()} Schedule"
            out.append(_ap(p, sec.text, sec.label, None, "SCHEDULE", sec.label, page))
    else:
        base = {} if act_level else {"section": gd["num"], **{k: v for k, v in instr.loc(rest_head).items() if k != "section"}}
        if not act_level and re.search(r"(?:is|are)\s+hereby\s+repealed\s+and\s+the\s+following", rest_head, re.I):
            m_follow = re.search(r"following", sec.text)
            out.append(AffectedProvision(operation="SUBSTITUTION", unit=unit, section=gd["num"], instruction_label=sec.label,
                                         new_wording=instr.quoted_after(sec.text, m_follow.end() if m_follow else 0),
                                         instruction_text=sec.text, source_section=sec.label, source_page=page))
        elif not act_level and re.search(r"(?:is|are)\s+hereby\s+repealed", rest_head, re.I) and not re.search(r"amended", rest_head, re.I):
            out.append(AffectedProvision(operation="REPEAL", unit=unit, section=gd["num"], instruction_label=sec.label,
                                         instruction_text=sec.text, source_section=sec.label, source_page=page))
        else:
            head, items = instr.split_items(sec.text)
            if items:
                for lf in instr.leaves(items):
                    ctx = "\n".join(x for x in (rest_head, instr.context_of(lf)) if x)
                    p = instr.parse_instruction(lf.full_text(), instr.context_of(lf), base)
                    out.append(_ap(p, lf.full_text(), f"{sec.label}{instr.item_path(lf)}", ctx, unit, sec.label, page))
            else:
                p = instr.parse_instruction(sec.text, "", base)
                out.append(_ap(p, sec.text, sec.label, rest_head, unit, sec.label, page))
    refs = []
    for cm in LAST_AMENDED_RE.finditer(rest_head):
        c = parse_citation(cm.group("cite"))
        if c and tid:
            refs.append((c, gd.get("num"), cm.group(0), page))
    return tid, tcite, out, refs


def amendments_from(inst: Instrument, doc: StructuredDocument) -> list[Relationship]:
    secs = list(iter_sections(doc.body))
    full = _norm("\n".join(s.text for s in secs))
    m = PRINCIPAL_RE.search(full)
    principal = parse_citation(m.group("cite")) if m else None
    const_alias = bool(CONSTITUTION_REF_RE.search(full))
    eff, dep, eff_raw = _effective(inst)
    fid = doc.source_file.file_id
    groups: dict[str, dict] = {}
    chain: dict[str, dict] = {}
    for sec in secs:
        tid, tcite, aps, refs = amending_instructions(sec, principal, const_alias)
        if not aps:
            continue
        g = groups.setdefault(tid or tcite, {"tid": tid, "cite": tcite, "affected": [], "page": sec.page_start, "sec": sec.label})
        g["affected"].extend(aps)
        for c, num, ev, page in refs:
            ch = chain.setdefault(c["id"], {"cite": c["raw"], "sections": set(), "target": tid, "evidence": ev, "page": page})
            if num:
                ch["sections"].add(num)

    rels = []
    for key, g in groups.items():
        notes = []
        if g["tid"] is None:
            notes.append("target cited without number/year - cannot be resolved automatically")
        if eff_raw and re.search(r"\b(unless|except|save)\b", eff_raw, re.I):
            notes.append(f"commencement clause has exceptions - individual provisions may take effect on other dates: "
                         f"{eff_raw!r}")
        rels.append(_rel("AMENDS", inst.legislation_id, g["tid"], g["cite"],
                         Evidence(file_id=fid, page=g["page"], text=f"section {g['sec']}"), EXTRACTOR,
                         affected=g["affected"], notes=notes, eff=eff, dep=dep))
    for cid, ch in chain.items():
        if load_instrument(cid):
            continue          # the amending Act itself is in the dataset: its own text is the evidence
        rels.append(_rel("AMENDS", cid, ch["target"], ch["cite"], Evidence(file_id=fid, page=ch["page"], text=ch["evidence"]),
                         "as-last-amended-reference",
                         affected=[AffectedProvision(section=s, operation="MODIFICATION",
                                                     instruction_text=f"stated in {inst.legislation_id}: {ch['evidence']}")
                                   for s in sorted(ch["sections"])],
                         notes=[f"inferred from a statement in {inst.legislation_id}; the amending Act itself is not in "
                                "the dataset - affected provisions/dates unknown"]))
    return rels


def repeals_from(inst: Instrument, doc: StructuredDocument) -> list[Relationship]:
    rels = []
    for sec in iter_sections(doc.body):
        flat = _norm(sec.text)
        for m in WHOLE_REPEAL_RE.finditer(flat):
            before = flat[max(0, m.start() - 40):m.start()]
            if re.search(r"(section|Article|regulation)\s+\w+\s+of\s*$", before, re.I):
                continue                                   # provision repeal - handled as an amendment
            cit = parse_citation(m.group("cite"))
            if not cit:
                continue
            notes = []
            if re.search(r"save\s+and\s+except|without\s+prejudice", m.group("after"), re.I):
                notes.append(f"savings clause: {m.group('after').strip()[:200]}")
            eff, dep, _ = _effective(inst)
            rels.append(_rel("REPEALS", inst.legislation_id, cit["id"], cit["raw"],
                             Evidence(file_id=doc.source_file.file_id, page=sec.page_start, text=m.group(0)[:300]),
                             EXTRACTOR, notes=notes, eff=eff, dep=dep))
    return rels


def subsidiary_from(inst: Instrument, doc: StructuredDocument | None) -> list[Relationship]:
    rels = []
    fid = inst.language_versions[0].files[0].file_id
    if inst.parent_instrument_id and inst.long_title:
        enabling = re.findall(r"(?:section|regulation|rule)\s+\d+[A-Z]*(?:\s*\(\d+\))?", inst.long_title, re.I)
        cit = parse_citation(inst.long_title)
        rels.append(_rel("MADE_UNDER", inst.legislation_id, inst.parent_instrument_id, cit["raw"] if cit else inst.long_title,
                         Evidence(file_id=fid, page=1, text=inst.long_title[:400]), EXTRACTOR,
                         notes=[f"enabling provisions: {', '.join(enabling)}"] if enabling else []))
    ag = inst.metadata_checks.get("amends_gazette")
    if ag:
        itype = {"regulations": "REGULATION", "rules": "RULE", "order": "ORDER"}.get((ag.get("instrument_word") or "").lower(),
                                                                                   inst.classification.value)
        tid = gazette_instrument_id(itype, ag["year"], ag["gazette_no"]) if ag.get("year") else None
        affected = []
        if doc:
            ctx = instr.loc(ag["evidence"])
            for sec in (list(iter_sections(doc.body)) or doc.body):
                head, items = instr.split_items(sec.text)
                units = [(lf.full_text(), instr.context_of(lf), f"{sec.label or ''}{instr.item_path(lf)}") for lf in instr.leaves(items)]                     or [(sec.text, "", sec.label)]
                for text, c, label in units:
                    p = instr.parse_instruction(text, c, ctx)
                    affected.append(_ap(p, text, label, c, inst.classification.value if inst.classification else None,
                                        sec.label, sec.page_start))
        rels.append(_rel("AMENDS", inst.legislation_id, tid, f"{ag.get('instrument_word')} published in Gazette Extraordinary "
                         f"No. {ag['gazette_no']}" + (f" of {ag['date_text']}" if ag.get("date_text") else ""),
                         Evidence(file_id=fid, page=1, text=ag["evidence"]), EXTRACTOR, affected=affected,
                         notes=[] if tid else ["year of the amended gazette not stated - target id unresolved"]))
    return rels


def _check_targets(rels: list[Relationship]) -> None:
    """Automatic check: do the affected section numbers exist in the parsed target?"""
    for r in rels:
        if not r.target_id:
            continue
        tdoc = load_structure(r.target_id)
        if tdoc is None:
            continue
        labels = {s.label for s in iter_sections(tdoc.body)}
        for ap in r.affected_provisions:
            if ap.section and re.fullmatch(r"\d+[A-Z]*", ap.section):
                ap.target_provision_found = ap.section in labels


def extract_all_relationships() -> dict:
    rels: list[Relationship] = []
    for inst in iter_instruments():
        doc = load_structure(inst.legislation_id)
        snapshot = inst.metadata_checks.get("constitution_snapshot")
        if snapshot:
            rels.append(_rel("CONSOLIDATES", inst.legislation_id, "LK-CONST-1978", "Constitution of Sri Lanka",
                Evidence(file_id=inst.language_versions[0].files[0].file_id, text=snapshot["date_evidence"]),
                "printed_consolidation_cutoff", notes=["Parliament-published unofficial edition; a dated snapshot, not an amending enactment."]))
            continue
        itype = inst.classification.value if inst.classification else None
        if doc and itype == "AMENDMENT_ACT":
            rels += amendments_from(inst, doc)
        if doc:
            rels += repeals_from(inst, doc)
        if itype in ("REGULATION", "RULE", "ORDER"):
            rels += subsidiary_from(inst, doc)
    _check_targets(rels)
    uniq = {r.relationship_id: r for r in rels}
    allr = sorted(uniq.values(), key=lambda r: (r.source_id, r.relationship_type, r.target_id or ""))
    dump = lambda rs: [r.model_dump(mode="json") for r in rs]
    meta = {"generated_at": utc_now(), "extractor": EXTRACTOR, "provenance_level": "MACHINE_INFERRED",
            "note": "Automatically extracted. Not legally verified. verification_status=PENDING until a person checks it."}
    write_json(REL_DIR / "amendment_relationships.json", meta | {"relationships": dump([r for r in allr if r.relationship_type == "AMENDS"])})
    write_json(REL_DIR / "repeal_relationships.json", meta | {"relationships": dump([r for r in allr if r.relationship_type in ("REPEALS", "PARTIALLY_REPEALS")])})
    write_json(REL_DIR / "legislation_relationships.json", meta | {"relationships": dump(allr)})
    return {"total": len(allr), "by_type": {t: sum(1 for r in allr if r.relationship_type == t) for t in {r.relationship_type for r in allr}},
            "summary": [{"source": r.source_id, "type": r.relationship_type, "target": r.target_id, "citation": r.target_citation,
                         "affected": len(r.affected_provisions),
                         "ops": sorted({a.operation for a in r.affected_provisions})} for r in allr]}
