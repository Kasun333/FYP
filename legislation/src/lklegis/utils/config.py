"""Project paths and configuration loading."""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

import yaml

PROJECT_DIR = Path(__file__).resolve().parents[3]          # .../legislation
CONFIG_DIR = PROJECT_DIR / "config"
DATA_DIR = PROJECT_DIR / "data"
LOG_DIR = PROJECT_DIR / "logs"

RAW_DIR = DATA_DIR / "raw"                                  # immutable original files (by source)
REGISTRY_DIR = DATA_DIR / "registry"
SOURCE_RECORDS = REGISTRY_DIR / "source_records.jsonl"      # every listing record ever discovered
FILES_DIR = REGISTRY_DIR / "files"                          # one JSON per stored original file
STATE_DIR = REGISTRY_DIR / "state"                          # caches (e.g. detected server-action ids)

PROCESSED_DIR = DATA_DIR / "processed"
TEXT_DIR = PROCESSED_DIR / "extracted_text"
STRUCT_DIR = PROCESSED_DIR / "structured_json"
META_DIR = PROCESSED_DIR / "document_metadata"              # one JSON per legal instrument

REL_DIR = DATA_DIR / "relationships"
INDEX_DIR = DATA_DIR / "indexes"
VALID_DIR = DATA_DIR / "validation"


@lru_cache(maxsize=None)
def load_config(name: str) -> dict:
    with open(CONFIG_DIR / f"{name}.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def config_hash(*names: str) -> str:
    """Stable hash of config files, stored with outputs so changed settings trigger reprocessing."""
    blob = json.dumps({n: load_config(n) for n in names}, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:12]


def ensure_dirs() -> None:
    for d in (RAW_DIR, FILES_DIR, STATE_DIR, TEXT_DIR, STRUCT_DIR, META_DIR, REL_DIR, INDEX_DIR,
              VALID_DIR / "extraction_reports", LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)
