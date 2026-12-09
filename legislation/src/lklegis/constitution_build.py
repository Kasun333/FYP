"""Build separate amendment instruments and dated Constitution snapshots from official PDFs."""
from __future__ import annotations

import re

import pymupdf

from .constitution import DIRECTORY, MANIFEST
from .extractors.pdf_text import extract_file, load_extraction
from .extractors.metadata import extract_metadata
from .extractors.build_instruments import _assign_id, _instrument_from, _merge
from .classifiers.classify import classify
from .ids import ordinal_to_int
from .models import Classification, FileRef, Instrument, LanguageVersion
from .parsers.layout import analyse
from .parsers.structure import parse_instrument, load_structure, iter_sections
from .registry import load_file, raw_path, save_file, load_source_records, load_instrument, save_instrument
from .utils.dates import parse_date
from .utils.io import read_json, write_json, utc_now


def snapshot_identity(front):
    flat = " ".join(front.split())
    cutoff = re.search(r"as amended up to\s+([^)\n]+?)\)", flat, re.I)
    ordinal = re.search(r"up to the\s+([a-z]+(?:[ -]+[a-z]+)?)\s+Amendment", flat, re.I)
    if not cutoff or not ordinal:
        return None
    number = ordinal_to_int(ordinal[1])
    when = parse_date(re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", cutoff[1], flags=re.I).title())
    if not number or not when:
        raise ValueError("Consolidation cutoff/ordinal not readable; requires review")
    return {"through_amendment": number, "as_of": when.isoformat(), "date_evidence": cutoff[0],
            "ordinal_evidence": ordinal[0], "publisher_unofficial_edition": bool(re.search(r"unofficial edition", flat, re.I))}


def build():
    manifest = read_json(MANIFEST)
    records = load_source_records()
    files = {}
    for key, status in manifest.get("downloads", {}).items():
        if status.get("status") == "DOWNLOADED":
            files.setdefault(status["file_id"], []).append(records[key])
    built, issues, snapshots = [], [], []
    catalog = {r["number"]: r for r in manifest["amendment_catalog"]}
    for fid, listings in files.items():
        f = load_file(fid)
        with pymupdf.open(raw_path(f)) as pdf:
            front = "\n".join(pdf[i].get_text() for i in range(min(8, len(pdf))))
        identity = snapshot_identity(front)
        # Existing original-form reference is retained as-is; do not silently replace it.
        if any("1978ConstitutionWithoutAmendments" in (r.document_url or "") for r in listings):
            continue
        print(f"Extracting {fid} ({f.page_count} pages)", flush=True)
        extract_file(f)
        if identity:
            lid = f"LK-CONST-1978-CONSOL-AMD{identity['through_amendment']}"
            f.representation = "CONSOLIDATED"
            save_file(f)
            title = f"Constitution of Sri Lanka — consolidated through Amendment {identity['through_amendment']}"
            inst = Instrument(legislation_id=lid, id_basis=identity["ordinal_evidence"], title=title,
                official_citation=title, year=int(identity["as_of"][:4]),
                classification=Classification(value="CONSTITUTION", confidence=1, method="printed_consolidation_cutoff",
                    evidence=[identity["date_evidence"], identity["ordinal_evidence"]], needs_review=False),
                language_versions=[LanguageVersion(files=[FileRef(file_id=fid, representation="CONSOLIDATED")])],
                source_record_keys=[r.record_key for r in listings],
                metadata_checks={"constitution_managed": True, "constitution_snapshot": identity},
                review_flags=["Parliament-published consolidation; publisher describes this as an unofficial edition. Not an original enactment."],
                created_at=utc_now(), updated_at=utc_now())
            snapshots.append({"instrument_id": lid, "file_id": fid, **identity})
        else:
            ext = load_extraction(fid)
            md = extract_metadata(analyse(ext)[:25], fid)
            cls = classify(md)
            lid, basis = _assign_id(md, cls.value)
            if not lid or not lid.startswith("LK-CONST-1978-AMD-"):
                issues.append({"file_id": fid, "problem": "Not identified as a constitutional Amendment Act; not guessed"})
                continue
            inst = _instrument_from(md, cls, lid, basis, FileRef(file_id=fid), f, listings, None)
            inst.metadata_checks["constitution_managed"] = True
            number = int(lid.rsplit("-", 1)[1])
            cert = next((d for d in inst.dates if d.date_type == "CERTIFICATION"), None)
            catalog[number] = {**catalog.get(number, {}), "number": number, "status": "ENACTED",
                "instrument_id": lid, "file_id": fid, "certified_on": str(cert.value) if cert and cert.value else None,
                "evidence": cert.raw_text if cert else "Certification not extracted", "source_page": listings[0].source_page_url,
                "original_collected": True}
        save_instrument(_merge(inst, load_instrument(lid)))
        result = parse_instrument(load_instrument(lid))
        print(str(result), flush=True)
        built.append(lid)
    for row in catalog.values():
        row.setdefault("original_collected", False)
    temporal_cautions = []
    nineteenth = load_structure("LK-CONST-1978-AMD-19")
    if nineteenth:
        clause = next((p for p in iter_sections(nineteenth.body) if p.label == "1"), None)
        if clause and "conclusion of the General Election" in " ".join(clause.text.split()):
            temporal_cautions.append({"source_id": "LK-CONST-1978-AMD-19", "source_section": "1(3)",
                "file_id": nineteenth.source_file.file_id, "page": clause.page_start, "evidence": clause.text,
                "snapshot_through_amendment": 19, "provisions": ["s46", "s62", "s111D", "s111E", "s122", "s123"],
                "reason": "Section 1(3) defers specified changes until conclusion of the following General Election. The event date is not resolved in this dataset. Article 46 is affected only in paragraph (1); other listed Articles may also be affected only in part."})
    manifest.update({"built_at": utc_now(), "instruments": sorted(set(built)), "snapshots": snapshots,
                     "temporal_cautions": temporal_cautions,
                     "amendment_catalog": sorted(catalog.values(), key=lambda x: x["number"]), "build_issues": issues})
    write_json(MANIFEST, manifest)
    return {"built": built, "snapshots": snapshots, "issues": issues}
