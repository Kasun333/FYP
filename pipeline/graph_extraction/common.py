"""Case lookup, output paths, and file I/O for the graph pipeline."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from ..common import DATASET_DIR, FYP_DIR

FR_DIR = DATASET_DIR / "fundamental_rights"
MANIFEST_PATH = FR_DIR / "manifest.csv"
OUTPUT_ROOT = FR_DIR / "graph_extraction"
CASE_ID_FORMAT = re.compile(r"SLLR-[A-Za-z0-9-]+")  # Judgments from 2015 on have lowercase letters.


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fingerprint(value: object) -> str:
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def read_json(path: Path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def write_bytes(path: Path, data: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, value: object) -> None:
    write_bytes(path, (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def merged_graph_path(case_dir: Path, case_id: str, source_file: str | None = None) -> Path:
    stem = Path(source_file).stem if source_file else case_id
    if stem.casefold() in {"entity_registry", "id_mapping"}:
        stem = case_id
    return case_dir / "merged" / f"{stem}.json"


def read_manifest() -> list[dict]:
    with MANIFEST_PATH.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


@dataclass(frozen=True)
class Case:
    case_id: str
    title: str
    metadata: dict
    text: str
    source_sha256: str


def load_case(path: Path, rows: list[dict]) -> Case:
    path = (FYP_DIR / path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() != ".txt":
        raise ValueError("Set CASE_PATH to one cleaned judgment .txt file.")
    matches = [
        row for row in rows
        if (FR_DIR / row["clean_text_path"]).resolve() == path
        or (FYP_DIR / row["source_clean_text_path"]).resolve() == path
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected one manifest row for {path}; found {len(matches)}.")
    row = matches[0]
    case_id = row["case_id"]
    if not CASE_ID_FORMAT.fullmatch(case_id):
        raise ValueError(f"Invalid dataset case ID: {case_id}")
    raw_text = path.read_bytes()
    source_sha256 = digest(raw_text)
    expected_hash = row.get("clean_text_sha256")
    if expected_hash and expected_hash != source_sha256:
        # Accept checkout line-ending conversions only when they match the manifest.
        lf_text = raw_text.replace(b"\r\n", b"\n")
        if expected_hash != digest(lf_text):
            crlf_text = lf_text.replace(b"\n", b"\r\n")
            if expected_hash != digest(crlf_text):
                raise ValueError(f"Cleaned text and manifest hash disagree for {path}.")
            # Restore the original bytes so existing v16 evidence offsets remain valid.
            raw_text = crlf_text
            source_sha256 = expected_hash
    text = raw_text.decode("utf-8-sig")
    if not text.strip():
        raise ValueError(f"Empty judgment: {path}")
    header = text.splitlines()[0]
    if header.startswith("# SLLR-") and header.split("|", 1)[0].strip() != f"# {case_id}":
        raise ValueError(f"Judgment header and manifest disagree for {path}.")
    return Case(
        case_id=case_id,
        title=row["case_name"],
        metadata={
            "court": row.get("court_guess") or None,
            "case_number": row.get("sc_number") or None,
            "report_year": int(row["year"]) if row.get("year") else None,
            "judgment_date": None,
            "source_file": path.relative_to(FYP_DIR).as_posix(),
            "source_pdf": row.get("source_pdf_path") or None,
            "source_url": row.get("source_url") or None,
        },
        text=text,
        source_sha256=source_sha256,
    )


@contextmanager
def case_workspace(root: Path, case_id: str, *, version: str):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", version):
        raise ValueError("RUN_VERSION must contain letters, digits, underscores or hyphens.")
    case_dir = root / "runs" / version / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    lock = case_dir / ".running"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ValueError(f"Case is locked: {lock}. Remove it only if the previous run has stopped.") from exc
    try:
        for name in ("chunks", "raw_outputs", "extracted", "merged", "reference", "review", "reports"):
            (case_dir / name).mkdir(parents=True, exist_ok=True)
        yield case_dir
    finally:
        lock.rmdir()
