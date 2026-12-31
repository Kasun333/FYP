"""Offline graph extraction checks with invented text and simulated Ollama replies."""

import json
import os
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from pipeline.graph_extraction import case_pipeline, run_batch, run_case
from pipeline.graph_extraction.model_api import modal_client, run_case as api_run_case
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

    def reply_for(self, body, schema):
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
        return {key: result[key] for key in schema["properties"]}

    def respond(self, request, timeout):
        body = json.loads(request.data)
        reply = self.reply_for(body, body["format"])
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

    def test_v20_adds_cited_case_ids_and_v16_does_not(self):
        original = self.reply_for

        def with_citation(body, schema):
            citation = {"cited_case_title": "Fernando v. Jayaratna", "citation_reference": "(1974) 78 NLR 123",
                        "citation_treatment": "REFERRED_TO", "source": ["Q2"]}
            return {**original(body, schema), "citations": [citation]}

        text = self.case.text.replace(self.evidence, self.evidence + "\nFernando v. Jayaratna (1974) 78 NLR 123.")
        self.case = Case(self.case.case_id, self.case.title, self.case.metadata, text, digest(text.encode()))
        self.reply_for = with_citation
        self.assertEqual([case_pipeline.uses_citation_ids(v) for v in ("v16", "v16-c600", "v16_x", "v20", "v20-c600")],
                         [False, False, False, True, True])
        old = self.run_offline("v16", run_case.OLLAMA)
        new = self.run_offline("v20", run_case.OLLAMA, citation_ids=True)
        self.assertEqual(new, self.run_offline("v20", run_case.OLLAMA, citation_ids=True))
        self.assertIsNone(old["citations"][0]["cited_case_id"])
        self.assertEqual(new["citations"][0]["cited_case_id"], "NLR-78-123")
        self.assertEqual(new["facts"], old["facts"])
        report = read_json(self.root / "runs/v20/SLLR-TEST/reports/pipeline_report.json")
        self.assertEqual((report["citations_with_id"], report["citations_to_check"]), (1, []))

    def test_v20_takes_temporary_ids_out_of_descriptions_and_v16_does_not(self):
        original = self.reply_for

        def with_id(body, schema):
            result = original(body, schema)
            result["facts"][0]["description"] = "The applicant (E1) received a letter."
            return {**result, "entities": [{
                "entity_id": "E1", "name": "Alpha", "raw_entity_type": "person", "canonical_entity_type": "PERSON",
                "description": "The applicant", "aliases": [], "source": ["Q1"]}]}

        self.reply_for = with_id
        old = self.run_offline("v16", run_case.OLLAMA)["facts"][0]["description"]
        new = self.run_offline("v20", run_case.OLLAMA, citation_ids=True)["facts"][0]["description"]
        self.assertEqual((old, new), ("The applicant (E1) received a letter.", "The applicant received a letter."))

    def test_v20_adds_a_listed_case_that_the_model_missed(self):
        text = self.case.text.replace(self.evidence, self.evidence + "\nCases referred to:\n1. Dias v. Mendis 52 NLR 324.")
        self.case = Case(self.case.case_id, self.case.title, self.case.metadata, text, digest(text.encode()))
        graph = self.run_offline("v20", run_case.OLLAMA, citation_ids=True)
        self.assertEqual(graph["citations"], [{
            "cited_case_id": "NLR-52-324", "cited_case_title": "Dias v. Mendis 52 NLR 324",
            "citation_treatment": "REFERRED_TO", "evidence_text": "Dias v. Mendis 52 NLR 324."}])
        report = read_json(self.root / "runs/v20/SLLR-TEST/reports/pipeline_report.json")
        self.assertEqual((report["citations_from_model"], report["citations_with_id"]), (0, 1))

    def test_whole_case_links_are_added_only_when_asked(self):
        original = self.reply_for

        def reply(body, schema):
            if "links" in schema["properties"]:
                self.calls.append("case_links")
                return {"links": [{"target": "F2", "source": "F1", "type": "PRECEDES"}]}
            result = original(body, schema)
            if result.get("facts"):
                row = result["facts"][0]
                result["facts"] = [row, {**row, "fact_id": "F2", "description": "The letter was returned later.", "source": ["Q2"],
                                         "predicate": {"raw_predicate": "returned", "predicate_description": "Returned"}}]
            return result

        text = self.case.text.replace(self.evidence, self.evidence + "\nThe letter was returned later.")
        self.case = Case(self.case.case_id, self.case.title, self.case.metadata, text, digest(text.encode()))
        self.reply_for = reply
        self.assertFalse(run_case.LINK_WHOLE_CASE)
        self.assertEqual(self.run_offline("v20", run_case.OLLAMA, citation_ids=True)["fact_relationships"], [])
        self.assertNotIn("case_links", self.calls)
        # A finished case only sends the new requests, because its chunks are saved.
        before = len(self.calls)
        graph = self.run_offline("v20", run_case.OLLAMA, citation_ids=True, link_whole_case=True)
        self.assertEqual(self.calls[before:], ["case_links"])
        link, = graph["fact_relationships"]
        self.assertEqual((link["source_fact_id"], link["target_fact_id"], link["relationship_type"], link["evidence_text"]),
                         ("SLLR-TEST_F1", "SLLR-TEST_F2", "PRECEDES", "The letter was returned later."))

    def test_v16_record_requests(self):
        with patch.object(case_pipeline, "DIRECT_RECORD_TOKENS", 1):
            self.run_offline("v16-trial", run_case.OLLAMA)
        self.assertEqual(self.calls, ["entities", "facts", "links"])

    def test_v16_modal_cli_writes_graph_and_resumes(self):
        env_path = self.root / ".env"
        env_path.write_text(
            "MODAL_BASE_URL=https://example.invalid/v1/\nMODAL_MODEL=fixture-model\n"
            "MODAL_PROXY_TOKEN_ID=wk-fixture\nMODAL_PROXY_TOKEN_SECRET=ws-fixture\n",
            encoding="utf-8",
        )

        def respond(request, timeout):
            self.assertEqual(request.full_url, "https://example.invalid/v1/chat/completions")
            self.assertEqual(request.get_header("Authorization"), "Bearer wk-fixture.ws-fixture")
            body = json.loads(request.data)
            self.assertEqual(body["model"], "fixture-model")
            self.assertEqual(body["max_tokens"], run_case.OLLAMA.output_tokens)
            response_format = body["response_format"]
            self.assertEqual(response_format["type"], "json_schema")
            reply = self.reply_for(body, response_format["json_schema"]["schema"])
            return BytesIO(json.dumps({
                "model": "fixture-model",
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(reply)}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 40},
            }).encode())

        connection = Mock()
        connection.open.side_effect = respond
        with (
            patch.dict(os.environ, clear=True),
            patch.object(api_run_case, "ENV_PATH", env_path),
            patch.object(api_run_case, "OUTPUT_ROOT", self.root),
            patch.object(api_run_case, "read_manifest", return_value=[]),
            patch.object(api_run_case, "load_case", return_value=self.case),
            patch.object(modal_client, "build_opener", return_value=connection),
            patch.object(case_pipeline, "Ollama", side_effect=AssertionError("Unexpected Ollama call")),
        ):
            self.assertEqual(api_run_case.main([]), 0)
            self.assertEqual(api_run_case.main([]), 0)

        connection.open.assert_called_once()
        case_dir = self.root / "runs/model-api/SLLR-TEST"
        report = read_json(case_dir / "reports/pipeline_report.json")
        self.assertEqual(report["modal_requests"], 0)
        graph = read_json(case_dir / "merged/SLLR-TEST.json")
        self.assertEqual(graph["facts"][0]["fact_id"], "SLLR-TEST_F1")
        raw_path, = (case_dir / "raw_outputs/modal/chunk_0001").glob("*.json")
        self.assertIn("choices", read_json(raw_path))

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
