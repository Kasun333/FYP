"""Verified Neon connections for relevance and retrieval, plus explicit local access."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import certifi
import psycopg

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parents[1] / "legislation/.local/postgresql.json"
ENV_FILE = HERE.parents[1] / ".env"


def connect_local():
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    return psycopg.connect(**{**config, "dbname": "fr_research", "connect_timeout": 10},
                           autocommit=True)


def neon_url():
    url = os.environ.get("FR_RELEVANCE_DATABASE_URL", "").strip()
    if not url and ENV_FILE.is_file():
        # The workspace uses a quoted URL on a line alongside a separate Groq key.
        # Read only the URL. Never evaluate the .env file or log its contents.
        lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
        urls = [m[0] for line in lines if not line.lstrip().startswith("#")
                for m in re.finditer(r"""postgres(?:ql)?://[^\s'"`]+""", line)]
        if len(urls) == 1:
            url = urls[0]
    try:
        parsed = urlsplit(url)
        if (parsed.scheme in ("postgres", "postgresql") and parsed.hostname
                and parsed.hostname.endswith(".neon.tech") and parsed.path.strip("/")):
            return url
    except ValueError:
        pass
    raise RuntimeError("Set FR_RELEVANCE_DATABASE_URL or provide one Neon PostgreSQL URL in .env")


def connect():
    """Never silently resume labeling against the pre-migration local copy."""
    try:
        return psycopg.connect(neon_url(), sslmode="verify-full", sslrootcert=certifi.where(),
                               connect_timeout=20, autocommit=True, prepare_threshold=None)
    except psycopg.Error:
        raise RuntimeError("Could not connect to Neon. Check the connection string and network.") from None


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         allow_nan=False, separators=(",", ":"))
    return sha256(encoded.encode()).hexdigest()
