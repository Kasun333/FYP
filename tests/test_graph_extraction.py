"""Offline graph extraction checks with invented text and simulated Ollama replies."""

import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from pipeline.graph_extraction import case_pipeline, run_batch, run_case
from pipeline.graph_extraction.common import Case, digest, read_json
from pipeline.graph_extraction.extract import Ollama


class GraphExtractionTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        text = "The applicant received a letter."
        self.case = Case("SLLR-TEST", "Alpha v Beta", {"source_file": "SLLR-TEST.txt"},
                         text, digest(text.encode()))
        self.calls = []

    def respond(self, request, timeout):
        body = json.loads(request.data)
        payload = json.loads(body["messages"][1]["content"])
        self.calls.append(payload.get("task", "combined"))
        self.assertFalse(body["stream"])
        result = {
            "entities": [],
            "facts": [{
                "fact_id": "F1", "description": self.case.text, "source": ["Q1"],
                "predicate": {"raw_predicate": "received", "predicate_description": "Received a letter"},
                "attribution": None, "polarity": "AFFIRMED", "legal_status": "REPORTED",
                "source_type": "NEUTRAL", "export_legal_status": "RECORDED",
                "fact_type": "EVENT", "participants": [],
            }],
            "fact_relationships": [], "citations": [],
        }
        reply = {key: result[key] for key in body["format"]["properties"]}
        return BytesIO(json.dumps({
            "model": body["model"], "done": True, "done_reason": "stop",
            "message": {"content": json.dumps(reply)},
        }).encode())

    def run_offline(self, version, settings):
        client = Ollama.__new__(Ollama)
        client.settings = settings
        client.case_dir = self.root / "runs" / version / self.case.case_id
        client.model_digest = "offline"
        client.requests_sent = client.failed_attempts = 0
        client.connection = Mock()
        client.connection.open.side_effect = self.respond
        with patch.object(case_pipeline, "Ollama", return_value=client):
            root = case_pipeline.run_loaded_case(
                self.case, [], version=version, settings=settings, output_root=self.root,
            )
        graph = read_json(root / "merged/SLLR-TEST.json")
        self.assertTrue(read_json(root / "reports/export_report.json")["schema_valid"])
        self.assertEqual(graph["facts"][0]["source"]["evidence_text"], self.case.text)
        return graph

    def test_v16_combined_and_resume(self):
        self.assertEqual(run_case.OLLAMA.extraction_revision, 16)
        graph = self.run_offline("v16", run_case.OLLAMA)
        self.assertEqual(graph, self.run_offline("v16", run_case.OLLAMA))
        self.assertEqual(self.calls, ["combined"])

    def test_v16_record_requests(self):
        with patch.object(case_pipeline, "DIRECT_RECORD_TOKENS", 1):
            self.run_offline("v16-trial", run_case.OLLAMA)
        self.assertEqual(self.calls, ["entities", "facts", "links"])

    def test_batch_settings_remain_separate(self):
        self.assertEqual(run_batch.SETTINGS.extraction_revision, 8)
        self.run_offline("v8", run_batch.SETTINGS)
        self.assertEqual(self.calls, ["combined"])
