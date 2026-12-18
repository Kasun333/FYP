import unittest
from evaluation.fr_citations.supporting_authorities import treatment_class, treatment_metrics


class SupportingAuthoritiesTests(unittest.TestCase):
    def test_positive_treatments(self):
        for treatment in ('followed', 'applied', 'approved'):
            self.assertEqual(treatment_class([treatment]), 'support_proxy')

    def test_distinguished_is_separate_from_cited(self):
        self.assertEqual(treatment_class(['distinguished']), 'non_support_proxy')
        self.assertEqual(treatment_class(['cited']), 'unjudged')

    def test_mixed_or_unknown_treatment_requires_review(self):
        self.assertEqual(treatment_class(['followed', 'distinguished']), 'ambiguous_needs_review')
        self.assertEqual(treatment_class(['followed', 'unrecognized']), 'ambiguous_needs_review')
        self.assertEqual(treatment_class(['applied', 'cited']), 'support_proxy')

    def test_unjudged_does_not_become_negative(self):
        m = treatment_metrics(['support', 'contrast', 'unknown', 'ambiguous'],
                              {'support': 'support_proxy', 'contrast': 'non_support_proxy',
                               'ambiguous': 'ambiguous_needs_review'}, 10)
        self.assertEqual(m['judged_support_fraction'], .5)
        self.assertEqual(m['judgment_coverage'], .5)
        self.assertEqual(m['non_support_fraction_of_returned'], .25)
        self.assertEqual(m['unjudged_or_ambiguous'], 2)

    def test_no_judged_results_has_no_precision_claim(self):
        m = treatment_metrics(['unknown'], {}, 10)
        self.assertIsNone(m['judged_support_fraction'])
        self.assertEqual(m['judgment_coverage'], 0)
        self.assertIsNone(treatment_metrics([], {}, 10)['judgment_coverage'])


if __name__ == '__main__':
    unittest.main()
