import json
import os
import threading
import unittest
from hashlib import sha256
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np
from rank_bm25 import BM25Okapi

from retrieval.service import (rank_scores, validate_query, display_name, SearchInputError,
                               SearchEngine, decision_year, validate_year, TOP_K, RRF_K)
from retrieval.server import SearchServer
from retrieval import storage


class StorageTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_neon_default_and_local_opt_in(self):
        self.assertEqual(storage.database_source(), 'neon')
        os.environ['FR_RETRIEVAL_SOURCE'] = 'local'
        self.assertEqual(storage.database_source(), 'local')
        os.environ['FR_RETRIEVAL_SOURCE'] = 'unknown'
        with self.assertRaises(ValueError):
            storage.database_source()

    @patch.object(storage.store, 'connect_local')
    @patch.object(storage.store, 'connect', side_effect=RuntimeError('unavailable'))
    def test_failed_neon_connection_stays_offline(self, neon, local):
        with self.assertRaisesRegex(RuntimeError, 'unavailable'):
            with storage.read_connection('neon'):
                self.fail('Unexpected connection')
        local.assert_not_called()

    @patch.object(storage.bm25, 'schema')
    def test_cloud_index_requires_matching_bytes_and_document_map(self, schema):
        db = Mock()
        raw = b'{"build_id":"test","documents":[]}'
        db.execute.return_value.fetchone.return_value = (raw,)
        with self.assertRaisesRegex(ValueError, 'corrupt'):
            storage.neon_bm25(db, 'test', 'wrong checksum')
        db.execute.return_value.fetchall.return_value = [(1, 'unexpected')]
        with self.assertRaisesRegex(ValueError, 'mapping'):
            storage.neon_bm25(db, 'test', sha256(raw).hexdigest())

    def test_source_digest_accounts_for_duplicates_and_nulls(self):
        a, b = ('abc', 1, None), ('abc', 1, '')
        self.assertEqual(storage.row_digest([a, b]), storage.row_digest([b, a]))
        self.assertNotEqual(storage.row_digest([a]), storage.row_digest([b]))
        self.assertNotEqual(storage.row_digest([a]), storage.row_digest([a, a]))

    @unittest.skipUnless(os.getenv('FR_TEST_DB') == '1', 'Set FR_TEST_DB=1 for local PostgreSQL')
    def test_check_source_in_read_only_snapshot(self):
        with storage.read_connection('local') as db:
            self.assertEqual(db.execute('SHOW transaction_read_only').fetchone(), ('on',))
            storage.verify_source(db)
            with patch.object(storage.manage, 'load', return_value={'fact': []}):
                with self.assertRaisesRegex(ValueError, 'fr.fact'):
                    storage.verify_source(db)


