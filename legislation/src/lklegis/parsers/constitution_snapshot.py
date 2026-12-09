"""Article boundaries in Parliament's consolidated editions, including editorial prefixes.

Use unmerged extraction lines so narrow marginal headings do not swallow Article numbers.
Raw PDF/extraction and editorial markers remain available; only boundary recognition ignores them.
"""
from __future__ import annotations

import re
from collections import Counter

from ..extractors.pdf_text import load_extraction
from ..models import Provision, StructuredDocument
from ..utils.io import utc_now, write_json

ARTICLE = re.compile(r"^(?:\*+\s*)?(?:\d+\s*\[\s*)?\[?\s*(\d{1,3}\s*[A-Z]{0,3})\s*\.\s*\]?")
UNDOTTED = re.compile(r"^(?:\*+\s*)?(?:\d+\s*)?\[\s*\(?(\d{1,3}\s*[A-Z]{0,3})(?:\)\s+|\s+(?=\(1\)|After\b))")
SCHEDULE = re.compile(r'^(?:\*+\s*"?\s*)?(?:\d+\s*\[?\s*)?(FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH)\s+SCHEDULE\b', re.I)


def replay_text(text):
    """Remove publisher editorial delimiters only; preserve the unmodified structure separately."""
    text = re.sub(r"(?<!\w)\d+\s*\[", "", text)
    return text.replace("[", "").replace("]", "").replace("*", "")


def parse_snapshot(inst):
    from .structure import structure_path
    fref = inst.language_versions[0].files[0]
    ext = load_extraction(fref.file_id)
    sizes = Counter(round(l.size or 0, 1) for p in ext.pages for l in p.lines if len(l.text) > 35 and (l.size or 0) >= 9)
    body_size = sizes.most_common(1)[0][0]
    from .constitution_recovery import recover_rows
    ext, recoveries = recover_rows(ext, body_size, fref.file_id)
    body, schedules, editorial, warnings = [], [], recoveries, []
    current, started, in_schedules, chapter, appendix = None, False, False, False, False
    last_number = (0, "")
    seen = set()
    for page in ext.pages:
        lines = sorted(page.lines, key=lambda l: (round(l.bbox[1] / 3), l.bbox[0]))
        for line_index, line in enumerate(lines):
            text = line.text.strip()
            if not text:
                continue
            if not started:
                if not re.match(r"^1\.\s*Sri\s+Lanka", text, re.I):
                    continue
                started = True
            if re.fullmatch(r"(?:The Constitution of the Democratic(?: Socialist)?(?: Republic of Sri Lanka)?|Republic of Sri Lanka)", text) or ((line.bbox[1] < 85 or not in_schedules) and re.fullmatch(r"\d+|[ivxlc]+", text)):
                continue
            if last_number[0] == 172 and re.search(r"Other Consequential|TRANSITIONAL PROVISIONS", text, re.I):
                appendix = True
            if re.match(r"^CHAPTER\b", text):
                chapter = True
                continue
            sm = SCHEDULE.match(text)
            if sm and last_number[0] >= 170:
                in_schedules = True
                appendix = False
                label = sm[1].title()
                if any(s.label == label for s in schedules):
                    continue
                current = Provision(provision_id=f"{inst.legislation_id}/en/sch{len(schedules)+1}", kind="SCHEDULE",
                                    label=label, heading=text, text="", page_start=page.page, page_end=page.page,
                                    extraction_method=page.method)
                schedules.append(current)
                chapter = False
            boundary_text = re.sub(r"^l(?=\d{2}\.)", "1", text)
            boundary_text = re.sub(r"(?<=\[)\((\d+)\.\)", r"\1.", boundary_text)
            boundary = ARTICLE.match(boundary_text) or UNDOTTED.match(boundary_text)
            placeholder = boundary and re.fullmatch(r"(?:\d+\s*\[\s*)?\d+[A-Z]*\.", text)
            if line.size and line.size < body_size * .94 and not placeholder:
                editorial.append({"page": page.page, "text": text, "reason": "small-type marginal note or editorial footnote"})
                continue
            if appendix:
                editorial.append({"page": page.page, "text": text, "reason": "appended amendment provisions, not Article 172"})
                continue
            match = boundary if not in_schedules else None
            if match:
                label = re.sub(r"\s+", "", match[1])
                numeric = re.fullmatch(r"(\d+)([A-Z]*)", label)
                order = (int(numeric[1]), numeric[2])
                # A bare '40.' may be the final cross-reference line of Article 31.
                next_text = " ".join(l.text for l in lines[line_index + 1:line_index + 3])
                standalone_jump = re.fullmatch(r"\d+\.", text) and order[0] > last_number[0] + 1 and not next_text.startswith("Repealed")
                renumbered_placeholder = "Renumbered as Article" in text or (text.startswith("99[116.") and "116" not in seen)
                if (order > last_number or renumbered_placeholder) and label not in seen and order[0] <= 172 and not standalone_jump:
                    current = Provision(provision_id=f"{inst.legislation_id}/en/s{label}", kind="SECTION", unit_name="Article",
                                        label=label, text="", page_start=page.page, page_end=page.page,
                                        extraction_method=page.method)
                    body.append(current)
                    last_number = max(last_number, order)
                    seen.add(label)
                    chapter = False
            if chapter:
                continue
            if current:
                current.text += ("\n" if current.text else "") + text
                current.page_end = page.page
                if "CONSTITUTION_OCR_ROW_RECOVERY" in line.flags:
                    current.extraction_method = "pymupdf_with_ocr_row_recovery"
                    current.ocr_mean_conf = line.conf
    # Missing numbers may be repeal placeholders or extraction gaps: report, never repair by invention.
    missing = [str(n) for n in range(1, 173) if str(n) not in seen]
    if missing:
        warnings.append("Numbered Articles absent from snapshot extraction (may include repealed placeholders): " + ", ".join(missing))
    if len(schedules) < 9:
        warnings.append(f"Only {len(schedules)} of nine schedule headings extracted; figures may have no text layer")
    # Enrich headings from the existing general parser's marginal notes where available.
    from .structure import load_structure, iter_sections
    previous = load_structure(inst.legislation_id)
    headings = {s.label: s.heading for s in iter_sections(previous.body)} if previous else {}
    for p in body:
        p.heading = headings.get(p.label)
    doc = StructuredDocument(legislation_id=inst.legislation_id, version_id=f"{inst.legislation_id}/en",
        source_file=fref, unit_name="Article", body=body, schedules=schedules, editorial_notes=editorial,
        parse_warnings=warnings, parser_version="constitution-snapshot-1", config_hash="constitution-snapshot-1",
        generated_at=utc_now())
    write_json(structure_path(inst.legislation_id), doc.model_dump(mode="json"))
    return {"legislation_id": inst.legislation_id, "articles": len(body), "schedules": len(schedules), "warnings": warnings}
