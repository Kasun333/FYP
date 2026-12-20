"""Build and verify local BGE-M3 facts embeddings in PostgreSQL. No online retrieval."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
# Inference is strictly offline. Downloads are a separate, explicit preparation step.
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
os.environ['TOKENIZERS_PARALLELISM'] = 'false'
os.environ['HF_HOME'] = str(ROOT / 'legislation/.local/huggingface')

import numpy as np
import psycopg
from psycopg.types.json import Jsonb
from pgvector.psycopg import register_vector
from databases.fr_extracted import manage, schema_layout
from databases.fr_extracted.prepare_bge import MODEL_ID, REVISION, MODEL_DIR, digest

DIMENSIONS = 1024
MAX_TOKENS = 512
RECIPE = 'facts-newline-nonoverlap-sentence-first-cls-tokenweighted-l2-v1'


def text_hash(text):
    return sha256(text.encode('utf-8')).hexdigest()


def object_hash(value):
    return text_hash(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')))


def vector_array(vector):
    # pgvector 0.5 returns Vector objects; older adapters return NumPy arrays.
    if hasattr(vector, 'to_numpy'):
        vector = vector.to_numpy()
    return np.asarray(vector, dtype=np.float32)


def vector_hash(vector):
    return sha256(vector_array(vector).astype('<f4', copy=False).tobytes()).hexdigest()


def normalized(vector):
    vector = vector_array(vector)
    norm = float(np.linalg.norm(vector.astype(np.float64)))
    if vector.shape != (DIMENSIONS,) or not np.isfinite(vector).all() or not np.isfinite(norm) or norm <= 0:
        raise ValueError('Invalid BGE vector: dimension, finiteness or norm')
    return np.asarray(vector / norm, dtype=np.float32)


def aggregate(vectors, weights):
    if len(vectors) != len(weights) or not len(vectors) or any(w <= 0 for w in weights):
        raise ValueError('Invalid chunk weights')
    return normalized(np.average(np.asarray(vectors, dtype=np.float64), axis=0, weights=weights))


@dataclass(frozen=True)
class Chunk:
    start: int
    end: int
    text: str
    tokens: int
    fact_ordinals: tuple[int, ...]


@dataclass
class Case:
    case_id: str
    extraction_sha256: str
    text: str
    chunks: list[Chunk]


def chunks_for_facts(facts, tokenizer, max_tokens=MAX_TOKENS):
    """Exact, non-overlapping Unicode spans; never silently truncate model input."""
    text = '\n'.join(facts)
    if not text.strip():
        raise ValueError('Cannot embed empty facts')
    budget = max_tokens - tokenizer.num_special_tokens_to_add(pair=False)
    if budget < 2:
        raise ValueError('Token budget too small')
    ranges, cursor = [], 0
    for ordinal, fact in enumerate(facts, 1):
        ranges.append((cursor, cursor + len(fact), ordinal))
        cursor += len(fact) + 1
    chunks, start = [], 0
    while start < len(text):
        remaining = text[start:]
        encoded = tokenizer(remaining, add_special_tokens=False, return_offsets_mapping=True, truncation=False, verbose=False)
        ids, offsets = encoded['input_ids'], encoded['offset_mapping']
        if not ids:
            # Preserve trailing whitespace in the previous chunk's source span.
            if not chunks:
                raise ValueError('Facts contain no tokens')
            last = chunks.pop()
            chunks.append(Chunk(last.start, len(text), text[last.start:], last.tokens, last.fact_ordinals))
            break
        if len(ids) <= budget:
            end = len(text)
        else:
            hard_end = offsets[budget][0]
            # Prefer complete facts or sentences; avoid very small chunks.
            boundaries = [m.end() for m in re.finditer(r'\n|[.!?][\"\u201d\u2019\)]*\s+', remaining[:hard_end])]
            choices = [pos for pos in boundaries if pos >= hard_end // 2]
            end = start + (choices[-1] if choices else hard_end)
        if end <= start:
            raise ValueError('Tokenizer offsets cannot produce a nonempty chunk')
        content = text[start:end]
        count = len(tokenizer(content, add_special_tokens=False, truncation=False, verbose=False)['input_ids'])
        while count > budget:
            # Re-tokenization at a substring boundary may add a token.
            end -= 1
            content = text[start:end]
            count = len(tokenizer(content, add_special_tokens=False, truncation=False, verbose=False)['input_ids'])
        if not count:
            raise ValueError('Empty-token chunk')
        ordinals = tuple(n for left, right, n in ranges if left < end and start < right)
        chunks.append(Chunk(start, end, content, count, ordinals))
        start = end
    if ''.join(c.text for c in chunks) != text:
        raise ValueError('Chunking lost source content')
    return text, chunks


def connection():
    config = json.loads(manage.CONFIG.read_text(encoding='utf-8'))
    return psycopg.connect(**{**config, 'dbname': manage.DATABASE}, autocommit=True)


def schema(conn, install=False):
    script = (HERE / 'schemas/retrieval/bge_schema.sql').read_text(encoding='utf-8')
    checksum = text_hash(script)
    with conn.transaction():
        conn.execute('SELECT pg_advisory_xact_lock(19780907, 22)')
        if install:
            conn.execute('CREATE EXTENSION IF NOT EXISTS vector')
        exists = conn.execute("SELECT to_regnamespace('retrieval')").fetchone()[0]
        if not exists and install:
            conn.execute(script)
            conn.execute('INSERT INTO retrieval.schema_version VALUES (1, %s)', (checksum,))
        if conn.execute('SELECT version, checksum FROM retrieval.schema_version').fetchall() != [(1, checksum)]:
            raise RuntimeError('Unrecognized retrieval schema version/checksum')
    register_vector(conn)


def validate_model_files():
    manifest = json.loads((MODEL_DIR / 'download_manifest.json').read_text(encoding='utf-8'))
    if manifest['model_id'] != MODEL_ID or manifest['revision'] != REVISION:
        raise RuntimeError('Wrong downloaded model')
    for name, info in manifest['files'].items():
        path = MODEL_DIR / name
        if path.stat().st_size != info['size'] or digest(path) != info['sha256']:
            raise RuntimeError(f'Model file changed: {name}')
    pooling = json.loads((MODEL_DIR / '1_Pooling/config.json').read_text(encoding='utf-8'))
    if not pooling['pooling_mode_cls_token'] or pooling['word_embedding_dimension'] != DIMENSIONS:
        raise RuntimeError('Unexpected BGE pooling configuration')
    return manifest


def prepare(conn, threads=4, *, verify=False):
    from transformers import AutoTokenizer
    manifest = validate_model_files()
    tokenizer = AutoTokenizer.from_pretrained(str(MODEL_DIR), local_files_only=True, trust_remote_code=False, use_fast=True)
    tokenizer.model_max_length = 8192
    # Validate all source fields against both JSON and PostgreSQL before projecting facts.
    rows = manage.load()
    with conn.transaction():
        conn.execute('SELECT pg_advisory_xact_lock(19780907, 21)')
        manage.schema(conn, False)
        manage.verify(conn, rows)
    facts = {}
    for case_id, ordinal, fact in rows['fact']:
        facts.setdefault(case_id, []).append((ordinal, fact))
    sha_index = manage.COLUMNS['judgment'].split().index('extraction_sha256')
    cases = []
    for row in sorted(rows['judgment']):
        text, chunks = chunks_for_facts([v for _, v in sorted(facts.get(row[0], []))], tokenizer)
        cases.append(Case(row[0], row[sha_index], text, chunks))
    config = {
        'recipe': RECIPE, 'max_input_tokens': MAX_TOKENS, 'overlap_tokens': 0,
        'chunk_pooling': 'last_hidden_state[:,0] then L2 normalization',
        'case_pooling': 'content-token-weighted mean of chunk vectors then L2 normalization',
        'device': 'cpu', 'dtype': 'float32', 'trust_remote_code': False,
        'cpu_threads': threads, 'interop_threads': 1, 'attention': 'sdpa',
        'model_files': manifest['files'], 'script_sha256': digest(Path(__file__)),
        'packages': {n: importlib.metadata.version(n) for n in ['torch', 'transformers', 'tokenizers', 'numpy', 'pgvector', 'psycopg']},
    }
    if verify:
        active = conn.execute("""SELECT m.configuration FROM retrieval.active_embedding a
            JOIN retrieval.bge_build b USING (build_id)
            JOIN retrieval.embedding_model m USING (model_version_id)
            WHERE a.name='bge_facts'""").fetchone()
        if active and schema_layout.matches(active[0], config, 'script_sha256'):
            config = active[0]
    model_version = object_hash({'model': MODEL_ID, 'revision': REVISION, 'config': config})
    corpus = [{'case_id': c.case_id, 'extraction_sha256': c.extraction_sha256, 'facts_sha256': text_hash(c.text)} for c in cases]
    corpus_hash = object_hash(corpus)
    build_id = object_hash({'model_version': model_version, 'corpus': corpus_hash})
    return tokenizer, cases, config, model_version, corpus_hash, build_id


class Encoder:
    def __init__(self, tokenizer, threads):
        import torch
        from transformers import AutoModel
        torch.set_num_threads(threads)
        torch.set_num_interop_threads(1)
        torch.manual_seed(0)
        self.torch, self.tokenizer = torch, tokenizer
        self.model, loading = AutoModel.from_pretrained(
            str(MODEL_DIR), local_files_only=True, trust_remote_code=False,
            dtype=torch.float32, attn_implementation='sdpa',
            weights_only=True, output_loading_info=True,
        )
        missing = [key for key in loading.get('missing_keys', []) if not key.startswith('pooler.')]
        if missing or loading.get('mismatched_keys') or loading.get('error_msgs'):
            raise RuntimeError(f'Incomplete BGE encoder checkpoint: {loading}')
        self.model = self.model.to('cpu').eval()
        if self.model.config.hidden_size != DIMENSIONS:
            raise RuntimeError('Wrong embedding dimension')

    def encode(self, text):
        tokens = self.tokenizer(text, return_tensors='pt', truncation=False, padding=False)
        if tokens['input_ids'].shape[1] > MAX_TOKENS:
            raise RuntimeError('Input exceeds configured model budget; truncation forbidden')
        with self.torch.inference_mode():
            output = self.model(**tokens)
            vector = output.last_hidden_state[0, 0].float().cpu().numpy().copy()
        return normalized(vector)


def verify_case(conn, build_id, case):
    saved = conn.execute('''SELECT extraction_sha256, facts_sha256, facts_text, chunk_count,
        content_token_count, embedding, embedding_sha256 FROM retrieval.bge_case
        WHERE build_id=%s AND case_id=%s''', (build_id, case.case_id)).fetchone()
    if saved is None:
        raise RuntimeError(f'Missing case {case.case_id}')
    saved = (*saved[:5], vector_array(saved[5]), saved[6])
    expected = (case.extraction_sha256, text_hash(case.text), case.text, len(case.chunks), sum(c.tokens for c in case.chunks))
    if saved[:5] != expected:
        raise RuntimeError(f'Case source mismatch: {case.case_id}')
    records = conn.execute('''SELECT ordinal,char_start,char_end,fact_ordinals,chunk_text,
        text_sha256,content_token_count,embedding,embedding_sha256 FROM retrieval.bge_chunk
        WHERE build_id=%s AND case_id=%s ORDER BY ordinal''', (build_id, case.case_id)).fetchall()
    if len(records) != len(case.chunks):
        raise RuntimeError(f'Chunk count mismatch: {case.case_id}')
    vectors, norms = [], []
    for n, (record, chunk) in enumerate(zip(records, case.chunks), 1):
        record = (*record[:7], vector_array(record[7]), record[8])
        if record[:7] != (n, chunk.start, chunk.end, list(chunk.fact_ordinals), chunk.text, text_hash(chunk.text), chunk.tokens):
            raise RuntimeError(f'Chunk source mismatch: {case.case_id}/{n}')
        vectors.append(record[7])
        if vector_hash(record[7]) != record[8]:
            raise RuntimeError('Chunk vector checksum mismatch')
    for vector in [*vectors, saved[5]]:
        if vector.shape != (DIMENSIONS,) or not np.isfinite(vector).all():
            raise RuntimeError('Invalid stored vector')
        norm = float(np.linalg.norm(vector.astype(np.float64)))
        if abs(norm - 1) > 0.0001:
            raise RuntimeError('Stored vector is not normalized')
        norms.append(norm)
    if vector_hash(saved[5]) != saved[6]:
        raise RuntimeError('Case vector checksum mismatch')
    computed = aggregate(vectors, [c.tokens for c in case.chunks])
    if not np.allclose(computed, saved[5], rtol=0, atol=1e-6):
        raise RuntimeError('Case aggregation mismatch')
    return min(norms), max(norms)


def verify_all(conn, cases, build_id):
    stored_ids = {r[0] for r in conn.execute('SELECT case_id FROM retrieval.bge_case WHERE build_id=%s', (build_id,))}
    if stored_ids != {c.case_id for c in cases}:
        raise RuntimeError('Incomplete or unexpected case coverage')
    bounds = [verify_case(conn, build_id, c) for c in cases]
    total_chunks = conn.execute('SELECT count(*) FROM retrieval.bge_chunk WHERE build_id=%s', (build_id,)).fetchone()[0]
    if total_chunks != sum(len(c.chunks) for c in cases):
        raise RuntimeError('Unexpected chunk coverage')
    # Sources must still match at the end, including changes made during a long run.
    rows = manage.load()
    manage.verify(conn, rows)
    index = manage.COLUMNS['judgment'].split().index('extraction_sha256')
    if {r[0]: r[index] for r in rows['judgment']} != {c.case_id: c.extraction_sha256 for c in cases}:
        raise RuntimeError('Sources changed during embedding build')
    return {'cases': len(cases), 'chunks': total_chunks, 'dimensions': DIMENSIONS,
            'min_norm': min(b[0] for b in bounds), 'max_norm': max(b[1] for b in bounds),
            'source_and_vector_hashes_verified': True, 'aggregation_verified': True,
            'source_coverage_verified': True, 'no_truncation': True,
            'max_chunk_input_tokens': max(c.tokens for case in cases for c in case.chunks) + 2}


def build(conn, tokenizer, cases, config, model_version, corpus_hash, build_id, threads, limit):
    if not conn.execute('SELECT pg_try_advisory_lock(19780907, 23)').fetchone()[0]:
        raise RuntimeError('Another embedding builder is already running')
    with conn.transaction():
        conn.execute('''INSERT INTO retrieval.embedding_model
            (model_version_id,model_name,revision,dimensions,configuration)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
            (model_version, MODEL_ID, REVISION, DIMENSIONS, Jsonb(config)))
        conn.execute('''INSERT INTO retrieval.bge_build
            (build_id,model_version_id,corpus_sha256,expected_cases,expected_chunks,status)
            VALUES (%s,%s,%s,%s,%s,'building') ON CONFLICT DO NOTHING''',
            (build_id,model_version,corpus_hash,len(cases),sum(len(c.chunks) for c in cases)))
    existing = {r[0] for r in conn.execute('SELECT case_id FROM retrieval.bge_case WHERE build_id=%s', (build_id,))}
    pending = []
    for case in cases:
        if case.case_id in existing:
            verify_case(conn, build_id, case)
        else:
            pending.append(case)
    if limit:
        pending = pending[:limit]
    print(json.dumps({'build_id':build_id,'cases':len(cases),'chunks':sum(len(c.chunks) for c in cases),
                      'already_complete':len(existing),'to_compute':len(pending)}), flush=True)
    start = time.monotonic()
    if pending:
        print('Loading pinned BGE-M3 on CPU in float32...', flush=True)
        encoder = Encoder(tokenizer, threads)
        print('Model loaded.', flush=True)
    for i, case in enumerate(pending, 1):
        vectors = [encoder.encode(c.text) for c in case.chunks]
        case_vector = aggregate(vectors, [c.tokens for c in case.chunks])
        with conn.transaction():
            conn.execute('''INSERT INTO retrieval.bge_case VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                (build_id,case.case_id,case.extraction_sha256,text_hash(case.text),case.text,len(case.chunks),
                 sum(c.tokens for c in case.chunks),case_vector,vector_hash(case_vector)))
            with conn.cursor() as cur:
                cur.executemany('''INSERT INTO retrieval.bge_chunk VALUES
                    (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                    [(build_id,case.case_id,n,c.start,c.end,list(c.fact_ordinals),c.text,text_hash(c.text),
                      c.tokens,v,vector_hash(v)) for n,(c,v) in enumerate(zip(case.chunks,vectors),1)])
            verify_case(conn, build_id, case)
        print(json.dumps({'completed_cases':len(existing)+i,'total_cases':len(cases),
                          'case_id':case.case_id,'chunks':len(case.chunks),
                          'elapsed_seconds':round(time.monotonic()-start,1)}), flush=True)
    count = conn.execute('SELECT count(*) FROM retrieval.bge_case WHERE build_id=%s', (build_id,)).fetchone()[0]
    if count < len(cases):
        print('Partial build saved; run build again to resume. Not activated.', flush=True)
        return
    with conn.transaction():
        conn.execute('SELECT pg_advisory_xact_lock(19780907, 21)')
        report = verify_all(conn, cases, build_id)
        conn.execute("UPDATE retrieval.bge_build SET status='ready',completed_at=now(),verification=%s WHERE build_id=%s",
                     (Jsonb(report),build_id))
        conn.execute('''INSERT INTO retrieval.active_embedding VALUES ('bge_facts',%s)
            ON CONFLICT (name) DO UPDATE SET build_id=excluded.build_id''',(build_id,))
    write_report(report, config, model_version, corpus_hash, build_id)


def write_report(report, config, model_version, corpus_hash, build_id):
    report.update({'verified_at':datetime.now(timezone.utc).isoformat(), 'database':manage.DATABASE,
                   'build_id':build_id,'model_id':MODEL_ID,'revision':REVISION,'model_version_id':model_version,
                   'corpus_sha256':corpus_hash,'configuration':config})
    (HERE / 'bge_build_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan','build','verify','status'])
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--limit', type=int, help='Compute at most this many missing cases; partial builds are not activated')
    args = parser.parse_args()
    if args.threads < 1 or (args.limit is not None and args.limit < 1):
        parser.error('threads and limit must be positive')
    with connection() as conn:
        if args.action == 'status':
            schema(conn)
            print(json.dumps(conn.execute('SELECT row_to_json(h) FROM retrieval.bge_build_health h ORDER BY build_id').fetchall(), default=str,indent=2))
            return
        tokenizer,cases,config,model_version,corpus_hash,build_id = prepare(conn, args.threads, verify=args.action=='verify')
        if args.action == 'plan':
            print(json.dumps({'cases':len(cases),'chunks':sum(len(c.chunks) for c in cases),
                              'content_tokens':sum(c.tokens for x in cases for c in x.chunks),
                              'max_chunks_per_case':max(len(c.chunks) for c in cases),
                              'model_revision':REVISION,'build_id':build_id},indent=2))
            return
        schema(conn, install=args.action=='build')
        if args.action == 'build':
            build(conn,tokenizer,cases,config,model_version,corpus_hash,build_id,args.threads,args.limit)
        else:
            with conn.transaction():
                conn.execute('SELECT pg_advisory_xact_lock(19780907, 21)')
                report = verify_all(conn,cases,build_id)
            write_report(report,config,model_version,corpus_hash,build_id)


if __name__ == '__main__':
    main()
