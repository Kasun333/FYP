"""Build and verify a persistent, offline BM25 facts index aligned with BGE-M3."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import unicodedata

import numpy as np
import psycopg
from psycopg.types.json import Jsonb
from rank_bm25 import BM25Okapi
import regex

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from databases.fr_extracted import manage, schema_layout

INDEX_ROOT = ROOT / 'legislation/.local/bm25'
PARAMETERS = {'k1': 1.5, 'b': 0.75, 'epsilon': 0.25}
# Keep Unicode combining marks; preserve numeric references and word apostrophes.
TOKEN = regex.compile(r"\p{N}+(?:[./-]\p{N}+)*(?:\([\p{L}\p{N}]+\))*|[\p{L}\p{M}\p{N}]+(?:'[\p{L}\p{M}\p{N}]+)*")


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value):
    return sha256(encoded(value)).hexdigest()


def tokenize(text):
    text = unicodedata.normalize('NFKC', text).casefold().replace('\u2019', "'")
    text = regex.sub(r'(?<=[\p{N})])\s*\(\s*([\p{L}\p{N}]+)\s*\)', r'(\1)', text)
    return TOKEN.findall(text)


def configuration():
    return {
        'algorithm': 'rank_bm25.BM25Okapi', 'parameters': PARAMETERS,
        'tokenizer': 'unicode-nfkc-casefold-legal-reference-v1',
        'stopwords': False, 'stemming': False, 'document_unit': 'case-ordered-facts-newline',
        'packages': {name: importlib.metadata.version(name) for name in ('rank_bm25', 'numpy', 'regex')},
        'unicode_version': unicodedata.unidata_version,
        'implementation_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
    }


def make_index(documents, config):
    tokens = [tokenize(d['facts_text']) for d in documents]
    if not tokens or any(not row for row in tokens):
        raise ValueError('Every case must have nonempty tokenized facts')
    scorer = BM25Okapi(tokens, **config['parameters'])
    metadata = [
        {**{k: d[k] for k in ('case_id', 'extraction_sha256', 'facts_sha256')},
         'tokens_sha256': digest(t), 'token_count': len(t)}
        for d, t in zip(documents, tokens)
    ]
    df = Counter(term for frequencies in scorer.doc_freqs for term in frequencies)
    payload = {
        'format_version': 1, 'configuration': config, 'documents': metadata,
        'term_frequencies': scorer.doc_freqs, 'document_frequencies': dict(df),
        'idf': scorer.idf, 'average_idf': scorer.average_idf,
        'average_document_length': scorer.avgdl,
    }
    return payload, scorer


def restore_index(payload):
    """Restore scorer from data only; never unpickle executable Python objects."""
    if payload['format_version'] != 1:
        raise ValueError('Unsupported BM25 artifact format')
    if not schema_layout.matches(payload['configuration'], configuration(), 'implementation_sha256'):
        raise ValueError('BM25 implementation or environment changed; rebuild the index')
    docs, frequencies = payload['documents'], payload['term_frequencies']
    ids = [d['case_id'] for d in docs]
    if not ids or ids != sorted(set(ids)) or len(docs) != len(frequencies):
        raise ValueError('Invalid BM25 document mapping')
    for doc, terms in zip(docs, frequencies):
        if not terms or any(type(n) is not int or n <= 0 for n in terms.values()):
            raise ValueError('Invalid BM25 term frequencies')
        if sum(terms.values()) != doc['token_count']:
            raise ValueError('BM25 document length mismatch')
    df = dict(Counter(term for terms in frequencies for term in terms))
    if df != payload['document_frequencies'] or set(df) != set(payload['idf']):
        raise ValueError('BM25 vocabulary or document frequency mismatch')
    scorer = BM25Okapi.__new__(BM25Okapi)
    scorer.k1, scorer.b, scorer.epsilon = (payload['configuration']['parameters'][k] for k in ('k1', 'b', 'epsilon'))
    scorer.tokenizer = None
    scorer.corpus_size = len(docs)
    scorer.doc_freqs = frequencies
    scorer.doc_len = [d['token_count'] for d in docs]
    scorer.avgdl = sum(scorer.doc_len) / len(docs)
    if scorer.avgdl != payload['average_document_length']:
        raise ValueError('BM25 average document length mismatch')
    # Recalculate IDF in original vocabulary insertion order, which affects rounding.
    scorer.idf = {}
    scorer._calc_idf(df)
    if not np.isclose(scorer.average_idf, payload['average_idf'], rtol=1e-12, atol=1e-12):
        raise ValueError('BM25 average IDF mismatch')
    if any(not np.isclose(scorer.idf[t], value, rtol=1e-12, atol=1e-12) for t, value in payload['idf'].items()):
        raise ValueError('BM25 IDF mismatch')
    scorer.idf = payload['idf']
    scorer.average_idf = payload['average_idf']
    return scorer


def read_index(path, expected_sha256):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected_sha256:
        raise ValueError('BM25 artifact checksum mismatch')
    payload = json.loads(raw)
    return payload, restore_index(payload)


def atomic_write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def schema(conn, install=False):
    script = (HERE / 'schemas/retrieval/bm25_schema.sql').read_text(encoding='utf-8')
    checksum = sha256(script.encode()).hexdigest()
    if not conn.execute("SELECT to_regclass('retrieval.bm25_schema_version')").fetchone()[0]:
        if not install:
            raise ValueError('BM25 schema missing; run build first')
        conn.execute(script)
        conn.execute('INSERT INTO retrieval.bm25_schema_version VALUES (1, %s)', (checksum,))
    if conn.execute('SELECT version, checksum FROM retrieval.bm25_schema_version').fetchall() != [(1, checksum)]:
        raise ValueError('Unrecognized BM25 schema version or checksum')


def source_documents(conn):
    rows = manage.load()
    manage.schema(conn, False)
    manage.verify(conn, rows)
    active = conn.execute("""SELECT b.build_id, b.corpus_sha256 FROM retrieval.bge_build b
        JOIN retrieval.active_embedding a USING (build_id)
        JOIN retrieval.bge_build_health h USING (build_id)
        WHERE a.name = 'bge_facts' AND h.source_current""").fetchone()
    if not active:
        raise ValueError('Build/refresh the BGE facts snapshot before BM25')
    records = conn.execute("""SELECT j.case_id, j.extraction_sha256,
        string_agg(f.fact, E'\n' ORDER BY f.ordinal)
        FROM fr.judgment j JOIN fr.fact f USING (case_id)
        GROUP BY j.case_id ORDER BY j.case_id""").fetchall()
    documents = [{'case_id': key, 'extraction_sha256': extraction,
                  'facts_sha256': sha256(facts.encode('utf-8')).hexdigest(), 'facts_text': facts}
                 for key, extraction, facts in records]
    identities = [{k: d[k] for k in ('case_id', 'extraction_sha256', 'facts_sha256')} for d in documents]
    if len(documents) != len(rows['judgment']) or digest(identities) != active[1]:
        raise ValueError('BM25 corpus differs from active BGE corpus')
    bge_records = conn.execute('SELECT case_id, extraction_sha256, facts_text FROM retrieval.bge_case WHERE build_id = %s ORDER BY case_id', (active[0],)).fetchall()
    if records != bge_records:
        raise ValueError('BM25 and BGE facts text differs')
    return documents, active[0], active[1]


def mapping(payload):
    return [(i, d['case_id'], d['extraction_sha256'], d['facts_sha256'], d['tokens_sha256'], d['token_count'])
            for i, d in enumerate(payload['documents'])]


def verify_scores(reference, restored):
    probes = ['arrest detention police', 'article 12(1) equality', 'not informed reasons', 'zzzzunknownterm']
    # Include every vocabulary item across batches, in addition to realistic probes.
    terms = list(reference.idf)
    batches = [tokenize(q) for q in probes] + [terms[i:i + 128] for i in range(0, len(terms), 128)]
    for query in batches:
        np.testing.assert_allclose(reference.get_scores(query), restored.get_scores(query), rtol=1e-12, atol=1e-12)
    return len(batches)


def registered_index(conn, build_id):
    row = conn.execute('SELECT artifact_path, artifact_sha256 FROM retrieval.bm25_build WHERE build_id = %s', (build_id,)).fetchone()
    if not row:
        raise ValueError('BM25 build is not registered')
    path = (ROOT / row[0]).resolve()
    if not path.is_relative_to(INDEX_ROOT.resolve()):
        raise ValueError('BM25 artifact path outside index directory')
    payload, scorer = read_index(path, row[1])
    if payload['build_id'] != build_id:
        raise ValueError('BM25 artifact build ID mismatch')
    actual = conn.execute('SELECT ordinal, case_id, extraction_sha256, facts_sha256, tokens_sha256, token_count FROM retrieval.bm25_document WHERE build_id = %s ORDER BY ordinal', (build_id,)).fetchall()
    if actual != mapping(payload):
        raise ValueError('BM25 database/artifact document mapping mismatch')
    return payload, scorer


def load_active(conn):
    """Checked loader for future retrieval; SQL alone cannot inspect local artifacts."""
    schema(conn)
    row = conn.execute("""SELECT a.build_id FROM retrieval.active_bm25 a
        JOIN retrieval.bm25_build_health h USING (build_id)
        WHERE a.name = 'bm25_facts' AND h.source_current""").fetchone()
    if not row:
        raise ValueError('No current BM25 index; refresh source/BGE and rebuild BM25')
    return registered_index(conn, row[0])


def run(conn, action):
    # Serialize with the source importer, BGE builder, and other BM25 builders.
    for key in (21, 23, 24):
        conn.execute('SELECT pg_advisory_xact_lock(19780907, %s)', (key,))
    schema(conn, install=action == 'build')
    if action == 'status':
        rows = conn.execute('SELECT b.build_id, b.document_count, b.token_count, b.vocabulary_size, b.artifact_path, h.source_current FROM retrieval.bm25_build b JOIN retrieval.active_bm25 a USING (build_id) JOIN retrieval.bm25_build_health h USING (build_id)').fetchall()
        return {'active': [dict(zip(('build_id', 'documents', 'tokens', 'vocabulary', 'artifact_path', 'source_current'), row)) for row in rows], 'artifact_checked': False}
    documents, bge_build, corpus = source_documents(conn)
    if action == 'verify':
        # load_active already checks the implementation and every scoring parameter.
        payload, restored = load_active(conn)
        config = payload['configuration']
    else:
        config = configuration()
    build_id = digest({'configuration': config, 'corpus_sha256': corpus, 'bge_build_id': bge_build})
    expected, reference = make_index(documents, config)
    expected.update(build_id=build_id, bge_build_id=bge_build, corpus_sha256=corpus)
    raw = encoded(expected)
    artifact_hash = sha256(raw).hexdigest()
    path = INDEX_ROOT / build_id / 'index.json'
    if action == 'build':
        # A failed database transaction can leave a reusable, unregistered artifact.
        if not path.exists() or path.read_bytes() != raw:
            atomic_write(path, raw)
        payload, restored = read_index(path, artifact_hash)
    if payload != expected:
        raise ValueError('Saved BM25 index differs from the current facts/configuration')
    probes = verify_scores(reference, restored)
    report = {'build_id': build_id, 'bge_build_id': bge_build, 'corpus_sha256': corpus,
              'documents': len(documents), 'tokens': sum(reference.doc_len),
              'vocabulary': len(reference.idf), 'average_document_length': reference.avgdl,
              'artifact_path': path.relative_to(ROOT).as_posix(), 'artifact_sha256': artifact_hash,
              'artifact_bytes': len(raw), 'score_parity_batches': probes,
              'verified_at': datetime.now(timezone.utc).isoformat()}
    if action == 'build':
        conn.execute('''INSERT INTO retrieval.bm25_build
            (build_id,bge_build_id,corpus_sha256,configuration,artifact_path,artifact_sha256,
             document_count,token_count,vocabulary_size,average_document_length,verification)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (build_id) DO NOTHING''',
            (build_id,bge_build,corpus,Jsonb(config),report['artifact_path'],artifact_hash,
             len(documents),report['tokens'],report['vocabulary'],reference.avgdl,Jsonb(report)))
        if not conn.execute('SELECT 1 FROM retrieval.bm25_document WHERE build_id = %s', (build_id,)).fetchone():
            with conn.cursor().copy('COPY retrieval.bm25_document (build_id,ordinal,case_id,extraction_sha256,facts_sha256,tokens_sha256,token_count) FROM STDIN') as copy:
                for row in mapping(payload):
                    copy.write_row((build_id, *row))
        registered_index(conn, build_id)
        conn.execute("INSERT INTO retrieval.active_bm25 VALUES ('bm25_facts', %s) ON CONFLICT (name) DO UPDATE SET build_id = EXCLUDED.build_id", (build_id,))
    load_active(conn)
    # Re-read files immediately before commit to catch extraction changes during build.
    if source_documents(conn)[1:] != (bge_build, corpus):
        raise ValueError('Source corpus changed during BM25 verification')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'verify', 'status'))
    args = parser.parse_args()
    config = json.loads(manage.CONFIG.read_text(encoding='utf-8'))
    with psycopg.connect(**{**config, 'dbname': manage.DATABASE}) as conn:
        report = run(conn, args.action)
    if args.action != 'status':
        atomic_write(HERE / 'bm25_build_report.json', json.dumps(report, indent=2).encode('utf-8') + b'\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
