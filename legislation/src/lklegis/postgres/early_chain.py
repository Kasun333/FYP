"""An evidence chain from supplied early summaries, never executable amendment text."""
import re

from ..history import textops
from ..parsers.structure import iter_sections, load_structure

ARTICLE = re.compile(r"\b(?i:Articles?)\s+(\d+(?:\s*[A-Z]\b)?)(?:\s+(and|to)\s+(\d+(?:\s*[A-Z]\b)?))?")
SCHEDULE = re.compile(r"\b(First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth)\s+Schedule\b")
BASE_WARNING = (
    "The principal reference PDF is a revised edition. Its opening page mentions the 1st and 2nd Amendments; "
    "its exact incorporation cutoff is not established. It is not a verified original 1978 baseline. "
    "Reference wording may include margin text/OCR errors. Omission from a summary does not prove an article unchanged."
)


def mentioned_provisions(description):
    """Conservative mentions, including cross-references; these are not verified targets."""
    keys = set()
    for match in ARTICLE.finditer(description):
        first, operator, last = match.groups()
        first = re.sub(r"\s", "", first)
        keys.add("s" + first)
        if last:
            last = re.sub(r"\s", "", last)
            keys.add("s" + last)
            if operator == "to":
                a, b = re.fullmatch(r"(\d+)([A-Z]?)", first).groups(), re.fullmatch(r"(\d+)([A-Z]?)", last).groups()
                if a[0] == b[0] and a[1] and b[1]:
                    keys.update("s" + a[0] + chr(c) for c in range(ord(a[1]), ord(b[1]) + 1))
                elif not a[1] and not b[1] and int(b[0])-int(a[0]) < 500:
                    keys.update("s" + str(n) for n in range(int(a[0]), int(b[0]) + 1))
    keys.update("sch:" + name + " Schedule" for name in SCHEDULE.findall(description))
    return sorted(keys)


def build_rows(manifest):
    events, changes, references, base = [], [], [], []
    for entry in manifest["amendment_catalog"]:
        if entry["number"] > 16:
            continue
        summary = entry.get("user_summary", {})
        events.append(dict(amendment_number=entry["number"], certified_on=entry.get("certified_on"),
            enactment_status=entry["status"], summary_source=summary.get("source_id"),
            description_missing=not bool(summary.get("summary_text")),
            scope_unresolved=entry["status"] == "ENACTED" and (
                not summary.get("changes") or bool(summary.get("catalog_conflicts")) or
                any(not mentioned_provisions(c["description"]) for c in summary.get("changes", []))),
            evidence={"catalog":entry,"date_assumption":"Certification dates are chronological markers only; effective dates and transitional exceptions are unresolved."}))
        if entry["status"] != "ENACTED":
            continue
        for ordinal, change in enumerate(summary.get("changes", []), 1):
            mentions = [m for pattern in (ARTICLE,SCHEDULE) if (m := pattern.search(change["description"]))]
            subject = min(mentions,key=lambda m:m.start()).group(0) if mentions else ""
            changes.append(dict(amendment_number=entry["number"], change_ordinal=ordinal,
                operation=change["change_word"], description=change["description"],
                evidence={**change,"summary_subject_provisions":mentioned_provisions(subject),
                          "summary_subject_basis":"First article/range or schedule named; machine inferred for summary display only."}))
            for key in mentioned_provisions(change["description"]):
                references.append(dict(amendment_number=entry["number"], change_ordinal=ordinal, provision_key=key))
    doc = load_structure("LK-CONST-1978")
    provisions = [("s"+section.label,section) for section in iter_sections(doc.body)]
    provisions += [("sch:"+s.label.removesuffix(" Schedule")+" Schedule",s) for s in doc.schedules]
    for key, section in provisions:
        base.append(dict(provision_key=key, source_file_id=doc.source_file.file_id,
            source_page=section.page_start, source_text=section.text,
            reference_text=textops.reflow(section.text), evidence={
                "representation":doc.source_file.representation,"warning":BASE_WARNING,
                "parse_warnings":doc.parse_warnings,"parse_warnings_scope":"SOURCE_DOCUMENT, not necessarily this provision",
                "parser_version":doc.parser_version,"extraction_method":section.extraction_method}))
    return {"early_amendment_event":events,"early_summary_change":changes,
            "early_change_reference":references,"early_base_provision":base}
