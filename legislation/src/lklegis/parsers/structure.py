"""Legal structure parser: front matter, Parts, Chapters, Sections/Articles, Subsections, Paragraphs,
Subparagraphs, Schedules.

Principles
  * statutory text is copied verbatim (line breaks kept); nothing is summarised or renumbered
  * numbers are taken as printed; implausible numbering is reported, never "corrected"
  * text inside quotation marks (new wording inserted by an amending law) is kept as content of
    the amending provision and is NOT treated as the structure of the document being parsed
  * section headings come from the marginal notes printed beside each section
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from ..extractors.pdf_text import load_extraction
from ..extractors.segment_volume import trim_to_segment
from ..ids import fs_name
from ..models import FileRef, Instrument, Provision, StructuredDocument
from ..registry import iter_instruments
from ..utils.config import STRUCT_DIR, config_hash, load_config
from ..utils.io import read_json, utc_now, write_json
from ..utils.labels import is_letter_label, is_roman, next_letter, next_roman, normalise_label
from .layout import Line, PageLayout, _merge_rows, analyse, group_margin_notes

log = logging.getLogger(__name__)
PARSER_VERSION = "0.3.1"

ENACT_RE = re.compile(r"(BE\s+it\s+(?:therefore\s+|further\s+)?enacted\b|IT\s+IS\s+(?:THEREFORE\s+)?HEREBY\s+ENACTED|"
                      r"hereby\s+adopt\s+and\s+enact)", re.I)
PART_RE = re.compile(r"^PART\s*[-–—]?\s*([IVXLC]+|\d+|[A-Z])\b\.?\s*(.*)$")
CHAPTER_RE = re.compile(r"^CHAPTER\s+([IVXLC]+[A-Z]?|\d+[A-Z]?)\b\.?\s*(.*)$")
SCHEDULE_RE = re.compile(r"^(?:THE\s+)?(?:(FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)\s+)?SCHEDULE\b\.?(.*)$")
SECTION_RE = re.compile(r"^([0-9lI]{1,4}[A-Z]{0,3})\s*[.,]\s*(\S.*)?$")
UNDOTTED_ARTICLE_RE = re.compile(r"^(\d{1,3})\s+(\(1\)\s+.*)$")
SUBSEC_RE = re.compile(r"^\((\d{1,3}[A-Z]{0,2})\)\s*(.*)$")
PARA_RE = re.compile(r"^\(\s?([a-z]{1,10}|[ivxlc]*I[ivxlcI]*)\s?\)\s*(.*)$")
BACK_COVER_RE = re.compile(r"Annual subscription of Bills and Laws|English Acts of the Parliament can be purchased|"
                           r"TO BE PURCHASED AT THE GOVERNMENT PUBLICATIONS BUREAU", re.I)
# "(1) of that section as follows" is a cross-reference continuing a sentence, not a new label
CONTINUATION_RE = re.compile(r"^\([0-9a-z]{1,6}\)\s*(?:of|thereof|and|or|to|in|is|are|shall|which)\b")
CLOSING_RE = re.compile(r"^(Passed\s+in\s+Council|Assented\s+to\s+by)", re.I)
EDITORIAL_RE = re.compile(r"^[*•†‡]\s*\S")
GAZETTE_BODY_HEAD_RE = re.compile(r"^(Regulations?|Rules?|Orders?|By-laws)(\s*\(\s*amendment\s*\))?\.?$", re.I)



@dataclass
class Node:
    kind: str
    label: str | None = None
    heading: str | None = None
    lines: list[Line] = field(default_factory=list)
    own_lines: int = 0                       # number of lines before the first child
    children: list["Node"] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)

    def add_line(self, ln: Line) -> None:
        self.lines.append(ln)
        if not self.children:
            self.own_lines = len(self.lines)


def _num(label: str) -> tuple[int, str]:
    m = re.match(r"(\d+)([A-Z]*)", label)
    return (int(m.group(1)), m.group(2)) if m else (-1, "")


def _next_letter(lbl: str) -> str | None:
    return next_letter(lbl)


def _next_roman(lbl: str | None) -> str | None:
    return next_roman(lbl)


def update_quote(depth: int, text: str) -> int:
    """Track whether we are inside quoted (inserted) wording. Curly quotes open/close; straight
    double quotes toggle."""
    for ch in text:
        if ch == "“":
            depth += 1
        elif ch == "”":
            depth = max(0, depth - 1)
        elif ch == '"':
            depth = depth - 1 if depth > 0 else depth + 1
    return depth


class Parser:
    def __init__(self, inst: Instrument, layouts: list[PageLayout], unit: str):
        self.inst, self.layouts, self.unit = inst, layouts, unit
        self.warnings: list[str] = []
        self.digital = any(pl.method == "pymupdf_text_layer" for pl in layouts)
        self.label_bold = [0, 0]                 # [bold section labels, all section labels] seen so far

    def _labels_usually_bold(self) -> bool:
        bold, total = self.label_bold
        return total >= 3 and bold / total >= 0.8

    # ------------------------------------------------------------------ helpers
    def _all_lines(self) -> list[Line]:
        return [ln for pl in self.layouts for ln in pl.body]

    def _find_body_start(self, lines: list[Line]) -> tuple[int, int | None]:
        """Returns (index of first body line, index where the enacting formula starts)."""
        itype = self.inst.classification.value if self.inst.classification else ""
        if itype in ("REGULATION", "RULE", "ORDER", "OTHER") and self.inst.gazette_reference:
            for i, ln in enumerate(lines):
                if GAZETTE_BODY_HEAD_RE.match(ln.text.strip()):
                    return i + 1, None
            for i, ln in enumerate(lines):
                if re.search(r"\bmade\s+by\b", ln.text):
                    return i + 1, i
            self.warnings.append("gazette instrument: body start not recognised; whole text treated as body")
            return 0, None
        for i in range(len(lines)):
            window = " ".join(l.text for l in lines[i:i + 2])
            if ENACT_RE.search(window) and ENACT_RE.search(lines[i].text + " " + (lines[i + 1].text if i + 1 < len(lines) else "")):
                start = i if ENACT_RE.search(lines[i].text) else i + 1
                j = start
                if itype == "CONSTITUTION":
                    while j < len(lines) and not CHAPTER_RE.match(lines[j].text.strip()):
                        j += 1
                    return j, start
                while j < len(lines) and not re.search(r"follows\s*[:;.\-—–]*\s*$", lines[j].text) and j < start + 4:
                    j += 1
                return j + 1, start
        self.warnings.append("enacting formula not found; body starts at first numbered section")
        for i, ln in enumerate(lines):
            m = SECTION_RE.match(ln.text.strip())
            if m and _num(m.group(1).replace("l", "1").replace("I", "1"))[0] == 1:
                return i, None
        return 0, None

    def _attach_headings(self, nodes: list[tuple[Node, Line]]) -> list[dict]:
        notes = {pl.page: group_margin_notes(pl.margin) for pl in self.layouts}
        used: set[tuple[int, int]] = set()
        for node, ln in nodes:
            best = None
            for k, note in enumerate(notes.get(ln.page, [])):
                if (ln.page, k) in used or note.col != ln.col:
                    continue
                d = note.y0 - ln.y0
                if -8 <= d <= 2.0 * ln.h and (best is None or abs(d) < abs(best[1])):
                    best = (k, d)
            if best is not None:
                used.add((ln.page, best[0]))
                node.heading = notes[ln.page][best[0]].text
        leftovers = []
        body_pages = range(nodes[0][1].page, nodes[-1][1].page + 1) if nodes else range(0)
        for page, ns in notes.items():
            if page not in body_pages:
                continue
            for k, note in enumerate(ns):
                if (page, k) not in used:
                    leftovers.append({"page": page, "text": note.text})
        return leftovers

    # ------------------------------------------------------------------ main
    def parse(self, schedules_after: int | None = None) -> dict:
        self.label_bold = [0, 0]
        lines = self._all_lines()
        start, enact_at = self._find_body_start(lines)
        if enact_at is not None:
            m = ENACT_RE.search(lines[enact_at].text)
            if m and m.start() > 0 and lines[enact_at].text[:m.start()].strip():
                ln = lines[enact_at]                 # "...birth of children: IT IS THEREFORE HEREBY ENACTED"
                head = Line(ln.page, ln.text[:m.start()].rstrip(), ln.x0, ln.y0, ln.x1, ln.y1, ln.bold, ln.size, ln.conf, ln.method, ln.col, ln.indent)
                tail = Line(ln.page, ln.text[m.start():], ln.x0, ln.y0, ln.x1, ln.y1, ln.bold, ln.size, ln.conf, ln.method, ln.col, ln.indent)
                lines = lines[:enact_at] + [head, tail] + lines[enact_at + 1:]
                enact_at += 1
                start += 1
        front = lines[:enact_at if enact_at is not None else start]
        enacting = lines[enact_at:start] if enact_at is not None else []
        body_lines = lines[start:]

        # editorial footnotes (revised editions) are separated from statutory text
        editorial, kept = [], []
        for ln in body_lines:
            if EDITORIAL_RE.match(ln.text) and (ln.size or 99) < 10:
                editorial.append({"page": ln.page, "text": ln.text})
            else:
                kept.append(ln)
        body_lines = kept

        # closing attestation (ordinances)
        closing = []
        for i, ln in enumerate(body_lines):
            if CLOSING_RE.match(ln.text):
                closing, body_lines = body_lines[i:], body_lines[:i]
                break

        root = Node("ROOT")
        schedules: list[Node] = []
        part = chapter = section = subsec = para = subpara = None
        section_nodes: list[tuple[Node, Line]] = []
        prev_sec: str | None = None
        quote = 0
        quote_lines = 0
        # Constitution text quotes terms and oaths, not inserted amendment instructions.
        # Those quotes must not suppress the document's own numbered articles.
        quote_protects_structure = not (self.inst.classification and self.inst.classification.value == "CONSTITUTION")
        reference_profile = self.inst.legislation_id == "LK-CONST-1978" and any(
            f.file_id == "F-34e9c8094201bf98" for lv in self.inst.language_versions for f in lv.files)
        unresolved_numbering = False
        in_schedule = False
        pending_heading_for: Node | None = None

        def container() -> Node:
            return chapter or part or root

        def deepest() -> Node:
            return subpara or para or subsec or section or (schedules[-1] if in_schedule and schedules else None) \
                or chapter or part or root

        last_section_idx = -1
        prev_x0: float | None = None
        for idx, ln in enumerate(body_lines):
            text = ln.text.strip()
            if not text:
                continue
            # This source really prints 117 between 126 and 128. Keep the block
            # separately rather than attaching it to 126 or silently renumbering it.
            if reference_profile and prev_sec == "126" and ln.page == 41 and text.startswith("117. (1) The Supreme Court shall"):
                unresolved_numbering = True
                self.warnings.append("Source numbering anomaly on PDF page 41: printed 117 between Articles 126 and 128; "
                                     "passage retained in editorial_notes as UNRESOLVED_ARTICLE_LABEL, not assigned to Article 127.")
            if unresolved_numbering:
                if text.startswith("128."):
                    unresolved_numbering = False
                else:
                    editorial.append({"page":ln.page,"text":ln.text,"reason":"UNRESOLVED_ARTICLE_LABEL",
                                      "printed_label":"117","expected_label":"127","verification_status":"PENDING"})
                    continue
            if not quote_protects_structure:
                quote = 0
            starts_quoted = quote_protects_structure and (text[:1] in "“\"" or text.startswith("''"))
            if quote > 0 and not starts_quoted and self._escapes_quote(text, ln, prev_sec, prev_x0):
                self.warnings.append(f"quotation left open before {self.unit.lower()} {SECTION_RE.match(text).group(1)} "
                                     f"(page {ln.page}); closed implicitly")
                quote, quote_lines = 0, 0
            if quote > 0 or starts_quoted:
                target = deepest()
                target.add_line(ln)
                quote = update_quote(quote, text)
                quote_lines = quote_lines + 1 if quote else 0
                if quote_lines > 800:
                    self.warnings.append(f"unbalanced quotation marks near page {ln.page}; quote tracking reset")
                    quote, quote_lines = 0, 0
                continue

            # headings of Parts/Chapters can continue on the next line (all caps)
            if pending_heading_for is not None:
                if text.isupper() and len(text) < 90 and not SECTION_RE.match(text):
                    pending_heading_for.heading = f"{pending_heading_for.heading}\n{text}" if pending_heading_for.heading else text
                    pending_heading_for.add_line(ln)
                    continue
                pending_heading_for = None

            m_sched = SCHEDULE_RE.match(text)
            if m_sched and section_nodes and len(text) < 70 and schedules_after is not None and idx > schedules_after:
                in_schedule = True
                node = Node("SCHEDULE", label=(m_sched.group(1) or "").title() or None, heading=text)
                node.add_line(ln)
                schedules.append(node)
                part = chapter = section = subsec = para = subpara = None
                continue
            if in_schedule:
                schedules[-1].add_line(ln)
                continue

            m = PART_RE.match(text)
            if m and len(text) < 90:
                part = Node("PART", label=m.group(1), heading=m.group(2).strip() or None)
                part.add_line(ln)
                root.children.append(part)
                chapter = section = subsec = para = subpara = None
                pending_heading_for = part
                continue
            m = CHAPTER_RE.match(text)
            if m and len(text) < 90:
                chapter = Node("CHAPTER", label=m.group(1), heading=m.group(2).strip() or None)
                chapter.add_line(ln)
                (part or root).children.append(chapter)
                section = subsec = para = subpara = None
                pending_heading_for = chapter
                continue

            m = SECTION_RE.match(text)
            if not m and reference_profile:
                candidate = UNDOTTED_ARTICLE_RE.match(text)
                if candidate and prev_sec and int(candidate[1]) == _num(prev_sec)[0]+1:
                    m = candidate
            if m:
                raw_label = m.group(1)
                label = raw_label.replace("l", "1").replace("I", "1") if not self.digital else raw_label
                ok, why = self._plausible_section(label, prev_sec, ln, prev_x0)
                if ok:
                    if reference_profile and prev_sec == "126" and label == "128" and any(
                            e.get("reason") == "UNRESOLVED_ARTICLE_LABEL" for e in editorial):
                        why = None  # The specific source-numbering warning already explains this gap.
                    if label != raw_label:
                        self.warnings.append(f"OCR section label {raw_label!r} read as {label!r} (page {ln.page})")
                    if why:
                        self.warnings.append(why)
                    section = Node("SECTION", label=label)
                    section.add_line(ln)
                    container().children.append(section)
                    section_nodes.append((section, ln))
                    subsec = para = subpara = None
                    prev_sec = label
                    prev_x0 = ln.indent
                    self.label_bold[0] += int(bool(ln.bold))
                    self.label_bold[1] += 1
                    last_section_idx = idx
                    rest = (m.group(2) or "").strip()
                    ms = SUBSEC_RE.match(rest)
                    if ms:                                   # "2. (1) Every person ..."
                        subsec = Node("SUBSECTION", label=ms.group(1))
                        section.lines.pop()                  # the line belongs to the subsection only
                        section.own_lines = 0
                        subsec.add_line(ln)
                        section.children.append(subsec)
                    quote = update_quote(0, text)
                    continue

            if section is not None and not CONTINUATION_RE.match(text):
                ms = SUBSEC_RE.match(text)
                if ms:
                    subsec = Node("SUBSECTION", label=ms.group(1))
                    subsec.add_line(ln)
                    section.children.append(subsec)
                    para = subpara = None
                    quote = update_quote(0, text)
                    continue
                mp = PARA_RE.match(text)
                if mp and not (is_letter_label(normalise_label(mp.group(1))) or is_roman(normalise_label(mp.group(1)))):
                    mp = None
                if mp:
                    lbl = normalise_label(mp.group(1))
                    is_sub = False
                    if para is not None and is_roman(lbl):
                        next_para = _next_letter(para.label or "")
                        next_sub = _next_roman(subpara.label) if subpara is not None else "i"
                        if lbl == next_sub and lbl != next_para:
                            is_sub = True
                        elif lbl == next_sub and lbl == next_para:     # '(i)' after '(h)': paragraph
                            is_sub = subpara is not None
                        elif subpara is not None and lbl != next_para and not is_letter_label(lbl):
                            is_sub = True                              # roman sequence with a gap (e.g. OCR/print skip)
                    if is_sub:
                        subpara = Node("SUBPARAGRAPH", label=lbl)
                        subpara.add_line(ln)
                        para.children.append(subpara)
                    else:
                        para = Node("PARAGRAPH", label=lbl)
                        para.add_line(ln)
                        (subsec or section).children.append(para)
                        subpara = None
                    quote = update_quote(0, text)
                    continue

            target = deepest()
            target.add_line(ln)
            quote = update_quote(quote, text)

        if quote and quote_protects_structure:
            self.warnings.append("quotation marks left open at end of document")
        leftovers = self._attach_headings(section_nodes)
        if not section_nodes and root.lines:
            self.warnings.append("no numbered units found; body kept as one unnumbered provision")
        return {"last_section_idx": last_section_idx, "front": front, "enacting": enacting, "root": root, "schedules": schedules, "closing": closing,
                "editorial": editorial, "leftover_notes": leftovers}

    def _escapes_quote(self, text: str, ln: Line, prev: str | None, prev_x0: float | None) -> bool:
        """Inside quoted wording, a line still starts a new unit of THIS document if it carries the
        next expected number at exactly this document's section indent (inserted sections are
        indented further) and, for digital text, is bold."""
        m = SECTION_RE.match(text)
        if not m or prev is None or prev_x0 is None or ln.indent is None or abs(ln.indent - prev_x0) >= 3:
            return False
        if self.digital and self._labels_usually_bold() and not ln.bold:
            return False
        n, suf = _num(m.group(1))
        pn, psuf = _num(prev)
        return pn < n <= pn + 3 or (n == pn and suf > psuf)

    def _plausible_section(self, label: str, prev: str | None, ln: Line, prev_x0: float | None = None) -> tuple[bool, str | None]:
        n, suffix = _num(label)
        if n < 0:
            return False, None
        if prev is None:
            if n <= 3:
                return True, None
            return (ln.bold and self.digital), f"first {self.unit.lower()} is numbered {label} (page {ln.page})"
        pn, psuf = _num(prev)
        if n == pn and suffix > psuf:
            return True, None
        if pn < n <= pn + 5:
            return True, (f"{self.unit} numbering jumps from {prev} to {label} (page {ln.page}) - possible "
                          "missing section or OCR misreading" if n > pn + 1 and not suffix else None)
        if self.digital and ln.bold and n > pn:
            return True, f"{self.unit} numbering jumps from {prev} to {label} (page {ln.page})"
        if n > pn and prev_x0 is not None and ln.indent is not None and abs(ln.indent - prev_x0) < 4 and n <= pn + 15:
            return True, (f"{self.unit} numbering jumps from {prev} to {label} (page {ln.page}) at the usual "
                          "section indent - possible OCR misreading of the number; verify against the scan")
        return False, None


def _provisions(node: Node, base: str, method: str, unit: str, counters: dict) -> list[Provision]:
    out = []
    for i, ch in enumerate(node.children, start=1):
        seg = {"PART": "pt", "CHAPTER": "ch", "SECTION": "s", "SUBSECTION": "ss", "PARAGRAPH": "p",
               "SUBPARAGRAPH": "sp", "SCHEDULE": "sch"}[ch.kind] + (ch.label or f"u{i}")
        pid = f"{base}/{seg}"
        counters[pid] = counters.get(pid, 0) + 1
        if counters[pid] > 1:
            pid = f"{pid}~{counters[pid]}"
        out.append(_to_provision(ch, pid, method, unit, counters))
    return out


def _collect_lines(node: Node) -> list[Line]:
    out = list(node.lines)
    for ch in node.children:
        out.extend(_collect_lines(ch))
    return out


def _to_provision(node: Node, pid: str, method: str, unit: str, counters: dict) -> Provision:
    all_lines = sorted(_collect_lines(node), key=lambda l: (l.page, l.col, l.y0, l.x0))
    confs = [l.conf for l in all_lines if l.conf is not None]
    return Provision(
        provision_id=pid, kind=node.kind, unit_name=unit if node.kind == "SECTION" else None, label=node.label,
        heading=node.heading, text="\n".join(l.text for l in all_lines),
        own_text="\n".join(l.text for l in node.lines[:node.own_lines]) if node.children else "\n".join(l.text for l in node.lines),
        page_start=all_lines[0].page if all_lines else None, page_end=all_lines[-1].page if all_lines else None,
        extraction_method=method, ocr_mean_conf=round(sum(confs) / len(confs), 1) if confs else None,
        children=_provisions(node, pid, method, unit, counters),
    )


def pick_file(inst: Instrument) -> FileRef | None:
    refs = [r for lv in inst.language_versions if lv.language == "ENGLISH" for r in lv.files]
    refs.sort(key=lambda r: r.representation != "ORIGINAL")
    return refs[0] if refs else None


def structure_path(lid: str):
    return STRUCT_DIR / f"{fs_name(lid)}.en.structure.json"


def parse_instrument(inst: Instrument, force: bool = False) -> dict:
    if inst.metadata_checks.get("constitution_snapshot"):
        from .constitution_snapshot import parse_snapshot
        return parse_snapshot(inst)
    fref = pick_file(inst)
    if fref is None:
        return {"legislation_id": inst.legislation_id, "error": "no English file"}
    ext = load_extraction(fref.file_id)
    if ext is None:
        return {"legislation_id": inst.legislation_id, "error": "file not extracted"}
    chash = f"{config_hash('extraction', 'categories')}-p{PARSER_VERSION}"
    out = structure_path(inst.legislation_id)
    prev = read_json(out)
    if prev and not force and prev.get("config_hash") == chash and prev.get("source_file", {}).get("file_id") == fref.file_id \
            and prev.get("generated_at", "") >= ext.processed_at and prev.get("generated_at", "") >= inst.updated_at:
        return {"legislation_id": inst.legislation_id, "skipped": "up to date"}

    if inst.legislation_id == "LK-CONST-1978" and fref.file_id == "F-34e9c8094201bf98":
        from .constitution_reference import reference_layouts
        layouts = reference_layouts(ext, fref.page_start, fref.page_end)
    else:
        layouts = analyse(ext, fref.page_start, fref.page_end)
    if fref.segmentation:
        layouts = trim_to_segment(layouts, fref.segmentation)
    back = []
    while layouts and BACK_COVER_RE.search(" ".join(l.text for l in layouts[-1].body + layouts[-1].furniture))             and len(layouts) > 1:
        back.append(layouts.pop().page)          # publisher's back cover, not part of the instrument
    itype = inst.classification.value if inst.classification else "OTHER"
    unit = load_config("categories")["instrument_types"].get(itype, {}).get("unit", "Section")
    p = Parser(inst, layouts, unit)
    first = p.parse(schedules_after=None)                 # pass 1: no schedules -> find the last section
    p.warnings = []
    r = p.parse(schedules_after=first["last_section_idx"])
    if back:
        p.warnings.append(f"publisher back-cover page(s) {sorted(back)} excluded from the instrument text")
    method = "tesseract_ocr" if all(pl.method == "tesseract_ocr" for pl in layouts) else \
        "pymupdf_text_layer" if all(pl.method != "tesseract_ocr" for pl in layouts) else "mixed"
    base = f"{inst.legislation_id}/en"
    counters: dict = {}
    body = _provisions(r["root"], base, method, unit, counters)
    if not body and r["root"].lines:
        body = [_to_provision(Node("SECTION", lines=r["root"].lines, own_lines=len(r["root"].lines)),
                              f"{base}/u1", method, unit, counters)]
    sched = []
    for i, s in enumerate(r["schedules"], start=1):
        pid = f"{base}/sch{i}"
        sched.append(_to_provision(s, pid, method, unit, counters))

    front_text = "\n".join(l.text for l in r["front"])
    preamble = None
    m = re.search(r"\b(W\s?HEREAS|HEREAS|Whereas|W eres)\b", front_text)
    if m:
        preamble = front_text[m.start():].strip()
        front_text = front_text[:m.start()].strip()
    doc = StructuredDocument(
        legislation_id=inst.legislation_id, version_id=base, source_file=fref, unit_name=unit,
        title_block=front_text or None, long_title=inst.long_title, preamble=preamble,
        enacting_formula="\n".join(l.text for l in r["enacting"]) or None, body=body, schedules=sched,
        closing_text="\n".join(l.text for l in r["closing"]) or None, editorial_notes=r["editorial"],
        unattached_margin_notes=r["leftover_notes"], parse_warnings=p.warnings, parser_version=PARSER_VERSION,
        config_hash=chash, generated_at=utc_now(),
    )
    write_json(out, doc.model_dump(mode="json"))
    n_sections = sum(1 for _ in iter_sections(doc.body))
    return {"legislation_id": inst.legislation_id, "sections": n_sections, "schedules": len(sched),
            "warnings": len(p.warnings), "unattached_notes": len(r["leftover_notes"])}


def iter_sections(provs: list[Provision]):
    for pr in provs:
        if pr.kind == "SECTION":
            yield pr
        yield from iter_sections([c for c in pr.children if c.kind in ("PART", "CHAPTER", "SECTION")])


def load_structure(lid: str) -> StructuredDocument | None:
    data = read_json(structure_path(lid))
    return StructuredDocument(**data) if data else None


def parse_all(force: bool = False) -> list[dict]:
    out = []
    for inst in iter_instruments():
        try:
            out.append(parse_instrument(inst, force=force))
        except Exception as exc:
            log.exception("parse failed for %s", inst.legislation_id)
            out.append({"legislation_id": inst.legislation_id, "error": str(exc)})
    return out
