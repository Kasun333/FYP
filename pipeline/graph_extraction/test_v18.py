"""Offline checks for v18 using invented passages and an in-memory Ollama transport."""

from dataclasses import asdict
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from . import run_case, v17, v18
from .chunking import logical_blocks
from .common import read_json, write_json
from .export_case import write_final_graph
from .extract import Ollama, passage_index, read_fact_stream
from .test_v17 import fact


def packet(result, done=True):
    content = result if isinstance(result, str) else json.dumps(result)
    return (json.dumps({"done": done, "done_reason": "stop" if done else None,
                        "model": run_case.ollama_settings("v18").model,
                        "message": {"content": content}}) + "\n").encode()


def graph_for(text):
    case = SimpleNamespace(case_id="TEST", title="Alpha v. Beta", text=text)
    blocks = {b.block_id: asdict(b) for b in logical_blocks(text)}
    indexed, quotes = passage_index(case, "chunk_0001", blocks)
    graph = dict(case_id=case.case_id, case_title=case.title, case_metadata={},
                 entities=[], facts=[], fact_relationships=[], citations=[])
    return case, blocks, indexed, quotes, graph


def link(a, b, label="SUPPORTS"):
    return dict(source_fact_id=a["fact_id"], target_fact_id=b["fact_id"], raw_relationship=label,
                description="Reason for the conclusion", source=a["source"] + b["source"],
                canonical_relationship="RELATES_TO")