class RankingTests(unittest.TestCase):
    def test_file_slug_titles_use_recorded_parties(self):
        parties = {'appellants_or_petitioners': ['Perera'], 'respondents': ['Silva', 'Inspector General']}
        self.assertEqual(display_name('sc_fr_296_2014', parties), 'Perera v. Silva and others')
        self.assertEqual(display_name('In re an Application', parties), 'In re an Application')
        self.assertEqual(display_name('sc_fr_296_2014', {}), 'sc_fr_296_2014')

    def test_top_25_unique_and_stable_ties(self):
        ids = [f'case-{i:02}' for i in range(40)]
        result = rank_scores(ids, np.ones(40), None, 'bm25')
        self.assertEqual(len(result), TOP_K)
        self.assertEqual([r['case_id'] for r in result], ids[:25])
        self.assertEqual([r['rank'] for r in result], list(range(1, 26)))

    def test_fusion_rewards_agreement_and_keeps_component_scores(self):
        rows = rank_scores(['a', 'b', 'c'], [30, 20, 10], [.1, .2, .3], 'hybrid')
        a = next(r for r in rows if r['case_id'] == 'a')
        self.assertAlmostEqual(a['score'], 1/(RRF_K+1) + 1/(RRF_K+3))
        self.assertEqual(a['bm25_score'], 30)
        self.assertEqual(a['bge_score'], .1)
        # Different raw score scales must not affect reciprocal rank fusion.
        scaled = rank_scores(['a', 'b', 'c'], [30000, 20000, 10000], [.1, .2, .3], 'hybrid')
        self.assertEqual([r['score'] for r in rows], [r['score'] for r in scaled])

    def test_exclusion_precedes_ranking_and_refills_results(self):
        ids = [f'case-{i:02}' for i in range(30)]
        rows = rank_scores(ids, list(range(30, 0, -1)), np.arange(30, 0, -1), 'hybrid', {ids[0], ids[1]})
        self.assertEqual(len(rows), 25)
        self.assertEqual(rows[0]['case_id'], ids[2])
        self.assertEqual(rows[0]['bm25_rank'], 1)
        self.assertEqual(rows[0]['bge_rank'], 1)
        self.assertAlmostEqual(rows[0]['score'], 2/61)

    def test_zero_bm25_scores_never_create_false_keyword_matches(self):
        self.assertEqual(rank_scores(['a', 'b'], [0, 0], None, 'bm25'), [])
        result = rank_scores(['a', 'b'], [0, 0], [.4, .8], 'hybrid')
        self.assertEqual(result[0]['case_id'], 'b')
        self.assertIsNone(result[0]['bm25_rank'])
        self.assertAlmostEqual(result[0]['score'], 1/61)

    def test_query_validation(self):
        for query in (' ', '...', 'a'*6001, None, '\x00hello'):
            with self.assertRaises(SearchInputError):
                validate_query(query, 'hybrid', [], {'a'})
        for mode, exclusions in [('wrong', []), ('bge', ['missing']), ('bge', 'a')]:
            with self.assertRaises(SearchInputError):
                validate_query('facts', mode, exclusions, {'a'})
        self.assertEqual(validate_query(' facts ', 'hybrid', ['a', 'a'], {'a'}), ('facts', {'a'}))


class YearFilterTests(unittest.TestCase):
    def setUp(self):
        engine = self.engine = SearchEngine.__new__(SearchEngine)
        engine.lock = threading.Lock()
        engine.build_ids = {}
        engine._check_current = Mock()
        engine._query_vector = Mock(return_value=(np.array([1., 0.]), 1))
        engine.case_ids = ['future', 'unknown', 'boundary', 'older', 'other', 'source']
        engine.known_ids = set(engine.case_ids)
        engine.cases = {
            key: dict(case_name=key, display_name=key, year=2006, judgment_date=None,
                      judgment_year=year, facts='facts', _pdf_path=None)
            for key, year in zip(engine.case_ids, [2006, None, 2005, 2004, 2002, 2005])
        }
        engine.matrix = np.array([[value, 0.] for value in (1., .99, .8, .4, .1, .9)])
        self.docs = [['arrest']]*2 + [['police', 'arrest'], ['land'], ['water'], ['arrest']]
        engine.lexical = BM25Okapi(self.docs)
        engine.payload = {'configuration': {'parameters': {}}}

    def test_inclusive_cutoff_with_source_mask_before_scoring(self):
        expected = BM25Okapi(self.docs[2:5]).get_scores(['arrest'])[0]
        for mode in ('bm25', 'bge', 'hybrid'):
            result = self.engine.search('arrest', mode, ['source', 'future'], through_year=2005)
            self.assertEqual(result['eligible_cases'], 3)
            self.assertEqual(result['results'][0]['case_id'], 'boundary')
            self.assertTrue(all(r['judgment_year'] <= 2005 for r in result['results']))
            if mode != 'bge':
                self.assertAlmostEqual(result['results'][0]['bm25_score'], expected)
            if mode == 'hybrid':
                self.assertAlmostEqual(result['results'][0]['score'], 2/61)
        all_years = self.engine.search('arrest', 'bge')
        self.assertEqual(all_years['eligible_cases'], 6)
        self.assertEqual(all_years['results'][0]['case_id'], 'future')

    def test_empty_year_range_skips_inference(self):
        result = self.engine.search('arrest', through_year=1900)
        self.assertEqual(result['results'], [])
        self.engine._query_vector.assert_not_called()

    def test_date_formats_and_invalid_cutoffs(self):
        self.assertEqual(decision_year('2005-12-31'), 2005)
        self.assertEqual(decision_year('December 2020'), 2020)
        for value in ('', None, '2005-02-30'):
            self.assertIsNone(decision_year(value))
        for value in ('2005', 2005.5, True, 9999, 95):
            with self.assertRaises(SearchInputError):
                self.engine.search('arrest', through_year=value)


