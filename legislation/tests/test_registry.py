"""Storage guarantees: originals are immutable, identical bytes are stored once, records are idempotent."""
from __future__ import annotations

import os
import stat

import pytest

import lklegis.registry as reg
from lklegis.models import Provenance, SourceRecord


@pytest.fixture()
def tmp_registry(tmp_path, monkeypatch):
    monkeypatch.setattr(reg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(reg, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(reg, "FILES_DIR", tmp_path / "registry" / "files")
    monkeypatch.setattr(reg, "SOURCE_RECORDS", tmp_path / "registry" / "source_records.jsonl")
    (tmp_path / "registry" / "files").mkdir(parents=True)
    yield tmp_path
    for root, _, files in os.walk(tmp_path):                 # allow pytest to clean read-only files
        for f in files:
            os.chmod(os.path.join(root, f), stat.S_IWRITE | stat.S_IREAD)


def _prov(url: str, key: str = "k1") -> Provenance:
    return Provenance(source_name="test", institution="Test", authority="PRIMARY", source_record_key=key,
                      document_url=url, retrieved_at="2026-01-01T00:00:00+00:00", http_status=200)


def test_same_bytes_stored_once_with_two_provenances(tmp_registry):
    data = b"%PDF-1.4 test document"
    f1, new1 = reg.store_original(data, source_name="test", original_filename="a.pdf", provenance=_prov("http://a/1", "k1"))
    f2, new2 = reg.store_original(data, source_name="test", original_filename="b.pdf", provenance=_prov("http://b/2", "k2"))
    assert new1 and not new2 and f1.file_id == f2.file_id
    assert len(reg.load_file(f1.file_id).provenance) == 2
    assert len(list((tmp_registry / "raw" / "test").iterdir())) == 1


def test_original_is_read_only_and_tamper_detected(tmp_registry):
    f, _ = reg.store_original(b"%PDF-1.4 original", source_name="test", original_filename="a.pdf", provenance=_prov("http://a/1"))
    path = tmp_registry / f.stored_path
    assert not os.access(path, os.W_OK)
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    path.write_bytes(b"%PDF-1.4 altered")
    with pytest.raises(reg.ImmutableFileError):
        reg.store_original(b"%PDF-1.4 original", source_name="test", original_filename="a.pdf", provenance=_prov("http://a/2"))


def test_different_bytes_never_overwrite(tmp_registry):
    f1, _ = reg.store_original(b"%PDF-1.4 version one", source_name="test", original_filename="same.pdf", provenance=_prov("u1"))
    f2, _ = reg.store_original(b"%PDF-1.4 version two", source_name="test", original_filename="same.pdf", provenance=_prov("u2"))
    assert f1.file_id != f2.file_id and f1.stored_path != f2.stored_path


def test_source_records_are_idempotent(tmp_registry):
    rec = SourceRecord(record_key="s:1", source_name="test", discovered_at="2026-01-01T00:00:00+00:00", raw={"a": 1})
    assert reg.upsert_source_records([rec]) == 1
    rec2 = rec.model_copy(update={"discovered_at": "2026-02-02T00:00:00+00:00"})
    assert reg.upsert_source_records([rec2]) == 0                 # unchanged content -> nothing appended
    rec3 = rec.model_copy(update={"raw": {"a": 2}})
    assert reg.upsert_source_records([rec3]) == 1                 # changed at source -> new history row
