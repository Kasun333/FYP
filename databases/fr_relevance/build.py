"""Build and verify an all-years, full-facts pool without external API calls."""
import argparse
from collections import Counter
import json

import numpy as np
from psycopg.types.json import Jsonb

from evaluation.fr_citations.build_dataset import duplicate_groups
from retrieval.service import SearchEngine, rank_scores, bm25, manage, RRF_K, TOP_K
from .store import HERE, connect, digest

METHODS = ("bm25", "bge", "hybrid")
QUERY_FIELDS = "case_id,facts,excluded_case_ids"
RESULT_FIELDS = "query_id,result_id,bm25_rank,bm25_score,bge_rank,bge_score,hybrid_rank,hybrid_score"


def query_rows(engine):
    # Reuse the citation benchmark's duplicate policy, without importing any labels.
    cases = {}
    fields = manage.COLUMNS["judgment"].split()
    for values in manage.load()["judgment"]:
        row = dict(zip(fields, values, strict=True))
        key = row["case_id"]
        cases[key] = {
            "data": {"facts": engine.cases[key]["facts"].split("\n"),
                     "authority": {"case_identifier": row["case_identifier"], "court": row["court"]}},
            "identity": {"pdf_sha256": row["pdf_sha256"]},
        }
    if set(cases) != engine.known_ids:
        raise ValueError("The indexed cases do not cover the extracted collection")
    groups, _ = duplicate_groups(cases)
    return [(k, engine.cases[k]["facts"], sorted(groups[k])) for k in engine.case_ids]


def pool(case_ids, query_id, excluded, lexical, dense):
    """Pool by directed pair. Keep only actual top-25 memberships and scores."""
    merged = {}
    for i, method in enumerate(METHODS):
        hits = rank_scores(case_ids, None if method == "bge" else lexical,
                           None if method == "bm25" else dense, method, excluded)
        if len(hits) != TOP_K:
            raise ValueError(f"{query_id} has only {len(hits)} results for {method}")
        for hit in hits:
            key = hit["case_id"]
            if key in excluded or key == query_id:
                raise ValueError(f"Excluded result {key} in {query_id}")
            fields = merged.setdefault(key, [None] * 6)
            fields[2*i:2*i+2] = [hit["rank"], hit["score"]]
    return [(query_id, key, *fields) for key, fields in sorted(merged.items())]


def collect(engine, queries):
    results = []
    for i, (key, facts, excluded) in enumerate(queries):
        if engine.case_ids[i] != key or engine.cases[key]["facts"] != facts:
            raise ValueError("Query does not match its indexed vector")
        # Query text equals the indexed text. Reuse its normalized full case vector.
        # No interactive query length limit, year filter or additional inference.
        lexical = engine.lexical.get_scores(bm25.tokenize(facts))
        dense = np.clip(engine.matrix @ engine.matrix[i], -1., 1.)
        results.extend(pool(engine.case_ids, key, excluded, lexical, dense))
        if (i+1) % 100 == 0 or i+1 == len(queries):
            print(f"Ranked {i+1}/{len(queries)} queries", flush=True)
    engine._check_current()
    return results


def save(db, recipe, queries, results, verify_only):
    key = digest([recipe, queries, results])
    with db.transaction():
        if not verify_only:
            db.execute("SELECT pg_advisory_xact_lock(19780907, 61)")
            db.execute((HERE / "schema.sql").read_text(encoding="utf8"))
            new = db.execute("""INSERT INTO fr_relevance.dataset(dataset_id,recipe)
                VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING dataset_id""",
                (key, Jsonb(recipe))).fetchone()
            if new:
                for table, fields, rows in (("query", QUERY_FIELDS, queries),
                                           ("result", RESULT_FIELDS, results)):
                    with db.cursor().copy(f"COPY fr_relevance.{table}(dataset_id,{fields}) FROM STDIN") as copy:
                        for row in rows:
                            copy.write_row((key, *row))
        stored = db.execute("SELECT recipe FROM fr_relevance.dataset WHERE dataset_id=%s", (key,)).fetchone()
        if stored != (recipe,):
            raise ValueError("No matching frozen dataset. Check the active indexes and build first.")
        actual_q = db.execute(f"SELECT {QUERY_FIELDS} FROM fr_relevance.query WHERE dataset_id=%s",
                              (key,)).fetchall()
        actual_r = db.execute(f"SELECT {RESULT_FIELDS} FROM fr_relevance.result WHERE dataset_id=%s",
                              (key,)).fetchall()
        if sorted(actual_q) != sorted(queries) or sorted(actual_r) != sorted(results):
            raise ValueError("Readback differs from the calculated queries or rankings")
    return key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Recompute and compare without saving")
    args = parser.parse_args()
    engine = SearchEngine()
    queries = query_rows(engine)
    results = collect(engine, queries)
    recipe = dict(indexes=engine.build_ids, methods=list(METHODS), top_k=TOP_K,
                  rrf_k=RRF_K, through_year=None, text="full ordered facts",
                  exclude="source and duplicate_groups family")
    with connect() as db:
        key = save(db, recipe, queries, results, args.verify)
    sizes = Counter(row[0] for row in results)
    print(json.dumps(dict(dataset_id=key, queries=len(queries), pairs=len(results),
                          per_method=len(queries)*TOP_K, smallest_pool=min(sizes.values()),
                          largest_pool=max(sizes.values()),
                          sources_with_duplicates=sum(len(row[2])>1 for row in queries)), indent=2))


if __name__ == "__main__":
    main()
