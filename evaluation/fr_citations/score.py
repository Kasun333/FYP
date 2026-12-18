"""Score a ranked CSV against a frozen split, enforcing source-case exclusions."""
import argparse
from collections import defaultdict
import csv
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_DATASET = ROOT / 'dataset/fundamental_rights/evaluation/citation_facts_v1'


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def metrics(ranking, relevant):
    if not relevant:
        raise ValueError('A scored query must have eligible labels')
    result = {f'recall@{k}': len(set(ranking[:k]) & relevant) / len(relevant) for k in (10, 20, 200)}
    result['mrr@10'] = next((1 / i for i, key in enumerate(ranking[:10], 1) if key in relevant), 0.)
    dcg = sum(1 / math.log2(i + 1) for i, key in enumerate(ranking[:10], 1) if key in relevant)
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(10, len(relevant)) + 1))
    result['ndcg@10'] = dcg / ideal
    return result


def score_run(rows, metadata, corpus, labels):
    ranks = defaultdict(dict)
    seen = defaultdict(set)
    for row in rows:
        qid, case_id = row['query_id'], row['case_id']
        if qid not in metadata:
            raise ValueError(f'Unknown query or wrong split: {qid}')
        if case_id not in corpus:
            raise ValueError(f'Target is not in the frozen corpus: {case_id}')
        if case_id in metadata[qid]['excluded_case_ids']:
            raise ValueError(f'Source/duplicate-case leakage: {qid} -> {case_id}. Apply exclusion masks BEFORE ranking.')
        rank = int(row['rank'])
        if rank < 1 or rank in ranks[qid] or case_id in seen[qid]:
            raise ValueError(f'Duplicate document/rank or invalid rank for {qid}')
        ranks[qid][rank] = case_id
        seen[qid].add(case_id)
    per_query = []
    for qid in sorted(metadata):
        ordering = sorted(ranks[qid])
        if ordering != list(range(1, len(ordering) + 1)):
            raise ValueError(f'Ranks must start at 1 and be contiguous: {qid}')
        ranking = [ranks[qid][r] for r in ordering]
        per_query.append({'query_id': qid, 'returned_cases': len(ranking), 'eligible_labels': len(labels[qid]),
                          **metrics(ranking, labels[qid])})
    if not per_query:
        raise ValueError('No queries in selected split')
    names = ('recall@10', 'recall@20', 'recall@200', 'mrr@10', 'ndcg@10')
    return {'query_count': len(per_query),
            'queries_with_no_results': sum(r['returned_cases'] == 0 for r in per_query),
            'macro_average': {k: sum(r[k] for r in per_query) / len(per_query) for k in names},
            'per_query': per_query,
            'interpretation': 'Citation recovery with incomplete silver labels, not exhaustive legal relevance. Graph leakage must be prevented by the retrieval pipeline; a result CSV cannot prove this.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path, help='CSV columns: query_id,case_id,rank (1-based; extra columns allowed)')
    parser.add_argument('--dataset', type=Path, default=DEFAULT_DATASET)
    parser.add_argument('--split', choices=['dev', 'test'], default='dev')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    metadata = {m['query_id']: m for m in read_jsonl(args.dataset / 'query_metadata.jsonl') if m['split'] == args.split}
    corpus = {c['case_id'] for c in read_jsonl(args.dataset / 'corpus.jsonl')}
    labels = defaultdict(set)
    with (args.dataset / args.split / 'qrels.tsv').open(encoding='utf-8') as stream:
        for line in stream:
            qid, _, target, relevance = line.split()
            if int(relevance) > 0:
                labels[qid].add(target)
    with args.run.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if not {'query_id', 'case_id', 'rank'} <= set(reader.fieldnames or []):
            raise ValueError('Expected CSV columns query_id,case_id,rank')
        result = score_run(list(reader), metadata, corpus, labels)
    result['split'] = args.split
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'per_query'}, indent=2))


if __name__ == '__main__':
    main()
