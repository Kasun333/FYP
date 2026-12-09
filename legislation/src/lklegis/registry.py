"""Dataset registry: source records, immutable original files, and instrument metadata.

Design rules
  * Original files are content-addressed (file_id = hash of bytes). The same bytes found at two URLs
    become ONE file with TWO provenance entries; different bytes are always kept as separate files.
  * A stored original is written once, made read-only, and never overwritten or moved.
  * All writes are upserts keyed on stable ids, so running the pipeline twice creates no duplicates.
"""
from __future__ import annotations

import logging
import os
import stat
from pathlib import Path
from typing import Iterator, Optional

from .ids import file_id_from_sha, fs_name
from .models import Instrument, Provenance, SourceFile, SourceRecord
from .utils.config import DATA_DIR, FILES_DIR, META_DIR, RAW_DIR, SOURCE_RECORDS
from .utils.io import append_jsonl, read_json, read_jsonl, safe_filename, sha256_bytes, sha256_file, utc_now, write_json

log = logging.getLogger(__name__)


class ImmutableFileError(RuntimeError):
    pass


# ----------------------------------------------------------------------------- source records
def load_source_records() -> dict[str, SourceRecord]:
    """Latest version of every record (the JSONL file is append-only history)."""
    out: dict[str, SourceRecord] = {}
    for row in read_jsonl(SOURCE_RECORDS):
        out[row["record_key"]] = SourceRecord(**row)
    return out


def upsert_source_records(records: list[SourceRecord]) -> int:
    """Append only records that are new or whose content changed. Returns number appended."""
    existing = load_source_records()
    new_rows = []
    for rec in records:
        old = existing.get(rec.record_key)
        if old is not None:
            a = old.model_dump(exclude={"discovered_at"})
            b = rec.model_dump(exclude={"discovered_at"})
            if a == b:
                continue
        new_rows.append(rec.model_dump(mode="json"))
    append_jsonl(SOURCE_RECORDS, new_rows)
    return len(new_rows)


# ----------------------------------------------------------------------------- original files
def file_record_path(file_id: str) -> Path:
    return FILES_DIR / f"{file_id}.json"


def load_file(file_id: str) -> Optional[SourceFile]:
    data = read_json(file_record_path(file_id))
    return SourceFile(**data) if data else None


def iter_files() -> Iterator[SourceFile]:
    for p in sorted(FILES_DIR.glob("F-*.json")):
        yield SourceFile(**read_json(p))


def save_file(rec: SourceFile) -> None:
    write_json(file_record_path(rec.file_id), rec.model_dump(mode="json"))


def find_file_by_url(url: str) -> Optional[SourceFile]:
    for f in iter_files():
        if any(p.document_url == url for p in f.provenance):
            return f
    return None


def store_original(data: bytes, *, source_name: str, original_filename: str, provenance: Provenance,
                   representation: str = "ORIGINAL", language: str = "ENGLISH") -> tuple[SourceFile, bool]:
    """Store bytes immutably. Returns (file record, created_new)."""
    sha = sha256_bytes(data)
    fid = file_id_from_sha(sha)
    existing = load_file(fid)
    if existing is not None:
        # Same bytes already stored: verify integrity, then just add the new provenance entry.
        stored = DATA_DIR / existing.stored_path
        if not stored.exists() or sha256_file(stored) != sha:
            raise ImmutableFileError(f"stored original {stored} is missing or altered")
        if not any(p.document_url == provenance.document_url and p.source_record_key == provenance.source_record_key
                   for p in existing.provenance):
            existing.provenance.append(provenance)
            save_file(existing)
        return existing, False

    dest_dir = RAW_DIR / source_name
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{fid}__{safe_filename(original_filename)}"
    if dest.exists():
        if sha256_file(dest) != sha:
            raise ImmutableFileError(f"refusing to overwrite different content at {dest}")
    else:
        tmp = dest.with_name(dest.name + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, dest)
        os.chmod(dest, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)     # read-only: originals are immutable

    rec = SourceFile(
        file_id=fid, sha256=sha, size_bytes=len(data), original_filename=original_filename,
        stored_path=dest.relative_to(DATA_DIR).as_posix(), representation=representation,
        language=language, first_stored_at=utc_now(), provenance=[provenance],
    )
    save_file(rec)
    return rec, True


def raw_path(f: SourceFile) -> Path:
    return DATA_DIR / f.stored_path


# ----------------------------------------------------------------------------- instruments
def instrument_path(legislation_id: str) -> Path:
    return META_DIR / f"{fs_name(legislation_id)}.json"


def load_instrument(legislation_id: str) -> Optional[Instrument]:
    data = read_json(instrument_path(legislation_id))
    return Instrument(**data) if data else None


def iter_instruments() -> Iterator[Instrument]:
    for p in sorted(META_DIR.glob("*.json")):
        yield Instrument(**read_json(p))


def save_instrument(inst: Instrument) -> None:
    inst.updated_at = utc_now()
    write_json(instrument_path(inst.legislation_id), inst.model_dump(mode="json"))
