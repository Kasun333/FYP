"""Read the whole local law-report catalogue; no extraction/model inference."""
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]


def header_name(text):
    header = re.split(r'\b(?:SUPREME COURT|COURT OF APPEAL)\b', text[:1200], flags=re.I)[0]
    # Exclude leftover running headers before the actual title.
    lines = header.splitlines()
    for n, line in enumerate(lines):
        if re.fullmatch(r'\s*v\.?\s*', line, re.I) and n:
            return ' '.join(lines[max(0, n - 2):]).strip()
    return ' '.join(lines).strip() if re.search(r'\bv\.?\s', header, re.I) else ''


def load(read, own_identifiers, name_score, citation_keys):
    catalogue = list(csv.DictReader(StringIO(read(ROOT / 'dataset/manifest.csv').decode('utf-8-sig'))))
    clean = {}
    for line in read(ROOT / 'dataset/cases_clean.jsonl').decode('utf-8').split('\n'):
        if not line.strip():
            continue
        row = json.loads(line)
        row['text'] = row['text'][:1200]
        clean[row['case_id']] = row
    cases, identifiers, reviews = {}, [], []
    for row in catalogue:
        if row['include'] != 'True':
            continue
        key = row['case_id']
        if key in cases:
            raise ValueError(f'Duplicate catalogue ID: {key}')
        item = clean.get(key)
        title = header_name(item['text']) if item else ''
        names = [row['case_name']]
        if title:
            names.append(title)
        if item and item['boundary']['method'] not in ('title_block', 'title_block_near_start'):
            if title and name_score(row['case_name'], title) >= .85:
                item = {**item, 'boundary': {**item['boundary'], 'method': 'title_block'}}
        aliases, reason = own_identifiers(key, item, row)
        cases[key] = {'case_id': key, 'case_name': row['case_name'], 'names': names,
                      'judgment_date': None, 'extraction_sha256': None, 'source_file_sha256': None,
                      'has_extraction': False, 'source_pdf_path': row['pdf_path'], 'pdf_path': None,
                      'pdf_sha256': row['sha256'], 'citations': []}
        for alias in aliases:
            alias['evidence']['source'] = 'dataset/cases_clean.jsonl'
            alias['evidence']['source_pdf_path'] = row['pdf_path']
            alias['evidence']['pdf_sha256'] = row['sha256']
            identifiers.append({**alias, 'case_id': key, 'case_name': row['case_name']})
        if reason:
            reviews.append({'case_id': key, 'case_name': row['case_name'], 'reason': reason})
        # Only actual printed pages in this judgment support pinpoint matching.
        cases[key]['report_pages'] = sorted({p['printed_page'] for p in (item or {}).get('pages', [])
                                             if isinstance(p.get('printed_page'), int) and p['printed_page'] > 0})

    supplements = csv.DictReader(StringIO(read(ROOT / 'databases/fr_extracted/citation_supplemental_cases.csv').decode('utf-8-sig')))
    for row in supplements:
        key = row['case_id']
        raw = read(ROOT / row['source_pdf_path'])
        if not raw.startswith(b'%PDF-'):
            raise ValueError(f'Not a PDF: {row["source_pdf_path"]}')
        if key not in cases:
            cases[key] = {'case_id': key, 'case_name': row['case_name'], 'names': [row['case_name']],
                          'judgment_date': None, 'extraction_sha256': None, 'source_file_sha256': None,
                          'has_extraction': False, 'source_pdf_path': row['source_pdf_path'], 'pdf_path': None,
                          'pdf_sha256': sha256(raw).hexdigest(), 'citations': [], 'report_pages': []}
        else:
            cases[key]['names'].append(row['case_name'])
        for citation_key in citation_keys(row['citation']):
            if not any(i['case_id'] == key and i['identifier_key'] == citation_key for i in identifiers):
                identifiers.append({'case_id': key, 'case_name': cases[key]['case_name'],
                    'identifier_key': citation_key, 'citation': row['citation'],
                    'evidence': {'source': row['source_pdf_path'], 'pdf_sha256': sha256(raw).hexdigest(),
                                 'review': row['evidence']}})
    return cases, identifiers, reviews
