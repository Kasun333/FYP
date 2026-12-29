"""run_all_cases.py: the order of the steps, the CSV, and continuing after a problem. No database is used."""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

KNOWLEDGE_GRAPH = Path(__file__).resolve().parents[1] / "knowledge_graph"
sys.path.insert(0, str(KNOWLEDGE_GRAPH))

import run_all_cases as runner  # noqa: E402

CASES = ["SLLR-1978-V1-006", "SLLR-1978-V1-009", "SLLR-1978-V1-010"]


class RunAllCasesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for case_id in CASES:
            shutil.copy(KNOWLEDGE_GRAPH / "extracted_cases" / f"{case_id}.json", self.folder)
        self.csv = self.folder / runner.PROGRESS_NAME
        self.settings = runner.load_settings()
        self.imported = []
        self.database = "neo4j-test"

        def fake_ingest(arrays, case, vocabulary, env_file):
            runner.ingestion.prepare_rows(arrays, case, vocabulary)  # The real check of the data and vectors.
            self.imported.append(case["case_id"])

        self.ingest = mock.Mock(side_effect=fake_ingest)
        for target, name, value in (
            (runner, "connect", lambda env_file: self.database),
            (runner.ingestion, "ingest_case", self.ingest),
            (runner.embedding_pipeline, "create_embeddings", lambda texts, *_: [[0.1, 0.2] for _ in texts]),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_all(self, **options):
        paths = sorted(self.folder.glob("*.json"))
        with contextlib.redirect_stdout(io.StringIO()):
            return runner.run(paths, self.csv, self.settings, env_file=Path(".env"), model="test", **options)

    def statuses(self):
        return {case_id: row["status"] for case_id, row in runner.read_progress(self.csv).items()}

    def test_imports_in_order_and_skips_finished_cases(self):
        self.assertEqual(self.run_all(limit=1), 0)
        self.assertEqual(self.imported, CASES[:1])
        self.run_all()
        self.assertEqual(self.imported, CASES)
        self.run_all()
        self.assertEqual(self.imported, CASES)
        self.assertEqual(set(self.statuses().values()), {"success"})

    def test_bad_case_is_marked_and_the_next_case_still_runs(self):
        path = self.folder / f"{CASES[0]}.json"
        good = path.read_bytes()
        case = json.loads(good)
        case["facts"][0]["fact_type"] = "WRONG"
        path.write_text(json.dumps(case), encoding="utf-8")
        self.assertEqual(self.run_all(), 1)
        self.assertEqual(self.imported, CASES[1:])
        self.assertEqual(runner.read_progress(self.csv)[CASES[0]]["failed_step"], "validate")
        path.write_bytes(good)
        self.assertEqual(self.run_all(), 0)
        self.assertEqual(self.imported, CASES[1:] + CASES[:1])

    def test_lost_connection_stops_and_the_next_run_continues(self):
        lost = type("ServiceUnavailable", (Exception,), {})
        working = self.ingest.side_effect
        self.ingest.side_effect = lost("no route")
        with self.assertRaises(runner.RunStopped):
            self.run_all()
        self.assertEqual(self.ingest.call_count, 1)
        self.assertEqual(self.statuses(), {CASES[0]: "failed"})
        self.ingest.side_effect = working
        self.run_all()
        self.assertEqual(self.imported, CASES)

    def test_changed_file_or_other_database_is_imported_again(self):
        self.run_all()
        path = self.folder / f"{CASES[1]}.json"
        path.write_bytes(path.read_bytes() + b"\n")
        self.run_all()
        self.assertEqual(self.imported, CASES + [CASES[1]])
        self.database = "neo4j-other"
        self.run_all()
        self.assertEqual(self.imported[-3:], CASES)


if __name__ == "__main__":
    unittest.main()
