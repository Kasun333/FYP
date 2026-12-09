"""Validated, append-only imports of the existing Constitution dataset.

Original files are stored once by SHA-256. Each import revision owns its metadata,
source structures, instructions and derived versions. Publication is atomic.
"""
from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import asdict
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import re

from ..history.engine import load_chain
from ..history.query import _sub_text, provision_at
from ..history import textops
from ..utils.config import DATA_DIR, PROJECT_DIR

PRINCIPAL = "LK-CONST-1978"
SCHEMA = Path(__file__).with_name("schema.sql")
MIGRATIONS = [(1, SCHEMA), (2, Path(__file__).with_name("002_early_summary_chain.sql")),
              (3, Path(__file__).with_name("003_summary_text_fallback.sql")),
              (4, Path(__file__).with_name("004_append_summary_text.sql"))]
FR = {"10", "11", "12", "13", "14", "14A", "15", "16", "17", "126"}
RELATED = {"3", "4", "35", "80", "118", "120", "121", "122", "123", "124", "125", "140", "155"}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def interval_end(inclusive_end):
    return str(date.fromisoformat(inclusive_end) + timedelta(days=1)) if inclusive_end else None


def subprovisions(content):
    """Conservative candidates, accepted only by the project's existing path parser.

    Numeric paragraphs, lettered subparagraphs and Roman items (up to three levels).
    This is an index into the full version text, not an independent reconstruction.
    """
    if not content:
        return {}
    out = {}

    def visit(fragment, path, family):
        if path:
            fragment = re.sub(r"^\(\s*" + re.escape(path[-1]) + r"\s*\)", "", fragment).lstrip()
        labels = {m.group(1) for m in textops.ANY_LABEL_RE.finditer(fragment)}
        if family == 0:
            labels.update(re.findall(r"(?m)^(?:\d+[A-Z]*\.\s*)?\(\s*(\d+[A-Z]?)\s*\)", fragment))
        for label in sorted(labels):
            pattern = [r"\d+[A-Z]?", r"[a-z]", r"[ivxlc]+"] [family]
            if not re.fullmatch(pattern, label):
                continue
            candidate = [*path, label]
            selected, error = _sub_text(content, candidate)
            if error or not selected:
                continue
            out[tuple(candidate)] = selected
            if family < 2:
                visit(selected, candidate, family + 1)
    visit(content, [], 0)
    # Articles containing only lettered paragraphs are also queryable.
    if not out:
        visit(content, [], 1)
    return out


