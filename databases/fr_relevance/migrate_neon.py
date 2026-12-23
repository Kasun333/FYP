"""Copy only fr_relevance from local PostgreSQL to an empty Neon namespace."""
import argparse
from contextlib import nullcontext
from hashlib import sha256

import psycopg
from .store import HERE, connect, connect_local

# Binary COPY preserves timestamps, arrays, JSONB and floating point scores.
# Generated relevance text is calculated by the destination and checked below.
TABLES = {
    "dataset": ("dataset_id", "created_at,recipe"),
    "query": ("dataset_id,case_id", "facts,excluded_case_ids"),
    "result": ("dataset_id,query_id,result_id",
               "bm25_rank,bm25_score,bge_rank,bge_score,hybrid_rank,hybrid_score"),
    "protocol": ("protocol_id", "model,settings"),
    "label": ("dataset_id,query_id,result_id,protocol_id",
              "grade,justification,response_id,token_usage,labeled_at"),
}


def fingerprint(db, table, fields, order, output=None):
    checksum = sha256()
    command = (f"COPY (SELECT {fields} FROM fr_relevance.{table} ORDER BY {order}) "
               "TO STDOUT (FORMAT BINARY)")
    with db.cursor().copy(command) as reader:
        for block in reader:
            checksum.update(block)
            if output is not None:
                output.write(block)
    return checksum.digest()


def migrate(source, target, verify_only):
    with source.transaction(), target.transaction():
        source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        for lock in (61, 62):
            if not source.execute("SELECT pg_try_advisory_xact_lock(19780907,%s)", (lock,)).fetchone()[0]:
                raise RuntimeError("Wait for the local build or labeling job to finish")
        if verify_only:
            target.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        elif target.execute("SELECT to_regnamespace('fr_relevance')").fetchone()[0] is not None:
            raise RuntimeError("Neon already has fr_relevance. Use --verify to compare without writing.")
        else:
            target.execute((HERE / "schema.sql").read_text(encoding="utf8"))
        for table, (keys, data) in TABLES.items():
            fields = keys + "," + data
            order = ",".join(f'{key} COLLATE "C"' for key in keys.split(","))
            command = f"COPY fr_relevance.{table} ({fields}) FROM STDIN (FORMAT BINARY)"
            with (nullcontext() if verify_only else target.cursor().copy(command)) as writer:
                expected = fingerprint(source, table, fields, order, writer)
            if fingerprint(target, table, fields, order) != expected:
                raise ValueError(f"Stored row mismatch in {table}")
            count = target.execute(f"SELECT count(*) FROM fr_relevance.{table}").fetchone()[0]
            print(f"Verified {table}: {count:,}", flush=True)
        for db in (source, target):
            if db.execute("""SELECT count(*) FROM fr_relevance.label
                WHERE relevance IS DISTINCT FROM
                (ARRAY['not relevant','partially relevant','relevant','highly relevant'])[grade+1]"""
                          ).fetchone()[0]:
                raise ValueError("Generated relevance text mismatch")
        if not target.execute("""SELECT (SELECT count(*) FROM fr_relevance.pairs)
            = (SELECT count(*) FROM fr_relevance.result)""").fetchone()[0]:
            raise ValueError("Incomplete pairs view")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--copy", action="store_true", help="Initialize a new Neon schema")
    action.add_argument("--verify", action="store_true", help="Compare current snapshots, read only")
    args = parser.parse_args()
    with connect_local() as source, connect() as target:
        migrate(source, target, args.verify)
    print("Neon copy committed." if args.copy else "Snapshots match.")


if __name__ == "__main__":
    try:
        main()
    except psycopg.Error as exc:
        raise SystemExit(f"PostgreSQL error {type(exc).__name__} ({exc.sqlstate}).") from None
