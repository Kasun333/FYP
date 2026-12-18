"""Offline regression tests for v17. No case files or model server required."""

import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from . import run_case, v17
from .common import digest, fingerprint, write_json
from .extract import Ollama, read_cached, recover_chunk, save_cached


def fact(number, passage):
    return {
        "fact_id": f"F{number}", "description": f"Event reported in {passage}",
        "predicate": {"raw_predicate": "reported", "predicate_description": "Reported event"},
        "attribution": None, "polarity": "AFFIRMED", "legal_status": "REPORTED",
        "source_type": "NEUTRAL", "export_legal_status": "RECORDED", "fact_type": "EVENT",
        "participants": [], "source": [passage],
    }


class RecoveryTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.old = self.client("v16")
        self.new = self.client("v17")
        self.identity = {"case_id": "TEST", "case_title": "Example", "chunk_id": "chunk_0002"}
        self.quotes = {f"Q{i}": {"evidence_text": f"Event {i}"} for i in range(1, 11)}
        self.blocks = [{"block_id": "B1", "page": 1, "passages": [
            {"id": key, "text": value["evidence_text"]} for key, value in self.quotes.items()
        ]}]
        self.manifest = {"chunks": [{"chunk_id": f"chunk_{i:04d}"} for i in (1, 2)]}
        self.config = {"model_digest": "original", "extraction_revision": 16}
        self.run = {**self.config, "extraction_revision": 17, "fact_recovery_sha256": v17.POLICY}
        self.requests = []

    def client(self, version):
        client = Ollama.__new__(Ollama)
        client.settings = run_case.ollama_settings(version)
        client.case_dir = self.root / version / "TEST"
        client.requests_sent = client.failed_attempts = 0
        client.connection = Mock()
        for sub in ("chunks", "raw_outputs/qwen", "reports/coverage", "extracted"):
            (client.case_dir / sub).mkdir(parents=True)
        return client

    def response(self, request, timeout):
        body = json.loads(request.data)
        payload = json.loads(body["messages"][-1]["content"])
        task = payload["task"]
        ids = [p["id"] for b in payload["blocks"] for p in b["passages"]]
        self.requests.append((task, ids))
        if task == "entities":
            result = {"entities": []}
        elif task == "facts":
            result = {"facts": [fact(i, q) for i, q in enumerate(ids, 1)]}
        else:
            self.assertEqual([f["fact_id"] for f in payload["facts"]], [f"F{i}" for i in range(1, 11)])
            result = {"fact_relationships": [], "citations": []}
        return BytesIO(json.dumps({"model": self.new.settings.model, "done": True, "done_reason": "stop",
                                   "message": {"content": json.dumps(result)}}).encode())

    def previous_run(self):
        old = self.old.case_dir
        write_json(old / "reports/pipeline_report.json", {
            "failed_stage": "extract", "status": "failed", "error": "chunk_0002_facts exceeded the output budget.",
        })
        write_json(old / "reports/extraction_run.json", self.config)
        write_json(old / "chunks/manifest.json", self.manifest)
        raw = "raw_outputs/qwen/prior.json"
        (old / raw).write_bytes(b"{}")
        result = {"chunk_id": "chunk_0001", "case_id": "TEST"}
        write_json(old / "reports/coverage/chunk_0001.json", {"chunk_id": result["chunk_id"]})
        save_cached(old / "extracted/chunk_0001.json", fingerprint([self.config, self.manifest["chunks"][0]]),
                    {"result": result, "raw_responses": [{"raw_file": raw, "raw_sha256": digest(b"{}")}]})

    def recover(self, resume):
        checksum = fingerprint([self.run, self.manifest["chunks"][1]])
        return v17.recover(self.new, self.identity, self.blocks, self.quotes, checksum,
                           {"corrections": []}, resume)

    def test_checkpoint_import_and_interrupted_window(self):
        self.previous_run()

        def interrupt(request, timeout):
            if len(self.requests) == 1:
                raise KeyboardInterrupt
            return self.response(request, timeout)

        self.old.connection.open.side_effect = interrupt
        with self.assertRaises(KeyboardInterrupt):
            recover_chunk(self.old, self.identity, self.blocks, self.quotes,
                          fingerprint([self.config, self.manifest["chunks"][1]]))
        before = {p: p.read_bytes() for p in self.old.case_dir.rglob("*") if p.is_file()}
        resume = v17.resume_v16(self.new, self.manifest, self.run)
        self.assertEqual(resume["imported_chunks"], ["chunk_0001"])
        self.requests.clear()
        self.new.connection.open.side_effect = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.recover(resume)
        self.assertEqual(self.requests, [("facts", list(self.quotes)[:8])])
        self.new.connection.open.side_effect = self.response
        graph = self.recover(resume)["result"]
        self.assertEqual(self.requests[1:], [("facts", ["Q9", "Q10"]), ("links", list(self.quotes))])
        self.assertEqual([row["source"][0] for row in graph["facts"]], list(self.quotes.values()))
        self.assertEqual(before, {p: p.read_bytes() for p in self.old.case_dir.rglob("*") if p.is_file()})
        key = fingerprint([self.run, self.manifest["chunks"][0]])
        self.assertEqual(read_cached(self.new, self.new.case_dir / "extracted/chunk_0001.json", key)["case_id"], "TEST")

    def test_refuse_incompatible_or_corrupt_cache(self):
        self.previous_run()
        with self.assertRaisesRegex(ValueError, "Incompatible"):
            v17.resume_v16(self.new, self.manifest, {**self.run, "model_digest": "changed"})
        (self.old.case_dir / "raw_outputs/qwen/prior.json").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "modified"):
            v17.resume_v16(self.new, self.manifest, self.run)
        self.assertFalse((self.new.case_dir / "extracted/chunk_0001.json").exists())

    def test_repetitions_and_length_switch_to_smaller_groups(self):
        def replies(request, timeout):
            response = self.response(request, timeout)
            if self.requests[-1] == ("facts", list(self.quotes)):
                data = json.load(response)
                data["message"]["content"] = json.dumps({"facts": [fact(i, "Q1") for i in range(1, 5)]})
                return BytesIO(json.dumps(data).encode())
            if self.requests[-1] == ("facts", list(self.quotes)[:8]):
                return BytesIO(b'{"done":true,"done_reason":"length","prompt_eval_count":100}')
            return response

        self.new.connection.open.side_effect = replies
        result = self.recover({"split_facts": None})
        self.assertEqual(self.new.failed_attempts, 2)
        self.assertEqual([len(ids) for task, ids in self.requests if task == "facts"], [10, 8, 4, 4, 2])
        self.assertEqual(len(result["result"]["facts"]), 10)
        self.assertEqual(len(result["raw_responses"]), 5)

    def test_single_passage_failure_is_bounded_and_never_reaches_links(self):
        def truncated(request, timeout):
            self.response(request, timeout)
            return BytesIO(b'{"done":true,"done_reason":"length","model":"qwen3.5:9b-q4_K_M"}')

        self.blocks[0]["passages"] = self.blocks[0]["passages"][:1]
        self.new.connection.open.side_effect = lambda request, timeout: (
            self.response(request, timeout) if not self.requests else truncated(request, timeout)
        )
        with self.assertRaisesRegex(RuntimeError, "one passage"):
            self.recover({"split_facts": None})
        self.assertEqual([task for task, ids in self.requests], ["entities", "facts", "facts"])
        self.assertFalse((self.new.case_dir / "extracted/chunk_0002.json").exists())
