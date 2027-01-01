"""Read-only BM25 / BGE-M3 case retrieval with a fixed top-25 result limit."""
from __future__ import annotations

from collections import Counter, OrderedDict
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
import re
import threading
import time

import numpy as np
from pgvector.psycopg import register_vector
from rank_bm25 import BM25Okapi

from databases.fr_extracted import build_bm25 as bm25, embed_bge as bge, manage
from databases.fr_extracted.prepare_bge import MODEL_ID, REVISION, MODEL_DIR
from retrieval.storage import database_source, neon_bm25, read_connection, verify_source

TOP_K = 25
RRF_K = 60
MAX_QUERY_CHARS = 6000
MODES = ('hybrid', 'bm25', 'bge')
ROOT = Path(__file__).resolve().parents[1]


def display_name(catalogue_name, parties):
    """Use recorded party names when a newer catalogue title is just a file slug."""
    if not re.match(r'^(?:sc[_\W]*fr|fr[_\W]*\d|sc[_\W]*\d)', catalogue_name, re.I):
        return catalogue_name
    left, right = parties.get('appellants_or_petitioners', []), parties.get('respondents', [])
    if not left or not right:
        return catalogue_name
    def first(names):
        return names[0] + (' and others' if len(names) > 1 and 'others' not in names[0].lower() else '')
    return f'{first(left)} v. {first(right)}'


class SearchInputError(ValueError):
    pass


class IndexUnavailable(RuntimeError):
    pass


def decision_year(value):
    """Use the recorded decision date, including month-only and year-only dates."""
    value = (value or '').strip()
    if re.fullmatch(r'[1-9][0-9]{3}', value):
        return int(value)
    try:
        return date.fromisoformat(value).year
    except ValueError:
        try:
            return datetime.strptime(value, '%B %Y').year
        except ValueError:
            return None


def validate_year(year):
    if year is not None and (type(year) is not int or not 1000 <= year <= date.today().year):
        raise SearchInputError(f'Enter a four-digit year from 1000 through {date.today().year}.')


def validate_query(query, mode, exclusions, known_ids):
    if not isinstance(query, str) or not query.strip():
        raise SearchInputError('Enter a description of the facts to search.')
    query = query.strip()
    if len(query) > MAX_QUERY_CHARS:
        raise SearchInputError(f'Keep the query within {MAX_QUERY_CHARS:,} characters.')
    if '\x00' in query or not bm25.tokenize(query):
        raise SearchInputError('Enter a query containing words or numbers.')
    if mode not in MODES:
        raise SearchInputError('Choose hybrid, bm25 or bge search.')
    if not isinstance(exclusions, list) or any(not isinstance(k, str) for k in exclusions):
        raise SearchInputError('exclude_case_ids must be a list of case IDs.')
    excluded = set(exclusions)
    if excluded - known_ids:
        raise SearchInputError('An excluded case ID is not in the indexed corpus.')
    return query, excluded


def rank_scores(case_ids, lexical, dense, mode, excluded=()):
    """Rank the complete eligible lists, fuse, then cap at 25 unique cases.

    Zero/non-positive lexical scores do not create arbitrary BM25 matches. Dense
    search ranks all eligible cases; no unvalidated relevance threshold is used.
    Exclusions precede ranking, so ranks/fusion never contain the source family.
    """
    excluded = set(excluded)
    indexes = [i for i, key in enumerate(case_ids) if key not in excluded]
    ranks, scores = {}, {}
    for name, values in [('bm25', lexical), ('bge', dense)]:
        if values is None:
            ranks[name], scores[name] = {}, {}
            continue
        values = np.asarray(values, dtype=np.float64)
        if values.shape != (len(case_ids),) or not np.isfinite(values).all():
            raise IndexUnavailable('A retrieval component produced invalid scores.')
        ordering = sorted((i for i in indexes if name != 'bm25' or values[i] > 0),
                          key=lambda i: (-values[i], case_ids[i]))
        ranks[name] = {case_ids[i]: n for n, i in enumerate(ordering, 1)}
        scores[name] = {case_ids[i]: float(values[i]) for i in ordering}
    if mode == 'hybrid':
        candidates = set(ranks['bm25']) | set(ranks['bge'])
        primary = {key: sum(1 / (RRF_K + ranks[m][key]) for m in ('bm25', 'bge') if key in ranks[m])
                   for key in candidates}
    else:
        primary = scores[mode]
    ordered = sorted(primary, key=lambda key: (-primary[key], key))[:TOP_K]
    return [{'rank': n, 'case_id': key, 'score': primary[key],
             'bm25_score': scores['bm25'].get(key), 'bge_score': scores['bge'].get(key),
             'bm25_rank': ranks['bm25'].get(key), 'bge_rank': ranks['bge'].get(key)}
            for n, key in enumerate(ordered, 1)]


