"""Offline tests for the full-case script."""

import csv
import json
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch
from urllib.request import Request

from pipeline.graph_extraction import run_full_case as full
from pipeline.graph_extraction import run_full_batch as batch
from pipeline.graph_extraction.common import Case, digest, read_json
from pipeline.graph_extraction.extract import ChatClient
from pipeline.graph_extraction.model_api.api_clients import portable_schema
from pipeline.graph_extraction.run_all_models import Model

TEXT = ("# SLLR-TEST | Alpha v Beta\n\n[page 1 | printed 60]\nThe applicant received\na letter.\n"
        "[page 2 | printed 61]\nThe application is “dismissed”.\nCur adv. vutt\nJuly 25, 1979.").replace("\n", "\r\n")


def fact(identifier, description, quote, entity="E1"):
    return {
        "fact_id": identifier, "fact_type": "EVENT", "description": description, "source_type": "NEUTRAL",
        "evidence_text": quote, "predicate": {"raw_predicate": "DID", "description": "What happened"},
        "legal_status": "ESTABLISHED",
        "participants": [{"entity_id": entity, "raw_role": "Applicant", "role_description": "Took part"}],
    }


def link(source, target):
    return {"source_fact_id": source, "target_fact_id": target, "raw_relationship": "THEN",
            "relationship_type": "PRECEDES", "description": "Came first", "evidence_text": 'The application is "dismissed".'}


ANSWER = {
    "case_metadata": {"court": "Supreme Court", "judgment_date": "1979-06-15", "case_number": None},
    "entities": [{"entity_id": "E1", "name": "Alpha", "raw_entity_type": "Applicant",
                  "canonical_entity_type": "PERSON", "description": "The applicant"}],
    "facts": [fact("F1", "Alpha received a letter.", "The applicant received a letter."),
              fact("F7", "The application was dismissed.", 'The application is "dismissed".', entity="E9"),
              fact("F8", "Invented.", "This sentence is not in the judgment.")],
    "fact_relationships": [link("F1", "F7"), link("F1", "F99")],
    "citations": [],
}


class FullCaseTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "prompt_1.txt").write_text("Extract everything.", encoding="utf-8")
        self.case = Case("SLLR-TEST", "Alpha v Beta", {"source_file": "x.txt"}, TEXT, digest(TEXT.encode()))
        self.requests = []
        self.together = Barrier(2)
        self.finish = {"good-model": "stop", "short-model": "length"}

    def run_main(self, *arguments, main=None):
        test = self

        class FakeClient(ChatClient):
            provider, service_name, raw_subdir, model_digest = "fake", "Fake", "fake", "offline"

            def __init__(self, settings, case_dir):
                super().__init__(settings, case_dir)
                self.connection = self

            def request(self, messages, schema, output_budget):
                test.requests.append((self.settings.model, json.loads(messages[1]["content"])))
                return Request("https://example.invalid")

            def open(self, request, timeout):
                test.together.wait(timeout=20)  # Fails unless both models are running at once.
                return BytesIO(json.dumps({"done": True, "done_reason": test.finish[self.settings.model],
                                           "message": {"content": json.dumps(ANSWER)}}).encode())

            def decode_reply(self, reply):
                return reply

        models = [Model(name, name, "claude", FakeClient) for name in self.finish]
        output = StringIO()
        with (
            patch.object(full, "OUTPUT_ROOT", self.root), patch.object(full, "PROMPT_DIR", self.root),
            patch.object(full, "SCORES_PATH", self.root / "scores.csv"),
            patch.object(full, "find_api_models", return_value=(models, [])),
            patch.object(full, "read_manifest", return_value=[]), patch.object(full, "load_case", return_value=self.case),
            redirect_stdout(output), redirect_stderr(output),
        ):
            return (main or full.main)(list(arguments)), output.getvalue()

    def rows(self):
        with (self.root / "scores.csv").open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_batch_records_progress_and_continues(self):
        (self.root / "SLLR-TEST.txt").write_text(TEXT, encoding="utf-8")
        progress = self.root / "progress.csv"
        with patch.object(batch, "CASE_DIR", self.root), patch.object(batch, "PROGRESS_PATH", progress):
            with patch.object(Path, "glob", lambda folder, pattern: [self.root / "SLLR-TEST.txt"]):
                code, output = self.run_main("--providers", main=batch.main)
                sent = len(self.requests)
                again, second = self.run_main("--providers", main=batch.main)
        statuses = {key[2]: row["status"] for key, row in batch.read_progress(progress).items()}
        self.assertEqual(statuses, {"good-model": "success", "short-model": "too_long"}, output)
        self.assertEqual((code, again, len(self.requests)), (1, 0, sent), second)

    def test_whole_case_is_sent_once_and_saved(self):
        code, output = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("short-model: FAILED: The answer was longer than the model's output limit", output)
        self.assertEqual(sorted(name for name, _ in self.requests), ["good-model", "short-model"])
        self.assertEqual(self.requests[0][1]["judgment"], TEXT)

        graph = read_json(self.root / "full_cases/prompt_1/SLLR-TEST/claude/good-model.json")
        self.assertEqual([f["fact_id"] for f in graph["facts"]], ["SLLR-TEST_F1", "SLLR-TEST_F2", "SLLR-TEST_F3"])
        self.assertEqual([f["source"]["page_number"] for f in graph["facts"]], [1, 2, None])
        self.assertEqual(graph["case_metadata"]["judgment_date"], "1979-07-25", "The printed date wins")
        self.assertEqual(graph["facts"][1]["participants"], [])
        report = read_json(self.root / "runs/full-prompt_1-good-model/SLLR-TEST/reports/full_case_report.json")
        self.assertEqual([q["record"] for q in report["quotes_not_found"]], ["SLLR-TEST_F3"])
        self.assertEqual(len(report["dropped_references"]), 2)
        self.assertFalse(report["neo4j_ready"])
        self.assertIn("3/4 quotes found in the judgment, NOT READY FOR NEO4J", output)
        self.assertEqual(self.rows(), [{"prompt": "prompt_1", "case_id": "SLLR-TEST", "good-model": "E1 F3 R1 C0", "expert": ""}])

    def test_second_run_is_free_and_an_edited_prompt_is_refused(self):
        self.finish = {"good-model": "stop", "other-model": "stop"}
        self.assertEqual(self.run_main()[0], 0)
        sheet = self.root / "scores.csv"
        sheet.write_text(sheet.read_text(encoding="utf-8").replace("C0,\n", "C0,E2 F4 R1 C0\n"), encoding="utf-8")
        self.assertEqual(self.run_main()[0], 0)
        self.assertEqual(len(self.requests), 2, "Saved answers must be reused")
        self.assertEqual(self.rows()[0]["expert"], "E2 F4 R1 C0")

        (self.root / "prompt_1.txt").write_text("Changed.", encoding="utf-8")
        code, output = self.run_main()
        self.assertEqual((code, len(self.requests)), (1, 2))
        self.assertIn("such as prompt_2.txt", output)
        (self.root / "prompt_1.txt").rename(self.root / "prompt_2.txt")
        self.assertEqual(self.run_main("--prompt", "prompt_2")[0], 0)
        self.assertEqual([r["prompt"] for r in self.rows()], ["prompt_1", "prompt_2"])
        self.assertEqual(self.run_main("--prompt", "../prompt_2")[0], 1)

    def test_schema_is_accepted_by_every_provider(self):
        def objects(node):
            if node.get("type") == "object":
                yield node
                for child in node["properties"].values():
                    yield from objects(child)
            elif "items" in node:
                yield from objects(node["items"])
        for node in objects(portable_schema(full.case_schema(), keep_minimums=False)):
            self.assertEqual(node["required"], list(node["properties"]))
            self.assertFalse(node["additionalProperties"])