class V18Tests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.client = Ollama.__new__(Ollama)
        self.client.case_dir = self.path
        self.client.settings = run_case.ollama_settings("v18")
        self.client.requests_sent = self.client.failed_attempts = 0
        self.client.connection = Mock()
        for d in ("extracted", "raw_outputs/qwen"):
            (self.path / d).mkdir(parents=True)

    def test_stream_stops_before_end_and_preserves_valid_reply(self):
        data = json.dumps({"facts": [fact(1, "Q1"), fact(2, "Q2")], "citations": []})
        parts = [packet(data[i:i+5], False) for i in range(0, len(data), 5)]
        raw = read_fact_stream([*parts, packet("")])
        self.assertEqual(json.loads(raw)["message"]["content"], data)

        def looping():
            yield packet({"facts": [fact(i, "Q1") for i in range(1, 4)]}, False)
            self.fail("Stream should have been closed")

        self.assertEqual(json.loads(read_fact_stream(looping()))["done_reason"], "repeated_facts")

    def test_recovery_and_checkpoint_reuse(self):
        case, _, indexed, quotes, _ = graph_for("First event.\nSecond event.")
        identity = dict(case_id=case.case_id, case_title=case.title, chunk_id="chunk_0001")
        calls = []

        def respond(request, timeout):
            body = json.loads(request.data)
            payload = json.loads(body["messages"][-1]["content"])
            task = payload["task"]
            calls.append(task)
            if task == "entities":
                result = {"entities": []}
            elif task == "facts":
                self.assertTrue(body["stream"])
                ids = [p["id"] for b in payload["blocks"] for p in b["passages"]]
                if len(ids) > 1:
                    return BytesIO(packet({"facts": [fact(i, "Q1") for i in range(1, 4)]}, False))
                result = {"facts": [fact(1, ids[0])]}
            else:
                self.assertEqual(len(payload["facts"]), 2)
                result = {"fact_relationships": [], "citations": []}
            return BytesIO(packet(result))

        self.client.connection.open.side_effect = respond
        for _ in range(2):
            response = v17.recover(self.client, identity, indexed, quotes, "test", {"corrections": []},
                                   {"split_facts": None}, instructions=v18.EVIDENCE)
            self.assertEqual([r["source"][0] for r in response["result"]["facts"]], list(quotes.values()))
        self.assertEqual(calls, ["entities", "facts", "facts", "facts", "links"])
        self.assertEqual(self.client.failed_attempts, 1)

    def test_claim_review_holds_dependencies_and_updates_coverage(self):
        _, _, _, quotes, graph = graph_for(
            "Counsel for the petitioner argued that the fee was excessive.\nA notice was sent.\nNo reply came.")
        graph["chunk_id"] = "chunk_0001"
        a, b, c = graph["facts"] = [fact(i, q) for i, q in enumerate(quotes.values(), 1)]
        a.update(description="The fee was excessive", source_type="COURT_FINDING")
        b.update(description="The notice was sent in 1988")
        c.update(description="The fee was paid in cash")
        graph["fact_relationships"] = [link(a, b), link(b, c), link(b, a)]
        review = dict(warnings=[], corrections=[], unresolved=[], added_fact_ids=[],
                      targets=[dict(passage_id="Q3", **quotes["Q3"])], decisions={}, grounded_qualifications=[])
        self.client.connection.open.side_effect = [
            BytesIO(packet({"F1": "KEEP", "F2": "KEEP", "F3": "UNSUPPORTED"})),
            BytesIO(packet({"L1": "HOLD", "L3": "KEEP"})),
        ]
        initial = self.client.settings
        v18.review_chunk(self.client, graph, review)
        run_case.finalize_v14_coverage(graph, quotes, review)
        self.assertIs(self.client.settings, initial)
        self.assertEqual(a["source_type"], "PETITIONER_ALLEGATION")
        self.assertEqual(graph["facts"], [a, b])
        self.assertEqual(len(review["held_links"]), 2)
        self.assertEqual(review["held_facts"][0]["candidate"], c)
        self.assertEqual(review["unresolved"][0]["passage_id"], "Q3")
        self.assertEqual(graph["fact_relationships"], [link(b, a)])
        self.assertIn("Year absent", review["warnings"][0])

    def test_separate_opinions_and_export_schema(self):
        case, blocks, _, quotes, graph = graph_for(
            "ALPHA, J.\nThe applicant has no remedy here.\nBETA, J.\nThe applicant has no remedy here.\n"
            "GAMMA, J. - I agree\nApplication dismissed.")
        for i, key in enumerate(["Q2", "Q2", "Q4", "Q5", "Q6"], 1):
            row = fact(i, quotes[key])
            row.update(description=quotes[key]["evidence_text"], source_type="COURT_FINDING",
                       legal_status="FOUND", fact_type="DECISION", export_legal_status="COURT_FINDING")
            graph["facts"].append(row)
        v18.attach_authors(case, {"chunk_0001": blocks}, graph, {"entities": []}, {})
        run_case.consolidate_facts(graph, v12=True, enhanced=True)
        self.assertEqual([f["attribution"] for f in graph["facts"]], ["ALPHA, J.", "BETA, J.", "GAMMA, J.", None])
        a, b = graph["facts"][:2]
        self.assertIn("opinions", v18.edge_issue(link(a, b), {"F1": a, "F3": b}))
        full, final = self.path / "full.json", self.path / "final.json"
        write_json(full, graph)
        write_final_graph(graph, final, full, self.path / "report.json", remap_description_ids=True)
        exported = read_json(final)
        self.assertEqual(len(exported["facts"]), 4)
        self.assertEqual(exported["facts"][0]["participants"][0]["raw_role"], v18.AUTHOR)

    def test_party_and_office_aliases_remap_without_combining_respondents(self):
        _, _, _, quotes, graph = graph_for("A request was sent.")
        names = ["Alpha", "The petitioner", "Attorney-General", "Attorney General",
                 "First respondent", "Second respondent"]
        graph["entities"] = [dict(entity_id=f"E{i}", name=name, aliases=[], description=name,
                                  canonical_entity_type="PERSON", source=[quotes["Q1"]])
                             for i, name in enumerate(names, 1)]
        registry = {"entities": [dict(entity_id=e["entity_id"], mentions=[dict(e, chunk_id="chunk_0001")])
                                 for e in graph["entities"]]}
        graph["facts"] = [dict(participants=[dict(entity_id="E2")])]
        ids = run_case.consolidate_entities(graph, registry, v12=True, enhanced=True)
        self.assertEqual(ids["E1"], ids["E2"])
        self.assertEqual(graph["facts"][0]["participants"][0]["entity_id"], "E1")
        self.assertEqual(ids["E3"], ids["E4"])
        self.assertNotEqual(ids["E5"], ids["E6"])

    def test_weak_and_reversed_links(self):
        _, _, _, quotes, _ = graph_for("There was no violation.\nThe application was dismissed.")
        a, b = [fact(i, q) for i, q in enumerate(quotes.values(), 1)]
        for row in (a, b):
            row.update(description=row["source"][0]["evidence_text"], source_type="COURT_FINDING")
        facts = {"F1": a, "F2": b}
        self.assertIsNone(v18.edge_issue(link(a, b), facts))
        self.assertIn("reversed", v18.edge_issue(link(b, a), facts))
        self.assertIn("Causation", v18.edge_issue(link(a, b, "CAUSES"), facts))
        self.assertIn("common topic", v18.edge_issue(dict(link(a, b), description="Same topic"), facts))

    def test_compact_evidence_stays_verbatim_and_does_not_bridge_gaps(self):
        text = "The claim fails.  Therefore the application is dismissed. No further relief follows."
        case, _, _, q, graph = graph_for(text)
        a, b, c = [fact(i, quote) for i, quote in enumerate(q.values(), 1)]
        graph.update(facts=[dict(a, source=[q["Q2"], q["Q1"]])],
                     fact_relationships=[link(a, b), link(a, c)])
        view = v18.export_view(case, graph)
        expected = text.split(" No further")[0]
        for row in [view["facts"][0], view["fact_relationships"][0]]:
            self.assertEqual(len(row["source"]), 1)
            self.assertEqual(row["source"][0]["evidence_text"], expected)
            self.assertEqual(row["source"][0]["end_char"], len(expected))
        self.assertEqual(len(view["fact_relationships"][1]["source"]), 2)
        self.assertEqual(len(graph["facts"][0]["source"]), 2)

    def test_reversed_dismissal_repaired_before_python_link_checks(self):
        _, _, _, quotes, graph = graph_for("The complaint cannot be sustained. Therefore the application is dismissed.")
        graph["chunk_id"] = "chunk_0001"
        a, b = graph["facts"] = [fact(i, q) for i, q in enumerate(quotes.values(), 1)]
        for row in (a, b):
            row.update(description=row["source"][0]["evidence_text"], source_type="COURT_FINDING",
                       legal_status="FOUND", fact_type="DECISION", export_legal_status="COURT_FINDING")
        graph["fact_relationships"] = [link(b, a, "LEADS_TO")]
        self.client.connection.open.side_effect = [
            BytesIO(packet({"F1": "KEEP", "F2": "KEEP"})), BytesIO(packet({"L1": "REVERSE_SUPPORT"})),
        ]
        review = dict(warnings=[], corrections=[])
        v18.review_chunk(self.client, graph, review)
        facts = {f["fact_id"]: f for f in graph["facts"]}
        links, _ = run_case.reconcile_links(graph, facts, {k: k for k in facts}, v12=True, v14=True,
                                             v16=True, enhanced=True)
        self.assertEqual(list(links), [("F1", "F2", "SUPPORTS")])
        self.assertEqual(review["corrections"][0]["original"]["source_fact_id"], "F2")

    def test_mocked_chunk_through_reconciliation_and_resume(self):
        case, blocks, _, _, graph = graph_for("DELTA, J.\nThe complaint cannot be sustained.")
        case.metadata = {}
        chunk = "chunk_0001"
        entries = {chunk: blocks}
        record = fact(1, "Q2")
        record.update(description="The complaint cannot be sustained.", legal_status="FOUND", fact_type="DECISION",
                      source_type="COURT_FINDING", export_legal_status="COURT_FINDING")
        self.client.model_digest = "synthetic"
        self.client.connection.open.side_effect = [
            BytesIO(packet(dict(facts=[record], entities=[], fact_relationships=[], citations=[]))),
            BytesIO(packet({"F1": "KEEP"})),
        ]
        for directory in ["merged", "reports", "chunks", "review"]:
            (self.path / directory).mkdir()
        manifest = dict(manifest_sha256="test", chunks=[dict(chunk_id=chunk, meta_file="test.json")])
        write_json(self.path / "chunks/test.json", {"estimated_tokens": 12})
        results = run_case.extract_focused_chunks(self.client, case, manifest, entries)
        self.assertEqual(results, run_case.extract_focused_chunks(self.client, case, manifest, entries))
        self.assertEqual(self.client.requests_sent, 2)
        full = self.path / "merged/full.json"
        graph, review = run_case.merge_case(case, results, entries, [], self.path, graph_path=full,
                                            refine_links=True, evidence_based_links=True, remap_description_ids=True)
        run_case.reconcile_v11(graph, review, self.path, entries, v12=True, v14=True, v16=True, opinion_case=case)
        self.assertEqual(graph["facts"][0]["attribution"], "DELTA, J.")
        write_json(full, graph)
        write_final_graph(v18.export_view(case, graph), self.path / "final.json", full, self.path / "report.json")
        self.assertTrue(read_json(self.path / "report.json")["schema_valid"])
