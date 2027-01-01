"""Offline tests. The optional PostgreSQL test uses isolated local test rows."""
import json
import os
from pathlib import Path
from threading import Barrier, Event
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from . import build, gemini, label, store, work_queue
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


def gemini_reply(grade=2, finish="STOP"):
    item = {"grade": grade, "justification": "Similar conduct and dispute"}
    parts = [{"text": json.dumps(item)}]
    return json.dumps({"responseId": "gemini-test", "usageMetadata": {"totalTokenCount": 80},
                       "candidates": [{"finishReason": finish, "content": {"parts": parts}}]})


class GeminiTests(unittest.TestCase):
    def test_groq_compatibility_and_separate_settings(self):
        self.assertEqual(label.PROTOCOL,
                         "a6750350ee1e01914a01c4ad970714d56f92134241616d504905e81e7f60de8a")
        self.assertNotEqual(label.PROTOCOL, gemini.PROTOCOL)
        self.assertEqual(label.SETTINGS["instructions"], gemini.SETTINGS["instructions"])
        self.assertEqual(gemini.PROTOCOL, store.digest(gemini.SETTINGS))

    @patch.dict(os.environ, {}, clear=True)
    @patch.object(gemini, "ENV_FILE")
    def test_key_loading(self, env):
        env.read_text.return_value = '# Gemini: "comment"\nGROQ_API_KEY_1="x"\nGemini: "a.test-key"'
        self.assertEqual(gemini.worker_keys(1), ["a.test-key"])
        with self.assertRaises(ValueError):
            gemini.worker_keys(2)
        with patch.dict(os.environ, GEMINI_API_KEY="env-key", GEMINI_API_KEY_2="another"):
            self.assertEqual(gemini.worker_keys(2), ["env-key", "another"])
        env.read_text.return_value = 'GROQ_API_KEY_1="x"'
        with self.assertRaises(ValueError):
            gemini.worker_keys(1)

    @patch.object(gemini, "HTTPSConnection")
    def test_native_request_and_grades(self, https):
        response = https.return_value.getresponse.return_value
        response.status = 200
        for grade in range(4):
            response.read.return_value = gemini_reply(grade)
            output = gemini.request("a" * 47129, "b", "fake-secret")
            self.assertEqual(output, (grade, "Similar conduct and dispute", "gemini-test", {"totalTokenCount": 80}))
        method, path, body, headers = https.return_value.request.call_args.args
        self.assertEqual(method, "POST")
        self.assertEqual(path, f"/v1beta/models/{gemini.MODEL}:generateContent")
        self.assertEqual(headers["x-goog-api-key"], "fake-secret")
        self.assertNotIn(b"fake-secret", body)
        data = json.loads(body)
        self.assertEqual(data["generationConfig"]["responseMimeType"], "application/json")
        self.assertEqual(json.loads(data["contents"][0]["parts"][0]["text"]),
                         {"query_facts": "a" * 47129, "result_facts": "b"})

    def test_blocked_or_invalid_never_earns_a_grade(self):
        for raw in ["{}", gemini_reply(3, "SAFETY"), gemini_reply(1, "MAX_TOKENS"),
                    gemini_reply(False), gemini_reply(4), gemini_reply("3")]:
            with self.assertRaises(ValueError):
                gemini.parse_response(raw)

    @patch.object(gemini, "HTTPSConnection")
    def test_rate_limit_and_failed_requests(self, https):
        response = https.return_value.getresponse.return_value
        response.status = 429
        response.getheader.return_value = "2"
        response.read.return_value = b'{"error":{"details":[{"retryDelay":"12.5s"}]}}'
        with self.assertRaises(label.RateLimited) as error:
            gemini.request("a", "b", "fake")
        self.assertEqual(error.exception.seconds, 13)
        for status, exc in [(413, label.OversizedPair), (503, label.TemporaryFailure), (403, RuntimeError)]:
            response.status = status
            with self.assertRaises(exc):
                gemini.request("a", "b", "fake")

    @patch.object(label, "connect")
    @patch.object(gemini, "worker_keys")
    @patch.object(gemini, "request")
    def test_status_only(self, request, keys, connect_mock):
        db = connect_mock.return_value.__enter__.return_value
        db.execute.return_value.__iter__.return_value = [("test",)]
        db.execute.return_value.fetchone.side_effect = [(2,), (0,)]
        with patch("sys.argv", ["label", "--provider", "gemini"]):
            label.main()
        self.assertEqual(db.execute.call_args.args[1], ("test", gemini.PROTOCOL))
        request.assert_not_called()
        keys.assert_not_called()