def prepare_bundle():
    """Read only; fail on stale histories, missing files, broken scope or intervals."""
    rows = defaultdict(list)
    inputs = {}
    assets = {}

    def read(relative):
        raw = (DATA_DIR / relative).read_bytes()
        inputs[relative] = sha(raw)
        return json.loads(raw.decode("utf-8-sig"))

    def asset(path, expected, media):
        raw = path.read_bytes()
        if sha(raw) != expected:
            raise ValueError(f"Source checksum mismatch: {path.name}")
        assets[expected] = {"path": str(path), "media_type": media}

    manifest = read("constitution/manifest.json")
    history = read(f"history/{PRINCIPAL}.versions.json")
    if history["principal"] != PRINCIPAL:
        raise ValueError("Only Constitution history can be imported")
    instruments = []
    for path in sorted((DATA_DIR / "processed/document_metadata").glob(f"{PRINCIPAL}*.json")):
        inst = read(path.relative_to(DATA_DIR).as_posix())
        ident = inst["legislation_id"]
        if ident != PRINCIPAL and not ident.startswith(PRINCIPAL + "-"):
            raise ValueError("Non-Constitution instrument encountered")
        instruments.append(inst)
    ids = {i["legislation_id"] for i in instruments}
    if PRINCIPAL not in ids:
        raise ValueError("Principal Constitution metadata missing")
    files = {f["file_id"] for i in instruments for lang in i["language_versions"] for f in lang["files"]}
    source_keys = {key for i in instruments for key in i["source_record_keys"]}
    for file_id in sorted(files):
        f = read(f"registry/files/{file_id}.json")
        asset(DATA_DIR / f["stored_path"], f["sha256"], f["media_type"])
        rows["source_file"].append(dict(file_id=file_id, sha256=f["sha256"], original_filename=f["original_filename"],
            stored_path=f["stored_path"], representation=f["representation"], language=f["language"],
            page_count=f["page_count"], metadata=f))
        for n, p in enumerate(f["provenance"], 1):
            source_keys.add(p["source_record_key"])
            rows["file_provenance"].append(dict(file_id=file_id, ordinal=n, record_key=p["source_record_key"],
                authority=p["authority"], document_url=p["document_url"], retrieved_at=p["retrieved_at"], evidence=p))
    records = {}
    source_raw = (DATA_DIR / "registry/source_records.jsonl").read_bytes()
    for line in source_raw.decode("utf-8-sig").splitlines():
        if line.strip():
            rec = json.loads(line)
            if rec["record_key"] in source_keys:
                records[rec["record_key"]] = rec
    inputs["registry/source_records.jsonl (Constitution subset)"] = sha(canonical(records).encode())
    if source_keys - records.keys():
        raise ValueError(f"Source records missing: {source_keys - records.keys()}")
    for key, r in sorted(records.items()):
        rows["source_record"].append(dict(record_key=key, source_name=r["source_name"], source_page_url=r["source_page_url"],
            document_url=r["document_url"], metadata=r))
    for i in instruments:
        ident = i["legislation_id"]
        rows["instrument"].append(dict(instrument_id=ident, title=i["title"], classification=i["classification"]["value"], metadata=i))
        for lang in i["language_versions"]:
            for f in lang["files"]:
                rows["instrument_file"].append(dict(instrument_id=ident, file_id=f["file_id"], language=lang["language"],
                    representation=f["representation"], evidence=f))
        for n, d in enumerate(i["dates"], 1):
            rows["instrument_date"].append(dict(instrument_id=ident, ordinal=n, date_type=d["date_type"],
                date_value=d["value"], provision_ref=d["provision_ref"], depends_on=d["depends_on"], evidence=d))
    for c in manifest["amendment_catalog"]:
        rows["amendment_catalog"].append(dict(amendment_number=c["number"], enactment_status=c["status"],
            certified_on=c.get("certified_on"), original_collected=c["original_collected"], instrument_id=c.get("instrument_id"), evidence=c))
    for source_id, info in sorted(manifest.get("user_supplied_summary_sources", {}).items()):
        r = read("constitution/" + info["report"])
        asset(DATA_DIR / "constitution" / r["stored_source"], r["sha256"], "text/plain; charset=utf-8")
        rows["summary_source"].append(dict(source_id=source_id, sha256=r["sha256"], original_filename=r["original_filename"], metadata=r))
        for s in r["amendments"]:
            if s["replay_eligible"] or s["representation"] != "SUMMARY_ONLY":
                raise ValueError("A summary must never enter legal-text replay")
            rows["amendment_summary"].append(dict(source_id=source_id, amendment_number=s["number"], summary_text=s["summary_text"],
                description_missing=s["description_missing"], replay_eligible=False, verification_status=s["verification_status"], evidence=s))
    for s in manifest["snapshots"]:
        rows["snapshot"].append({**{k:s[k] for k in ("instrument_id","file_id","through_amendment","as_of","publisher_unofficial_edition")}, "evidence":s})

    def nodes(document, items, prefix, parent=None):
        for n, item in enumerate(items):
            path = f"{prefix}/{n}"
            rows["source_provision"].append(dict(instrument_id=document["legislation_id"], language=document["language"], node_path=path,
                parent_path=parent, provision_id=item.get("provision_id"), kind=item["kind"], label=item.get("label"),
                heading=item.get("heading"), source_text=item.get("text"), page_start=item.get("page_start"), page_end=item.get("page_end"),
                extraction_method=item.get("extraction_method"), evidence={k:v for k,v in item.items() if k!="children"}))
            nodes(document, item.get("children", []), path, path)
    for ident in sorted(ids):
        paths = sorted((DATA_DIR / "processed/structured_json").glob(ident + ".*.structure.json"))
        if not paths:
            raise ValueError(f"Structure missing for {ident}")
        for path in paths:
            d = read(path.relative_to(DATA_DIR).as_posix())
            rows["source_document"].append(dict(instrument_id=ident, language=d["language"], file_id=d["source_file"]["file_id"],
                parser_version=d["parser_version"], structure=d))
            nodes(d, d["body"], "body")
            nodes(d, d["schedules"], "schedules")
    rels = read("relationships/legislation_relationships.json")["relationships"]
    rels = [r for r in rels if r["source_id"] in ids and r["target_id"] in ids]
    relationship_by_source = {}
    for r in rels:
        rows["relationship"].append({**{k:r.get(k) for k in ("relationship_id","source_id","target_id","relationship_type",
            "effective_date","commencement_dependency","verification_status")}, "evidence":r})
        if r["relationship_type"] == "AMENDS":
            relationship_by_source[r["source_id"]] = r["relationship_id"]
    load_chain.cache_clear()
    chain = load_chain(PRINCIPAL)
    for e in chain.events:
        rows["amendment_instruction"].append(dict(event_id=e.event_id, relationship_id=relationship_by_source[e.instrument_id],
            instrument_id=e.instrument_id, provision_key=e.key, sequence=e.seq, operation=e.ap.operation,
            enacted_on=str(e.enacted_on) if e.enacted_on else None, effective_from=str(e.effective_from) if e.effective_from else None,
            effective_basis=e.effective_basis, default_date_rule=e.default_rule, instruction_text=e.ap.instruction_text,
            old_wording=e.ap.original_wording, new_wording=e.ap.new_wording, evidence=json.loads(canonical(asdict(e)))))
    for n, t in enumerate(chain.transitional, 1):
        if t["source_id"] not in ids or t["applies_to"] != PRINCIPAL:
            raise ValueError("Non-Constitution transitional provision")
        rows["transitional_provision"].append(dict(ordinal=n, source_id=t["source_id"], provision_label=t["section"],
            kind=t["kind"], source_text=t["text"], evidence=t))
    for n, caution in enumerate(manifest.get("temporal_cautions", []), 1):
        rows["temporal_caution"].append(dict(ordinal=n, source_id=caution["source_id"],
            source_section=caution["source_section"], reason=caution["reason"], evidence=caution))
    comparison = read("constitution/snapshot_comparison.json")
    for pair in comparison["comparisons"]:
        for item in pair["provisions"]:
            rows["snapshot_comparison"].append(dict(from_snapshot=pair["from"], to_snapshot=pair["to"],
                provision_key=item["provision"], comparison=item["comparison"], evidence=item))
    audit_path = f"history/{PRINCIPAL}.application_log.csv"
    inputs[audit_path] = sha((DATA_DIR / audit_path).read_bytes())
    with (DATA_DIR / audit_path).open(encoding="utf-8-sig", newline="") as stream:
        for a in csv.DictReader(stream):
            rows["application_audit"].append(dict(event_id=a["event_id"], status=a["status"], detail=a["detail"], evidence=a))
    for key, section in sorted(history["sections"].items()):
        label = key[4:] if key.startswith("sch:") else key[1:]
        rows["provision"].append(dict(provision_key=key, label=label, kind="SCHEDULE" if key.startswith("sch:") else "ARTICLE",
            heading=section["heading_original"], fr_focus=label in FR, fr_related=label in RELATED))
        expected_start = history["in_force_from"]
        for version in section["versions"]:
            if version["valid_from"] != expected_start:
                raise ValueError(f"Gap, overlap or unsorted interval: {key} at {expected_start}")
            expected_start = interval_end(version["valid_to"])
            if expected_start and expected_start <= version["valid_from"]:
                raise ValueError(f"Empty or reversed interval: {key}")
            q = provision_at(PRINCIPAL, key, date.fromisoformat(version["valid_from"]))
            exported_status = "NOT_IN_FORCE_ON_THIS_DATE" if version["status"] == "NOT_IN_FORCE" else version["status"]
            if (q["status"],q["text"]) != (exported_status,version["text"]):
                raise ValueError(f"History is stale relative to the engine: {version['version_id']}; rebuild history first")
            # Transitional texts have their own table; keep only references here, avoiding duplication.
            q["transitional_provisions"] = [{"source_id":t["source_id"],"section":t["section"],"kind":t["kind"]}
                for t in q.get("transitional_provisions", [])]
            rows["provision_version"].append(dict(version_id=version["version_id"], provision_key=key,
                valid_from=version["valid_from"], valid_until=expected_start, status=q["status"], provision_text=q["text"],
                confidence=q["confidence"], baseline_id=(version.get("baseline") or {}).get("instrument_id"), result=q, history_evidence=version))
            for path, text in sorted(subprovisions(q["text"]).items()):
                rows["subprovision_version"].append(dict(version_id=version["version_id"], sub_path=list(path), provision_text=text))
        if expected_start is not None:
            raise ValueError(f"Final interval unexpectedly bounded for {key}")
    for path in sorted((DATA_DIR / "constitution").rglob("*.json")):
        relative = path.relative_to(DATA_DIR).as_posix()
        payload = read(relative)
        rows["artifact"].append(dict(path=relative, sha256=inputs[relative], payload=payload))
    from .early_chain import build_rows
    for table, data in build_rows(manifest).items():
        rows[table].extend(data)
    for item in rows["early_base_provision"]:
        for path, text in sorted(subprovisions(item["reference_text"]).items()):
            rows["early_base_subprovision"].append(dict(provision_key=item["provision_key"],sub_path=list(path),reference_text=text))
    # Record implementation/configuration fingerprints as well as the source hashes.
    package = Path(__file__).resolve().parents[1]
    for path in sorted(package.rglob("*.py")) + [p for _, p in MIGRATIONS] + sorted((PROJECT_DIR / "config").glob("*.yaml")):
        inputs[path.relative_to(PROJECT_DIR).as_posix()] = sha(path.read_bytes())
    counts = {name:len(values) for name,values in sorted(rows.items())}
    header = dict(principal_id=PRINCIPAL, coverage_checked_on=history["completeness"]["coverage_checked_on"],
        in_force_from=history["in_force_from"], earliest_snapshot=min(s["as_of"] for s in manifest["snapshots"]),
        completeness=history["completeness"], manifest=manifest, input_hashes=inputs, counts=counts)
    revision = sha(canonical({"header":header,"rows":rows}).encode())
    return {"revision_id":revision,"header":header,"rows":dict(rows),"assets":assets}


