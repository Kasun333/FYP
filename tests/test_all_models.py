"""Offline tests for the all-models runner, the API clients and the comparison."""

import csv
import json
from contextlib import redirect_stdout
from email.message import Message
from functools import partial
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import anthropic
import httpx2

from pipeline.graph_extraction import compare_case, run_all_models, run_case
from pipeline.graph_extraction.case_pipeline import run_loaded_case
from pipeline.graph_extraction.common import Case, digest, read_json
from pipeline.graph_extraction.extract import COVERAGE_SCHEMA, Ollama, OllamaUnavailableError
from pipeline.graph_extraction.model_api import api_clients
from pipeline.graph_extraction.model_api.api_clients import AccountError, PatientConnection, RunStopped, portable_schema
from pipeline.graph_extraction.score_sheet import save_scores

EVIDENCE = "The applicant received a letter."
KEYS = "GEMINI_API_KEY=g-key\nOPENAI_API_KEY=o-key\nANTHROPIC_API_KEY=a-key\n"


def extraction(schema):
    result = {
        "entities": [], "fact_relationships": [], "citations": [],
        "facts": [{
            "fact_id": "F1", "description": EVIDENCE, "source": ["Q1"],
            "predicate": {"raw_predicate": "received", "predicate_description": "Received a letter"},
            "attribution": None, "polarity": "AFFIRMED", "legal_status": "REPORTED",
            "source_type": "NEUTRAL", "export_legal_status": "RECORDED", "fact_type": "EVENT", "participants": [],
        }],
    }
    return json.dumps({key: result[key] for key in schema["properties"]})


def http_error(code, message="", retry_after=None):
    headers = Message()
    if retry_after:
        headers["Retry-After"] = retry_after
    return HTTPError("https://example.invalid", code, "error", headers,
                     BytesIO(json.dumps({"error": {"message": message}}).encode()))


def claude_stream(request):
    """Answer the real SDK with the events the Messages API streams."""
    body = json.loads(request.content)
    text = extraction(body["output_config"]["format"]["schema"])
    events = [
        {"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 100, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
         "usage": {"output_tokens": 40}},
        {"type": "message_stop"},
    ]
    content = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=content.encode())


class AllModelsTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = self.root / ".env"
        self.env.write_text(KEYS, encoding="utf-8")
        self.sheet = self.root / "scores.csv"
        self.sheet.write_text(
            "version,case_id,score,qwen3.5_9b_q4,claude (model name),trusted_reference\n"
            "v20,SLLR-TEST,facts,34,,\nv20,SLLR-OTHER,facts,5,,\n", encoding="utf-8")
        text = f"[page 1]\n{EVIDENCE}\nCur adv. vutt\nJuly 25, 1979."
        self.case = Case("SLLR-TEST", "Alpha v Beta", {"source_file": "SLLR-TEST.txt", "court": "Supreme Court"},
                         text, digest(text.encode()))
        self.bodies = {}
        self.local_runs = []
        self.together = Barrier(3)
        self.openai_error = None

    def http_reply(self, request, timeout):
        body = json.loads(request.data)
        family = "openai" if "openai.com" in request.full_url else "gemini"
        self.meet(family)
        self.bodies[family] = (request, body)
        if family == "openai":
            if self.openai_error:
                raise self.openai_error()
            text = extraction(body["response_format"]["json_schema"]["schema"])
            reply = {"choices": [{"finish_reason": "stop", "message": {"content": text, "refusal": None}}]}
        else:
            text = extraction(body["generationConfig"]["responseJsonSchema"])
            reply = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
                {"text": "thinking", "thought": True}, {"text": text}]}}]}
        return BytesIO(json.dumps(reply).encode())

    def meet(self, family):
        # Every provider's first request must be in flight at once, or this times out.
        if family not in self.bodies:
            self.together.wait(timeout=20)

    def claude_reply(self, request):
        self.meet("claude")
        self.bodies["claude"] = (request, json.loads(request.content))
        return claude_stream(request)

    def fake_local(self, case, rows, *, settings, auto_start_ollama=False, client_factory=None, **options):
        if client_factory:
            return run_loaded_case(case, rows, settings=settings, client_factory=client_factory, **options)
        self.assertTrue(auto_start_ollama)
        self.local_runs.append(settings.model)
        self.assertEqual(len(self.bodies), 3, "Local models must wait for the API models")
        if settings.model == "missing:latest":
            raise OllamaUnavailableError("model is not installed")

        def connect(settings, case_dir):
            client = Ollama.__new__(Ollama)
            client.settings, client.case_dir, client.model_digest = settings, case_dir, "offline"
            client.requests_sent = client.failed_attempts = 0
            client.connection = Mock()
            client.connection.open.side_effect = lambda request, timeout: BytesIO(json.dumps({
                "model": settings.model, "done": True, "done_reason": "stop",
                "message": {"content": extraction(json.loads(request.data)["format"])}}).encode())
            return client

        return run_loaded_case(case, rows, settings=settings, client_factory=connect, **options)

    def run_main(self, *arguments):
        sdk = partial(anthropic.Anthropic, http_client=anthropic.DefaultHttpxClient(
            transport=httpx2.MockTransport(self.claude_reply)))
        output = StringIO()
        with (
            patch.object(run_all_models, "ENV_PATH", self.env),
            patch.object(run_all_models, "OUTPUT_ROOT", self.root),
            patch.object(run_all_models, "SCORES_PATH", self.sheet),
            patch.object(run_all_models, "LOCAL_MODELS", (("missing:latest", "missing"), ("qwen3.5:9b-q4_K_M", "qwen3.5_9b_q4"))),
            patch.object(run_all_models, "read_manifest", return_value=[]),
            patch.object(run_all_models, "load_case", return_value=self.case),
            patch.object(run_all_models, "run_loaded_case", side_effect=self.fake_local),
            patch.object(compare_case, "REFERENCE_DIR", self.root / "references"),
            patch.object(api_clients, "build_opener", return_value=Mock(open=self.http_reply)),
            patch.object(anthropic, "Anthropic", sdk),
            patch("pipeline.graph_extraction.extract.time.sleep"),
            redirect_stdout(output),
        ):
            return run_all_models.main(list(arguments)), output.getvalue()

    def rows(self):
        with self.sheet.open(encoding="utf-8", newline="") as stream:
            return {(r["version"], r["case_id"], r["score"]): r for r in csv.DictReader(stream)}

    def test_runs_apis_together_then_locals_and_saves_everything(self):
        references = self.root / "references"
        references.mkdir()
        (references / "SLLR-TEST.json").write_text(json.dumps({
            "case_id": "SLLR-TEST", "entities": [], "fact_relationships": [], "citations": [],
            "facts": [{"fact_id": "R1", "description": "A letter was received by the applicant.",
                       "participants": [], "source": {"evidence_text": EVIDENCE}}],
        }), encoding="utf-8")
        code, output = self.run_main()
        self.assertEqual(code, 1, "The missing local model must be reported")
        self.assertIn("missing:latest: FAILED: model is not installed", output)
        self.assertEqual(self.local_runs, ["missing:latest", "qwen3.5:9b-q4_K_M"])

        folder = self.root / "extracted_cases/v20/SLLR-TEST"
        saved = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.json"))
        self.assertEqual(saved, ["chatgpt/gpt-6.2-sol.json", "claude/claude-opus-5-6.json",
                                 "gemini/gemini-helium.json", "qwen3.5_9b_q4.json"])
        graph = read_json(self.root / "extracted_cases/v20/SLLR-TEST/claude/claude-opus-5-6.json")
        self.assertEqual(graph["facts"][0]["source"]["evidence_text"], EVIDENCE)

        rows = self.rows()
        facts = rows["v20", "SLLR-TEST", "facts"]
        self.assertEqual([facts[m] for m in ("claude-opus-5-6", "gemini-helium", "gpt-6.2-sol")], ["1", "1", "1"])
        self.assertEqual(facts["qwen3.5_9b_q4"], "34", "A recorded score must not be replaced")
        self.assertIn("kept 34, this run gave 1", output)
        self.assertEqual(facts["trusted_reference"], "1")
        self.assertNotIn("claude (model name)", facts)
        self.assertEqual(rows["v20", "SLLR-TEST", "facts_f1"]["claude-opus-5-6"], "1.0")
        self.assertEqual(rows["v20", "SLLR-OTHER", "facts"]["qwen3.5_9b_q4"], "5")

        # The keys travel in headers and never reach the saved files or the output.
        self.assertEqual(self.bodies["gemini"][0].get_header("X-goog-api-key"), "g-key")
        self.assertEqual(self.bodies["openai"][0].get_header("Authorization"), "Bearer o-key")
        self.assertEqual(self.bodies["claude"][0].headers["authorization"], "Bearer a-key")
        for path in self.root.rglob("*.json"):
            self.assertNotRegex(path.read_text(encoding="utf-8"), "g-key|o-key|a-key")
        self.assertNotRegex(output, "g-key|o-key|a-key")
        self.assertIn("[claude-opus-5-6] ", output)

        first = self.sheet.read_bytes()
        with patch.object(self, "http_reply", side_effect=AssertionError("A finished chunk was sent again")):
            self.run_main()
        self.assertEqual(first, self.sheet.read_bytes())

    def test_chunk_sizes_change_only_the_size(self):
        text = "[page 1]\n" + "\n".join([EVIDENCE] * 120) + "\nCur adv. vutt\nJuly 25, 1979."
        self.case = Case("SLLR-TEST", "Alpha v Beta", self.case.metadata, text, digest(text.encode()))
        code, output = self.run_main("--dry-run", "--chunk-tokens", "500", "1250")
        self.assertEqual((code, self.bodies), (0, {}))
        self.assertIn("Version v20-c500: 5 chunks of up to 500 tokens", output)
        self.assertIn("Version v20: 2 chunks of up to 1250 tokens", output)

        self.run_main("--chunk-tokens", "500", "1250")
        self.assertEqual({v for v, case, _ in self.rows() if case == "SLLR-TEST"}, {"v20", "v20-c500"})
        reports = {}
        for version in ("v20", "v20-c500"):
            self.assertTrue((self.root / f"extracted_cases/{version}/SLLR-TEST/gemini/gemini-helium.json").is_file())
            folder = self.root / f"runs/{version}-gemini-helium/SLLR-TEST/reports"
            reports[version] = read_json(folder / "pipeline_report.json")["chunk_strategies"]
        self.assertEqual(set(reports["v20-c500"].values()), {"direct"}, "Small chunks must use the separate requests")
        self.assertEqual(len(reports["v20-c500"]), 5)

        # run_case.py uses the same folder for the same size, so either script can resume the other's work.
        for size, version, argument in ((500, "v20-c500", 500), (1250, "v20", None)):
            with (
                patch.object(run_case, "CHUNK_TOKENS", size), patch.object(run_case, "read_manifest", return_value=[]),
                patch.object(run_case, "load_case", return_value=self.case),
                patch.object(run_case, "run_loaded_case") as run,
            ):
                run_case.run_case()
            self.assertEqual((run.call_args.kwargs["version"], run.call_args.kwargs["chunk_tokens"]), (version, argument))
            self.assertTrue((self.root / "runs" / version / "SLLR-TEST/reports/pipeline_report.json").is_file())

        with patch("sys.stderr", new_callable=StringIO) as errors:
            self.assertEqual(self.run_main("--chunk-tokens", "300")[0], 1)
        self.assertIn("above 400 tokens", errors.getvalue())

    def test_one_api_failure_leaves_the_others(self):
        self.openai_error = lambda: http_error(400, "Unknown model for o-key")
        code, output = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("ChatGPT HTTP 400: Unknown model for [key]", output)
        rows = self.rows()
        self.assertEqual(rows["v20", "SLLR-TEST", "facts"]["gemini-helium"], "1")
        self.assertNotIn("gpt-6.2-sol", rows["v20", "SLLR-TEST", "facts"])

    def test_detects_only_real_keys_and_several_models(self):
        self.env.write_text("GEMINI_API_KEY=g\nGEMINI_MODEL=one, two\nOPENAI_API_KEY=your-openai-key\n", encoding="utf-8")
        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "from-the-shell"}):
            models, skipped = run_all_models.find_api_models(self.env)
        self.assertEqual([m.name for m in models], ["one", "two"])
        self.assertEqual(len(skipped), 4)
        code, output = self.run_main("--dry-run")
        self.assertEqual((code, self.bodies, self.local_runs), (0, {}, []))
        self.assertIn("API models, together: one, two", output)
        self.env.write_text("GROQ_API_KEY=q\n", encoding="utf-8")
        groq = run_all_models.find_api_models(self.env)[0][0]
        self.assertEqual((groq.name, groq.column, groq.family), ("openai/gpt-oss-120b", "gpt-oss-120b", "groq"))

    def test_schema_for_each_provider(self):
        def keywords(node):
            found = set(node)
            for child in [*node.get("properties", {}).values(), *([node["items"]] if "items" in node else [])]:
                found |= keywords(child)
            return found
        allowed = {"type", "properties", "required", "additionalProperties", "items", "enum"}
        self.assertEqual(keywords(portable_schema(COVERAGE_SCHEMA, keep_minimums=True)), allowed | {"minItems"})
        self.assertEqual(keywords(portable_schema(COVERAGE_SCHEMA, keep_minimums=False)), allowed | {"description"})

    def test_busy_provider_account_problem_and_stop(self):
        stop = Mock(spec=Event, is_set=Mock(return_value=False))
        inner = Mock()
        inner.open.side_effect = [http_error(429, "slow down", retry_after="45"), http_error(503), "reply"]
        with redirect_stdout(StringIO()):
            self.assertEqual(PatientConnection(inner, "Test", stop).open("request", 5), "reply")
        self.assertEqual([call.args[0] for call in stop.wait.call_args_list], [45, 30])
        inner.open.side_effect = [http_error(429, "insufficient_quota")]
        with self.assertRaises(AccountError):
            PatientConnection(inner, "Test", stop).open("request", 5)
        stop.is_set.return_value = True
        with self.assertRaises(RunStopped):
            PatientConnection(inner, "Test", stop).open("request", 5)


