import unittest

from databases.fr_extracted import import_citation_review as review


class CitationReviewTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(zip(review.REQUIRED, ['source', '1', 'A v B', '[1991] 1 SLR 134', 'cited', '',
                        'needs_review', '', 'name_conflict', '[]', '["target"]', 'hash']))
        self.row.update(review_line=2, review_note='correct')
        self.payload = {'cases': [{'case_id': 'source', 'source_pdf_path': 'source.pdf'},
                                 {'case_id': 'target', 'source_pdf_path': 'folder/full-target-name.pdf'}],
                        'citations': [{'source_case_id': 'source', 'ordinal': 1, 'case_name': 'A v B',
                                       'citation': '[1991] 1 SLR 134', 'treatment': 'cited',
                                       'citation_sha256': 'hash', 'resolution_status': 'needs_review'}]}

    def test_single_confirmation_and_filename_alias(self):
        for value in ['["target"]', 'full-target-name', 'full-target-name.pdf']:
            self.row['candidate_case_ids'] = value
            overrides, decisions = review.plan_review([self.row], self.payload, 'review.csv')
            self.assertEqual(overrides[0]['cited_case_id'], 'target')
            self.assertEqual(decisions[0]['decision'], 'confirmed_single_candidate')

    def test_multiple_candidates_are_never_selected(self):
        self.row['candidate_case_ids'] = '["source", "target"]'
        overrides, decisions = review.plan_review([self.row], self.payload, 'review.csv')
        self.assertEqual(overrides, [])
        self.assertEqual(decisions[0]['decision'], 'multiple_candidates_awaiting_user_selection')

    def test_deferred_mismatching_pdf_is_not_imported(self):
        self.row['candidate_case_ids'] = '50-nlr-313'
        overrides, decisions = review.plan_review([self.row], self.payload, 'review.csv', deferred={('source', 1)})
        self.assertEqual(overrides, [])
        self.assertEqual(decisions[0]['decision'], 'deferred_by_user')

    def test_stale_hash_and_changed_reference_are_rejected(self):
        self.row['citation_sha256'] = 'stale'
        with self.assertRaisesRegex(ValueError, 'Stale review'):
            review.plan_review([self.row], self.payload, 'review.csv')
        self.row['citation_sha256'] = 'hash'
        self.row['citation'] = '[1992] 1 SLR 134'
        with self.assertRaisesRegex(ValueError, 'text differs'):
            review.plan_review([self.row], self.payload, 'review.csv')

    def test_unknown_and_duplicate_rows_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            review.plan_review([self.row, self.row], self.payload, 'review.csv')
        self.row['candidate_case_ids'] = '["missing"]'
        with self.assertRaisesRegex(ValueError, 'Unknown or ambiguous'):
            review.plan_review([self.row], self.payload, 'review.csv')


if __name__ == '__main__':
    unittest.main()
