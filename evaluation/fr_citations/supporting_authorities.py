"""Derive and score a supporting-authority silver benchmark from citation_facts_v1.

Treatment is relative to the source judgment, not to a claimant's preferred result.
No existing benchmark, extraction, review sheet or database is modified.
"""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from evaluation.fr_citations.build_dataset import csv_bytes, encoded
from evaluation.fr_citations.score import read_jsonl, score_run

BASE = ROOT / 'dataset/fundamental_rights/evaluation/citation_facts_v1'
DEFAULT_OUTPUT = BASE.parent / 'supporting_authorities_v1'
SUPPORT = {'followed', 'applied', 'approved'}
NON_SUPPORT = {'distinguished', 'doubted', 'disapproved', 'overruled'}


def treatment_class(treatments):
    values = {t.strip().lower() for t in treatments}
    if (values & SUPPORT and values & NON_SUPPORT) or values - SUPPORT - NON_SUPPORT - {'cited'}:
        return 'ambiguous_needs_review'
    if values & SUPPORT:
        return 'support_proxy'
    if values & NON_SUPPORT:
        return 'non_support_proxy'
    return 'unjudged'


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def verify_frozen(path):
    manifest = json.loads((path / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['outputs'].items():
        if sha256((path / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f'Frozen benchmark file was modified: {path / name}. Preserve reviews and create a new version.')
    return manifest


def derive(base):
    verify_frozen(base)
    metadata = {m['query_id']: m for m in read_jsonl(base / 'query_metadata.jsonl')}
    queries = {q['query_id']: q for split in ('dev', 'test') for q in read_jsonl(base / split / 'queries.jsonl')}
    labels, positive_queries = [], set()
    for row in read_csv(base / 'qrels.csv'):
        row = dict(row)
        for key in ('treatments', 'source_citation_ordinals', 'resolution_methods'):
            row[key] = json.loads(row[key])
        kind = treatment_class(row['treatments'])
        row.update(label_class=kind, relevance=1 if kind == 'support_proxy' else 0 if kind == 'non_support_proxy' else None,
                   label_type='treatment_silver', review_status='pending_human_review')
        labels.append(row)
        if kind == 'support_proxy':
            positive_queries.add(row['query_id'])
    if not positive_queries:
        raise ValueError('No queries with eligible supporting labels')
    by_query = defaultdict(list)
    for row in labels:
        by_query[row['query_id']].append(row)
    selected = []
    for qid in sorted(positive_queries):
        m = dict(metadata[qid])
        m['original_citation_label_count'] = m['eligible_label_count']
        m['eligible_label_count'] = sum(r['label_class'] == 'support_proxy' for r in by_query[qid])
        m['label_policy'] = 'followed/applied/approved; unverified treatment proxy'
        selected.append(m)
    included_labels = [r for r in labels if r['query_id'] in positive_queries]
    counts = Counter(r['label_class'] for r in included_labels)
    summary = {'task': 'retrieve authorities supporting the source judgment, using extracted treatment proxies',
               'queries': len(selected), 'splits': dict(Counter(m['split'] for m in selected)),
               'indexed_corpus_cases': len(read_jsonl(base / 'corpus.jsonl')),
               'supporting_positive_labels': counts['support_proxy'],
               'non_support_proxy_labels': counts['non_support_proxy'],
               'unjudged_cited_labels': counts['unjudged'],
               'ambiguous_labels': counts['ambiguous_needs_review'],
               'excluded_queries_without_known_support': len(metadata) - len(selected),
               'all_original_treatment_label_counts': dict(Counter(r['label_class'] for r in labels)),
               'human_reviewed_labels': 0, 'human_reviewed_queries': 0,
               'split_policy': 'Inherited unchanged from citation_facts_v1; no reshuffle',
               'candidate_policy': 'Original corpus and source-family masks, including non-support and unjudged cases',
               'limitations': ['Treatment extraction is unverified.', 'Support for a judgment is not support for a particular litigant.',
                              'A distinguished case may still support a different proposition.',
                              'Cited-only and uncited pairs are unjudged, not negative.',
                              'Facts-only queries may omit the proposition for which a case was cited.',
                              'Queries retain copied source wording.']}
    def jsonl(rows):
        return ''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in rows).encode('utf-8')
    files = {name: (base / name).read_bytes() for name in ('corpus.jsonl', 'index_snapshot.json', 'graph_policy.json')}
    files.update({'summary.json': encoded(summary), 'query_metadata.jsonl': jsonl(selected),
                  'candidate_masks.jsonl': jsonl([r for r in read_jsonl(base / 'candidate_masks.jsonl') if r['query_id'] in positive_queries])})
    fields = ['query_id', 'case_id', 'relevance', 'label_class', 'treatments', 'source_citation_ordinals',
              'resolution_methods', 'label_type', 'review_status']
    files['treatment_labels.csv'] = csv_bytes(included_labels, fields)
    files['all_original_treatment_labels.csv'] = csv_bytes(labels, fields)
    files['qrels.csv'] = csv_bytes([r for r in included_labels if r['relevance'] is not None], fields)
    excluded = [{'query_id': qid, 'source_case_id': m['source_case_id'], 'original_split': m['split'],
                 'reason': 'no_known_support_positive; does not establish that supporting authorities do not exist'}
                for qid, m in metadata.items() if qid not in positive_queries]
    files['excluded_queries.csv'] = csv_bytes(excluded, ['query_id', 'source_case_id', 'original_split', 'reason'])
    for split in ('dev', 'test'):
        ids = {m['query_id'] for m in selected if m['split'] == split}
        files[f'{split}/queries.jsonl'] = jsonl([queries[qid] for qid in sorted(ids)])
        files[f'{split}/qrels.tsv'] = ''.join(f"{r['query_id']}\t0\t{r['case_id']}\t{r['relevance']}\n"
                                             for r in included_labels if r['query_id'] in ids and r['relevance'] is not None).encode()
    review = []
    for m in selected:
        qid = m['query_id']
        review.append({'query_id': qid, 'source_case_id': m['source_case_id'], 'split': m['split'],
                       'query_text': queries[qid]['text'],
                       'supporting_case_ids': [r['case_id'] for r in by_query[qid] if r['label_class'] == 'support_proxy'],
                       'non_support_case_ids': [r['case_id'] for r in by_query[qid] if r['label_class'] == 'non_support_proxy'],
                       'unjudged_case_ids': [r['case_id'] for r in by_query[qid] if r['relevance'] is None],
                       'review_status': 'pending_human_review', 'reviewer': '', 'comments': ''})
    files['review_queue.csv'] = csv_bytes(review, list(review[0]))
    pair_review = [{**r, 'source_case_id': metadata[r['query_id']]['source_case_id'],
                    'human_support_class': '', 'supporting_proposition': '', 'evidence_location': '', 'reviewer': '', 'comments': ''}
                   for r in included_labels]
    files['label_review_queue.csv'] = csv_bytes(pair_review, fields + ['source_case_id', 'human_support_class',
                                              'supporting_proposition', 'evidence_location', 'reviewer', 'comments'])
    # Independent invariants: original queries/splits/masks unchanged, positives indexed.
    corpus = {r['case_id'] for r in read_jsonl(base / 'corpus.jsonl')}
    for m in selected:
        assert m['split'] == metadata[m['query_id']]['split']
        assert m['eligible_label_count'] > 0
        assert m['excluded_case_ids'] == metadata[m['query_id']]['excluded_case_ids']
    for r in included_labels:
        assert r['case_id'] in corpus and r['case_id'] not in metadata[r['query_id']]['excluded_case_ids']
    input_files = ['manifest.json', 'qrels.csv', 'query_metadata.jsonl', 'corpus.jsonl', 'index_snapshot.json',
                   'graph_policy.json', 'candidate_masks.jsonl', 'dev/queries.jsonl', 'test/queries.jsonl']
    manifest = {'format_version': 1, 'recipe': 'supporting-treatment-v1',
                'builder_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
                'base_dataset': base.relative_to(ROOT).as_posix(),
                'inputs': {name: sha256((base / name).read_bytes()).hexdigest() for name in input_files},
                'outputs': {name: sha256(raw).hexdigest() for name, raw in files.items()}}
    return files, manifest, summary


def treatment_metrics(ranking, labels, k):
    top = ranking[:k]
    counts = Counter(labels.get(case_id, 'unjudged') for case_id in top)
    positive, negative = counts['support_proxy'], counts['non_support_proxy']
    judged = positive + negative
    return {'returned': len(top), 'support_proxy': positive, 'non_support_proxy': negative,
            'unjudged_or_ambiguous': len(top) - judged,
            'judged_support_fraction': positive / judged if judged else None,
            'judgment_coverage': judged / len(top) if top else None,
            'non_support_fraction_of_returned': negative / len(top) if top else None}


def evaluate(dataset, run_path, split):
    verify_frozen(dataset)
    metadata = {m['query_id']: m for m in read_jsonl(dataset / 'query_metadata.jsonl') if m['split'] == split}
    corpus = {r['case_id'] for r in read_jsonl(dataset / 'corpus.jsonl')}
    treatment, positive = defaultdict(dict), defaultdict(set)
    for r in read_csv(dataset / 'treatment_labels.csv'):
        if r['query_id'] in metadata:
            treatment[r['query_id']][r['case_id']] = r['label_class']
            if r['label_class'] == 'support_proxy':
                positive[r['query_id']].add(r['case_id'])
    rows = read_csv(run_path)
    # Reuse strict split/rank/corpus/source-family validation and zero-result handling.
    result = score_run(rows, metadata, corpus, positive)
    result['split'] = split
    result['interpretation'] = ('Support-treatment proxy recovery, not verified supporting-authority precision. '
                                'Always read judged support fraction together with judgment coverage. '
                                'Unknown/uncited results are not negative. Graph leakage must be prevented by the pipeline.')
    ranking = defaultdict(list)
    for row in rows:
        ranking[row['query_id']].append((int(row['rank']), row['case_id']))
    totals = {k: Counter() for k in (10, 20, 200)}
    for r in result['per_query']:
        qid = r['query_id']
        ordered = [case_id for _, case_id in sorted(ranking[qid])]
        for k in totals:
            m = treatment_metrics(ordered, treatment[qid], k)
            r[f'treatment@{k}'] = m
            totals[k].update({key: m[key] for key in ('returned', 'support_proxy', 'non_support_proxy', 'unjudged_or_ambiguous')})
    pooled = {}
    for k, counts in totals.items():
        p, n, total = counts['support_proxy'], counts['non_support_proxy'], counts['returned']
        pooled[f'@{k}'] = {**dict(counts), 'judged_support_fraction': p / (p+n) if p+n else None,
                           'judgment_coverage': (p+n) / total if total else None,
                           'non_support_fraction_of_returned': n / total if total else None}
    result['pooled_treatment_metrics'] = pooled
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['build', 'verify', 'score'])
    parser.add_argument('--base', type=Path, default=BASE)
    parser.add_argument('--dataset', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--run', type=Path)
    parser.add_argument('--split', choices=['dev', 'test'], default='dev')
    parser.add_argument('--metrics-output', type=Path)
    args = parser.parse_args()
    if args.action == 'score':
        if args.run is None:
            parser.error('score requires --run')
        result = evaluate(args.dataset, args.run, args.split)
        if args.metrics_output:
            args.metrics_output.write_bytes(encoded(result))
        print(json.dumps({k: v for k, v in result.items() if k != 'per_query'}, indent=2))
        return
    files, manifest, summary = derive(args.base.resolve())
    if args.action == 'verify':
        assert verify_frozen(args.dataset) == manifest, 'Builder/base dataset changed'
    else:
        output = args.dataset.resolve()
        if output.exists():
            raise ValueError('Refusing to overwrite an existing benchmark or review sheet')
        output.parent.mkdir(parents=True, exist_ok=True)
        staging = output.parent / (output.name + '_staging_' + uuid4().hex)
        staging.mkdir()
        for name, raw in {**files, 'manifest.json': encoded(manifest)}.items():
            path = staging / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        staging.rename(output)
    print(json.dumps({'action': args.action, **summary}, indent=2))


if __name__ == '__main__':
    main()
