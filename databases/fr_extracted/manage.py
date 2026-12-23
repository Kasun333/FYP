"""Import and check the extracted FR judgments on the workspace PostgreSQL server."""
import argparse
from collections import Counter
import csv
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sys

import psycopg
from psycopg import sql

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / "dataset/fundamental_rights"
CONFIG = ROOT / "legislation/.local/postgresql.json"
DATABASE = "fr_research"
sys.path.insert(0, str(ROOT))
from extraction.schema import LegalExtraction
from extraction.citation_annotations import strip_citation_ids


# Columns are explicit for both COPY and the independent database readback.
COLUMNS = {
    "judgment": ("case_id case_name manifest_year case_identifier court court_level "
                 "judgment_date_text judgment_date case_type outcome extraction_path extraction_sha256 "
                 "pdf_path clean_text_path source_url pdf_sha256 clean_text_sha256"),
    "judge": "case_id ordinal name",
    "party": "case_id role ordinal name",
    "counsel": "case_id ordinal appearance",
    "hearing": "case_id ordinal hearing_date_text",
    "procedural_history": "case_id ordinal event",
    "fact": "case_id ordinal fact",
    "legal_issue": "case_id ordinal issue holding",
    "law": "case_id ordinal statute application",
    "law_provision": "case_id law_ordinal ordinal provision",
    "case_citation": "case_id ordinal case_name citation treatment",
    "other_authority": "case_id ordinal authority",
}


def parse_date(value):
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def project(path, manifest, rows):
    raw = path.read_bytes()
    data = LegalExtraction.model_validate_json(raw, strict=True)
    a = data.authority
    key = path.stem
    row = manifest[key]
    rows["judgment"].append((
        key, row["case_name"], int(row["year"]) if row["year"] else None,
        a.case_identifier, a.court, a.court_level, a.judgment_date, parse_date(a.judgment_date),
        a.case_type, a.outcome, path.relative_to(ROOT).as_posix(), sha256(strip_citation_ids(raw)).hexdigest(),
        row["pdf_path"], row["clean_text_path"], row["source_url"], row["pdf_sha256"], row["clean_text_sha256"],
    ))
    for table, values in (("judge", a.judges), ("counsel", a.counsel), ("hearing", a.hearing_dates),
                          ("procedural_history", a.procedural_history), ("fact", data.facts),
                          ("other_authority", a.other_authorities)):
        rows[table].extend((key, n, value) for n, value in enumerate(values, 1))
    for role, names in a.parties.model_dump().items():
        rows["party"].extend((key, role, n, name) for n, name in enumerate(names, 1))
    for n, item in enumerate(a.cases_cited, 1):
        rows["case_citation"].append((key, n, item.case_name, item.citation, item.treatment))
    for n, item in enumerate(data.legal_issues, 1):
        rows["legal_issue"].append((key, n, item.issue, item.holding))
    for n, law in enumerate(data.laws, 1):
        rows["law"].append((key, n, law.statute, law.application))
        rows["law_provision"].extend((key, n, i, v) for i, v in enumerate(law.sections, 1))


def load():
    rows = {table: [] for table in COLUMNS}
    with (SOURCE / "manifest.csv").open(encoding="utf-8-sig", newline="") as stream:
        manifest = {}
        for record in csv.DictReader(stream):
            key = record["case_id"]
            if key in manifest:
                raise ValueError(f"Duplicate manifest case ID {key}")
            manifest[key] = record
    for path in sorted((SOURCE / "extracted").glob("*.json")):
        try:
            project(path, manifest, rows)
        except (KeyError, ValueError) as exc:
            raise ValueError(f"Cannot import {path.name}: {exc}") from exc
    if not rows["judgment"]:
        raise ValueError(f"No extractions in {SOURCE / 'extracted'}")
    return rows


def ensure_database(config):
    with psycopg.connect(**{**config, "dbname": "postgres"}, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(19780907, 20)")
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DATABASE,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8'").format(sql.Identifier(DATABASE)))


def schema(conn, install):
    script = (HERE / "schemas/fr/schema.sql").read_text(encoding="utf-8")
    digest = sha256(script.encode()).hexdigest()
    if not conn.execute("SELECT to_regnamespace('fr')").fetchone()[0] and install:
        conn.execute(script)
        conn.execute("INSERT INTO fr.schema_version VALUES (1, %s)", (digest,))
    if conn.execute("SELECT version, checksum FROM fr.schema_version").fetchall() != [(1, digest)]:
        raise RuntimeError("Unrecognized FR schema version or checksum")


def table_fields(table):
    return sql.Identifier("fr", table), sql.SQL(", ").join(map(sql.Identifier, COLUMNS[table].split()))


def import_rows(conn, rows):
    # Only replace a case when its extraction or manifest metadata changed.
    table, fields = table_fields("judgment")
    existing = {r[0]: r for r in conn.execute(sql.SQL("SELECT {} FROM {}").format(fields, table))}
    changed = {r[0] for r in rows["judgment"] if existing.get(r[0]) != r}
    if changed:
        conn.execute("DELETE FROM fr.judgment WHERE case_id = ANY(%s)", (sorted(changed),))
        with conn.cursor() as cur:
            for name, records in rows.items():
                table, fields = table_fields(name)
                with cur.copy(sql.SQL("COPY {} ({}) FROM STDIN").format(table, fields)) as copy:
                    for record in records:
                        if record[0] in changed:
                            copy.write_row(record)
    return len(changed)


def verify(conn, rows):
    for name, expected in rows.items():
        table, fields = table_fields(name)
        actual = Counter(conn.execute(sql.SQL("SELECT {} FROM {}").format(fields, table)))
        if actual != Counter(expected):
            raise ValueError(f"Database/source mismatch in fr.{name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("import", "verify"))
    action = parser.parse_args().action
    rows = load()
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    install = action == "import"
    if install:
        ensure_database(config)
    with psycopg.connect(**{**config, "dbname": DATABASE}) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(19780907, 21)")
        schema(conn, install)
        changed = import_rows(conn, rows) if install else 0
        verify(conn, rows)
    print(json.dumps({"database": DATABASE, "changed_cases": changed,
                      "verified_rows": {t: len(r) for t, r in rows.items()}}, indent=2))


if __name__ == "__main__":
    main()
