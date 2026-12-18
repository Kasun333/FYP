"""Stage explicitly confirmed single-candidate reviews as reproducible overrides.

Does not annotate JSONs or change PostgreSQL; run resolve_citations.py apply next.
Multiple candidates and explicitly deferred rows remain pending.
"""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from databases.fr_extracted import resolve_citations as resolver

REQUIRED = ['source_case_id', 'ordinal', 'case_name', 'citation', 'treatment',
            'cited_case_id', 'resolution_status', 'resolution_method', 'reason',
            'normalized_citations', 'candidate_case_ids', 'citation_sha256']


def read_review(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream)
        header = next(reader)
        if header[:len(REQUIRED)] != REQUIRED:
            raise ValueError('Unexpected review CSV columns')
        rows = []
        for line, values in enumerate(reader, 2):
            if not any(v.strip() for v in values):
                continue
            if len(values) < len(REQUIRED):
                raise ValueError(f'Incomplete CSV row at line {line}')
            rows.append({**dict(zip(REQUIRED, values)), 'review_line': line,
                         'review_note': ' | '.join(v.strip() for v in values[len(REQUIRED):] if v.strip())})
    return rows


def candidates(value):
    value = value.strip()
    if not value:
        return []
    if value.startswith('['):
        result = json.loads(value)
        if not isinstance(result, list) or any(not isinstance(v, str) for v in result):
            raise ValueError('Candidate list must contain strings')
        return result
    return [value]


def plan_review(rows, payload, review_reference, explicit_aliases=None, deferred=None):
    explicit_aliases, deferred = explicit_aliases or {}, deferred or set()
    current = {(r['source_case_id'], r['ordinal']): r for r in payload['citations']}
    cases = {c['case_id']: c for c in payload['cases']}
    alias_index = defaultdict(set)
    for key, case in cases.items():
        alias_index[key.casefold()].add(key)
        path = Path(case['source_pdf_path'])
        for alias in (path.name, path.stem):
            alias_index[alias.casefold()].add(key)
    for alias, key in explicit_aliases.items():
        if key not in cases:
            raise ValueError(f'Unknown explicit target ID: {key}')
        alias_index[alias.casefold()].add(key)
    overrides, decisions, seen = [], [], set()
    for row in rows:
        key = (row['source_case_id'], int(row['ordinal']))
        if key in seen or key not in current:
            raise ValueError(f'Duplicate or unknown reviewed citation: {key}')
        seen.add(key)
        citation = current[key]
        if row['citation_sha256'] != citation['citation_sha256']:
            raise ValueError(f'Stale review hash: {key}')
        for field in ('case_name', 'citation', 'treatment'):
            if (row[field] or '') != (citation[field] or ''):
                raise ValueError(f'Review/source text differs in {field}: {key}')
        selected = candidates(row['candidate_case_ids'])
        decision = {'source_case_id': key[0], 'ordinal': key[1], 'case_name': citation['case_name'],
                    'citation': citation['citation'], 'review_line': row['review_line'],
                    'review_note': row['review_note'], 'candidate_case_ids': selected,
                    'cited_case_id': None, 'decision': ''}
        if key in deferred:
            decision['decision'] = 'deferred_by_user'
        elif len(selected) > 1:
            decision['decision'] = 'multiple_candidates_awaiting_user_selection'
        elif not selected:
            decision['decision'] = 'no_candidate_selected'
        elif citation['resolution_status'] == 'out_of_scope':
            decision['decision'] = 'outside_sri_lr_scope'
        else:
            matches = alias_index.get(selected[0].casefold(), set())
            if len(matches) != 1:
                raise ValueError(f'Unknown or ambiguous selected filename/ID {selected[0]!r}: {key}')
            target = next(iter(matches))
            if target == key[0]:
                raise ValueError(f'Self-citation selection: {key}')
            evidence = (f'User confirmed the single selected candidate in {review_reference}, '
                        f'CSV line {row["review_line"]}; selected {selected[0]}. '
                        f'Original citation text retained. Note: {row["review_note"] or "global user confirmation"}')
            overrides.append({'source_case_id': key[0], 'ordinal': key[1],
                              'citation_sha256': citation['citation_sha256'],
                              'cited_case_id': target, 'evidence': evidence})
            decision.update(cited_case_id=target, decision='confirmed_single_candidate')
        decisions.append(decision)
    return overrides, decisions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('review', type=Path)
    parser.add_argument('--confirmed-single-candidates', action='store_true', required=True,
                        help='Use only after the user explicitly confirms the single candidate selections.')
    parser.add_argument('--alias', action='append', default=[], help='Verified filename alias=canonical_case_id')
    parser.add_argument('--defer', action='append', default=[], help='source_case_id:ordinal to leave pending')
    args = parser.parse_args()
    path = args.review.resolve()
    raw = path.read_bytes()
    reference = path.relative_to(ROOT).as_posix() + ' (SHA256 ' + sha256(raw).hexdigest() + ')'
    aliases = dict(value.split('=', 1) for value in args.alias)
    deferred = {(value.rsplit(':', 1)[0], int(value.rsplit(':', 1)[1])) for value in args.defer}
    new, decisions = plan_review(read_review(path), resolver.build(), reference, aliases, deferred)
    merged = {(r['source_case_id'], int(r['ordinal'])): r for r in resolver.read_csv(resolver.OVERRIDES)}
    for row in new:
        key = (row['source_case_id'], row['ordinal'])
        if key in merged and merged[key]['cited_case_id'] != row['cited_case_id']:
            raise ValueError(f'Review conflicts with an existing override: {key}')
        merged[key] = row
    fields = ['source_case_id', 'ordinal', 'citation_sha256', 'cited_case_id', 'evidence']
    temporary = resolver.OVERRIDES.with_suffix('.csv.tmp')
    resolver.write_csv(temporary, [merged[k] for k in sorted(merged)], fields)
    temporary.replace(resolver.OVERRIDES)
    output = resolver.OUTPUT / 'review_import_decisions.csv'
    resolver.write_csv(output, decisions, ['source_case_id', 'ordinal', 'case_name', 'citation', 'review_line',
                       'review_note', 'candidate_case_ids', 'cited_case_id', 'decision'])
    print(json.dumps({'review_rows': len(decisions), 'confirmed_overrides': len(new),
                      'decisions': dict(Counter(r['decision'] for r in decisions)),
                      'note': 'Staged only; run resolve_citations.py apply to update JSONs/database.'}, indent=2))


if __name__ == '__main__':
    main()
