import copy
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

import numpy as np

from databases.fr_extracted import build_bm25 as bm25


class BM25Tests(unittest.TestCase):
    def setUp(self):
        texts = ['Police arrested a man without reasons. Article 13(1).',
                 'Equal treatment in public employment under article 12(1).',
                 'Police did not inform the arrested woman of reasons.']
        self.docs = [{'case_id': str(i), 'extraction_sha256': 'a' * 64,
                      'facts_sha256': sha256(t.encode()).hexdigest(), 'facts_text': t}
                     for i, t in enumerate(texts)]
        self.payload, self.scorer = bm25.make_index(self.docs, bm25.configuration())

    def test_legal_tokens_and_negation(self):
        self.assertEqual(bm25.tokenize('Article 13 ( 1 ) (a), NOT lawful; 2024/12/14.'),
                         ['article', '13(1)(a)', 'not', 'lawful', '2024/12/14'])
        self.assertEqual(bm25.tokenize('O’Neil’s １２(１)'), ["o'neil's", '12(1)'])

    def test_unicode_words(self):
        self.assertEqual(bm25.tokenize('සිංහල தமிழ்'), ['සිංහල', 'தமிழ்'])

    def test_safe_serialization_preserves_scores(self):
        # Use a single temporary file (works on Windows without directory cleanup).
        with tempfile.NamedTemporaryFile(suffix='.json', delete=False) as stream:
            path = Path(stream.name)
            raw = bm25.encoded(self.payload)
            stream.write(raw)
        try:
            _, restored = bm25.read_index(path, sha256(raw).hexdigest())
            self.assertGreater(bm25.verify_scores(self.scorer, restored), 4)
            scores = restored.get_scores(bm25.tokenize('employment'))
            self.assertEqual(int(np.argmax(scores)), 1)
            self.assertTrue(np.all(restored.get_scores(['unknownterm']) == 0))
            with self.assertRaisesRegex(ValueError, 'checksum'):
                bm25.read_index(path, '0' * 64)
        finally:
            path.unlink()

    def test_statistics_corruption_rejected(self):
        broken = copy.deepcopy(self.payload)
        broken['documents'][0]['token_count'] += 1
        with self.assertRaisesRegex(ValueError, 'length mismatch'):
            bm25.restore_index(broken)
        broken = copy.deepcopy(self.payload)
        broken['idf']['police'] += 1
        with self.assertRaisesRegex(ValueError, 'IDF mismatch'):
            bm25.restore_index(broken)

    def test_empty_facts_rejected(self):
        self.docs[0]['facts_text'] = '...'
        with self.assertRaisesRegex(ValueError, 'nonempty'):
            bm25.make_index(self.docs, bm25.configuration())

    def test_duplicate_text_keeps_distinct_cases(self):
        self.docs[1]['facts_text'] = self.docs[0]['facts_text']
        payload, scorer = bm25.make_index(self.docs, bm25.configuration())
        self.assertEqual(len(payload['documents']), 3)
        scores = scorer.get_scores(['police'])
        self.assertEqual(scores[0], scores[1])


if __name__ == '__main__':
    unittest.main()