class FakeEngine:
    def status(self):
        return {'case_count': 2, 'status': 'ready'}

    def search(self, query, mode, exclusions, through_year=None):
        validate_year(through_year)
        query, exclusions = validate_query(query, mode, [] if exclusions is None else exclusions, {'a', 'b'})
        return {'query': query, 'mode': mode, 'through_year': through_year, 'excluded_case_ids': sorted(exclusions), 'results': []}

    def case_details(self, key):
        if key != 'a':
            raise SearchInputError('Unknown case')
        return {'case_id': 'a', 'facts': '<script>untrusted case content</script>'}

    def pdf_path(self, key):
        if key != 'a':
            raise SearchInputError('Unknown case')
        return None


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = SearchServer(('127.0.0.1', 0), FakeEngine())
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()

    def request(self, path, body=None, headers=None):
        return urlopen(Request(self.base+path, data=body, headers=headers or {}), timeout=5)

    def test_ui_and_security_headers(self):
        with self.request('/') as response:
            self.assertIn(b'Find top 25 cases', response.read())
            self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])

    def test_search_and_case_details(self):
        with self.request('/api/search', b'{"query":"arrest","through_year":2005}', {'Content-Type': 'application/json'}) as response:
            self.assertEqual(json.load(response)['through_year'], 2005)
        with self.request('/api/search', json.dumps({'query': 'detention', 'mode': 'bm25'}).encode(), {'Content-Type': 'application/json'}) as response:
            self.assertEqual(json.load(response)['mode'], 'bm25')
        with self.request('/api/cases/a') as response:
            self.assertTrue(response.headers['Content-Type'].startswith('application/json'))

    def test_bad_input_and_cross_origin_rejected(self):
        cases = [('/api/search', b'not json', {'Content-Type': 'application/json'}, 400),
                 ('/api/search', b'{"query":"arrest","through_year":false}', {'Content-Type': 'application/json'}, 400),
                 ('/api/search', b'{}', {'Content-Type': 'application/json'}, 400),
                 ('/api/search', b'{}', {'Content-Type': 'text/plain'}, 415),
                 ('/api/status', None, {'Origin': 'https://external.example'}, 403),
                 ('/api/status', None, {'Host': 'external.example'}, 403),
                 ('/../legislation/.local/postgresql.json', None, {}, 404),
                 ('/api/cases/../../postgresql.json/pdf', None, {}, 404)]
        for path, body, headers, expected in cases:
            with self.subTest(path=path, headers=headers):
                with self.assertRaises(HTTPError) as raised:
                    self.request(path, body, headers)
                self.assertEqual(raised.exception.code, expected)

    def test_concurrent_search_reports_busy(self):
        self.server.search_slot.acquire()
        try:
            with self.assertRaises(HTTPError) as raised:
                self.request('/api/search', b'{"query":"facts"}', {'Content-Type': 'application/json'})
            self.assertEqual(raised.exception.code, 429)
        finally:
            self.server.search_slot.release()


if __name__ == '__main__':
    unittest.main()
