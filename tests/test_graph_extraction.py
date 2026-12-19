"""Offline graph extraction checks with invented text and simulated Ollama replies."""

import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from pipeline.graph_extraction import case_pipeline, run_batch, run_case
from pipeline.graph_extraction.common import Case, digest, read_json
from pipeline.graph_extraction.export_case import find_judgment_date, write_final_graph
from pipeline.graph_extraction.extract import Ollama


class GraphExtractionTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.evidence = "The applicant received a letter."
        text = f"[page 1]\n{self.evidence}\nCur adv. vutt\nJuly 25, 1979."
        self.case = Case("SLLR-TEST", "Alpha v Beta",
                         {"source_file": "SLLR-TEST.txt", "court": "Supreme Court"},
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
                "fact_id": "F1", "description": self.evidence, "source": ["Q1"],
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

    def run_offline(self, version, settings, **options):
        client = Ollama.__new__(Ollama)
        client.settings = settings
        client.case_dir = self.root / "runs" / version / self.case.case_id
        client.model_digest = "offline"
        client.requests_sent = client.failed_attempts = 0
        client.connection = Mock()
        client.connection.open.side_effect = self.respond
        with patch.object(case_pipeline, "Ollama", return_value=client):
            root = case_pipeline.run_loaded_case(
                self.case, [], version=version, settings=settings, output_root=self.root, **options,
            )
        graph = read_json(root / "merged/SLLR-TEST.json")
        self.assertTrue(read_json(root / "reports/export_report.json")["schema_valid"])
        self.assertEqual(graph["facts"][0]["source"]["evidence_text"], self.evidence)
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
        graph = self.run_offline("v8", run_batch.SETTINGS)
        self.assertEqual(self.calls, ["combined"])
        self.assertEqual(graph["facts"][0]["fact_id"], "F1")

    def test_v16_writes_neo4j_format_directly_to_merged_json(self):
        merged = self.run_offline("v16", run_case.OLLAMA)
        case_dir = self.root / "runs/v16/SLLR-TEST"
        self.assertEqual(merged["case_metadata"]["judgment_date"], "1979-07-25")
        self.assertEqual(merged["facts"][0]["fact_id"], "SLLR-TEST_F1")
        self.assertEqual(merged["facts"][0]["legal_status"], "ESTABLISHED")
        self.assertFalse((case_dir / "neo4j").exists())

        full_path = case_dir / "merged/full/SLLR-TEST.json"
        full = read_json(full_path)
        first = full["facts"][0]
        entity_id, second_id = "entity-test", "fact-test"
        full["entities"].append({
            "entity_id": entity_id, "name": "Applicant", "raw_entity_type": "Applicant",
            "canonical_entity_type": "PERSON", "description": "Applicant in the case.",
            "aliases": [], "source": first["source"],
        })
        first["participants"].append({
            "entity_id": entity_id, "raw_role": "Applicant",
            "role_description": "Recipient of the letter.", "source": first["source"],
        })
        full["facts"].append({**first, "fact_id": second_id, "description": "A second fact for the test."})
        full["fact_relationships"].append({
            "source_fact_id": first["fact_id"], "target_fact_id": second_id,
            "raw_relationship": "OPPOSED_BY", "canonical_relationship": "RELATES_TO",
            "description": "The two facts are opposed.", "source": first["source"],
        })
        target = self.root / "projected.json"
        write_final_graph(full, target, full_path, self.root / "export.json", neo4j_source_text=self.case.text)
        projected = read_json(target)
        self.assertEqual(projected["entities"][0]["entity_id"], "SLLR-TEST_E1")
        self.assertEqual(projected["facts"][0]["participants"][0]["entity_id"], "SLLR-TEST_E1")
        link = projected["fact_relationships"][0]
        self.assertEqual(link["source_fact_id"], "SLLR-TEST_F1")
        self.assertEqual(link["target_fact_id"], "SLLR-TEST_F2")
        self.assertEqual(link["relationship_type"], "CONTRADICTED_BY")

    def test_invalid_neo4j_graph_is_not_published(self):
        with self.assertRaisesRegex(ValueError, "valid ISO date"):
            self.run_offline("v16", run_case.OLLAMA, judgment_date="1979-06-31")
        case_dir = self.root / "runs/v16/SLLR-TEST"
        self.assertTrue((case_dir / "merged/full/SLLR-TEST.json").is_file())
        self.assertFalse((case_dir / "merged/SLLR-TEST.json").exists())
        self.assertEqual(read_json(case_dir / "reports/pipeline_report.json")["failed_stage"], "merge")

    def test_judgment_date_uses_delivery_context(self):
        self.assertEqual(find_judgment_date("Argued on: 15.07.2025\nDecided on : 16.07.2025"), "2025-07-16")
        self.assertEqual(find_judgment_date("Cur.adv.vult.\n[page 2 | printed 62]\n17th October, 1979."), "1979-10-17")
        self.assertIsNone(find_judgment_date("JUNE 13, 15, 1979.\nFiled on June 1, 1979."))
        self.assertIsNone(find_judgment_date("Decided on: 16.07.2025\nJudgment date: 17.07.2025"))
