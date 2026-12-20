"""Offline tests. The optional PostgreSQL test rolls back all test rows."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import unittest
from unittest.mock import patch
from uuid import uuid4

from . import build, label, store
from .store import connect_local


class NeonTests(unittest.TestCase):
    @patch.dict(os.environ, FR_RELEVANCE_DATABASE_URL="")
    @patch.object(store, "ENV_FILE")
    def test_read_only_neon_uri(self, env):
        url = "postgresql://test:fake@ep-test-pooler.example.neon.tech/test?sslmode=require"
        env.read_text.return_value = f'# {url}\nGROQ_API_KEY=example\nDatabase: "{url}"'
        self.assertEqual(store.neon_url(), url)
        env.read_text.return_value = f"{url}\n{url}"
        with self.assertRaises(RuntimeError):
            store.neon_url()

    @patch.dict(os.environ, FR_RELEVANCE_DATABASE_URL="postgresql://fake:private@localhost/db")
    @patch.object(store.psycopg, "connect")
    def test_no_local_fallback(self, connect):
        with self.assertRaises(RuntimeError) as error:
            store.connect()
        self.assertNotIn("private", str(error.exception))
        connect.assert_not_called()


def reply(grade=2, stop="stop", reason="Both involve a refusal of benefits."):
    item = {"grade": grade, "justification": reason}
    return json.dumps({"id": "mock-id", "choices": [{"finish_reason": stop,
                       "message": {"content": json.dumps(item)}}], "usage": {"total_tokens": 80}})


class PoolTests(unittest.TestCase):
    def test_union_and_exclusions(self):
        ids = ["source", "duplicate"] + [str(i) for i in range(50)]
        a = [99, 98, *range(1, 51)]
        b = [99, 98, *range(50, 0, -1)]
        rows = build.pool(ids, "source", ids[:2], a, b)
        self.assertEqual({r[1] for r in rows}, set(ids[2:]))
        self.assertEqual(len(rows), 50)
        for pos in (2, 4, 6):
            self.assertEqual(sorted(r[pos] for r in rows if r[pos]), list(range(1, 26)))

    def test_three_matches_one_pair(self):
        ids = [str(i) for i in range(26)]
        rows = build.pool(ids, "0", ["0"], range(26), range(26))
        self.assertEqual(len(rows), 25)
        self.assertTrue(all(r[2] == r[4] == r[6] for r in rows))


class LabelTests(unittest.TestCase):
    def test_blind_full_text(self):
        texts = ["A" * 47129, "B" * 8000]
        messages = label.payload(*texts)["messages"]
        self.assertEqual(len(messages), 2)
        self.assertEqual(json.loads(messages[1]["content"]),
                         {"query_facts": texts[0], "result_facts": texts[1]})

    def test_grades_and_invalid_responses(self):
        for grade in range(4):
            self.assertEqual(label.parse_response(reply(grade))[0], grade)
        for raw in ["", "{}", reply(-1), reply(True), reply(4), reply("2"),
                    reply(reason=" "), reply(stop="length")]:
            with self.assertRaises(ValueError):
                label.parse_response(raw)

    @patch.object(label, "HTTPSConnection")
    @patch.object(label.time, "sleep")
    def test_rate_limit_and_no_redirect(self, sleep, https):
        response = https.return_value.getresponse.return_value
        response.getheader.return_value = "6"
        response.read.return_value = reply()
        response.status = 429
        sleep.side_effect = lambda seconds: setattr(response, "status", 200)
        self.assertEqual(label.request("a", "b", "fake")[0], 2)
        sleep.assert_called_once_with(6)
        response.status = 302
        with self.assertRaises(RuntimeError):
            label.request("a", "b", "fake")
        response.status = 413
        with self.assertRaises(label.OversizedPair):
            label.request("a", "b", "fake")

    @patch.object(label, "pending", return_value=[("a", "b"), ("a", "c"), ("a", "d")])
    @patch.object(label, "request")
    @patch.object(label, "connect")
    def test_defer_oversized_and_resume(self, connect_mock, request, pending):
        db = connect_mock.return_value
        db.execute.return_value.fetchone.return_value = ("facts", "other facts")
        request.side_effect = [label.OversizedPair(), label.parse_response(reply()), label.OversizedPair()]
        with NamedTemporaryFile(delete=False) as f:
            path = Path(f.name)
        try:
            with patch.object(label, "deferred_path", return_value=path):
                label.run(db, "test", 1, "fake", skip_oversized=True)
                self.assertEqual(request.call_count, 1)
                self.assertEqual(json.loads(path.read_text()), ["a", "b"])
                label.run(db, "test", 1, "fake", skip_oversized=True)
                pending.assert_called_with(db, "test", 2)
                self.assertEqual(request.call_count, 2)
                self.assertEqual(db.execute.call_args.args[1][:3], ("test", "a", "c"))
                with self.assertRaises(label.OversizedPair):
                    label.run(db, "test", 1, "fake")
        finally:
            path.unlink()

    @patch.object(label, "connect")
    @patch.object(label, "request")
    def test_default_offline_even_with_key(self, request, connect_mock):
        db = connect_mock.return_value.__enter__.return_value
        db.execute.return_value.__iter__.return_value = [("test",)]
        db.execute.return_value.fetchone.side_effect = [(2,), (0,)]
        with patch.dict(os.environ, GROQ_API_KEY="fake"), patch("sys.argv", ["label"]):
            label.main()
        request.assert_not_called()

    @unittest.skipUnless(os.getenv("FR_TEST_DB") == "1", "Set FR_TEST_DB=1 for local PostgreSQL")
    @patch.object(label, "request")
    def test_interrupted_run_resumes(self, request):
        with connect_local() as db, db.transaction(force_rollback=True):
            dataset = str(uuid4())
            db.execute("INSERT INTO fr_relevance.dataset(dataset_id,recipe) VALUES (%s,'{}')", (dataset,))
            for key in ("a", "b", "c"):
                db.execute("INSERT INTO fr_relevance.query VALUES (%s,%s,%s,%s)",
                           (dataset, key, "Facts "+key, [key]))
            for i, key in enumerate(("b", "c"), 1):
                db.execute("""INSERT INTO fr_relevance.result
                    (dataset_id,query_id,result_id,bge_rank,bge_score) VALUES (%s,'a',%s,%s,0.8)""",
                    (dataset, key, i))
            request.side_effect = [label.parse_response(reply(0)), TimeoutError(),
                                   label.parse_response(reply(3))]
            with self.assertRaises(TimeoutError):
                label.run(db, dataset, 2, "fake")
            self.assertEqual(len(label.pending(db, dataset, 2)), 1)
            label.run(db, dataset, 2, "fake")
            self.assertEqual(label.pending(db, dataset, 2), [])
            self.assertEqual(request.call_args_list[1], request.call_args_list[2])
            self.assertNotEqual(request.call_args_list[0], request.call_args_list[1])
            rows = db.execute("""SELECT relevance FROM fr_relevance.label
                WHERE dataset_id=%s ORDER BY grade""", (dataset,)).fetchall()
            self.assertEqual(rows, [("not relevant",), ("highly relevant",)])


if __name__ == "__main__":
    unittest.main()