def connect():
    import psycopg
    if os.environ.get("LKLEGIS_DATABASE_URL"):
        return psycopg.connect(os.environ["LKLEGIS_DATABASE_URL"], connect_timeout=10)
    local = PROJECT_DIR / ".local/postgresql.json"
    if local.exists():
        return psycopg.connect(**json.loads(local.read_text(encoding="utf-8")), connect_timeout=10)
    raise RuntimeError("Set LKLEGIS_DATABASE_URL or run scripts/local_postgres.py setup first")


def migrate(conn):
    conn.execute("SELECT pg_advisory_xact_lock(19780907, 1)")
    exists = conn.execute("SELECT to_regclass('constitution.schema_migration')").fetchone()[0]
    if not exists and conn.execute("SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='constitution')").fetchone()[0]:
        raise RuntimeError("An unmanaged constitution schema already exists; refusing to overwrite it")
    installed = dict(conn.execute("SELECT version,checksum FROM constitution.schema_migration")) if exists else {}
    if set(installed) - {version for version, _ in MIGRATIONS}:
        raise RuntimeError("Database has newer migrations; use matching application code")
    for version, path in MIGRATIONS:
        digest = sha(path.read_bytes())
        if version in installed:
            if installed[version] != digest:
                raise RuntimeError("Installed migration differs; use a new migration, never overwrite the schema")
            continue
        conn.execute(path.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO constitution.schema_migration(version,checksum) VALUES (%s,%s)", (version,digest))


ORDER = ("source_file","source_record","file_provenance","instrument","instrument_file","instrument_date",
    "amendment_catalog","summary_source","amendment_summary","snapshot","source_document","source_provision",
    "relationship","amendment_instruction","transitional_provision","temporal_caution","snapshot_comparison","application_audit","provision",
    "provision_version","subprovision_version","artifact","early_amendment_event","early_summary_change",
    "early_change_reference","early_base_provision","early_base_subprovision")


def import_bundle(conn, bundle):
    from psycopg import sql
    from psycopg.types.json import Jsonb
    revision = bundle["revision_id"]

    def values(row):
        return [Jsonb(value) if isinstance(value, (dict,list)) and key!="sub_path" else value for key,value in row.items()]

    def insert(table, data):
        if not data:
            return
        keys = list(data[0])
        query = sql.SQL("INSERT INTO constitution.{} ({}) VALUES ({})").format(sql.Identifier(table),
            sql.SQL(",").join(map(sql.Identifier, keys)), sql.SQL(",").join(sql.Placeholder() for _ in keys))
        with conn.cursor() as cursor:
            cursor.executemany(query, [values(row) for row in data])

    with conn.transaction():
        migrate(conn)
        if conn.execute("SELECT 1 FROM constitution.dataset_revision WHERE revision_id=%s", (revision,)).fetchone():
            # Re-running an older bundle must not silently roll the active dataset backwards.
            return {"revision_id":revision,"imported":False,"counts":bundle["header"]["counts"]}
        for digest, asset in bundle["assets"].items():
            if not conn.execute("SELECT 1 FROM constitution.asset WHERE sha256=%s", (digest,)).fetchone():
                raw = Path(asset["path"]).read_bytes()
                if sha(raw) != digest:
                    raise ValueError("Source changed between validation and import")
                conn.execute("INSERT INTO constitution.asset VALUES (%s,%s,%s)", (digest,asset["media_type"],raw))
        insert("dataset_revision", [{"revision_id":revision, **bundle["header"]}])
        for table in ORDER:
            insert(table, [{"revision_id":revision, **row} for row in bundle["rows"].get(table, [])])
        conn.execute("INSERT INTO constitution.active_dataset VALUES (true,%s) ON CONFLICT(singleton) DO UPDATE SET revision_id=excluded.revision_id", (revision,))
    return {"revision_id":revision,"imported":True,"counts":bundle["header"]["counts"]}


def article_at(conn, article, incident_date, sub=None, revision=None):
    return conn.execute("SELECT constitution.article_at(%s,%s::date,%s::text[],%s)",
        (article,str(incident_date),sub or [],revision)).fetchone()[0]
