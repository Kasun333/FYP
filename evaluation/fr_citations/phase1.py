"""Collect all three Phase 1 rankings in a single read-only index snapshot."""
import csv
import json
import time
from hashlib import sha256
from pathlib import Path

import numpy as np
from retrieval.service import SearchEngine, TOP_K, RRF_K, rank_scores, validate_query, validate_year

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'dataset/fundamental_rights/evaluation/citation_facts_v1'
OUT = ROOT / 'results' / 'phase 1 reteival' / 'citation_facts_v1'


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def read_inputs():
    snapshot = json.loads((BASE / 'index_snapshot.json').read_text(encoding='utf8'))
    with (BASE / 'review_queue.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    masks = {r['query_id']: r['excluded_case_ids'] for r in
             map(json.loads, (BASE / 'candidate_masks.jsonl').read_text(encoding='utf8').splitlines())}
    assert len(rows) == len(masks) and {r['query_id'] for r in rows} == set(masks)
    return snapshot, rows, masks


def collect():
    snapshot, rows, masks = read_inputs()
    engine = SearchEngine()
    for name in ('bge', 'bm25'):
        assert engine.build_ids[name] == snapshot['indexes'][name]['build_id']
        assert engine.known_ids == set(snapshot['indexes'][name]['cases'])
    # Keep a restartable cache of query vectors outside Git. Never read labels
    # or treatments to construct the query, score cases, or select ranks.
    cache = ROOT / 'legislation/.local/phase1_queries' / engine.build_ids['bge']
    cache.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    for i, row in enumerate(rows, 1):
        text = row['query_text'].strip()
        path = cache / (sha256(text.encode()).hexdigest() + '.json')
        if not path.exists():
            v, chunks = engine._query_vector(text)
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps([v.tolist(), chunks]), encoding='utf8')
            temp.replace(path)
        if i in (1, 5, 10) or i % 25 == 0 or i == len(rows):
            print(f'Encoded {i}/{len(rows)} in {time.monotonic() - start:.1f}s', flush=True)
    return engine, rows, masks, cache


def run():
    engine, rows, masks, cache = collect()
    runs, sources = [], []
    for i, row in enumerate(rows, 1):
        qid, source = row['query_id'], row['source_case_id']
        text, excluded = validate_query(row['query_text'], 'hybrid', masks[qid], engine.known_ids)
        assert source in excluded
        case = engine.cases[source]
        year = case['judgment_year'] or case['year']
        validate_year(year)
        assert year is not None
        path = cache / (sha256(text.encode()).hexdigest() + '.json')
        values, chunks = json.loads(path.read_text(encoding='utf8'))
        vector = np.asarray(values, dtype=np.float64)
        assert vector.shape == (1024,) and abs(np.linalg.norm(vector) - 1.) < 1e-7
        engine.query_cache.clear()
        engine.query_cache[text] = (vector, chunks)
        ids, bm, dense, _, count = engine._component_scores(text, 'hybrid', excluded, year)
        assert len(ids) == count and not excluded.intersection(ids)
        assert all(engine.cases[k]['judgment_year'] <= year for k in ids)
        sources.append(dict(query_id=qid, source_case_id=source, split=row['split'], through_year=year,
                            year_basis='judgment' if case['judgment_year'] else 'catalogue',
                            eligible_cases=count, excluded_case_ids=json.dumps(sorted(excluded))))
        for mode in ('bm25', 'bge', 'hybrid'):
            ranks = rank_scores(ids, None if mode == 'bge' else bm,
                                 None if mode == 'bm25' else dense, mode, excluded)
            if i == 1:
                # Verify the batch path against the ordinary UI service.
                live = engine.search(text, mode, masks[qid], year)
                assert [(x['case_id'], x['score']) for x in ranks] == [
                    (x['case_id'], x['score']) for x in live['results']]
            for hit in ranks:
                runs.append(dict(query_id=qid, method=mode, **hit,
                                 judgment_year=engine.cases[hit['case_id']]['judgment_year']))
        if i % 50 == 0:
            print(f'Ranked {i}/{len(rows)}', flush=True)
    engine._check_current()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [('rankings.csv', runs), ('query_scope.csv', sources)]:
        with (OUT / name).open('w', encoding='utf8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(data[0]), lineterminator='\n')
            writer.writeheader()
            writer.writerows(data)
    inputs = [BASE / p for p in ('review_queue.csv','candidate_masks.jsonl','corpus.jsonl','index_snapshot.json')]
    inputs += [BASE.parent / 'supporting_authorities_v1/review_queue.csv',
               ROOT / 'retrieval/service.py', Path(__file__).resolve(),
               OUT / 'rankings.csv', OUT / 'query_scope.csv']
    manifest = dict(builds=engine.build_ids, top_k=TOP_K, rrf_k=RRF_K,
                    corpus_size=len(engine.case_ids), queries=len(rows), results=len(runs),
                    sha256={p.relative_to(ROOT).as_posix(): fingerprint(p) for p in inputs})
    (OUT / 'run.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf8')
    print('Saved', len(runs), 'ranked results for', len(rows), 'queries.')


if __name__ == '__main__':
    run()
