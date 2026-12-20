"""Link all extracted Sri LR citations to the full local catalogue and annotate JSONs."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from difflib import SequenceMatcher
from functools import lru_cache
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import shutil
import sys
import unicodedata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / 'dataset/fundamental_rights'
OUTPUT = SOURCE / 'citation_resolution'
OVERRIDES = HERE / 'citation_overrides.csv'
sys.path.insert(0, str(ROOT))
from extraction.citation_annotations import annotate, strip_citation_ids
from databases.fr_extracted import citation_catalogue, schema_layout

# Match report citations, never interpret a file's listing number as a report page.
REPORT = re.compile(
    r'(?<!\d)[\[(]?(?P<year>(?:19|20)\d{2}(?:\s*[-–/]\s*\d{2,4})*)[\])]?\s*'
    r'(?:[,;]\s*)?(?:vol\.?\s*)?[\[(]?(?P<volume>[1-4]|iv|iii|ii|i)[\])]?\s*'
    r'(?:sri\s*(?:lanka\s*)?(?:law\s*reports?|l\s*\.?\s*r\.?)|s\s*\.?\s*l\s*\.?(?:\s*l\.?)?\s*r\.?)'
    r'\s*[,.:]?\s*(?:(?:pg?|at)\.?\s*)?(?P<page>\d{1,4})(?!\d)', re.I)
REPORT_MARKER = re.compile(r'\b(?:sri\s*(?:lanka\s*)?(?:law\s*report|l\s*\.?\s*r)|s\s*\.?\s*l\s*\.?(?:\s*l\.?)?\s*r)\b', re.I)
CASE_ID = re.compile(r'SLLR-(\d{4})-V([1-4])-(?:\d+|P\d+)\Z')


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def digest(value):
    return sha256(encoded(value)).hexdigest()


def report_years(value):
    parts = re.split(r'\s*[-–/]\s*', value)
    first = int(parts[0])
    years = [first] + [int(p) if len(p) == 4 else first // 100 * 100 + int(p) for p in parts[1:]]
    # A multi-year report is one volume; its individual year spellings are aliases.
    if len(years) == 2 and 0 < years[-1] - first <= 2:
        years = list(range(first, years[-1] + 1))
    if len(years) > 1 and years != list(range(first, years[-1] + 1)):
        return []
    return years if len(years) <= 3 else []


def citation_keys(text):
    keys = set()
    text = unicodedata.normalize('NFKC', text or '')
    text = re.sub(r'(?<!\d)(19\d{2})\.(\d{2})\.(\d{2})(?!\d)', r'\1-\2-\3', text)
    # Explicitly reordered forms only; never guess a missing year or volume.
    label = r'(?:sri\s*l\.?\s*r\.?|s\.?\s*l\.?\s*l?\.?\s*r\.?)'
    text = re.sub(r'(\d{4})[\])]?' + r'\s*' + label + r'\s*(?:vol\.?\s*)?([1-4])\s+V?\s*(\d{1,4})',
                  r'\1 \2 Sri LR \3', text, flags=re.I)
    text = re.sub(label + r'\s*([1-4])\s*\[(\d{4})\]\s*(\d{1,4})',
                  r'\2 \1 Sri LR \3', text, flags=re.I)
    for match in REPORT.finditer(text):
        for year in report_years(match['year']):
            if int(match['page']) > 0:
                volume = match['volume'].lower()
                volume = int(volume) if volume.isdigit() else {'i': 1, 'ii': 2, 'iii': 3, 'iv': 4}[volume]
                keys.add(f'SriLR:{year}:{volume}:{int(match["page"])}')
    return sorted(keys)


@lru_cache(maxsize=20000)
def normal_name(value):
    value = unicodedata.normalize('NFKC', value or '').casefold()
    value = re.split(r'\(\s*s\.?\s*c\b', value)[0]
    value = re.sub(r'\b(?:versus|vs)\b', 'v', value)
    value = re.sub(r'(?:\band\b|&)\s+(?:(?:\d+|two|three|four)\s+)?(?:others?|another)\b', '', value)
    value = re.sub(r'\bthe\b', '', value)
    value = value.replace("'", '').replace('\u2019', '')
    value = re.sub(r'\b(?:and|limited|ltd|company|co)\b|&', ' ', value)
    value = value.replace('0', 'o').replace('1', 'i')
    return ' '.join(re.findall(r'[a-z0-9]+', value))


def party_score(a, b):
    a, b = a.strip(), b.strip()
    if not a or not b:
        return 0.0
    # The report coordinates establish identity; names guard against conflicting
    # parties. Abbreviated citations often retain only a surname on each side.
    ta, tb = {w for w in a.split() if len(w) > 1}, {w for w in b.split() if len(w) > 1}
    if any(len(w) >= 4 for w in ta & tb) and (ta <= tb or tb <= ta):
        return .95
    if len(ta) == 1 or len(tb) == 1:
        short, long = (ta, tb) if len(ta) == 1 else (tb, ta)
        word = next(iter(short))
        if len(word) >= 5 and any(SequenceMatcher(None, word, other).ratio() >= .90 for other in long):
            return .90
    matcher = SequenceMatcher(None, a.replace(' ', ''), b.replace(' ', ''))
    return matcher.ratio() if matcher.quick_ratio() >= .80 else 0.0


@lru_cache(maxsize=100000)
def name_score(left, right):
    a, b = normal_name(left), normal_name(right)
    if not a or not b:
        return 0.0
    aa, bb = a.split(' v ', 1), b.split(' v ', 1)
    if len(aa) == len(bb) == 2:
        # Both sides must agree; common respondents must not mask different petitioners.
        return min(party_score(x, y) for x, y in zip(aa, bb))
    return party_score(a, b)


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def by_case_id(rows):
    result = {}
    for row in rows:
        if row['case_id'] in result:
            raise ValueError(f'Duplicate source case ID: {row["case_id"]}')
        result[row['case_id']] = row
    return result


def source_registry():
    inputs = {}

    def read(path):
        raw = path.read_bytes()
        inputs[path.relative_to(ROOT).as_posix()] = sha256(raw).hexdigest()
        return raw

    manifest = by_case_id(csv.DictReader(StringIO(read(SOURCE / 'manifest.csv').decode('utf-8-sig'))))
    cases, identifiers, review = citation_catalogue.load(read, own_identifiers, name_score, citation_keys)
    for path in sorted((SOURCE / 'extracted').glob('*.json')):
        raw = read(path)
        base = strip_citation_ids(raw)
        authority = json.loads(base)['authority']
        key = path.stem
        record = manifest[key]
        names = [record['case_name'], authority.get('case_identifier') or '']
        parties = authority.get('parties') or {}
        petitioners, respondents = parties.get('appellants_or_petitioners', []), parties.get('respondents', [])
        if petitioners and respondents:
            names.append(f'{petitioners[0]} v. {respondents[0]}')
            names.append(f'{petitioners[0].split(",")[0]} v. {respondents[0].split(",")[0]}')
        previous = cases.get(key, {})
        cases[key] = {**previous, 'case_id': key, 'case_name': record['case_name'], 'names': previous.get('names', []) + names,
                      'judgment_date': authority.get('judgment_date'), 'extraction_sha256': sha256(base).hexdigest(),
                      'source_file_sha256': sha256(raw).hexdigest(), 'has_extraction': True,
                      'source_pdf_path': record['source_pdf_path'],
                      'pdf_path': 'dataset/fundamental_rights/' + record['pdf_path'],
                      'pdf_sha256': record['pdf_sha256'], 'citations': authority['cases_cited']}
    if not cases:
        raise ValueError('No extracted cases found')
    read(OVERRIDES)
    read(HERE / 'schemas/fr/citation_schema.sql')
    read(SOURCE.parent / 'missing.md')
    for path in [Path(__file__), HERE / 'citation_catalogue.py', ROOT / 'extraction/citation_annotations.py']:
        read(path)
    # Existing FR PDFs remain in place; new cited targets go in the separate new/ folder.
    for key, case in cases.items():
        if key in manifest:
            case['pdf_path'] = 'dataset/fundamental_rights/' + manifest[key]['pdf_path']
    identified = {i['case_id'] for i in identifiers}
    review = [r for r in review if CASE_ID.fullmatch(r['case_id']) and r['case_id'] not in identified]
    return cases, identifiers, review, inputs


def own_identifiers(case_id, clean, catalogue):
    match = CASE_ID.fullmatch(case_id)
    if not match:
        return [], 'no_report_volume_in_dataset_id; unreported/court-number identity requires review'
    if not clean or not catalogue:
        return [], 'missing_source_metadata'
    if clean.get('boundary', {}).get('method') not in ('title_block', 'title_block_near_start'):
        return [], 'unconfirmed_judgment_start'
    pages = clean.get('pages', [])
    first = pages[0] if pages else {}
    page = first.get('printed_page')
    declared = int(float(catalogue['start_page'])) if catalogue.get('start_page') else None
    if page is not None and declared is not None and page != declared:
        return [], 'conflicting_start_pages'
    if first.get('start') != 0:
        return [], 'missing_start_page_provenance'
    if not page and not declared:
        return [], 'missing_report_start_page'
    page = page or declared
    if not isinstance(page, int) or page < 1:
        return [], 'invalid_report_start_page'
    years = report_years(catalogue.get('report_years') or match[1])
    if not years or int(match[1]) not in years or int(float(catalogue['volume'])) != int(match[2]):
        return [], 'conflicting_report_metadata'
    evidence = {'source': 'dataset/fundamental_rights/cases_clean.jsonl', 'pdf_page': first['page'],
                'printed_page': first.get('printed_page'), 'catalogue_start_page': declared,
                'report_years': catalogue['report_years'], 'boundary_method': clean['boundary']['method']}
    return [{'identifier_key': f'SriLR:{y}:{match[2]}:{page}',
             'citation': f'[{y}] {match[2]} Sri LR {page}', 'evidence': evidence} for y in years], None


def name_blocks(value):
    # Candidate generation only: misspelled names can still be reviewed manually.
    petitioner = normal_name(value).split(' v ', 1)[0]
    return {word[:3] for word in petitioner.split() if len(word) >= 3 and word not in ('the', 'and', 'others')}


def resolve_one(source, ordinal, citation, cases, index, suggestion_index=None, pinpoint_index=None):
    keys = citation_keys(citation.get('citation'))
    targets = sorted(set(t for k in keys for t in index.get(k, [])))
    result = {'source_case_id': source, 'ordinal': ordinal, **citation,
              'cited_case_id': None, 'resolution_status': 'unresolved', 'resolution_method': None,
              'reason': 'no_supported_report_citation' if not keys else 'report_citation_not_in_registry',
              'normalized_citations': keys, 'candidate_case_ids': targets,
              'citation_sha256': digest(citation)}
    raw_citation = citation.get('citation') or ''
    if not REPORT_MARKER.search(raw_citation) or re.search(r'\b(?:Singapore|Sing\.|SGHC|SGCA)\b', raw_citation, re.I):
        result.update(resolution_status='out_of_scope', reason='not_a_sri_lanka_law_reports_citation', candidate_case_ids=[])
        return result
    compatible = [t for t in targets if max(name_score(citation['case_name'], n) for n in cases[t]['names']) >= .80]
    if len(compatible) == 1:
        targets = compatible
    if len(targets) > 1:
        result.update(resolution_status='needs_review', reason='ambiguous_report_citation')
    elif targets:
        target = targets[0]
        score = max(name_score(citation['case_name'], n) for n in cases[target]['names'])
        src_date, dst_date = cases[source].get('judgment_date'), cases[target].get('judgment_date')
        reason = ('self_reference' if target == source else
                  'name_conflict' if score < .80 else
                  'target_judgment_after_source' if src_date and dst_date and dst_date > src_date else None)
        if reason:
            result.update(resolution_status='needs_review', reason=reason)
        else:
            result.update(cited_case_id=target, resolution_status='matched',
                          resolution_method='exact_report_citation', reason='unique_citation_with_name_agreement')
    if result['resolution_status'] != 'matched' and pinpoint_index:
        candidates = sorted({t for k in keys for t in pinpoint_index.get(k, []) if t != source
                             and max(name_score(citation['case_name'], n) for n in cases[t]['names']) >= .90})
        if len(candidates) == 1:
            target = candidates[0]
            src_date, dst_date = cases[source].get('judgment_date'), cases[target].get('judgment_date')
            if not (src_date and dst_date and dst_date > src_date):
                result.update(cited_case_id=target, resolution_status='matched',
                              resolution_method='report_pinpoint_with_name_agreement',
                              reason='cited_page_within_target_judgment', candidate_case_ids=candidates)
    if result['resolution_status'] != 'matched':
        # Suggestions are never promoted to links without reviewed evidence.
        pool = cases if suggestion_index is None else set().union(
            *(suggestion_index.get(b, set()) for b in name_blocks(citation['case_name'])))
        scores = [(max(name_score(citation['case_name'], n) for n in cases[k]['names']), k)
                  for k in pool if k != source]
        suggestions = [k for score, k in sorted(scores, key=lambda x: (-x[0], x[1])) if score >= .80][:3]
        if suggestions and not targets:
            result.update(candidate_case_ids=suggestions, resolution_status='needs_review',
                          reason='name_suggestion_requires_verification')
        elif suggestions:
            result['candidate_case_ids'] = sorted(set(result['candidate_case_ids'] + suggestions))
    return result


def apply_overrides(results, cases, overrides):
    by_key = {(r['source_case_id'], r['ordinal']): r for r in results}
    seen = set()
    for override in overrides:
        key = (override['source_case_id'], int(override['ordinal']))
        if key in seen or key not in by_key:
            raise ValueError(f'Duplicate or unknown override: {key}')
        seen.add(key)
        row = by_key[key]
        if row['resolution_status'] == 'out_of_scope':
            raise ValueError(f'Override is outside Sri LR scope: {key}')
        if override['citation_sha256'] != row['citation_sha256']:
            raise ValueError(f'Stale override: {key}')
        target = override['cited_case_id'] or None
        if target and (target not in cases or target == key[0]):
            raise ValueError(f'Invalid override target: {key}')
        if not override['evidence'].strip():
            raise ValueError(f'Override requires source evidence: {key}')
        row.update(cited_case_id=target, resolution_status='matched' if target else 'unresolved',
                   resolution_method='manual_review', reason=override['evidence'])


def build():
    cases, identifiers, identity_review, inputs = source_registry()
    index = defaultdict(list)
    for identifier in identifiers:
        index[identifier['identifier_key']].append(identifier['case_id'])
    pinpoint_index = defaultdict(set)
    for identifier in identifiers:
        case = cases[identifier['case_id']]
        prefix = identifier['identifier_key'].rsplit(':', 1)[0]
        for page in case.get('report_pages', []):
            pinpoint_index[f'{prefix}:{page}'].add(case['case_id'])
    suggestion_index = defaultdict(set)
    for key, case in cases.items():
        for name in case['names']:
            for block in name_blocks(name):
                suggestion_index[block].add(key)
    results = [resolve_one(key, n, cite, cases, index, suggestion_index, pinpoint_index) for key, case in sorted(cases.items())
               for n, cite in enumerate(case['citations'], 1)]
    apply_overrides(results, cases, read_csv(OVERRIDES))
    targets = {r['cited_case_id'] for r in results if r['cited_case_id']}
    copies = []
    for key in sorted(targets):
        case = cases[key]
        source = ROOT / (case['pdf_path'] or case['source_pdf_path'])
        if not source.is_file():
            raise ValueError(f'Matched target PDF is missing: {source}')
        actual = sha256(source.read_bytes()).hexdigest()
        if actual != case['pdf_sha256']:
            raise ValueError(f'Matched target PDF differs from catalogue: {source}')
        inputs[source.relative_to(ROOT).as_posix()] = actual
        if not case['pdf_path']:
            case['pdf_path'] = f'dataset/fundamental_rights/pdfs/new/{key}.pdf'
            copies.append({'case_id': key, 'source_pdf_path': case['source_pdf_path'],
                           'pdf_path': case['pdf_path'], 'pdf_sha256': actual})
    public_cases = [{k: v for k, v in case.items() if k not in ('names', 'citations', 'report_pages')}
                    for _, case in sorted(cases.items())]
    summary = {'cases': sum(c['has_extraction'] for c in cases.values()), 'catalogue_cases': len(cases),
               'citation_occurrences': len(results),
               'local_report_citations': sum(r['resolution_status'] != 'out_of_scope' for r in results),
               'pdf_only_linked_targets': sum(not cases[k]['has_extraction'] for k in targets),
               'pdfs_in_new_folder': len(copies),
               'cases_with_report_identifiers': len({i['case_id'] for i in identifiers}),
               'identifier_aliases': len(identifiers), 'identity_review_cases': len(identity_review),
               'resolution_counts': dict(sorted(Counter(r['resolution_status'] for r in results).items())),
               'reason_counts': dict(sorted(Counter('manual_review' if r['resolution_method'] == 'manual_review'
                                                   else r['reason'] for r in results).items())),
               'unique_linked_pairs': len({(r['source_case_id'], r['cited_case_id']) for r in results if r['cited_case_id']}),
               'identifier_collisions': {k: v for k, v in index.items() if len(v) > 1}}
    return {'format_version': 2, 'source_sha256': digest(inputs), 'input_sha256': inputs,
            'summary': summary, 'cases': public_cases, 'identifiers': identifiers,
            'identity_review': identity_review, 'citations': results, 'pdf_copies': copies}


def write_csv(path, rows, fields):
    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(row[k], ensure_ascii=False, sort_keys=True) if isinstance(row[k], (list, dict))
                             else row[k] for k in fields})


def export(payload):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for filename, value in [('resolution.json', payload), ('summary.json', payload['summary'])]:
        (OUTPUT / filename).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    write_csv(OUTPUT / 'case_identifiers.csv', payload['identifiers'], ['case_id', 'case_name', 'identifier_key', 'citation', 'evidence'])
    fields = ['source_case_id', 'ordinal', 'case_name', 'citation', 'treatment', 'cited_case_id',
              'resolution_status', 'resolution_method', 'reason', 'normalized_citations', 'candidate_case_ids', 'citation_sha256']
    write_csv(OUTPUT / 'case_citations.csv', payload['citations'], fields)
    # Keep the user's annotated review sheet intact; publish remaining work separately.
    write_csv(OUTPUT / 'review_queue_sllr_remaining.csv', [r for r in payload['citations'] if r['resolution_status'] in ('needs_review', 'unresolved')], fields)
    write_csv(OUTPUT / 'case_identity_review.csv', payload['identity_review'], ['case_id', 'case_name', 'reason'])
    write_csv(OUTPUT / 'new_pdf_manifest.csv', payload['pdf_copies'], ['case_id', 'source_pdf_path', 'pdf_path', 'pdf_sha256'])


def verify_database(conn, payload):
    from databases.fr_extracted import manage
    manage.schema(conn, False)
    manage.verify(conn, manage.load())
    stored = conn.execute('SELECT payload FROM fr.citation_resolution_build WHERE singleton').fetchone()
    if stored is None or stored[0] != payload:
        raise ValueError('Citation resolution build differs from current sources; rebuild/import')
    fingerprints = {c['case_id']: c['extraction_sha256'] or c['pdf_sha256'] for c in payload['cases']}
    expected = [(r['source_case_id'], r['ordinal'], r['cited_case_id'], r['resolution_status'],
                 r['resolution_method'], r['reason'], r['candidate_case_ids'], r['citation_sha256'],
                 fingerprints[r['source_case_id']], fingerprints.get(r['cited_case_id'])) for r in payload['citations']]
    actual = conn.execute('SELECT source_case_id, ordinal, cited_case_id, resolution_status, resolution_method, '
                          'reason, candidate_case_ids, citation_sha256, source_extraction_sha256, target_identity_sha256 '
                          'FROM fr.case_citation_resolution '
                          'ORDER BY source_case_id, ordinal').fetchall()
    if actual != expected:
        raise ValueError('Citation resolution table mismatch')
    expected_aliases = sorted((i['identifier_key'], i['case_id'], i['citation'], i['evidence']) for i in payload['identifiers'])
    actual_aliases = conn.execute('SELECT identifier_key, case_id, citation, evidence FROM fr.case_identifier_alias '
                                 'ORDER BY identifier_key, case_id').fetchall()
    if actual_aliases != expected_aliases:
        raise ValueError('Case identifier table mismatch')
    if conn.execute('SELECT * FROM fr.case_identity ORDER BY case_id').fetchall() != identity_rows(payload):
        raise ValueError('Case identity registry mismatch')
    expected_view = [(r['source_case_id'], r['ordinal'], r['cited_case_id'], r['resolution_status'], True)
                     for r in payload['citations']]
    actual_view = conn.execute('SELECT source_case_id, ordinal, cited_case_id, resolution_status, source_current '
                               'FROM fr.resolved_case_citation ORDER BY source_case_id, ordinal').fetchall()
    if actual_view != expected_view:
        raise ValueError('Resolved citation view mismatch or stale extraction')


def identity_rows(payload):
    return [(c['case_id'], c['case_name'], c['has_extraction'], c['source_pdf_path'], c['pdf_path'],
             c['pdf_sha256'], c['extraction_sha256'] or c['pdf_sha256'], c['source_file_sha256']) for c in payload['cases']]


def database(payload, install):
    import psycopg
    from psycopg.types.json import Jsonb
    from databases.fr_extracted import manage
    config = json.loads(manage.CONFIG.read_text(encoding='utf-8'))
    with psycopg.connect(**{**config, 'dbname': manage.DATABASE, 'connect_timeout': 10}) as conn:
        conn.execute('SELECT pg_advisory_xact_lock(19780907, 21)')
        manage.schema(conn, False)
        manage.verify(conn, manage.load())
        if install:
            conn.execute((HERE / 'schemas/fr/citation_schema.sql').read_text(encoding='utf-8'))
            # Replace only this derived mapping, atomically. Original FR and retrieval rows stay intact.
            conn.execute('DELETE FROM fr.case_citation_resolution')
            conn.execute('DELETE FROM fr.case_identifier_alias')
            conn.execute('DELETE FROM fr.case_identity')
            with conn.cursor() as cur:
                cur.executemany('INSERT INTO fr.case_identity VALUES (%s,%s,%s,%s,%s,%s,%s,%s)', identity_rows(payload))
                cur.executemany('INSERT INTO fr.case_identifier_alias VALUES (%s,%s,%s,%s)',
                                [(i['identifier_key'], i['case_id'], i['citation'], Jsonb(i['evidence'])) for i in payload['identifiers']])
                fingerprints = {c['case_id']: c['extraction_sha256'] or c['pdf_sha256'] for c in payload['cases']}
                cur.executemany('INSERT INTO fr.case_citation_resolution VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    [(r['source_case_id'], r['ordinal'], r['cited_case_id'], r['resolution_status'], r['resolution_method'],
                      r['reason'], r['candidate_case_ids'], r['citation_sha256'], fingerprints[r['source_case_id']],
                      fingerprints.get(r['cited_case_id'])) for r in payload['citations']])
            conn.execute('INSERT INTO fr.citation_resolution_build VALUES (true,%s) '
                         'ON CONFLICT (singleton) DO UPDATE SET payload=EXCLUDED.payload', (Jsonb(payload),))
        verify_database(conn, payload)


def annotation_targets(payload):
    targets = defaultdict(dict)
    for r in payload['citations']:
        if r['resolution_status'] != 'out_of_scope':
            targets[r['source_case_id']][r['ordinal']] = r['cited_case_id']
    return targets


def verify_files(payload):
    targets = annotation_targets(payload)
    for case in payload['cases']:
        if case['has_extraction']:
            path = SOURCE / 'extracted' / (case['case_id'] + '.json')
            raw = path.read_bytes()
            if annotate(raw, targets.get(case['case_id'], {})) != raw:
                raise ValueError(f'JSON citation IDs differ from mapping: {path.name}; run apply')
        if case['pdf_path']:
            path = ROOT / case['pdf_path']
            if not path.is_file() or sha256(path.read_bytes()).hexdigest() != case['pdf_sha256']:
                raise ValueError(f'PDF missing or different: {path}')


def apply(payload):
    targets = annotation_targets(payload)
    pending = {}
    for path in sorted((SOURCE / 'extracted').glob('*.json')):
        original = path.read_bytes()
        updated = annotate(original, targets.get(path.stem, {}))
        if updated != original:
            pending[path] = (original, updated)
    backup = ROOT / 'legislation/.local' / ('citation_json_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    if pending:
        backup.mkdir(parents=True)
        for path, (original, _) in pending.items():
            (backup / path.name).write_bytes(original)
    # Validate all copy destinations before writing any JSON. Originals stay in place.
    for copy in payload['pdf_copies']:
        destination = (ROOT / copy['pdf_path']).resolve()
        if not destination.is_relative_to((SOURCE / 'pdfs/new').resolve()):
            raise ValueError(f'Unexpected copy destination: {destination}')
        if destination.exists() and sha256(destination.read_bytes()).hexdigest() != copy['pdf_sha256']:
            raise ValueError(f'Refusing to overwrite a different PDF: {destination}')
    for copy in payload['pdf_copies']:
        destination = ROOT / copy['pdf_path']
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            shutil.copyfile(ROOT / copy['source_pdf_path'], destination)
    written = []
    try:
        for path, (_, updated) in pending.items():
            temporary = path.with_suffix('.json.tmp')
            temporary.write_bytes(updated)
            temporary.replace(path)
            written.append(path)
        current = build()
        verify_files(current)
        database(current, True)
    except Exception:
        for path in written:
            path.write_bytes(pending[path][0])
        raise
    export(current)
    print(json.dumps({'annotated_json_files': len(pending), 'json_backup': str(backup) if pending else None}))
    return current


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['build', 'apply', 'import', 'verify'])
    args = parser.parse_args()
    payload = build()
    if args.action == 'verify':
        stored = json.loads((OUTPUT / 'resolution.json').read_text(encoding='utf-8'))
        if stored != payload:
            payload = schema_layout.previous_citations(payload, digest)
        if stored != payload:
            raise ValueError('Export differs from current sources; rebuild/import')
        verify_files(payload)
        database(payload, False)
    elif args.action == 'apply':
        payload = apply(payload)
    else:
        if args.action == 'import':
            verify_files(payload)
            database(payload, True)
        export(payload)
    print(json.dumps({'action': args.action, **payload['summary']}, indent=2))


if __name__ == '__main__':
    main()
