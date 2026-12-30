"""run_pipeline.py: the stages, the progress file and the check for cases already in Neo4j. No model or database is used."""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

KNOWLEDGE_GRAPH = Path(__file__).resolve().parents[1] / "knowledge_graph"
sys.path.insert(0, str(KNOWLEDGE_GRAPH))

import run_pipeline as pipeline  # noqa: E402
import run_pipeline_batch as batch  # noqa: E402

CASE = "SLLR-1978-V1-006"
MAIN = "NEO4J_URI=neo4j+s://main.example\nNEO4J_USERNAME=user\nNEO4J_PASSWORD=secret\nNEO4J_DATABASE=claude\n"


class LlmDatabaseTests(unittest.TestCase):
    """Only the settings are read here. No connection is made."""

    def chosen(self, extra):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, clear=True):
            env = Path(folder) / ".env"
            env.write_text(MAIN + extra, encoding="utf-8")
            pipeline.use_llm_database(env)
            pipeline.ingestion.load_env_file(env)  # connect() loads the file again. It must not switch back.
            return pipeline.ingestion.check_environment()

    def test_another_database_on_the_same_server_or_another_server(self):
        self.assertEqual(self.chosen("NEO4J_LLM_DATABASE=llm\n"), ("neo4j+s://main.example", "user", "secret", "llm"))
        other = "NEO4J_LLM_URI=neo4j+s://llm.example\nNEO4J_LLM_USERNAME=u2\nNEO4J_LLM_PASSWORD=p2\n"
        self.assertEqual(self.chosen(other), ("neo4j+s://llm.example", "u2", "p2", "neo4j"))

    def test_the_claude_database_is_refused(self):
        login = "NEO4J_LLM_USERNAME=u\nNEO4J_LLM_PASSWORD=p\nNEO4J_LLM_DATABASE=claude\n"
        for extra, message in (
            ("", "no database for LLM cases yet"),
            ("NEO4J_LLM_DATABASE=\nNEO4J_LLM_URI=\n", "no database for LLM cases yet"),
            ("NEO4J_LLM_DATABASE=Claude\n", "point to the main database"),
            ("NEO4J_LLM_URI=bolt+s://MAIN.example/\n" + login, "point to the main database"),
            ("NEO4J_LLM_URI=neo4j+s://llm.example\n", "also needs"),
        ):
            with self.subTest(extra), self.assertRaisesRegex(pipeline.importer.RunStopped, message):
                self.chosen(extra)

    def test_the_case_can_be_a_path_or_an_id(self):
        relative = f"../dataset/fundamental_rights/text_clean/{CASE}.txt"
        for value in (CASE, relative, relative.replace("/", "\\") if os.name == "nt" else relative, str(pipeline.TEXT_DIR / f"{CASE}.txt")):
            with self.subTest(value):
                self.assertEqual(pipeline.find_case(value), CASE)
        self.assertTrue(pipeline.find_case(pipeline.CASE))
        for value, message in (("SLLR-0000", "no judgment at"), ("../dataset/missing.txt", "no judgment at"),
                               ("../pipeline/graph_extraction/requirements.txt", "must be in")):
            with self.subTest(value), self.assertRaisesRegex(ValueError, message):
                pipeline.find_case(value)

    def test_only_extraction_runs_by_default(self):
        self.assertEqual((pipeline.STOP_AFTER, batch.STOP_AFTER), ("extract", "extract"))


class RunPipelineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.csv = self.folder / "progress.csv"
        self.steps = []
        self.database_cases = set()
        self.extract_code = 0

        def fake_call(command, **_):
            self.steps.append("extract")
            self.command = command
            if not self.extract_code:
                self.write_result()
            return self.extract_code

        def fake_ingest(arrays, case, vocabulary, env_file):
            pipeline.ingestion.prepare_rows(arrays, case, vocabulary)
            self.steps.append("database")
            self.database_cases.add(case["case_id"])

        for target, name, value in (
            (pipeline.extraction, "CASE_OUTPUT_ROOT", self.folder),
            (pipeline.subprocess, "call", fake_call),
            (pipeline, "in_database", lambda case_id: case_id in self.database_cases),
            (pipeline, "use_llm_database", lambda env_file: None),
            (pipeline.importer, "connect", lambda env_file: "neo4j-test"),
            (pipeline.importer, "prepare_model", lambda model: model),
            (pipeline.ingestion, "ingest_case", fake_ingest),
            (pipeline.embedding_pipeline, "create_embeddings", lambda texts, *_: [[0.1, 0.2] for _ in texts]),
            (pipeline, "PROGRESS_PATH", self.csv),  # Never touch the real progress files.
            (batch, "IMPORT_PROGRESS_PATH", self.folder / "import.csv"),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_result(self, status="complete", change=False):
        path = pipeline.result_path(CASE)
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(KNOWLEDGE_GRAPH / "extracted_cases" / f"{CASE}.json", path)
        if change:
            case = json.loads(path.read_text(encoding="utf-8"))
            case["facts"][0]["description"] += " Changed."
            path.write_text(json.dumps(case), encoding="utf-8")
        report = path.parents[1] / "reports" / "pipeline_report.json"
        report.parent.mkdir(exist_ok=True)
        report.write_text(json.dumps({"status": status}), encoding="utf-8")

    def run_main(self, *arguments):
        output = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = pipeline.main(["--case", CASE, "--stop-after", "database", *arguments])
        return code, pipeline.importer.read_progress(self.csv).get(CASE, {})

    def run_batch(self, *arguments, cases=("A", "B", "C", CASE)):
        texts = self.folder / "texts"
        texts.mkdir(exist_ok=True)
        for case_id in cases:
            (texts / f"{case_id}.txt").write_text("text", encoding="utf-8")
        output = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output), mock.patch.object(pipeline, "TEXT_DIR", texts):
            code = batch.main(["--stop-after", "database", *arguments])
        output.flush()
        return code, output.buffer.getvalue().decode()

    def test_batch_takes_only_cases_that_are_not_in_a_csv(self):
        progress = {"A": {"status": "failed", "stage": ""}, "B": {"status": "success", "stage": "validate"},
                    "C": {"status": "success", "stage": "database"}}
        imported = {"E": {"status": "success"}, "F": {"status": "failed"}}
        cases = ["A", "B", "C", "D", "E", "F"]
        self.assertEqual(batch.waiting_cases(cases, progress, imported, "database"), (["B", "D", "F", "A"], 1))
        self.assertEqual(batch.waiting_cases(cases, progress, imported, "validate"), (["D", "F", "A"], 1))

    def test_batch_runs_the_limit_and_continues(self):
        code, output = self.run_batch("--dry-run", cases=(CASE,))
        self.assertEqual((code, self.steps), (0, []))
        self.assertIn(f"Next: {CASE}", output)
        self.assertEqual(self.run_batch("--limit", "1", cases=(CASE,))[0], 0)
        self.assertEqual(self.steps, ["extract", "database"])
        self.assertIn("left: 0", self.run_batch(cases=(CASE,))[1])
        self.assertEqual(self.steps, ["extract", "database"], "A finished case must not run again")

    def test_batch_stops_after_three_failures_in_a_row(self):
        self.extract_code = 1
        code, output = self.run_batch("--limit", "0")
        self.assertEqual((code, self.steps), (2, ["extract"] * 3))
        self.assertIn("3 cases failed one after another", output)

    def test_all_stages_and_a_repeat_that_writes_nothing(self):
        code, row = self.run_main()
        self.assertEqual((code, self.steps, row["stage"], row["status"]), (0, ["extract", "database"], "database", "success"))
        self.assertEqual(self.command[-1], str(pipeline.TEXT_DIR / f"{CASE}.txt"))
        self.assertEqual(self.run_main("--start-at", "validate")[0], 0)
        self.assertEqual(self.steps, ["extract", "database"])

    def test_stop_after_and_start_at(self):
        code, row = self.run_main("--stop-after", "extract")
        self.assertEqual((code, self.steps, row["stage"]), (0, ["extract"], "extract"))
        code, row = self.run_main("--start-at", "validate", "--stop-after", "validate")
        self.assertEqual((code, self.steps, row["stage"], row["facts"]), (0, ["extract"], "validate", "32"))
        self.assertEqual(self.run_main("--start-at", "validate")[1]["stage"], "database")
        with self.assertRaises(SystemExit):
            self.run_main("--start-at", "validate", "--stop-after", "extract")

    def test_another_extraction_in_the_database_is_never_mixed(self):
        self.database_cases.add(CASE)
        code, row = self.run_main()
        self.assertEqual((code, self.steps), (1, []), "It must stop before the long extraction")
        self.assertIn("another extraction", row["message"])

    def test_a_changed_result_is_not_written_over_the_old_one(self):
        self.run_main()
        self.write_result(change=True)
        code, row = self.run_main("--start-at", "validate")
        self.assertEqual((code, self.steps), (1, ["extract", "database"]))
        self.assertIn("an older result of this pipeline", row["message"])

    def test_failed_or_unfinished_extraction_does_not_reach_the_database(self):
        self.extract_code = 1
        code, row = self.run_main()
        self.assertEqual((code, row["status"], self.steps), (1, "failed", ["extract"]))
        self.write_result(status="failed")
        code, row = self.run_main("--start-at", "validate")
        self.assertEqual((code, self.database_cases), (1, set()))
        self.assertIn("did not finish", row["message"])


if __name__ == "__main__":
    unittest.main()
