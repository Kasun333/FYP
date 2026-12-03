"""Shared paths and helpers for the Legal Lense dataset pipeline."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

FYP_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = FYP_DIR / "LankaLawCases"          # downloaded PDFs + cases.csv (read-only input)
DATASET_DIR = FYP_DIR / "dataset"            # everything the pipeline produces

MANIFEST_CSV = DATASET_DIR / "manifest.csv"
PAGES_JSONL = DATASET_DIR / "pages.jsonl"
EXTRACTION_REPORT_CSV = DATASET_DIR / "extraction_report.csv"
TEXT_DIR = DATASET_DIR / "text"


def normalise_for_compare(text: str) -> str:
    """Lowercase letters/digits only - used for duplicate detection, never stored as data."""
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def detect_court(text: str) -> str:
    """Best-effort court label from the SLLR header block (refined later in Step 4).

    Looks for a stand-alone header line such as 'COURT OF APPEAL.' or 'SUPREME COURT'.
    Matching whole lines (not substrings) avoids hits on judgment prose like
    '...the Court of Appeal held...'.
    """
    lines = text.splitlines()
    for raw in lines:
        # Letters only, spaces removed: copes with 'S U P R E M E COURT' and 'SuPREME COuRT'.
        compact = re.sub(r"[^A-Z]", "", raw.upper())
        if not compact or len(compact) > 50:
            continue
        if re.fullmatch(r"(INTHE)?COURTO?[FPR]APPEAL(OF\w*)?", compact):     # OCR: 'COURT OP APPEAL'
            return "Court of Appeal"
        if re.fullmatch(r"(INTHE)?SUPREMECOURT(OF\w*)?", compact):
            return "Supreme Court"
        if re.fullmatch(r"(INTHE)?(PROVINCIAL)?HIGHCOURT(OF\w*|AT\w*)?", compact):
            return "High Court"
        if re.fullmatch(r"(INTHE)?COURTOFCRIMINALAPPEAL", compact):
            return "Court of Criminal Appeal"
        if compact == "PRIVYCOUNCIL":
            return "Privy Council"

    # Fallback: the first case-number line in the header ('C.A. 29/71.', 'S.C. APPEAL NO. 32/2003').
    # The deciding court's number is listed before lower-court numbers.
    for raw in lines[:60]:
        line = raw.strip().upper()
        if re.match(r"^S\s?\.?\s?C\s?\.?[\s(]*(\(?(SPL|SPECIAL|APPEAL|APPLICATION|APP|L\.?\s?A|F\.?R|REF|NO)\b|\d)", line):
            return "Supreme Court"
        if re.match(r"^C\s?\.?\s?A\s?\.?[\s(]*(\(?(L\.?\s?A|APPEAL|APPLICATION|APP|PHC|REV|WRIT|NO|\(?F\)?)\b|\d)", line):
            return "Court of Appeal"
    return "unknown"
