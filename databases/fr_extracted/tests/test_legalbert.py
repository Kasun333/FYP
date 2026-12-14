"""Representation and readback checks. No model, network, or database required."""
import unittest

import numpy as np
import torch
from pgvector import Vector

from databases.fr_extracted import manage
from databases.fr_extracted.embed_bge import vector_hash
from databases.fr_extracted.embed_legalbert import checked_vector, ddl, identify
from databases.fr_extracted.legalbert_encoder import (
    DIMENSIONS, aggregate, masked_mean, normalized, project,
)


class CharacterTokenizer:
    def num_special_tokens_to_add(self, pair=False):
        return 2

    def __call__(self, text, **kwargs):
        return {'input_ids': list(range(len(text))),
                'offset_mapping': [(i, i+1) for i in range(len(text))]}


def source():
    def judgment(key):
        return tuple({'case_id': key, 'extraction_sha256': 'a'*64}.get(name)
                     for name in manage.COLUMNS['judgment'].split())

    return {'judgment': [judgment('b'), judgment('a')],
            'fact': [('a', 2, 'End.'), ('b', 1, 'Other.'), ('a', 1, 'First. ' * 100)],
            'legal_issue': [('a', 2, 'Why?', 'Second answer.'),
                            ('a', 1, 'What happened?', 'First answer.')]}


class LegalBertTests(unittest.TestCase):
    def test_storage_variants_cover_all_three_tables(self):
        array_sql = ddl('array')
        self.assertEqual(array_sql.count('embedding real[] NOT NULL'), 3)
        self.assertEqual(array_sql.count('CHECK (retrieval.legalbert_unit_vector(embedding))'), 3)
        self.assertNotIn('vector(768)', array_sql)
        self.assertEqual(ddl('pgvector').count('embedding vector(768) NOT NULL'), 3)

    def test_native_array_round_trip(self):
        original = normalized(np.arange(DIMENSIONS))
        row = ('source', original.tolist(), vector_hash(original))
        np.testing.assert_array_equal(checked_vector(row, ('source',)), original)

    def test_order_coverage_and_separate_questions(self):
        cases = project(source(), CharacterTokenizer())
        a, b = cases
        self.assertEqual(a.text, 'First. ' * 100 + '\nEnd.')
        self.assertEqual(''.join(c.text for c in a.chunks), a.text)
        self.assertTrue(all(c.tokens <= 510 for c in a.chunks))
        self.assertEqual([(q.ordinal, q.text) for q in a.issues], [(1, 'What happened?'), (2, 'Why?')])
        self.assertEqual([q.chunks[0].text for q in a.issues], ['What happened?', 'Why?'])
        self.assertEqual(b.issues, [])
        plan = identify(cases, {})
        self.assertEqual((plan['cases'], plan['issues'], plan['cases_without_issues']), (2, 2, 1))

    def test_long_issue_remains_one_question(self):
        rows = source()
        question = 'Why? ' * 300
        rows['legal_issue'] = [('b', 1, question, 'Do not embed this.')]
        (issue,) = project(rows, CharacterTokenizer())[1].issues
        self.assertEqual(issue.tokens, len(question))
        self.assertEqual(''.join(c.text for c in issue.chunks), question)
        self.assertTrue(all(c.tokens <= 510 for c in issue.chunks))

    def test_masked_mean_ignores_special_tokens_and_padding(self):
        hidden = torch.tensor([[[99.], [2.], [4.], [98.], [97.]]])
        attention = torch.tensor([[1, 1, 1, 1, 0]])
        special = torch.tensor([[1, 0, 0, 1, 0]])
        self.assertEqual(masked_mean(hidden, attention, special).item(), 3.)
        with self.assertRaises(ValueError):
            masked_mean(hidden, attention * 0, special)

    def test_weighted_aggregation_and_vector_integrity(self):
        a, b = np.eye(2, DIMENSIONS, dtype=np.float32)
        chunks = [q.chunks[0] for q in project(source(), CharacterTokenizer())[0].issues]
        result = aggregate([a, b], chunks)
        np.testing.assert_allclose(result, normalized(14*a + 4*b), atol=1e-6)
        record = (1, Vector(result), vector_hash(result))
        np.testing.assert_array_equal(checked_vector(record, (1,)), result)
        for bad in [(1, b, record[-1]), (2, *record[1:]), (1, a*2, vector_hash(a*2))]:
            with self.assertRaises(ValueError):
                checked_vector(bad, (1,))
        for invalid in [np.zeros(DIMENSIONS), np.ones(1024), np.full(DIMENSIONS, np.nan)]:
            with self.assertRaises(ValueError):
                normalized(invalid)


if __name__ == '__main__':
    unittest.main()
