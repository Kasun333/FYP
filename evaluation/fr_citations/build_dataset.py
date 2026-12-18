"""Build a frozen, facts-only citation-recovery benchmark; never mutate source data.

The default candidate pool is the existing indexed collection, excluding each
query's source/duplicate family. This is a retrospective collection benchmark,
not a simulation of the documents available at the source judgment's date.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from extraction.citation_annotations import strip_citation_ids

SOURCE = ROOT / 'dataset/fundamental_rights'
DEFAULT_OUTPUT = SOURCE / 'evaluation/citation_facts_v1'
RECIPE = 'facts-extractive-mmr-v1'
STOP = set('a an the and or but if as at by for from in into of on to with was were is are be been being it its this that these those he she they his her their them had has have not which who whom when where after before also then such would could should may shall can did do does'.split())
REPORT = re.compile(r'\b(?:SLLR-[\w-]+|(?:\d{1,4}\s+)?(?:Sri\s*L\.?\s*R\.?|S\.?\s*L\.?\s*R\.?|N\.?\s*L\.?\s*R\.?)\s*\d+)', re.I)
CASE_NUMBER = re.compile(r'\b(?:S\.?\s*C\.?|C\.?\s*A\.?|H\.?\s*C\.?)\s*[/()]?\s*(?:(?:F\.?\s*R\.?|TAB|Application|Appeal|Case|Nos?)\.?[\s/()]*)+\d[\d/(), -]*|\b(?:Application|Appeal|Case)\s+(?:Nos?\.?\s*)?\d{1,4}\s*/\s*\d{2,4}', re.I)
DECISION = re.compile(r'\b(?:the\s+)?(?:supreme\s+court|court\s+of\s+appeal|court)\s+(?:held|found|concluded|determined|ruled|declared|ordered|awarded|dismissed|allowed|granted)|\b(?:application|petition|appeal)\s+(?:was\s+|is\s+)?(?:dismissed|allowed)|\b(?:held|found)\s+that\s+(?:there|the)', re.I)
CASE_NAME = re.compile(r'\b[A-Z][\w.-]+\s+v(?:s)?\.\s+[A-Z]')
PRECEDENT_FINDING = re.compile(r'\bheld\s+(?!at\b|in\b|on\b|by\b|an?\b)[^.!?]*\b(?:contrary|unlawful|unconstitutional)\b', re.I)
EVENT = re.compile(r'\b(?:alleg\w*|claim\w*|complain\w*|challeng\w*|refus\w*|deni\w*|arrest\w*|detain\w*|deten\w*|assault\w*|tortur\w*|discrimin\w*|interdict\w*|dismiss\w*|terminat\w*|suspend\w*|evict\w*|pollut\w*|contaminat\w*|threat\w*|shortage\w*|deplet\w*|unlaw\w*|arbitrar\w*|fail\w*|promot\w*|withheld|protest\w*|restrict\w*|retir\w*)\b', re.I)


def sentence_spans(fact):
    """Keep honorifics/initials/abbreviations attached to the following words."""
    start = 0
    for match in re.finditer(r'(?<=[.!?])\s+(?=[A-Z"“])', fact):
        prefix = fact[:match.start()]
        if re.search(r'\b(?:Mr|Mrs|Ms|Dr|Prof|Rev|Hon|No|Nos|Rs|Ltd|Pvt|St|Jr|Sr|vs)\.$|\b(?:[A-Za-z]\.)+$', prefix, re.I):
            continue
        yield fact[start:match.start()]
        start = match.end()
    yield fact[start:]


def digest(raw):
    return sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def normalized(text):
    return ' '.join(re.findall(r'\w+', text.casefold()))


def words(text):
    return re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", text.lower())


def valid_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def extract_summary(facts, max_words=150):
    """Within-document MMR; labels, corpus statistics and authority never enter.

    Sentence/fact selection preserves exact source wording. Entire units with
    conventional report citations, case numbers/names or judicial dispositions
    are omitted rather than allowing those strings to disclose a target/outcome.
    """
    units, excluded = [], []
    for ordinal, fact in enumerate(facts, 1):
        # Short fact bullets remain intact; split long bullets at sentence ends.
        spans = [fact] if len(fact.split()) <= 75 else list(sentence_spans(fact))
        offset = 0
        for span in spans:
            start = fact.find(span, offset)
            offset = start + len(span)
            text = ' '.join(span.split())
            reason = ('citation_or_case_identifier' if REPORT.search(text) or CASE_NUMBER.search(text) or CASE_NAME.search(text)
                      else 'judicial_decision_language' if DECISION.search(text) or PRECEDENT_FINDING.search(text)
                      else 'unit_exceeds_word_budget' if len(text.split()) > max_words
                      else 'too_short' if len(words(text)) < 5 else None)
            unit = {'fact_ordinal': ordinal, 'char_start': start, 'char_end': offset, 'text': text}
            if reason:
                excluded.append({**unit, 'reason': reason})
            elif text and not any(u['text'] == text for u in units):
                units.append(unit)
    if not units:
        return None, [], excluded
    token_sets = [set(words(u['text'])) - STOP for u in units]
    frequency = Counter(t for ts in token_sets for t in ts)
    salience = [sum(math.log1p(frequency[t]) for t in ts) / max(1, math.sqrt(len(ts)))
                for ts in token_sets]
    peak = max(salience) or 1
    event_scores = [min(1., len({m.group().lower()[:5] for m in EVENT.finditer(u['text'])}) / 3) for u in units]
    chosen, remaining = [], set(range(len(units)))
    count = 0
    while remaining:
        fitting = [i for i in remaining if count + len(units[i]['text'].split()) <= max_words]
        if not fitting:
            break
        def score(i):
            redundancy = max((len(token_sets[i] & token_sets[j]) / max(1, len(token_sets[i] | token_sets[j]))
                              for j in chosen), default=0)
            return (.25 * salience[i] / peak + .5 * event_scores[i] + .2 / (i + 1)
                    - .15 * len(units[i]['text'].split()) / max_words - .5 * redundancy)
        best = max(fitting, key=lambda i: (score(i), -i))
        chosen.append(best)
        remaining.remove(best)
        count += len(units[best]['text'].split())
    evidence = [units[i] for i in sorted(chosen)]
    return ' '.join(u['text'] for u in evidence), evidence, excluded


def duplicate_groups(cases):
    """Conservative exact fingerprints plus high-overlap fact five-grams."""
    keys = sorted(cases)
    parent = {k: k for k in keys}
    def find(k):
        while k != parent[k]:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    def join(a, b):
        a, b = find(a), find(b)
        parent[max(a, b)] = min(a, b)
    fingerprints = {}
    reasons = []
    shingles = {}
    for k in keys:
        c = cases[k]
        facts = normalized(' '.join(c['data']['facts']))
        docket = c['data']['authority'].get('case_identifier') or ''
        # Same court file across judgments belongs in one split, even at different dates.
        numbers = re.findall(r'(?<!\d)\d{1,4}\s*/\s*\d{2,4}(?!\d)', docket)
        court = normalized(c['data']['authority'].get('court') or '')
        tokens = facts.split()
        shingles[k] = {tuple(tokens[i:i+5]) for i in range(max(0, len(tokens)-4))}
        values = [('pdf', c['identity']['pdf_sha256']), ('facts', digest(facts.encode()))] if facts else []
        if court:
            values.extend(('court_docket', court + ':' + re.sub(r'\s', '', n)) for n in numbers)
        for kind, value in values:
            if not value:
                continue
            identity = (kind, value)
            if identity in fingerprints:
                other = fingerprints[identity]
                if other != k:
                    join(k, other)
                    reasons.append({'case_a': other, 'case_b': k, 'reason': kind})
            else:
                fingerprints[identity] = k
    for i, a in enumerate(keys):
        if len(shingles[a]) < 30:
            continue
        for b in keys[i+1:]:
            if min(len(shingles[a]), len(shingles[b])) < .85 * max(len(shingles[a]), len(shingles[b])):
                continue
            similarity = len(shingles[a] & shingles[b]) / max(1, len(shingles[a] | shingles[b]))
            if similarity >= .85:
                join(a, b)
                reasons.append({'case_a': a, 'case_b': b, 'reason': 'fact_5gram_jaccard', 'similarity': similarity})
    groups = defaultdict(list)
    for k in keys:
        groups[find(k)].append(k)
    return {k: groups[find(k)] for k in keys}, reasons


def snapshot_database():
    import psycopg
    config = json.loads((ROOT / 'legislation/.local/postgresql.json').read_text(encoding='utf-8'))
    indexes = {}
    with psycopg.connect(**{**config, 'dbname': 'fr_research', 'connect_timeout': 10}) as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        for name, view in [('bge', 'active_bge_case'), ('legalbert', 'active_legalbert_fact_case'), ('bm25', 'active_bm25_document')]:
            rows = conn.execute(f'SELECT build_id, case_id, extraction_sha256 FROM retrieval.{view} ORDER BY case_id').fetchall()
            if not rows or len({r[0] for r in rows}) != 1:
                raise ValueError(f'Missing or ambiguous current index: {name}')
            indexes[name] = {'build_id': rows[0][0], 'cases': {r[1]: r[2] for r in rows}}
        artifact = conn.execute('SELECT artifact_path, artifact_sha256 FROM retrieval.bm25_build WHERE build_id = %s',
                                (indexes['bm25']['build_id'],)).fetchone()
        path = ROOT / artifact[0]
        if digest(path.read_bytes()) != artifact[1]:
            raise ValueError('BM25 saved artifact checksum mismatch')
        indexes['bm25']['artifact_sha256'] = artifact[1]
    return {'captured_at_utc': datetime.now(timezone.utc).isoformat(), 'database': 'fr_research', 'indexes': indexes}


def load_sources(snapshot):
    resolution_path = SOURCE / 'citation_resolution/resolution.json'
    resolution = json.loads(resolution_path.read_text(encoding='utf-8'))
    identities = {c['case_id']: c for c in resolution['cases'] if c['has_extraction']}
    inputs = {resolution_path.relative_to(ROOT).as_posix(): digest(resolution_path.read_bytes())}
    cases = {}
    for path in sorted((SOURCE / 'extracted').glob('*.json')):
        raw = path.read_bytes()
        full_hash, base_hash = digest(raw), digest(strip_citation_ids(raw))
        identity = identities[path.stem]
        if (full_hash != identity['source_file_sha256'] or base_hash != identity['extraction_sha256']):
            raise ValueError(f'Stale citation registry: {path.stem}')
        inputs[path.relative_to(ROOT).as_posix()] = full_hash
        cases[path.stem] = {'data': json.loads(raw), 'identity': identity,
                            'extraction_sha256': base_hash, 'path': path.relative_to(ROOT).as_posix()}
    indexed = set.intersection(*(set(v['cases']) for v in snapshot['indexes'].values()))
    if not indexed:
        raise ValueError('No common indexed cases')
    for k in indexed:
        if k not in cases or any(v['cases'][k] != cases[k]['extraction_sha256'] for v in snapshot['indexes'].values()):
            raise ValueError(f'Index snapshot differs from extracted source: {k}')
    return cases, indexed, resolution, inputs


def assemble(snapshot):
    cases, indexed, resolution, inputs = load_sources(snapshot)
    groups, group_evidence = duplicate_groups(cases)
    citations = defaultdict(list)
    for r in resolution['citations']:
        citations[r['source_case_id']].append(r)
    queries, metadata, qrels, exclusions, omitted, source_audit = [], [], [], [], [], []
    for source_id in sorted(cases):
        case = cases[source_id]
        labels = defaultdict(list)
        source_date = valid_date(case['data']['authority'].get('judgment_date'))
        for r in citations[source_id]:
            target = r['cited_case_id']
            target_date = valid_date(cases[target]['data']['authority'].get('judgment_date')) if target in cases else None
            reason = ('outside_sri_lr_scope' if r['resolution_status'] == 'out_of_scope'
                      else 'unresolved_citation' if not target
                      else 'target_not_in_common_index' if target not in indexed
                      else 'self_or_same_case_family' if target in groups[source_id]
                      else 'target_judgment_after_source' if source_date and target_date and target_date > source_date
                      else None)
            if reason:
                exclusions.append({'source_case_id': source_id, 'ordinal': r['ordinal'], 'cited_case_id': target,
                                   'citation': r['citation'], 'reason': reason})
            else:
                labels[target].append(r)
        text, evidence, rejected = extract_summary(case['data']['facts']) if labels else (None, [], [])
        status = ('source_not_indexed' if source_id not in indexed else 'no_eligible_labels' if not labels
                  else 'no_safe_facts_summary' if not text else 'included')
        source_audit.append({'source_case_id': source_id, 'status': status, 'eligible_label_count': len(labels)})
        if status != 'included':
            continue
        query_id = 'FRQ-' + digest(source_id.encode())[:16]
        queries.append({'query_id': query_id, 'text': text})
        flags = ['not_human_reviewed', 'extractive_wording_overlap']
        if len(text.split()) < 80:
            flags.append('shorter_than_80_words')
        if rejected:
            flags.append('some_fact_units_omitted_by_safety_filters')
        if len(text.split()) < .25 * len(' '.join(case['data']['facts']).split()):
            flags.append('high_compression_review_key_facts')
        metadata.append({'query_id': query_id, 'source_case_id': source_id,
                         'source_judgment_date': case['data']['authority'].get('judgment_date'),
                         'source_report_year': int(source_id.split('-')[1]),
                         'group_id': groups[source_id][0], 'excluded_case_ids': groups[source_id],
                         'summary_method': RECIPE, 'word_count': len(text.split()),
                         'source_facts_word_count': len(' '.join(case['data']['facts']).split()),
                         'selected_fact_spans': evidence, 'quality_flags': flags,
                         'eligible_label_count': len(labels), 'review_status': 'pending_human_review'})
        for unit in rejected:
            omitted.append({'query_id': query_id, 'source_case_id': source_id, **unit})
        for target, refs in sorted(labels.items()):
            qrels.append({'query_id': query_id, 'case_id': target, 'relevance': 1,
                          'treatments': sorted({r['treatment'] for r in refs}),
                          'source_citation_ordinals': [r['ordinal'] for r in refs],
                          'resolution_methods': sorted({r['resolution_method'] for r in refs}),
                          'label_type': 'citation_silver', 'review_status': 'pending_human_review'})
    # Allocate groups by their latest source date, then report year and stable ID.
    grouped = defaultdict(list)
    for m in metadata:
        grouped[m['group_id']].append(m)
    def order(group):
        return max((m['source_judgment_date'] if valid_date(m['source_judgment_date']) else f"{m['source_report_year']:04d}-12-31", m['source_case_id']) for m in group)
    dev_groups, accumulated = set(), 0
    target_dev = max(1, round(.2 * len(metadata)))
    for group_id in sorted(grouped, key=lambda k: order(grouped[k])):
        if accumulated >= target_dev:
            break
        dev_groups.add(group_id)
        accumulated += len(grouped[group_id])
    for m in metadata:
        m['split'] = 'dev' if m['group_id'] in dev_groups else 'test'
    if len({m['split'] for m in metadata}) != 2:
        raise ValueError('Insufficient independent groups for dev/test')
    corpus = [{'case_id': k, 'extraction_path': cases[k]['path'],
               'extraction_sha256': cases[k]['extraction_sha256'],
               'facts_sha256': digest(encoded(cases[k]['data']['facts'])),
               'judgment_date': cases[k]['data']['authority'].get('judgment_date'),
               'group_id': groups[k][0]} for k in sorted(indexed)]
    hidden_graph_nodes = sorted({k for m in metadata for k in m['excluded_case_ids']})
    result = {'queries': queries, 'metadata': metadata, 'qrels': qrels, 'corpus': corpus,
              'citation_exclusions': exclusions, 'omitted_fact_units': omitted, 'source_audit': source_audit,
              'duplicate_group_evidence': group_evidence,
              'graph_policy': {'excluded_node_ids': hidden_graph_nodes,
                               'rule': 'Remove these query-source/duplicate nodes and ALL incident edges before evaluating either split. Do not read their original issues, holdings or citations to construct query features.'},
              'summary': {'extracted_cases': len(cases), 'indexed_corpus_cases': len(indexed),
                          'queries': len(queries), 'qrels': len(qrels),
                          'splits': dict(Counter(m['split'] for m in metadata)),
                          'source_status_counts': dict(Counter(r['status'] for r in source_audit)),
                          'citation_exclusion_counts': dict(Counter(r['reason'] for r in exclusions)),
                          'query_quality_flag_counts': dict(Counter(f for m in metadata for f in m['quality_flags'])),
                          'duplicate_families': len({v[0] for v in groups.values() if len(v) > 1}),
                          'label_type': 'citation_silver', 'human_reviewed_queries': 0,
                          'summary_method': RECIPE,
                          'candidate_policy': 'static_common_index_minus_source_family',
                          'temporal_policy': 'Known future positive links excluded; candidate pool is retrospective, not date-filtered.'}}
    return result, inputs


def csv_bytes(rows, fields):
    import io
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k: json.dumps(row.get(k), ensure_ascii=False) if isinstance(row.get(k), (dict, list)) else row.get(k) for k in fields})
    return stream.getvalue().encode('utf-8')


def outputs(result, snapshot):
    def jsonl(rows):
        return ''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in rows).encode('utf-8')
    files = {'index_snapshot.json': encoded(snapshot), 'summary.json': encoded(result['summary']),
             'corpus.jsonl': jsonl(result['corpus']), 'query_metadata.jsonl': jsonl(result['metadata']),
             'candidate_masks.jsonl': jsonl([{'query_id': m['query_id'], 'excluded_case_ids': m['excluded_case_ids']} for m in result['metadata']]),
             'graph_policy.json': encoded(result['graph_policy']),
             'duplicate_group_evidence.json': encoded(result['duplicate_group_evidence']),
             'omitted_fact_units.jsonl': jsonl(result['omitted_fact_units'])}
    for split in ('dev', 'test'):
        ids = {m['query_id'] for m in result['metadata'] if m['split'] == split}
        files[f'{split}/queries.jsonl'] = jsonl([r for r in result['queries'] if r['query_id'] in ids])
        labels = [r for r in result['qrels'] if r['query_id'] in ids]
        files[f'{split}/qrels.tsv'] = ''.join(f"{r['query_id']}\t0\t{r['case_id']}\t1\n" for r in labels).encode()
    files['qrels.csv'] = csv_bytes(result['qrels'], ['query_id', 'case_id', 'relevance', 'treatments', 'source_citation_ordinals', 'resolution_methods', 'label_type', 'review_status'])
    files['citation_exclusions.csv'] = csv_bytes(result['citation_exclusions'], ['source_case_id', 'ordinal', 'cited_case_id', 'citation', 'reason'])
    files['source_audit.csv'] = csv_bytes(result['source_audit'], ['source_case_id', 'status', 'eligible_label_count'])
    texts = {r['query_id']: r['text'] for r in result['queries']}
    labels = defaultdict(list)
    for r in result['qrels']:
        labels[r['query_id']].append(r['case_id'])
    reviews = [{**m, 'query_text': texts[m['query_id']], 'label_case_ids': labels[m['query_id']],
                'facts_only': '', 'key_facts_preserved': '', 'no_answer_leakage': '',
                'label_relevance_checked': '', 'reviewer': '', 'comments': ''} for m in result['metadata']]
    files['review_queue.csv'] = csv_bytes(reviews, ['query_id', 'source_case_id', 'split', 'query_text', 'word_count', 'label_case_ids', 'quality_flags', 'review_status', 'facts_only', 'key_facts_preserved', 'no_answer_leakage', 'label_relevance_checked', 'reviewer', 'comments'])
    return files


def validate(result):
    queries = {q['query_id']: q['text'] for q in result['queries']}
    metadata = {m['query_id']: m for m in result['metadata']}
    corpus = {c['case_id'] for c in result['corpus']}
    assert len(queries) == len(result['queries']) == len(metadata)
    groups = defaultdict(set)
    positives = defaultdict(set)
    for r in result['qrels']:
        m = metadata[r['query_id']]
        assert r['case_id'] in corpus and r['case_id'] not in m['excluded_case_ids']
        assert r['case_id'] not in positives[r['query_id']]
        positives[r['query_id']].add(r['case_id'])
    for qid, text in queries.items():
        m = metadata[qid]
        groups[m['group_id']].add(m['split'])
        assert positives[qid] and m['eligible_label_count'] == len(positives[qid])
        assert text == ' '.join(u['text'] for u in m['selected_fact_spans'])
        assert len(text.split()) <= 150 and not REPORT.search(text) and not CASE_NUMBER.search(text)
        assert not DECISION.search(text) and not PRECEDENT_FINDING.search(text) and not CASE_NAME.search(text)
    assert all(len(splits) == 1 for splits in groups.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['build', 'verify'])
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--snapshot', type=Path, help='Reuse a recorded index snapshot without contacting PostgreSQL')
    args = parser.parse_args()
    output = args.output.resolve()
    if args.action == 'verify':
        snapshot = json.loads((output / 'index_snapshot.json').read_text(encoding='utf-8'))
    elif args.snapshot:
        snapshot = json.loads(args.snapshot.read_text(encoding='utf-8'))
    else:
        snapshot = snapshot_database()
    result, inputs = assemble(snapshot)
    validate(result)
    files = outputs(result, snapshot)
    manifest = {'format_version': 1, 'recipe': RECIPE,
                'builder_sha256': digest(Path(__file__).read_bytes()), 'inputs': inputs,
                'outputs': {name: digest(raw) for name, raw in files.items()},
                'benchmark_kind': 'silver retrospective citation recovery; extractive facts queries',
                'review_note': 'Review files may be edited separately; do not claim human validation until reviewed.'}
    if args.action == 'verify':
        stored = json.loads((output / 'manifest.json').read_text(encoding='utf-8'))
        assert manifest == stored, 'Sources, builder, index snapshot or generated outputs have changed'
        for name, raw in files.items():
            assert (output / name).read_bytes() == raw, f'Output changed: {name}'
    else:
        if output.exists():
            raise ValueError('Refusing to overwrite an existing benchmark/review. Choose a new version directory.')
        output.parent.mkdir(parents=True, exist_ok=True)
        staging = output.parent / (output.name + '_staging_' + uuid4().hex)
        # Inherit workspace ACLs: Windows mkdtemp's restrictive ACL can exclude
        # the managed execution token from a directory it just created.
        staging.mkdir()
        for name, raw in {**files, 'manifest.json': encoded(manifest)}.items():
            path = staging / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        staging.rename(output)
    print(json.dumps({'action': args.action, 'output': str(output), **result['summary']}, indent=2))


if __name__ == '__main__':
    main()