class ComparisonTests(TestCase):
    def graph(self, facts, **extra):
        return {
            "case_id": "SLLR-TEST", "entities": [], "fact_relationships": [], "citations": [], **extra,
            "facts": [{"fact_id": f"F{i}", "description": text, "participants": [], "source": {"evidence_text": quote}}
                      for i, (text, quote) in enumerate(facts, 1)],
        }

    def test_paraphrase_matches_but_opposite_wording_does_not(self):
        quote = "Leave to proceed was granted on 28 March 2007 in Application No. 73/2007."
        reference = self.graph([("On 28 March 2007 the Supreme Court granted leave to proceed in SC FR No. 73/2007.", quote)])
        same = self.graph([("Leave to proceed was granted by the Court in application 73/2007 on 28 March 2007.", quote)])
        opposite = self.graph([("On 28 March 2007 the Supreme Court did not grant leave to proceed in SC FR No. 73/2007.", quote)])
        self.assertEqual(compare_case.compare(same, reference)["categories"]["facts"]["matched"], 1)
        report = compare_case.compare(opposite, reference)["categories"]["facts"]
        self.assertEqual(report["matched"], 0)
        self.assertTrue(report["near_misses_for_review"][0]["opposite_wording"])

    def test_repeated_fact_counts_once(self):
        fact = ("The petitioner received a cheque written in Sinhala.", "He received a cheque written in Sinhala.")
        facts = compare_case.compare(self.graph([fact, fact]), self.graph([fact]))["categories"]["facts"]
        self.assertEqual((facts["matched"], facts["precision"], facts["recall"]), (1, 0.5, 1.0))

    def test_names_links_and_citations(self):
        def person(name):
            return {"entity_id": name, "name": name, "canonical_entity_type": "PERSON"}
        self.assertGreater(compare_case.entity_score(person("SHARVANANDA, J."), person("Justice S. Sharvananda")), 0.75)
        self.assertLess(compare_case.entity_score(person("K. Perera"), person("N. Perera")), compare_case.NAME_THRESHOLD)
        self.assertEqual(compare_case.name_score("Article 12(1)", "Article 12(2)"), 0)
        facts = [("The cheque was written in Sinhala.", "cheque was written in Sinhala"),
                 ("The petitioner asked for relief under Article 126.", "asked for relief under Article 126")]
        link = {"source_fact_id": "F1", "target_fact_id": "F2", "raw_relationship": "OPPOSED_BY"}
        cited = {"cited_case_title": "Rajaratne Vs. Air Lanka Ltd., and Others", "citation_treatment": "RELIED_ON"}
        reference = self.graph(facts, fact_relationships=[{**link, "relationship_type": "CONTRADICTED_BY"}], citations=[cited])
        local = self.graph(facts, fact_relationships=[link], citations=[{**cited, "cited_case_title": "Rajaratne v. Air Lanka"}])
        categories = compare_case.compare(local, reference)["categories"]
        self.assertEqual([categories[k]["matched"] for k in ("fact_relationships", "citations")], [1, 1])
        backwards = {**link, "source_fact_id": "F2", "target_fact_id": "F1"}
        reversed_graph = self.graph(facts, fact_relationships=[backwards])
        self.assertEqual(compare_case.compare(reversed_graph, reference)["categories"]["fact_relationships"]["matched"], 0)


class ScoreSheetTests(TestCase):
    def test_real_sheet_keeps_every_recorded_value(self):
        source = run_all_models.SCORES_PATH.read_bytes()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "scores.csv"
            path.write_bytes(source)
            save_scores(path, "v20", "SLLR-1978-V1-009", [
                {"column": "new-model", "family": "claude", "scores": {"facts": 40, "facts_f1": 0.5}}])
            old = list(csv.DictReader(StringIO(source.decode("utf-8-sig"))))
            new = {(r["version"], r["case_id"], r["score"]): r
                   for r in csv.DictReader(StringIO(path.read_text(encoding="utf-8")))}
            for row in old:
                saved = new[row["version"], row["case_id"], row["score"]]
                self.assertEqual({k: v for k, v in row.items() if v}, {k: saved[k] for k, v in row.items() if v})
            self.assertEqual(new["v20", "SLLR-1978-V1-009", "facts"]["new-model"], "40")
