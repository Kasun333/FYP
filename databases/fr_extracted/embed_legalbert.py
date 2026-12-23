"""Plan, build, resume or verify offline Legal-BERT fact and issue vectors."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

import numpy as np
import psycopg
from psycopg.types.json import Jsonb

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from databases.fr_extracted import embed_bge as common, manage
from databases.fr_extracted.embed_bge import object_hash, text_hash, vector_array, vector_hash
from databases.fr_extracted.legalbert_encoder import DIMENSIONS, Encoder, aggregate, prepare, project
from databases.fr_extracted.prepare_legalbert import MODEL_ID, REVISION


def ddl(storage):
    script = (HERE / 'schemas/retrieval/legalbert_schema.sql').read_text(encoding='utf-8')
    if storage == 'array':
        prefix = (HERE / 'schemas/retrieval/legalbert_array.sql').read_text(encoding='utf-8')
        script = prefix + '\n' + script.replace(
            'vector(768) NOT NULL CHECK (abs(vector_norm(embedding)-1) < 0.0001)',
            'real[] NOT NULL CHECK (retrieval.legalbert_unit_vector(embedding))')
    return script


def schema(conn, install, requested=None):
    with conn.transaction():
        conn.execute('SELECT pg_advisory_xact_lock(19780907, 22)')
        conn.execute('SELECT pg_advisory_xact_lock(19780907, 25)')
        exists = conn.execute("SELECT to_regclass('retrieval.legalbert_schema_version')").fetchone()[0]
        if exists:
            version, storage, checksum = conn.execute(
                'SELECT version,storage,checksum FROM retrieval.legalbert_schema_version').fetchone()
            if version != 1 or checksum != text_hash(ddl(storage)):
                raise RuntimeError('Unrecognized Legal-BERT schema version or checksum')
            if requested and requested != storage:
                raise RuntimeError(f'Existing Legal-BERT storage is {storage}')
            if storage == 'pgvector':
                common.schema(conn, False)
        elif install:
            storage = requested or 'pgvector'
            if storage == 'pgvector':
                try:
                    common.schema(conn, True)
                except (psycopg.errors.UndefinedFile, psycopg.errors.FeatureNotSupported) as exc:
                    raise RuntimeError(
                        'Cannot initialize pgvector. On a fresh installation you can use '
                        'build --storage array for native PostgreSQL float32 storage.'
                    ) from exc
            script = ddl(storage)
            conn.execute(script)
            conn.execute('INSERT INTO retrieval.legalbert_schema_version VALUES (1,%s,%s)',
                         (storage, text_hash(script)))
        else:
            raise RuntimeError('Run build to initialize Legal-BERT storage')
    return storage


def check_source(conn, rows):
    conn.execute('SELECT pg_advisory_xact_lock(19780907, 21)')
    manage.schema(conn, False)
    manage.verify(conn, rows)


def identify(cases, config):
    model = object_hash({'model': MODEL_ID, 'revision': REVISION, 'config': config})
    # Same full-extraction and facts identity used in the BGE/BM25 reports.
    corpus = object_hash([{'case_id': c.case_id, 'extraction_sha256': c.extraction_sha256,
                           'facts_sha256': text_hash(c.text)} for c in cases])
    build = object_hash({'model_version': model, 'corpus': corpus})
    return dict(build_id=build, model_version_id=model, corpus_sha256=corpus,
                cases=len(cases), chunks=sum(len(c.chunks) for c in cases),
                issues=sum(len(c.issues) for c in cases),
                cases_without_issues=sum(not c.issues for c in cases),
                max_chunk_input_tokens=max(s.tokens for c in cases for s in c.chunks) + 2,
                max_issue_input_tokens=max((s.tokens + 2 for c in cases for i in c.issues
                                            for s in i.chunks), default=0))


def register(conn, plan, config, install):
    model = (MODEL_ID, REVISION, DIMENSIONS, config)
    build = (plan['model_version_id'], plan['corpus_sha256'], plan['cases'], plan['chunks'], plan['issues'])
    if install:
        conn.execute('''INSERT INTO retrieval.embedding_model
            (model_version_id,model_name,revision,dimensions,configuration)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
            (plan['model_version_id'], MODEL_ID, REVISION, DIMENSIONS, Jsonb(config)))
        conn.execute('''INSERT INTO retrieval.legalbert_build
            (build_id,model_version_id,corpus_sha256,expected_cases,expected_chunks,expected_issues)
            VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''', (plan['build_id'], *build))
    if conn.execute('''SELECT model_name,revision,dimensions,configuration
            FROM retrieval.embedding_model WHERE model_version_id=%s''',
            (plan['model_version_id'],)).fetchone() != model:
        raise RuntimeError('Missing or inconsistent model registration')
    if conn.execute('''SELECT model_version_id,corpus_sha256,expected_cases,expected_chunks,expected_issues
            FROM retrieval.legalbert_build WHERE build_id=%s''', (plan['build_id'],)).fetchone() != build:
        raise RuntimeError('Missing or inconsistent Legal-BERT build')


def case_fields(case):
    return (case.extraction_sha256, text_hash(case.text), case.text, len(case.chunks),
            len(case.issues), sum(c.tokens for c in case.chunks))


def chunk_fields(ordinal, chunk):
    return (ordinal, chunk.start, chunk.end, list(chunk.fact_ordinals), chunk.text,
            text_hash(chunk.text), chunk.tokens)


def issue_fields(issue):
    return (issue.ordinal, issue.text, text_hash(issue.text), issue.tokens)


def store_case(conn, build_id, case, encoder, storage):
    def adapt(vector):
        return vector.tolist() if storage == 'array' else vector

    key = (build_id, case.case_id)
    chunks = [encoder.encode(c) for c in case.chunks]
    combined = aggregate(chunks, case.chunks)
    issues = [encoder.encode_issue(i) for i in case.issues]
    with conn.transaction():
        conn.execute('''INSERT INTO retrieval.legalbert_fact_case
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
            (*key, *case_fields(case), adapt(combined), vector_hash(combined)))
        for n, (chunk, vector) in enumerate(zip(case.chunks, chunks, strict=True), 1):
            conn.execute('''INSERT INTO retrieval.legalbert_fact_chunk
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                (*key, *chunk_fields(n, chunk), adapt(vector), vector_hash(vector)))
        for issue, vector in zip(case.issues, issues, strict=True):
            conn.execute('''INSERT INTO retrieval.legalbert_issue
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''',
                (*key, *issue_fields(issue), adapt(vector), vector_hash(vector)))


def checked_vector(record, fields):
    if record is None or record[:-2] != fields:
        raise ValueError('Missing or mismatched source fields')
    vector = vector_array(record[-2])
    norm = np.linalg.norm(vector.astype(np.float64))
    if vector.shape != (DIMENSIONS,) or not np.isfinite(norm) or abs(norm - 1) >= 0.0001:
        raise ValueError('Invalid stored vector')
    if vector_hash(vector) != record[-1]:
        raise ValueError('Vector checksum mismatch')
    return vector


def verify_case(conn, build_id, case):
    key = (build_id, case.case_id)
    saved = conn.execute('''SELECT extraction_sha256,facts_sha256,facts_text,chunk_count,
        issue_count,content_token_count,embedding,embedding_sha256 FROM retrieval.legalbert_fact_case
        WHERE build_id=%s AND case_id=%s''', key).fetchone()
    combined = checked_vector(saved, case_fields(case))
    rows = conn.execute('''SELECT ordinal,char_start,char_end,fact_ordinals,chunk_text,
        text_sha256,content_token_count,embedding,embedding_sha256 FROM retrieval.legalbert_fact_chunk
        WHERE build_id=%s AND case_id=%s ORDER BY ordinal''', key).fetchall()
    vectors = [checked_vector(row, chunk_fields(n, chunk))
               for n, (row, chunk) in enumerate(zip(rows, case.chunks, strict=True), 1)]
    if not np.allclose(combined, aggregate(vectors, case.chunks), atol=1e-6, rtol=0):
        raise ValueError(f'Case aggregation mismatch: {case.case_id}')
    rows = conn.execute('''SELECT ordinal,issue_text,text_sha256,content_token_count,embedding,
        embedding_sha256 FROM retrieval.legalbert_issue
        WHERE build_id=%s AND case_id=%s ORDER BY ordinal''', key).fetchall()
    for row, issue in zip(rows, case.issues, strict=True):
        checked_vector(row, issue_fields(issue))


def compute(conn, cases, plan, tokenizer, threads, limit, storage):
    build_id = plan['build_id']
    existing = {row[0] for row in conn.execute(
        'SELECT case_id FROM retrieval.legalbert_fact_case WHERE build_id=%s', (build_id,))}
    pending = []
    for case in cases:
        if case.case_id in existing:
            verify_case(conn, build_id, case)
        else:
            pending.append(case)
    todo = pending[:limit]
    print(f'{len(existing)} saved cases, computing {len(todo)}', flush=True)
    if todo:
        encoder = Encoder(tokenizer, threads)
        start = time.monotonic()
        for n, case in enumerate(todo, 1):
            store_case(conn, build_id, case, encoder, storage)
            if n == 1 or n % 25 == 0 or n == len(todo):
                print(f'{n}/{len(todo)} new cases in {time.monotonic()-start:.1f}s', flush=True)
    return len(todo) == len(pending)


def finish(conn, cases, plan, config, activate, storage):
    build_id = plan['build_id']
    with conn.transaction():
        current = manage.load()
        check_source(conn, current)
        idx = manage.COLUMNS['judgment'].split().index('extraction_sha256')
        if {r[0]: r[idx] for r in current['judgment']} != {c.case_id: c.extraction_sha256 for c in cases}:
            raise RuntimeError('Source changed during build')
        for case in cases:
            verify_case(conn, build_id, case)
        report = dict(plan, storage=storage, verified_at=datetime.now(timezone.utc).isoformat(), database=manage.DATABASE,
                      dimensions=DIMENSIONS, model_id=MODEL_ID, revision=REVISION, configuration=config,
                      source_and_vector_hashes_verified=True, aggregation_verified=True, no_truncation=True)
        if activate:
            conn.execute("""UPDATE retrieval.legalbert_build SET status='ready',
                completed_at=coalesce(completed_at,now()), verification=%s WHERE build_id=%s""",
                (Jsonb(report), build_id))
            conn.execute('''INSERT INTO retrieval.active_legalbert (build_id) VALUES (%s)
                ON CONFLICT (singleton) DO UPDATE SET build_id=excluded.build_id''', (build_id,))
        if conn.execute('''SELECT active AND source_current FROM retrieval.legalbert_build_health
                WHERE build_id=%s''', (build_id,)).fetchone() != (True,):
            raise RuntimeError('Expected a complete, current, active Legal-BERT build')
    report_path = HERE / 'legalbert_build_report.json'
    report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(f'Verified active build. Report: {report_path}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('plan', 'build', 'verify', 'status'))
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--limit', type=int, help='Maximum new cases for a resumable trial build')
    parser.add_argument('--storage', choices=('pgvector', 'array'),
                        help='Initial storage type (default pgvector). Existing builds auto-detect it.')
    args = parser.parse_args()
    install = args.action == 'build'
    if args.threads < 1 or (args.limit is not None and (not install or args.limit < 1)):
        parser.error('Use positive threads and a positive limit only with build')
    if args.action == 'status':
        with common.connection() as conn:
            schema(conn, False)
            for (row,) in conn.execute('SELECT row_to_json(h) FROM retrieval.legalbert_build_health h'):
                print(json.dumps(row, indent=2))
        return
    tokenizer, config = prepare(args.threads)
    rows = manage.load()
    cases = project(rows, tokenizer)
    plan = identify(cases, config)
    print(json.dumps(plan, indent=2), flush=True)
    if args.action == 'plan':
        return
    with common.connection() as conn:
        with conn.transaction():
            check_source(conn, rows)
        if not conn.execute('SELECT pg_try_advisory_lock(19780907, 26)').fetchone()[0]:
            raise RuntimeError('Another Legal-BERT builder or verifier is running')
        storage = schema(conn, install, args.storage)
        with conn.transaction():
            register(conn, plan, config, install)
        if install and not compute(conn, cases, plan, tokenizer, args.threads, args.limit, storage):
            print('Partial build saved. Run build again to resume.')
            return
        finish(conn, cases, plan, config, install, storage)


if __name__ == '__main__':
    main()
