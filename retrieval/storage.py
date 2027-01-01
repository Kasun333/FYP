"""Read the published FR snapshot on Neon or an explicitly selected local copy."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os

from psycopg import sql

from databases.fr_extracted import build_bm25 as bm25, manage
from databases.fr_relevance import store


def database_source():
    source = os.environ.get("FR_RETRIEVAL_SOURCE", "neon").strip().lower()
    if source not in ("neon", "local"):
        raise ValueError("FR_RETRIEVAL_SOURCE must be neon or local")
    return source


@contextmanager
def read_connection(source):
    connect = {"neon": store.connect, "local": store.connect_local}[source]
    # Both connectors use autocommit. A transaction pins the pooled connection
    # and keeps source checks, view reads and vectors in the same snapshot.
    with connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        conn.execute("SET LOCAL DateStyle = 'ISO, YMD'")
        yield conn


def row_digest(rows):
    """Match PostgreSQL json_build_array for the source text, integers and ISO dates."""
    hashes = (sha256(json.dumps(row, ensure_ascii=False, default=str).encode()).digest()
              for row in rows)
    return sha256(b"".join(sorted(hashes))).digest()


def verify_source(conn):
    # Compare every projected source column, including duplicates, without
    # transferring all facts, issues and citations for each interactive search.
    rows = manage.load()
    checks = []
    for name in rows:
        table, fields = manage.table_fields(name)
        checks.append(sql.SQL("""
            (SELECT sha256(coalesce(string_agg(h, ''::bytea ORDER BY h), ''::bytea))
             FROM (SELECT sha256(convert_to(json_build_array({})::text, 'UTF8')) AS h
                   FROM {}) AS hashes)
        """).format(fields, table))
    actual = conn.execute(sql.SQL("SELECT ") + sql.SQL(", ").join(checks)).fetchone()
    for (name, entries), digest in zip(rows.items(), actual, strict=True):
        if row_digest(entries) != digest:
            raise ValueError(f"Database/source mismatch in fr.{name}")


def neon_bm25(conn, build_id, expected_hash):
    """Load the exact published JSON bytes without depending on a local index file."""
    bm25.schema(conn)
    row = conn.execute("SELECT content FROM retrieval.bm25_artifact WHERE build_id=%s",
                       (build_id,), binary=True).fetchone()
    if not row or sha256(row[0]).hexdigest() != expected_hash:
        raise ValueError("Missing or corrupt Neon BM25 artifact")
    payload = json.loads(row[0])
    if payload["build_id"] != build_id:
        raise ValueError("BM25 artifact build ID mismatch")
    documents = conn.execute("""
        SELECT ordinal, case_id, extraction_sha256, facts_sha256, tokens_sha256, token_count
        FROM retrieval.bm25_document WHERE build_id = %s ORDER BY ordinal
    """, (build_id,)).fetchall()
    if documents != bm25.mapping(payload):
        raise ValueError("BM25 database/artifact document mapping mismatch")
    return payload, bm25.restore_index(payload)
