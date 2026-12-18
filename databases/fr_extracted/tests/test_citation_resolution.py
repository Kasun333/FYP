import unittest
import json
from extraction.citation_annotations import annotate, strip_citation_ids

from databases.fr_extracted import resolve_citations as resolver


class CitationResolutionTests(unittest.TestCase):
    def setUp(self):
        self.cases = {
            'source': {'names': ['Senaratne v. Punya de Silva'], 'judgment_date': '1995-10-09'},
            'target': {'names': ['Elasinghe v. Wijewickrema and Others'], 'judgment_date': '1993-03-19'},
        }
        self.citation = {'case_name': 'Elasinghe v. Wijewickreme',
                         'citation': '[1993] 1 Sri LR 163', 'treatment': 'cited'}
        self.index = {'SriLR:1993:1:163': ['target']}

    def resolve(self):
        return resolver.resolve_one('source', 1, self.citation, self.cases, self.index)

    def test_format_variants_and_pinpoints(self):
        for text in ['[1993] 1 Sri LR 163', '(1993) 1 S.L.R. 163', '1993 (1) Sri L.R. 163, 165',
                     '(1993) 1 SLLR 163', '(1993) Vol. 1 SLR 163',
                     '[1993] 1 Sri L. R. 163 at 165']:
            self.assertEqual(resolver.citation_keys(text), ['SriLR:1993:1:163'])
        self.assertEqual(resolver.citation_keys('(1944) 1 All ER 326'), [])
        self.assertEqual(resolver.citation_keys('SC FR 163/1993'), [])
        self.assertEqual(resolver.citation_keys('[1978-79-80] 1 Sri LR 16'),
                         ['SriLR:1978:1:16', 'SriLR:1979:1:16', 'SriLR:1980:1:16'])

    def test_report_page_not_listing_number(self):
        clean = {'pages': [{'page': 1, 'printed_page': 163, 'start': 0}],
                 'boundary': {'method': 'title_block'}}
        catalogue = {'report_years': '1993', 'volume': '1', 'start_page': ''}
        aliases, reason = resolver.own_identifiers('SLLR-1993-V1-017', clean, catalogue)
        self.assertIsNone(reason)
        self.assertEqual(aliases[0]['identifier_key'], 'SriLR:1993:1:163')
        # A standalone judgment's page 1 is never a law report page.
        self.assertEqual(resolver.own_identifiers('SLLR-2024-X-scfr-17', clean, catalogue)[0], [])
        catalogue['start_page'] = '164.0'
        self.assertEqual(resolver.own_identifiers('SLLR-1993-V1-017', clean, catalogue)[1], 'conflicting_start_pages')
        catalogue['start_page'] = ''
        clean['boundary']['method'] = 'no_title_block_found'
        self.assertEqual(resolver.own_identifiers('SLLR-1993-V1-017', clean, catalogue)[0], [])

    def test_minor_spelling_variation_with_exact_citation(self):
        result = self.resolve()
        self.assertEqual(result['cited_case_id'], 'target')
        self.assertEqual(result['citation'], self.citation['citation'])
        self.assertEqual(result['treatment'], 'cited')

    def test_common_name_formatting(self):
        self.assertEqual(resolver.normal_name("Wijeratne and Another v. The People's Bank and Others"),
                         'wijeratne v peoples bank')

    def test_foreign_and_unreported_are_out_of_scope(self):
        for value in ['AIR 1993 SC 163', 'SC FR 163/1993', '[1993] 1 SLR 163 (Singapore)', None]:
            self.citation['citation'] = value
            result = self.resolve()
            self.assertEqual(result['resolution_status'], 'out_of_scope')
            self.assertIsNone(result['cited_case_id'])

    def test_pinpoint_requires_names_and_local_report_coordinates(self):
        self.citation['citation'] = '[1993] 1 SLR 166'
        result = resolver.resolve_one('source', 1, self.citation, self.cases, self.index,
                                      pinpoint_index={'SriLR:1993:1:166': {'target'}})
        self.assertEqual(result['cited_case_id'], 'target')
        self.assertEqual(result['resolution_method'], 'report_pinpoint_with_name_agreement')
        self.citation['case_name'] = 'Perera v Attorney General'
        result = resolver.resolve_one('source', 1, self.citation, self.cases, self.index,
                                      pinpoint_index={'SriLR:1993:1:166': {'target'}})
        self.assertIsNone(result['cited_case_id'])

    def test_annotation_preserves_payload_bytes_and_is_idempotent(self):
        data = {'authority': {'cases_cited': [self.citation, {'case_name': 'Foreign', 'citation': 'AIR 1950 SC 1'}]},
                'facts': ['Text contains "cited_case_id": "something" and Unicode \u0dc3\u0dd2\u0d82\u0dc4\u0dbd.']}
        for indent in [None, 1, 2, 4]:
            for newline in ['\n', '\r\n']:
                raw = (json.dumps(data, ensure_ascii=False, indent=indent) + '\n').replace('\n', newline).encode('utf-8')
                result = annotate(raw, {1: 'SLLR-1993-V1-017'})
                self.assertEqual(strip_citation_ids(result), raw)
                self.assertEqual(annotate(result, {1: 'SLLR-1993-V1-017'}), result)
                self.assertNotIn('cited_case_id', json.loads(result)['authority']['cases_cited'][1])
                cleared = annotate(result, {1: None})
                self.assertIsNone(json.loads(cleared)['authority']['cases_cited'][0]['cited_case_id'])
                self.assertEqual(strip_citation_ids(cleared), raw)

    def test_name_only_is_never_automatic(self):
        self.index = {}
        result = self.resolve()
        self.assertEqual(result['resolution_status'], 'needs_review')
        self.assertIsNone(result['cited_case_id'])
        self.assertEqual(result['candidate_case_ids'], ['target'])

    def test_conflicting_name(self):
        self.citation['case_name'] = 'Perera v. Attorney General'
        result = self.resolve()
        self.assertEqual(result['reason'], 'name_conflict')
        self.assertIsNone(result['cited_case_id'])

    def test_ambiguity_and_multiple_citations(self):
        self.index['SriLR:1993:1:163'].append('source')
        self.assertEqual(self.resolve()['cited_case_id'], 'target')
        self.cases['source']['names'] = self.cases['target']['names']
        self.assertEqual(self.resolve()['reason'], 'ambiguous_report_citation')
        self.index = {'SriLR:1993:1:163': ['target'], 'SriLR:1995:1:272': ['source']}
        self.citation['citation'] += '; [1995] 1 Sri LR 272'
        self.assertEqual(self.resolve()['reason'], 'ambiguous_report_citation')

    def test_self_and_future_links_not_accepted(self):
        self.index['SriLR:1993:1:163'] = ['source']
        self.assertEqual(self.resolve()['reason'], 'self_reference')
        self.index['SriLR:1993:1:163'] = ['target']
        self.cases['target']['judgment_date'] = '2000-01-01'
        self.assertEqual(self.resolve()['reason'], 'target_judgment_after_source')

    def test_review_override_requires_fresh_input_and_evidence(self):
        result = self.resolve()
        override = {'source_case_id': 'source', 'ordinal': '1', 'cited_case_id': 'target',
                    'citation_sha256': result['citation_sha256'], 'evidence': 'Checked original report header.'}
        resolver.apply_overrides([result], self.cases, [override])
        self.assertEqual(result['resolution_method'], 'manual_review')
        override['citation_sha256'] = 'stale'
        with self.assertRaisesRegex(ValueError, 'Stale override'):
            resolver.apply_overrides([result], self.cases, [override])


if __name__ == '__main__':
    unittest.main()
