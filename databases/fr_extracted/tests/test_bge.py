"""Representation integrity tests; synthetic vectors never enter the real database."""
import unittest
import numpy as np
from pgvector import Vector

from databases.fr_extracted.embed_bge import aggregate, chunks_for_facts, normalized, vector_hash


class CharacterTokenizer:
    def num_special_tokens_to_add(self, pair=False):
        return 2

    def __call__(self, text, **kwargs):
        return {'input_ids': list(range(len(text))), 'offset_mapping': [(i, i+1) for i in range(len(text))]}


class ChunkTests(unittest.TestCase):
    def test_exact_source_coverage_and_token_limit(self):
        facts = ['The petitioner did not consent. No charge was disclosed.',
                 'සිංහල தமிழ் naïve. ' * 15, 'A final finding.']
        text, chunks = chunks_for_facts(facts, CharacterTokenizer(), max_tokens=38)
        self.assertEqual(text, '\n'.join(facts))
        self.assertEqual(''.join(c.text for c in chunks), text)
        self.assertEqual(chunks[0].start, 0)
        self.assertEqual(chunks[-1].end, len(text))
        for i, chunk in enumerate(chunks):
            self.assertLessEqual(chunk.tokens+2, 38)
            self.assertEqual(text[chunk.start:chunk.end], chunk.text)
            self.assertTrue(chunk.fact_ordinals)
            if i:
                self.assertEqual(chunks[i-1].end, chunk.start)
        self.assertEqual(set(n for c in chunks for n in c.fact_ordinals), {1,2,3})

    def test_long_unbroken_fact_is_not_truncated(self):
        text, chunks = chunks_for_facts(['z'*1001], CharacterTokenizer(), max_tokens=100)
        self.assertEqual(len(text), 1001)
        self.assertGreater(len(chunks), 10)
        self.assertEqual(''.join(c.text for c in chunks), text)

    def test_short_case_is_one_chunk(self):
        text, chunks = chunks_for_facts(['A fact.', 'Another fact.'], CharacterTokenizer())
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].fact_ordinals, (1,2))

    def test_empty_facts_rejected(self):
        for facts in [[], [''], ['  ', '\n']]:
            with self.assertRaises(ValueError):
                chunks_for_facts(facts, CharacterTokenizer())


class VectorTests(unittest.TestCase):
    def test_token_weighting_not_unweighted_average(self):
        a,b = np.zeros(1024,dtype=np.float32), np.zeros(1024,dtype=np.float32)
        a[0],b[1] = 1,1
        result = aggregate([a,b],[3,4])
        self.assertAlmostEqual(float(result[0]), .6, places=6)
        self.assertAlmostEqual(float(result[1]), .8, places=6)
        self.assertAlmostEqual(float(np.linalg.norm(result)), 1, places=6)

    def test_invalid_vectors_rejected(self):
        for vector in [np.zeros(1024),np.ones(768),np.full(1024,np.nan)]:
            with self.assertRaises(ValueError):
                normalized(vector)

    def test_hash_preserves_float32_representation(self):
        vector = normalized(np.arange(1024,dtype=np.float32))
        self.assertEqual(vector_hash(vector), vector_hash(vector.astype(np.float64)))
        changed = vector.copy(); changed[100] += .01
        self.assertNotEqual(vector_hash(vector), vector_hash(changed))

    def test_pgvector_object_readback(self):
        vector = normalized(np.arange(1024,dtype=np.float32))
        stored = Vector(vector)
        self.assertEqual(vector_hash(stored), vector_hash(vector))
        np.testing.assert_allclose(normalized(stored), vector, atol=1e-7)


if __name__ == '__main__':
    unittest.main()
