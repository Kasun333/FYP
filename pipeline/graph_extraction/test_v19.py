"""Synthetic regression checks. No user cases and no live Ollama calls."""

from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from . import run_case, v19
from .common import read_json, write_json
from .export_case import write_final_graph
from .extract import Ollama
from .test_v17 import fact
from .test_v18 import graph_for, link, packet


def record(i, q, description=None, *, court=False):
    row = fact(i, q)
    row["description"] = description or q["evidence_text"]
    if court:
        row.update(source_type="COURT_FINDING", fact_type="DECISION", legal_status="FOUND",
                   export_legal_status="COURT_FINDING")
    return row


class V19Tests(TestCase):
    def test_different_applications_and_correction_context(self):
        _, _, _, q, g = graph_for(
            "Application No. 72 was selected but application No. 73 was not selected.\n"
            "The selection was cancelled.\nThe authority alleged succession and occupation.\n"
            "Counsel said the former allegation was mistakenly made.")
        g.update(chunk_id="chunk_0001", facts=[record(1, q["Q1"], "Application No. 72 was selected.")])
        self.assertTrue(v19.context_rules(q))
        self.assertEqual(v19.coverage_gaps(g, q), {"Q1", "Q2", "Q4"})
        payload = run_case.coverage_payload(g, q, ["Q4"])
        v19.add_context(payload, q)
        self.assertIn("Q2", payload["passages"])
        self.assertEqual(payload["targets"], ["Q4"])

    def test_missing_event_gets_an_evidence_check_even_after_none(self):
        _, _, _, q, graph = graph_for("The selection was cancelled.")
        graph["chunk_id"] = "chunk_0001"
        row = dict(record(1, q["Q1"]), source=["Q1"])
        del row["fact_id"]
        with TemporaryDirectory() as tmp:
            client = Ollama.__new__(Ollama)
            client.case_dir = Path(tmp)
            (client.case_dir / "extracted").mkdir()
            client.settings = run_case.ollama_settings("v19")
            client.model_digest = "mock"
            client.requests_sent = client.failed_attempts = 0
            client.connection = Mock()
            client.connection.open.side_effect = [
                BytesIO(packet({"Q1": "NONE"})),
                BytesIO(packet({"facts": [row], "needs_participant_review": False})),
            ]
            review = dict(warnings=[], corrections=[], unresolved=[])
            run_case.focused_coverage(client, graph, q, review)
            self.assertEqual(client.requests_sent, 2)
            self.assertEqual(review["added_fact_ids"], ["F1"])
            self.assertEqual(graph["facts"][0]["source"], [q["Q1"]])

    def test_status_and_doubtful_claim_are_audited_without_deletion(self):
        case, _, _, q, g = graph_for("A meeting took place.\nThe applicants denied ownership.\n"
                                      "Counsel for the respondent argued that the charge was invalid.")
        a, b, c = g["facts"] = [record(1, q["Q1"]), record(2, q["Q2"], "The applicants owned land."),
                                record(3, q["Q3"], court=True)]
        a["export_legal_status"] = "FILED"
        b["export_legal_status"] = "ORDERED"
        g.update(fact_relationships=[link(a, b)])
        review = dict(temporary_ids={"entities": {}}, warnings=[], corrections=[])
        v19.review_chunk(case, g, q, review)
        self.assertEqual(len(g["facts"]), 3)
        self.assertEqual(len(g["fact_relationships"]), 1)
        self.assertEqual(a["export_legal_status"], "RECORDED")
        self.assertEqual(b["export_legal_status"], "RECORDED")
        self.assertEqual(c["source_type"], "RESPONDENT_ARGUMENT")
        self.assertTrue(any("denial" in s for s in review["warnings"]))

    def test_citation_treatment_and_conflict(self):
        case, blocks, _, q, g = graph_for(
            "The rule applies (Smith v. The Crown et al., followed).\n(1) Smith v. Crown & Others, 1975 LR 99.")
        citation = dict(cited_case_title="Smith v. Crown & Others", citation_reference="1975 LR 99",
                        cited_case_id=None, citation_treatment="REFERRED_TO",
                        source=[q["Q2"]], evidence_text=q["Q2"]["evidence_text"])
        g["citations"] = [citation]
        v19.prepare_merge(case, {"chunk_0001": blocks}, g, {"entities": []}, {})
        self.assertEqual(citation["citation_treatment"], "FOLLOWED")
        self.assertEqual(len(citation["source"]), 2)
        citation["citation_treatment"] = "REFERRED_TO"
        g["citations"].append(dict(citation, citation_reference="1999 LR 42"))
        v19.prepare_merge(case, {"chunk_0001": blocks}, g, {"entities": []}, {})
        self.assertEqual([x["citation_treatment"] for x in g["citations"]], ["REFERRED_TO"] * 2)

    def test_separate_judges_and_reported_speech(self):
        case, blocks, _, q, g = graph_for(
            "DELTA, C.J.\nThe officer offered a transfer.\nI find the refusal was lawful.\n"
            "BETA, J.\nI find the refusal was lawful.")
        a, b, c = g["facts"] = [record(i, q[k], court=True) for i, k in enumerate(["Q2", "Q3", "Q5"], 1)]
        v19.prepare_merge(case, {"chunk_0001": blocks}, g, {"entities": []}, {})
        self.assertIsNone(a["attribution"])
        self.assertEqual([b["attribution"], c["attribution"]], ["DELTA, C.J.", "BETA, J."])
        run_case.consolidate_facts(g, v12=True, enhanced=True, v19_mode=True)
        self.assertEqual(len(g["facts"]), 3)

    def test_duplicate_actors_and_parallel_examples(self):
        _, _, _, q, g = graph_for("The applicant received an invitation yesterday.\nAnother person runs a hotel.")
        a, b, c = g["facts"] = [record(1, q["Q1"]), record(2, q["Q1"], "Applicant received an invitation yesterday"),
                                record(3, q["Q2"])]
        self.assertTrue(v19.relationship_issue(link(a, c), {"F1": a, "F3": c}))
        remap, _ = run_case.consolidate_facts(g, v12=True, enhanced=True, v19_mode=True)
        self.assertEqual(remap["F2"], "F1")
        self.assertEqual(len(g["facts"]), 2)
        keys = [v19.entity_key(dict(name=name, canonical_entity_type="LOCATION"), None)
                for name in ["North-West Farm", "Northwest Farm"]]
        self.assertEqual(keys[0], keys[1])
        self.assertIsNotNone(keys[0])

    def test_evidence_for_sentence_broken_over_lines(self):
        case, _, _, q, g = graph_for("In early February,\nthe committee met.")
        row = record(1, q["Q1"], "In early February the committee met.")
        g["facts"] = [row]
        v19.review_chunk(case, g, q, dict(temporary_ids={"entities": {}}, warnings=[], corrections=[]))
        view = v19.export_view(case, g)
        self.assertEqual(view["facts"][0]["source"][0]["evidence_text"], case.text)
        self.assertEqual(len(row["source"]), 2)

    def test_explicit_order_requires_unique_reason(self):
        _, _, _, q, g = graph_for("The complaint lacks evidence. Accordingly the petition is dismissed.")
        a, b = g["facts"] = [record(i, quote, court=True) for i, quote in enumerate(q.values(), 1)]
        facts = {"F1": a, "F2": b}
        links, _ = run_case.reconcile_links(g, facts, {k: k for k in facts}, v12=True, v14=True,
                                             v16=True, enhanced=True, v19_mode=True)
        self.assertIn(("F1", "F2", "SUPPORTS"), links)
        facts["F3"] = record(3, q["Q1"], court=True)
        self.assertFalse(list(v19.explicit_connections(facts)))

    def test_staged_recovery_through_merge_and_resume(self):
        case, blocks, _, q, _ = graph_for("ALPHA, J.\nA deposit was paid.\nI find the agreement was valid.")
        case.metadata = {}
        key = "chunk_0001"
        entries = {key: blocks}
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for directory in ("extracted", "merged", "review", "reports", "chunks"):
            (root / directory).mkdir()
        manifest = dict(manifest_sha256="invented", chunks=[dict(chunk_id=key, meta_file="test.json")])
        write_json(root / "chunks/test.json", {"estimated_tokens": 1050})
        client = Ollama.__new__(Ollama)
        client.settings = run_case.ollama_settings("v19")
        client.case_dir = root
        client.requests_sent = client.failed_attempts = 0
        client.model_digest = "mock"
        client.connection = Mock()
        self.assertEqual(client.settings.model, run_case.ollama_settings("v16").model)
        calls = []

        def respond(request, timeout):
            data = json.loads(request.data)
            payload = json.loads(data["messages"][1]["content"])
            task = payload["task"]
            calls.append(task)
            if task == "entities":
                return BytesIO(packet({"entities": []}))
            if task == "links":
                self.assertEqual(payload["facts"][0]["passage_ids"], ["Q2"])
                self.assertIn(v19.LINKS, data["messages"][0]["content"])
                return BytesIO(packet({"fact_relationships": [], "citations": []}))
            self.assertEqual(task, "facts")
            self.assertTrue(data["stream"])
            ids = [x["id"] for b in payload["blocks"] for x in b["passages"]]
            if len(ids) == 3:
                return BytesIO(packet({"facts": [fact(i, "Q1") for i in (1, 2, 3)]}, False))
            rows = [dict(record(i, q[k], court=k == "Q3"), source=[k])
                    for i, k in enumerate(ids, 1) if k != "Q1"]
            return BytesIO(packet({"facts": rows}))

        client.connection.open.side_effect = respond
        results = run_case.extract_focused_chunks(client, case, manifest, entries)
        self.assertEqual(results, run_case.extract_focused_chunks(client, case, manifest, entries))
        self.assertEqual(calls, ["entities", "facts", "facts", "facts", "links"])
        self.assertEqual(client.failed_attempts, 1)
        full = root / "merged/full.json"
        graph, review = run_case.merge_case(case, results, entries, [], root, graph_path=full, refine_links=True,
                                            evidence_based_links=True, remap_description_ids=True)
        run_case.reconcile_v11(graph, review, root, entries, v12=True, v14=True, v16=True,
                               opinion_case=case, v19_mode=True)
        write_json(full, graph)
        write_final_graph(v19.export_view(case, graph), root / "test.json", full, root / "report.json")
        self.assertEqual(len(read_json(root / "test.json")["facts"]), 2)
        self.assertTrue(read_json(root / "report.json")["schema_valid"])
