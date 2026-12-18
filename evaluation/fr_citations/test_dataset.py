import math
import unittest

from evaluation.fr_citations.build_dataset import extract_summary, duplicate_groups, sentence_spans
from evaluation.fr_citations.score import metrics, score_run


class SummaryTests(unittest.TestCase):
    def test_facts_preserved_and_answer_bearing_units_excluded(self):
        facts = ['The petitioner was arrested at home and alleges that police gave no reason for the arrest.',
                 'Police detained the petitioner for three days without access to family members.',
                 'The Court held that the detention violated fundamental rights.',
                 'Counsel relied on Perera v. Silva, [1993] 1 Sri LR 163.',
                 'The case was registered as S.C. Application No. 123/1992.']
        text, evidence, omitted = extract_summary(facts)
        self.assertIn(facts[0], text)
        self.assertIn(facts[1], text)
        self.assertEqual({u['fact_ordinal'] for u in evidence}, {1, 2})
        self.assertEqual(len(omitted), 3)
        for unit in evidence:
            self.assertEqual(unit['text'], facts[unit['fact_ordinal']-1][unit['char_start']:unit['char_end']])

    def test_no_unsafe_fallback(self):
        text, _, _ = extract_summary(['The Court dismissed the petition with costs.'])
        self.assertIsNone(text)

    def test_initials_and_honorifics_are_not_sentence_endings(self):
        text = 'The board included Mrs. Jane Silva and Dr. A. Perera. They refused the application.'
        self.assertEqual(list(sentence_spans(text)), ['The board included Mrs. Jane Silva and Dr. A. Perera.', 'They refused the application.'])

    def test_slash_format_court_numbers_are_excluded(self):
        for number in ('SC/FR/132/2021', 'HC(TAB) 725/19', 'Court Case No. 1535/08'):
            text, _, _ = extract_summary([f'The respondents in {number} lodged complaints alleging political victimization.'])
            self.assertIsNone(text)

    def test_dispute_is_selected_over_long_background(self):
        facts = ['The town is situated near the railway line and contains schools, churches and offices.'] * 2
        facts += ['Residents complained that the factory polluted their wells and refused to stop discharging contaminated wastewater.']
        text, _, _ = extract_summary(facts, max_words=24)
        self.assertIn('Residents complained', text)

    def test_budget_without_cutting_sentences(self):
        facts = [f'The employee described event {i} involving a disputed appointment and unequal treatment by the public employer.' for i in range(30)]
        text, evidence, _ = extract_summary(facts)
        self.assertLessEqual(len(text.split()), 150)
        self.assertEqual(text, ' '.join(u['text'] for u in evidence))
        self.assertEqual(extract_summary(facts), extract_summary(facts))

    def test_duplicate_family_transitive(self):
        def case(facts, pdf, docket):
            return {'data': {'facts': [facts], 'authority': {'case_identifier': docket, 'court': 'Supreme Court'}}, 'identity': {'pdf_sha256': pdf}}
        groups, _ = duplicate_groups({'a': case('same facts', 'pdf1', 'FR 1/2000'),
                                     'b': case('same facts', 'pdf2', 'FR 2/2000'),
                                     'c': case('different facts', 'pdf3', 'FR 2/2000')})
        self.assertEqual(groups['a'], ['a', 'b', 'c'])


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.metadata = {'q1': {'excluded_case_ids': ['source', 'duplicate']},
                         'q2': {'excluded_case_ids': ['other_source']}}
        self.corpus = {'source', 'duplicate', 'other_source', 'a', 'b', 'c'}
        self.labels = {'q1': {'a', 'b'}, 'q2': {'c'}}

    def test_known_ranking_metrics(self):
        result = metrics(['x', 'a'], {'a', 'b'})
        self.assertEqual(result['recall@200'], .5)
        self.assertEqual(result['mrr@10'], .5)
        self.assertAlmostEqual(result['ndcg@10'], (1/math.log2(3)) / (1+1/math.log2(3)))

    def test_missing_queries_count_as_zero(self):
        result = score_run([{'query_id': 'q1', 'case_id': 'a', 'rank': '1'}], self.metadata, self.corpus, self.labels)
        self.assertEqual(result['queries_with_no_results'], 1)
        self.assertEqual(result['macro_average']['recall@200'], .25)

    def test_source_and_duplicate_rejected(self):
        for target in ('source', 'duplicate'):
            with self.assertRaisesRegex(ValueError, 'leakage'):
                score_run([{'query_id': 'q1', 'case_id': target, 'rank': '1'}], self.metadata, self.corpus, self.labels)

    def test_duplicate_ranks_unknown_queries_and_gaps_rejected(self):
        for rows in ([{'query_id': 'q1', 'case_id': 'a', 'rank': '2'}],
                     [{'query_id': 'wrong', 'case_id': 'a', 'rank': '1'}],
                     [{'query_id': 'q1', 'case_id': 'a', 'rank': '1'}, {'query_id': 'q1', 'case_id': 'b', 'rank': '1'}]):
            with self.assertRaises(ValueError):
                score_run(rows, self.metadata, self.corpus, self.labels)


if __name__ == '__main__':
    unittest.main()