def active_builds(conn):
    row = conn.execute("""SELECT b.build_id, b.model_version_id, b.corpus_sha256,
        m.model_name, m.revision, m.dimensions, m.configuration
        FROM retrieval.bge_build b JOIN retrieval.active_embedding a USING(build_id)
        JOIN retrieval.bge_build_health h USING(build_id)
        JOIN retrieval.embedding_model m USING(model_version_id)
        WHERE a.name='bge_facts' AND h.source_current""").fetchone()
    lexical = conn.execute("""SELECT b.build_id, b.bge_build_id, b.corpus_sha256, b.artifact_sha256
        FROM retrieval.bm25_build b JOIN retrieval.active_bm25 a USING(build_id)
        JOIN retrieval.bm25_build_health h USING(build_id)
        WHERE a.name='bm25_facts' AND h.source_current""").fetchone()
    if not row or not lexical or lexical[1:3] != (row[0], row[2]):
        raise IndexUnavailable('BM25 and BGE need current indexes built from the same facts. Refresh the offline indexes first.')
    return row, lexical


class SearchEngine:
    def __init__(self):
        self.lock = threading.Lock()
        self.encoder = None
        self.tokenizer = None
        self.query_cache = OrderedDict()
        self.model_state = 'not_loaded'
        self.source = database_source()
        with read_connection(self.source) as conn:
            model, lexical = active_builds(conn)
            self.build_ids = {'bge': model[0], 'bm25': lexical[0], 'corpus_sha256': model[2]}
            self.model_config = model[6]
            if model[3:6] != (MODEL_ID, REVISION, bge.DIMENSIONS):
                raise IndexUnavailable('The active vectors require a different BGE model or revision.')
            required = {'recipe': bge.RECIPE, 'max_input_tokens': bge.MAX_TOKENS,
                        'chunk_pooling': 'last_hidden_state[:,0] then L2 normalization',
                        'case_pooling': 'content-token-weighted mean of chunk vectors then L2 normalization',
                        'overlap_tokens': 0, 'dtype': 'float32', 'attention': 'sdpa'}
            if any(self.model_config.get(k) != v for k, v in required.items()):
                raise IndexUnavailable('The active BGE embedding recipe is incompatible with this query encoder.')
            # This compares every original source field, not just the facts hashes.
            verify_source(conn)
            self.artifact_hash = lexical[3]
            if self.source == 'neon':
                self.payload, self.lexical = neon_bm25(conn, lexical[0], self.artifact_hash)
            else:
                self.payload, self.lexical = bm25.load_active(conn)
                path = conn.execute('SELECT artifact_path FROM retrieval.bm25_build WHERE build_id=%s', (lexical[0],)).fetchone()[0]
                self.artifact_path = ROOT / path
                self.artifact_stat = self._stat(self.artifact_path)
            register_vector(conn)
            rows = conn.execute('''SELECT c.case_id,c.extraction_sha256,c.facts_sha256,c.facts_text,
                c.embedding,c.embedding_sha256,j.case_name,j.manifest_year,j.judgment_date_text,j.pdf_path
                FROM retrieval.bge_case c JOIN fr.judgment j USING(case_id)
                WHERE c.build_id=%s ORDER BY c.case_id''', (model[0],), binary=True).fetchall()
            parties = {}
            for key, role, name in conn.execute('SELECT case_id,role,name FROM fr.party ORDER BY case_id,role,ordinal'):
                parties.setdefault(key, {}).setdefault(role, []).append(name)
        self.case_ids = [r[0] for r in rows]
        self.known_ids = set(self.case_ids)
        docs = self.payload['documents']
        if self.case_ids != [d['case_id'] for d in docs]:
            raise IndexUnavailable('BM25 and BGE case mappings differ.')
        self.cases, vectors = {}, []
        for row, doc in zip(rows, docs):
            key, source_hash, facts_hash, facts, vector, vector_hash, title, year, judgment_date, pdf = row
            if (source_hash, facts_hash) != (doc['extraction_sha256'], doc['facts_sha256']) or bge.text_hash(facts) != facts_hash:
                raise IndexUnavailable(f'The stored facts differ between indexes: {key}')
            vector = bge.vector_array(vector)
            if vector.shape != (bge.DIMENSIONS,) or not np.isfinite(vector).all() or bge.vector_hash(vector) != vector_hash:
                raise IndexUnavailable(f'Invalid stored BGE vector: {key}')
            if abs(float(np.linalg.norm(vector)) - 1.) > .0001:
                raise IndexUnavailable(f'Stored BGE vector is not normalized: {key}')
            vectors.append(vector)
            pdf_path = (manage.SOURCE / pdf).resolve() if pdf else None
            if pdf_path and not pdf_path.is_relative_to(manage.SOURCE.resolve()):
                raise IndexUnavailable('A case PDF path falls outside the FR collection.')
            self.cases[key] = {'case_id': key, 'case_name': title, 'year': year,
                               'judgment_year': decision_year(judgment_date),
                               'display_name': display_name(title, parties.get(key, {})),
                               'judgment_date': judgment_date, 'facts': facts, '_pdf_path': pdf_path}
        self.matrix = np.stack(vectors).astype(np.float64)
        # Exact cosine similarity, without assuming float32 unit norms are exact.
        self.matrix /= np.linalg.norm(self.matrix, axis=1, keepdims=True)

    @staticmethod
    def _stat(path):
        stat = path.stat()
        return stat.st_size, stat.st_mtime_ns

    def _check_current(self):
        with read_connection(self.source) as conn:
            model, lexical = active_builds(conn)
            if (model[0], lexical[0], model[2], lexical[3]) != (self.build_ids['bge'], self.build_ids['bm25'], self.build_ids['corpus_sha256'], self.artifact_hash):
                raise IndexUnavailable('The indexes changed. Restart the search app to load the new builds.')
            verify_source(conn)
            if self.source == 'neon':
                row = conn.execute("""SELECT encode(sha256(content),'hex') FROM retrieval.bm25_artifact
                    WHERE build_id=%s""", (lexical[0],)).fetchone()
                if not row or row[0] != self.artifact_hash:
                    raise IndexUnavailable('The published BM25 index changed. Check the Neon snapshot.')
                return
        current = self._stat(self.artifact_path)
        if current != self.artifact_stat:
            if sha256(self.artifact_path.read_bytes()).hexdigest() != self.artifact_hash:
                raise IndexUnavailable('The saved BM25 index changed. Restore or rebuild it before searching.')
            self.artifact_stat = current

    def _query_vector(self, query):
        if query in self.query_cache:
            self.query_cache.move_to_end(query)
            return self.query_cache[query]
        if self.encoder is None:
            if self.model_state == 'failed':
                raise IndexUnavailable('The BGE model failed to load. Check its local files and restart the search app.')
            self.model_state = 'loading'
            try:
                from transformers import AutoTokenizer
                manifest = bge.validate_model_files()
                if manifest['files'] != self.model_config['model_files']:
                    raise IndexUnavailable('Local BGE model files do not match the indexed model.')
                tokenizer = AutoTokenizer.from_pretrained(str(MODEL_DIR), local_files_only=True, trust_remote_code=False, use_fast=True)
                tokenizer.model_max_length = 8192
                encoder = bge.Encoder(tokenizer, self.model_config.get('cpu_threads', 4))
                self.tokenizer, self.encoder = tokenizer, encoder
                self.model_state = 'ready'
            except Exception:
                self.model_state = 'failed'
                raise
        _, chunks = bge.chunks_for_facts([query], self.tokenizer)
        if len(chunks) > 8:
            raise SearchInputError('This query is too long for an interactive search. Shorten it and try again.')
        vectors = [self.encoder.encode(c.text) for c in chunks]
        vector = bge.aggregate(vectors, [c.tokens for c in chunks]).astype(np.float64)
        vector /= np.linalg.norm(vector)
        result = (vector, len(chunks))
        self.query_cache[query] = result
        if len(self.query_cache) > 16:
            self.query_cache.popitem(last=False)
        return result

    def status(self):
        return {'status': 'ready', 'database': self.source, 'case_count': len(self.case_ids), 'top_k': TOP_K,
                'model_state': self.model_state, 'modes': list(MODES), 'builds': self.build_ids}

    def case_details(self, key):
        if key not in self.cases:
            raise SearchInputError('Case not found in the indexed corpus.')
        return {k: v for k, v in self.cases[key].items() if not k.startswith('_')}

    def pdf_path(self, key):
        if key not in self.cases:
            raise SearchInputError('Case not found in the indexed corpus.')
        path = self.cases[key]['_pdf_path']
        return path if path and path.is_file() else None

    def _component_scores(self, query, mode, excluded, through_year):
        """Score a validated query against the loaded snapshot for UI or batch use."""
        ids, matrix = self.case_ids, self.matrix
        eligible_count = len(ids) - len(excluded)
        lexical, dense, chunks = None, None, None
        use_lexical = mode in ('hybrid', 'bm25')
        scorer = self.lexical
        if through_year is not None:
            positions = [i for i, key in enumerate(ids) if key not in excluded
                         and (year := self.cases[key]['judgment_year']) is not None
                         and year <= through_year]
            ids = [ids[i] for i in positions]
            eligible_count = len(ids)
            if ids and use_lexical:
                # Recompute IDF and average length without future cases. Term
                # counts suffice because Okapi does not use token order.
                documents = (list(Counter(scorer.doc_freqs[i]).elements()) for i in positions)
                scorer = BM25Okapi(documents, **self.payload['configuration']['parameters'])
            if ids and mode != 'bm25':
                matrix = matrix[positions]
        if eligible_count and use_lexical:
            lexical = scorer.get_scores(bm25.tokenize(query))
        if eligible_count and mode in ('hybrid', 'bge'):
            vector, chunks = self._query_vector(query)
            dense = np.clip(matrix @ vector, -1., 1.)
        return ids, lexical, dense, chunks, eligible_count

    def search(self, query, mode='hybrid', exclude_case_ids=None, through_year=None):
        query, excluded = validate_query(query, mode, [] if exclude_case_ids is None else exclude_case_ids, self.known_ids)
        validate_year(through_year)
        start = time.perf_counter()
        with self.lock:
            self._check_current()
            ids, lexical, dense, chunks, eligible_count = self._component_scores(query, mode, excluded, through_year)
            ranked = rank_scores(ids, lexical, dense, mode, excluded)
            for row in ranked:
                case = self.cases[row['case_id']]
                row.update(case_name=case['case_name'], display_name=case['display_name'], year=case['year'], judgment_date=case['judgment_date'],
                           judgment_year=case['judgment_year'],
                           facts_excerpt=case['facts'][:450] + ('…' if len(case['facts']) > 450 else ''),
                           pdf_available=self.pdf_path(row['case_id']) is not None)
        return {'query': query, 'mode': mode, 'top_k': TOP_K, 'returned': len(ranked),
                'corpus_cases': len(self.case_ids), 'eligible_cases': eligible_count, 'through_year': through_year,
                'excluded_case_ids': sorted(excluded), 'query_chunks': chunks,
                'elapsed_ms': round((time.perf_counter() - start) * 1000),
                'fusion': {'method': 'reciprocal_rank_fusion', 'k': RRF_K, 'weights': {'bm25': 1, 'bge': 1},
                           'rank_depth': 'all_eligible_cases'} if mode == 'hybrid' else None,
                'builds': self.build_ids, 'results': ranked}