class PoolTests(unittest.TestCase):
    def test_only_combined_top_25_and_exclusions(self):
        ids = ["source", "duplicate"] + [str(i) for i in range(50)]
        a = [99, 98, *range(1, 51)]
        b = [99, 98, *range(50, 0, -1)]
        rows = build.pool(ids, "source", ids[:2], a, b)
        expected = build.rank_scores(ids, a, b, "hybrid", ids[:2])
        self.assertEqual(len(rows), 25)
        self.assertEqual([r[1] for r in sorted(rows, key=lambda r: r[6])],
                         [hit["case_id"] for hit in expected])
        self.assertFalse(set(ids[:2]).intersection(r[1] for r in rows))
        self.assertEqual(sorted(r[6] for r in rows), list(range(1, 26)))
        self.assertTrue(all(r[2] is None or r[4] is None for r in rows))

    def test_hybrid_result_can_be_outside_both_individual_top_25(self):
        ids = ["source", "common"] + [str(i) for i in range(100)]
        lexical = [100, 2] + [3] * 25 + [0] * 75
        dense = [100, 2] + [0] * 25 + [3] * 25 + [1] * 50
        rows = build.pool(ids, "source", ["source"], lexical, dense)
        common = next(row for row in rows if row[1] == "common")
        self.assertEqual(common[2:6], (None, None, None, None))
        self.assertIsNotNone(common[6])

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
    def test_rate_limit_and_no_redirect(self, https):
        response = https.return_value.getresponse.return_value
        response.getheader.return_value = "487.5"
        response.read.return_value = b'{"error":{"message":"tokens per minute (TPM)"}}'
        response.status = 429
        with self.assertRaises(label.RateLimited) as caught:
            label.request("a", "b", "fake")
        self.assertEqual((caught.exception.seconds, caught.exception.category), (488, "TPM"))
        response.status = 302
        with self.assertRaises(RuntimeError):
            label.request("a", "b", "fake")
        response.status = 413
        with self.assertRaises(label.OversizedPair):
            label.request("a", "b", "fake")

    @patch.dict(os.environ, {"GROQ_API_KEY": "legacy"}, clear=True)
    @patch.object(label, "ENV_FILE")
    def test_numbered_keys(self, env):
        env.read_text.return_value = '# GROQ_API_KEY_1=gsk_ignore\nGROQ_API_KEY_2:"gsk_B"\nGROQ_API_KEY_1=gsk_A'
        self.assertEqual(label.worker_keys(2), ["gsk_A", "gsk_B"])
        self.assertEqual(label.worker_keys(1), ["gsk_A"])
        with self.assertRaisesRegex(ValueError, "GROQ_API_KEY_3"):
            label.worker_keys(3)
        with patch.dict(os.environ, {"GROQ_API_KEY_2": "gsk_A"}), \
                self.assertRaisesRegex(ValueError, "GROQ_API_KEY_1 and GROQ_API_KEY_2") as error:
            label.worker_keys(2)
        self.assertNotIn("gsk_A", str(error.exception))
        env.read_text.return_value = ""
        self.assertEqual(label.worker_keys(1), ["legacy"])

    @patch.object(label, "connect")
    def test_worker_limits_by_provider(self, connect_mock):
        for provider, count in [("groq", 25), ("gemini", 11), ("groq", 0)]:
            with self.subTest(provider=provider, count=count), patch("sys.stderr"), \
                    patch("sys.argv", ["label", "--provider", provider, "--workers", str(count)]), \
                    self.assertRaises(SystemExit) as error:
                label.main()
            self.assertEqual(error.exception.code, 2)
        connect_mock.assert_not_called()

    @patch.object(label, "work_queue")
    @patch.object(label, "request")
    def test_successes_never_wait_for_local_budgets(self, request, queue):
        request.return_value = label.parse_response(reply())
        stop = Mock()
        stop.is_set.return_value = False
        for n in range(12):
            self.assertTrue(label.process("db", n, ("a"*47000, "b"*20000), "fake", stop, 1))
        self.assertEqual(request.call_count, 12)
        stop.wait.assert_not_called()
        self.assertEqual(queue.complete.call_count, 12)

    @patch.object(label, "work_queue")
    @patch.object(label, "request")
    def test_retry_only_for_groq_delay_on_same_key(self, request, queue):
        for seconds, waits in [(10, [10]), (488, [60]*8 + [8])]:
            with self.subTest(seconds=seconds):
                request.reset_mock()
                queue.reset_mock()
                request.side_effect = [label.RateLimited(seconds, "TPM"), label.parse_response(reply())]
                stop = Mock()
                stop.is_set.return_value = stop.wait.return_value = False
                self.assertTrue(label.process("db", "job", ("a", "b"), "fake", stop, 1))
                self.assertEqual([c.args[0] for c in stop.wait.call_args_list], waits)
                self.assertEqual(queue.renew.call_count, len(waits))
                self.assertEqual(request.call_args_list[0], request.call_args_list[1])
                queue.complete.assert_called_once()

    @patch.object(label, "work_queue")
    @patch.object(label, "request", side_effect=label.RateLimited(488, "TPD"))
    def test_cancel_during_retry(self, request, queue):
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.return_value = True
        self.assertFalse(label.process("db", "job", ("a", "b"), "fake", stop, 1))
        request.assert_called_once()
        queue.complete.assert_not_called()

    @patch.object(label, "work_queue")
    @patch.object(label, "request")
    def test_transient_error_retries_one_worker(self, request, queue):
        request.side_effect = [TimeoutError(), label.TemporaryFailure(), label.parse_response(reply())]
        stop = Mock()
        stop.is_set.return_value = stop.wait.return_value = False
        self.assertTrue(label.process("db", "job", ("a", "b"), "fake", stop, 2))
        self.assertEqual([call.args[0] for call in stop.wait.call_args_list], [2, 4])
        queue.complete.assert_called_once()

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
class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.db = connect_local()
        self.addCleanup(self.db.close)
        self.ds = str(uuid4())
        self.protocol = str(uuid4())
        self.model = "test-" + self.ds
        self.enterContext(patch.object(label, "PROTOCOL", self.protocol))
        self.enterContext(patch.dict(label.OPTIONS, model=self.model))
        self.enterContext(patch.object(label, "connect", connect_local))
        with self.db.transaction():
            self.db.execute("INSERT INTO fr_relevance.dataset(dataset_id,recipe) VALUES (%s,'{}')", (self.ds,))
            # One source and a full combined top 25, with more pairs than workers.
            for i in range(26):
                key = str(i)
                self.db.execute("INSERT INTO fr_relevance.query VALUES (%s,%s,%s,%s)",
                                (self.ds, key, "Facts "+key, [key]))
                if i:
                    self.db.execute("""INSERT INTO fr_relevance.result
                        (dataset_id,query_id,result_id,hybrid_rank,hybrid_score) VALUES (%s,'0',%s,%s,0.8)""",
                        (self.ds, key, i))
            work_queue.setup(self.db,self.ds,self.protocol,self.model,{},Path("missing-"+self.ds))
        self.addCleanup(self.cleanup_rows)

    def cleanup_rows(self):
        with self.db.transaction():
            for table in ("label_claim", "label", "result", "query", "dataset"):
                self.db.execute(f"DELETE FROM fr_relevance.{table} WHERE dataset_id=%s", (self.ds,))
            self.db.execute("DELETE FROM fr_relevance.protocol WHERE protocol_id=%s", (self.protocol,))

    def test_claim_excludes_nonhybrid_legacy_rows(self):
        self.db.execute("UPDATE fr_relevance.result SET bge_rank=hybrid_rank,bge_score=hybrid_score, "
                        "hybrid_rank=NULL,hybrid_score=NULL WHERE dataset_id=%s", (self.ds,))
        self.assertIsNone(work_queue.claim(self.db,self.ds,self.protocol,False))

    @patch.object(label, "request", return_value=label.parse_response(reply(3)))
    @patch.object(gemini, "request", return_value=gemini.parse_response(gemini_reply(1)))
    def test_models_judge_same_pair_and_resume_separately(self, gemini_request, groq_request):
        with self.db.transaction(force_rollback=True):
            self.assertEqual(label.run(self.db, self.ds, 1, ["test-groq"]), (1, 0))
            provider = label.provider_for("gemini")
            for _ in range(2):
                self.assertEqual(label.run(self.db, self.ds, 1, ["test-gemini"], provider=provider), (1, 0))
            self.assertEqual(groq_request.call_count, 1)
            self.assertEqual(gemini_request.call_count, 2)
            self.assertEqual(groq_request.call_args.args[:2], gemini_request.call_args_list[0].args[:2])
            self.assertNotEqual(gemini_request.call_args_list[0].args, gemini_request.call_args_list[1].args)
            rows = self.db.execute("""SELECT g.grade, m.grade FROM fr_relevance.label g
                JOIN fr_relevance.label m USING(dataset_id,query_id,result_id)
                WHERE g.dataset_id=%s AND g.protocol_id=%s AND m.protocol_id=%s""",
                (self.ds, self.protocol, gemini.PROTOCOL)).fetchall()
            self.assertEqual(rows, [(3, 1)])

    @patch.object(label, "request")
    def test_max_groq_workers_and_shared_batch_limit(self, request):
        count = label.WORKER_LIMITS["groq"]
        self.assertGreaterEqual(count, 24)
        barrier = Barrier(count)
        keys = {f"GROQ_API_KEY_{i}": f"gsk_test_{i}" for i in range(1, count + 1)}

        def fake(query, result, key):
            barrier.wait(timeout=15)
            return 2, "Synthetic match", key, {}

        request.side_effect = fake
        argv = ["label", "--send", "--dataset", self.ds, "--workers", str(count), "--limit", str(count)]
        with patch("sys.argv", argv), patch.dict(os.environ, keys), patch.object(label, "ENV_FILE") as env:
            env.is_file.return_value = False
            label.main()
        self.assertEqual(request.call_count, count)
        self.assertEqual(len({c.args[1] for c in request.call_args_list}), count)
        self.assertEqual({c.args[2] for c in request.call_args_list}, set(keys.values()))
        self.assertEqual(self.db.execute("SELECT count(*) FROM fr_relevance.label WHERE dataset_id=%s",
                                         (self.ds,)).fetchone()[0], count)

    @patch.object(label, "request")
    def test_one_throttled_organization_others_keep_working(self, request):
        keys = [f"key-{i}" for i in range(1, 9)]
        first = Event()
        paused = Event()
        barrier = Barrier(8, timeout=15)

        def fake(query, result, key):
            if key == "key-1":
                if not first.is_set():
                    first.set()
                    raise label.RateLimited(488, "TPD")
            else:
                self.assertTrue(paused.wait(15))
                barrier.wait()
            return 2, "Synthetic match", key, {}

        def advance_clock(delay):
            if not paused.is_set():
                self.assertEqual(delay, 60)
                paused.set()
                barrier.wait()
            return False

        request.side_effect = fake
        stop = Event()
        with patch.object(label, "Event", return_value=stop), patch.object(stop, "wait", advance_clock):
            self.assertEqual(label.run(self.db, self.ds, 8, keys), (8, 0))
        attempts = [call.args for call in request.call_args_list if call.args[2] == "key-1"]
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0], attempts[1])
        self.assertEqual(request.call_count, 9)

    @patch.object(label, "request")
    def test_persistent_429_does_not_cancel_peers(self, request):
        def fake(query, result, key):
            if key == "key-1":
                raise label.RateLimited(488, "TPD")
            return 2, "Synthetic match", key, {}

        request.side_effect = fake
        stop = Event()
        with patch.object(label, "Event", return_value=stop), patch.object(stop, "wait", return_value=False), \
                self.assertRaisesRegex(RuntimeError, "Rate-limited pairs"):
            label.run(self.db, self.ds, 8, ["key-1", "key-2"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM fr_relevance.label WHERE dataset_id=%s",
                                         (self.ds,)).fetchone()[0], 7)
        self.assertEqual(self.db.execute("""SELECT count(*) FROM fr_relevance.label_claim
            WHERE dataset_id=%s AND expires_at>now()""", (self.ds,)).fetchone()[0], 1)

    @patch.object(label, "request")
    def test_failed_and_deferred(self, request):
        request.side_effect = [ValueError(), label.OversizedPair(), label.parse_response(reply(0))]
        with self.assertRaises(ValueError):
            label.run(self.db,self.ds,1,["fake"])
        self.assertEqual(label.run(self.db,self.ds,1,["fake"],skip_oversized=True), (0, 1))
        self.assertEqual(label.run(self.db,self.ds,1,["fake"],skip_oversized=True), (1, 0))
        self.assertEqual(request.call_args_list[0], request.call_args_list[1])
        self.assertNotEqual(request.call_args_list[1], request.call_args_list[2])
        self.assertEqual(self.db.execute("SELECT relevance FROM fr_relevance.label WHERE dataset_id=%s",
                                         (self.ds,)).fetchall(), [("not relevant",)])

    def test_reclaim_expired_and_fence_old_worker(self):
        first, _ = work_queue.claim(self.db,self.ds,self.protocol,True)
        self.db.execute("UPDATE fr_relevance.label_claim SET expires_at=now()-interval '1 second' WHERE owner=%s",
                        (first[-1],))
        second, _ = work_queue.claim(self.db,self.ds,self.protocol,True)
        self.assertEqual(first[:-1], second[:-1])
        self.assertNotEqual(first[-1], second[-1])
        with self.assertRaises(RuntimeError):
            work_queue.complete(self.db, first, label.parse_response(reply()))
        work_queue.release(self.db,first)
        work_queue.complete(self.db, second, label.parse_response(reply()))

    def test_renew_rejects_stale_lease(self):
        job, _ = work_queue.claim(self.db, self.ds, self.protocol, True)
        work_queue.renew(self.db, job)
        work_queue.release(self.db, job)
        with self.assertRaises(RuntimeError):
            work_queue.renew(self.db, job)


if __name__ == "__main__":
    unittest.main()
