"""Give each cited case a stable ID, built by fixed rules from its law report reference.

  Sri Lankan reports in our catalogue   (1978-79-80) 1 Sri L.R. 128  ->  SLLR-1978-V1-014
  Our own cases by court case number    S.C. 57/80                   ->  SLLR-1978-V1-014
  Other reports                         A.I.R. 1952 (SC) 235         ->  AIR-1952-SC-235
  European Human Rights Reports         (1979) 2 E.H.R.R. 245        ->  EHRR-1979-2-245

Citations that were checked by hand are in knowledge_graph/graph_extraction/confirmed_citations.csv and are used first.
A row with the source ANY applies to every judgment, for a case that is cited from several law reports.
The model only copies the reference. A case with no usable reference keeps a null ID and is listed for review.
Run this file to write knowledge_graph/graph_extraction/citation_review.csv for the saved full-case graphs.
"""

import csv
import re
import sys
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
from io import StringIO
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from databases.fr_extracted.resolve_citations import citation_keys, name_score

from .common import FYP_DIR, OUTPUT_ROOT, read_json, read_manifest, write_bytes
from .schema import EXPORT_TREATMENTS

RESOLUTION_DIR = FYP_DIR / "dataset" / "fundamental_rights" / "citation_resolution"
REVIEW_PATH = FYP_DIR / "knowledge_graph" / "graph_extraction" / "citation_review.csv"
CONFIRMED_PATH = FYP_DIR / "knowledge_graph" / "graph_extraction" / "confirmed_citations.csv"
SAME_NAME = 0.85
# A small model sometimes writes record IDs ("E6" or "F9, F10") or a treatment label in the reference field.
NOT_A_REFERENCE = re.compile(rf"(?:(?:[EFQ]\d+|{'|'.join(EXPORT_TREATMENTS)})\W*)+")
TEXT_DIR = FYP_DIR / "dataset" / "fundamental_rights" / "text_clean"
# "57/80", "12 of 1979", "63 and 68 of 1980" and "351-361/2018", but not a date such as 15/08/2012.
DOCKET = re.compile(r"(?<![\d/.])((?:\d{1,4}\s*(?:,|&|and|-|–)\s*)*\d{1,4})\s*(?:/|\bof\b)\s*(\d{4}|\d{2})(?![\d/])", re.IGNORECASE)
OTHER_COURT_CASE = re.compile(r"\bAppeal\b|\bL\.?\s?A\b|\bC\.?\s?A\b|\bCHC\b|\bW\.?\s?P\b", re.IGNORECASE)
COMMON_WORDS = set("""attorney general others another officer charge police inspector commissioner commission director
minister ministry secretary chairman board corporation limited company state republic lanka supreme court case application
versus applications minutes judgment""".split())

# Longer names come first, so "Andhra Pradesh" is not read as "Andhra".
COURTS = {
    "SC": r"S\.?\s?C\.?|Supreme\s?Court", "PC": r"P\.?\s?C\.?|Privy\s?Council", "FC": r"F\.?\s?C\.?|Federal\s?Court",
    "AP": r"A\.?\s?P\.?|Andhra\s?Pradesh|Andh\.?\s?Pra?\.?|Andhra", "MP": r"M\.?\s?P\.?|Madhya\s?Pradesh",
    "HP": r"H\.?\s?P\.?|Himachal\s?Pradesh",
    "ALLAHABAD": r"Allahabad|All\.?", "BOMBAY": r"Bombay|Bom\.?", "CALCUTTA": r"Calcutta|Cal\.?",
    "DELHI": r"Delhi|Del\.?", "GUJARAT": r"Gujarat|Guj\.?", "KARNATAKA": r"Karnataka|Kant\.?|Kar\.?",
    "KERALA": r"Kerala|Ker\.?", "LAHORE": r"Lahore|Lah\.?", "PEPSU": r"Pepsu|Pep\.?", "MADRAS": r"Madras|Mad\.?", "MYSORE": r"Mysore|Mys\.?",
    "NAGPUR": r"Nagpur|Nag\.?", "ORISSA": r"Orissa|Ori\.?", "PATNA": r"Patna|Pat\.?",
    "PUNJAB": r"Punjab|Punj\.?", "RAJASTHAN": r"Rajasthan|Raj\.?",
}
COURT = "(?P<court>" + "|".join(COURTS.values()) + ")"
YEAR = r"[\[(]?(?P<year>1[89]\d\d|20\d\d)[\])]?"
VOLUME = r"[\[(]?(?P<volume>\d{1,3})[\])]?"
PAGE = r"[\s,.:]*(?:(?:at|pp?|page)\b[\s.]*)?(?P<page>\d{1,4})(?!\w)"
AIR = r"\bA[.\s]*[I1l\\|/][.\s]*R\b\.?"  # Scans print AIR as A\R or A1R.
LED = r"L(?:aw(?:yers)?)?\.?\s?Ed?\b\.?"
VOL = r"(?:Vol\b[.:\s]*)?"
# One volume can cover two years, as in (1979-80) 2 E.H.R.R. 214. Commission decisions (C.D.) have their own pages.
EHRR = rf"[\[(]?(?P<year>19\d\d|20\d\d)(?:\s*-\s*\d\d)?[\])]?[\s,]*{VOLUME}\s*E\.?\s?H\.?\s?R\.?\s?R\b\.?"


def dated(name: str) -> str:
    """A series that is found by year, with an optional volume."""
    return rf"{YEAR}[\s,]*(?:{VOL}{VOLUME}\s*)?{name}{PAGE}"


# When a case has two references, the first rule that matches gives the ID.
REPORTS = [(series, re.compile(pattern, re.IGNORECASE)) for series, pattern in (
    ("AIR", rf"{AIR}[\s,]*(?:\(\d{{1,3}}\)[\s,]*)?{YEAR}[\s,]*\(?{COURT}\)?{PAGE}"),
    ("AIR", rf"{YEAR}[\s,]*{AIR}[\s,]*(?:Vol\b[.:\s]*\d+[\s,]*)?\(?{COURT}\)?{PAGE}"),
    ("NLR", rf"\b{VOLUME}\s*N\.?\s?L\.?\s?R\b\.?{PAGE}"),
    ("CLR", rf"\b{VOLUME}\s*C\.?\s?L\.?\s?R\b\.?{PAGE}"),
    ("US", rf"\b{VOLUME}\s*U\.?\s?S\b\.?{PAGE}(?!\s*{LED})"),
    ("LED2D", rf"\b{VOLUME}\s*{LED}\s*2n?d\b\.?{PAGE}"),
    ("LED", rf"\b{VOLUME}\s*(?:U\.?\s?S\b\.?\s*)?{LED}{PAGE}"),
    ("EHRRCD", rf"{EHRR}[\s,]*C\.?\s?D\b\.?{PAGE}"),
    ("EHRR", rf"{EHRR}{PAGE}"),
    ("ALLER", dated(r"(?:All\s?E\.?\s?R|A\.?\s?E\.?\s?R)\b\.?")),
    ("WLR", dated(r"W\.?\s?L\.?\s?R\b\.?")),
    ("AC", dated(r"A\.?\s?C\b\.?")),
    ("QB", dated(r"Q\.?\s?B\b\.?")),
    ("KB", dated(r"K\.?\s?B\b\.?")),
    ("SCC", dated(r"S\.?\s?C\.?\s?C\b\.?")),
    ("SCR", dated(r"S\.?\s?C\.?\s?R\b\.?")),
)]
NEEDS_VOLUME = {"ALLER", "SCC"}


def report_id(text: str) -> str | None:
    """Read the first known law report reference, such as AIR-1952-SC-235."""
    text = unicodedata.normalize("NFKC", text or "")
    for series, pattern in REPORTS:
        match = pattern.search(text)
        if not match:
            continue
        found = match.groupdict()
        if series in NEEDS_VOLUME and not found["volume"]:
            continue
        court = next((name for name, spelling in COURTS.items()
                      if found.get("court") and re.fullmatch(spelling, found["court"], re.IGNORECASE)), None)
        numbers = [int(found[key]) if found.get(key) else None for key in ("year", "volume", "page")]
        return "-".join(str(part) for part in (series, numbers[0], court, numbers[1], numbers[2]) if part is not None)
    return None


def has_reference(text: str) -> bool:
    """True when the text has numbers that look like a report reference, not only a year."""
    return bool(re.search(r"\d", re.sub(r"\(?\b(?:1[89]|20)\d\d\b\)?", "", text)))


def case_name(title: str) -> str:
    """Drop the reference that follows the names of the parties."""
    return re.split(r"[\[(]?\b(?:1[89]|20)\d\d\b|\bA\.?\s?I\.?\s?R\b|\bVol\b|\s\d", title)[0].strip(" ,.([")


def docket_keys(text: str) -> set[tuple[int, int]]:
    """Read court case numbers as (number, year) pairs."""
    keys = set()
    for numbers, year in DOCKET.findall(text):
        year = int(year) if len(year) == 4 else int(year) + (1900 if int(year) >= 78 else 2000)
        for part in re.split(r",|&|and", numbers, flags=re.IGNORECASE):
            ends = [int(number) for number in re.findall(r"\d+", part)]
            if ends and 1978 <= year <= 2099 and 0 <= ends[-1] - ends[0] <= 20:
                keys |= {(number, year) for number in range(ends[0], ends[-1] + 1)}
    return keys


@lru_cache(maxsize=1)
def dockets() -> dict[tuple[int, int], set[str]]:
    """Map court case numbers to the judgments in our dataset."""
    owners = defaultdict(set)
    for row in read_manifest():
        # Newer files are named after the case number, such as sc_fr_79_2016.
        name = re.sub(r".*?fr_(\d+)_(\d{4}|\d{2})(?!\d).*", r"\1/\2", row["case_name"], flags=re.IGNORECASE)
        for key in docket_keys(row["sc_number"]) or docket_keys(name):
            owners[key].add(row["case_id"])
    return owners


@lru_cache(maxsize=1000)
def opening_words(case_id: str) -> frozenset[str]:
    """Read the words at the start of a judgment, where the parties are named."""
    path = TEXT_DIR / f"{case_id}.txt"
    text = path.read_text(encoding="utf-8")[:4000] if path.is_file() else ""
    return frozenset(re.findall(r"[a-z]{4,}", text.casefold()))


def names_party(case_id: str, name: str) -> bool:
    """True when the first cited party is named at the start of the judgment."""
    first, *rest = re.split(r"\bv(?:s|ersus)?\b\.?", name, maxsplit=1, flags=re.IGNORECASE)
    words = [word for word in re.findall(r"[a-z]{4,}", first.casefold()) if word not in COMMON_WORDS]
    found = [any(SequenceMatcher(None, word, other).ratio() >= SAME_NAME for other in opening_words(case_id))
             for word in words]
    return bool(found) and (any(found) if rest else all(found))


def docket_id(title: str, name: str, source: str = "") -> tuple[str | None, str]:
    """Find one of our own judgments by its court case number and party name."""
    number = re.split(r"\bminutes?\b|\bmins?\b|\bS\.?\s?C\.?\s?M\b|\bdecided\b", title[len(name):], flags=re.IGNORECASE)[0]
    if not re.search(r"\bS\.?\s?C\b|\bSCFR\b|\bF\.?\s?/?R\b", title, re.IGNORECASE) or OTHER_COURT_CASE.search(title[len(name):]):
        return None, ""
    matches = set().union(*(dockets().get(key, set()) for key in docket_keys(number))) - {source}
    named = {case_id for case_id in matches if names_party(case_id, name)}
    if len(named) == 1:
        return named.pop(), ""
    return None, f"court case number matches {', '.join(sorted(matches))}, but the name does not" if matches else ""


def read_rows(name: str) -> list[dict]:
    with (RESOLUTION_DIR / name).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


@lru_cache(maxsize=1)
def catalogue() -> tuple[dict, dict]:
    """Load the project's own report pages and its reviewed citations for each judgment."""
    owners, reviewed = defaultdict(set), defaultdict(list)
    for row in read_rows("case_identifiers.csv"):
        owners[row["identifier_key"]].add((row["case_id"], row["case_name"]))
    for row in read_rows("case_citations.csv"):
        reviewed[row["source_case_id"]].append(row)
    return owners, reviewed


def only(values) -> str | None:
    values = {value for value in values if value}
    return values.pop() if len(values) == 1 else None


@lru_cache(maxsize=1)
def confirmed() -> list[dict]:
    """Load the citations that were checked on the internet or in our own dataset."""
    if not CONFIRMED_PATH.is_file():
        return []
    with CONFIRMED_PATH.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def docket_numbers(text: str) -> set[str]:
    """Return the application numbers without the year, which is often misprinted, and any "(No. 2)" after the names."""
    numbers = {number.lstrip("0") for number in re.findall(r"\b(\d{1,4})\s*(?:/|of)\s*(?:19|20)?\d{2}\b", text)}
    return numbers | {f"No. {number}" for number in re.findall(r"\(No\.?\s*(\d)\)", text)}


def same_docket(title: str, reference: str) -> bool:
    """Keep two cases with the same name apart when both have an application number."""
    cited, checked = docket_numbers(title), docket_numbers(reference)
    return not cited or not checked or bool(cited & checked)


def identify(source_case_id: str, title: str) -> tuple[str | None, str]:
    """Return the ID of a cited case, or None and the reason it needs a person to check it."""
    owners, reviewed = catalogue()
    title = re.sub(r"\bSri\.\s?L", "Sri L", title)
    keys = set(citation_keys(re.sub(r"\bpage\b", "p", title, flags=re.IGNORECASE)))
    name = case_name(title)
    rows = [row for row in confirmed()
            if row["source_case_id"] in (source_case_id, "ANY") and name_score(row["case_name"], name) >= SAME_NAME
            and same_docket(title, row.get("confirmed_reference", ""))]
    # A row with exactly this name wins, so "Leo Fernando" and "Fernando" can both be confirmed for one judgment.
    exact = [row for row in rows if row["case_name"].casefold() == name.casefold()]
    checked = only(row["cited_case_id"] for row in exact or rows)
    if checked:
        return checked, ""
    same_name = [row for row in reviewed[source_case_id] if name_score(row["case_name"], name) >= SAME_NAME]
    found, reason = None, "no law report reference"
    if keys or not has_reference(title):
        # Links that were already matched or reviewed also correct misprinted pages.
        found = only(row["cited_case_id"] for row in same_name)
    if not found and keys:
        matches = {owner for key in keys for owner in owners.get(key, ())}
        found = only(case_id for case_id, owner in matches if name_score(owner, name) >= SAME_NAME)
        reason = "the Sri LR page belongs to a case with another name" if matches else "Sri LR page not in the catalogue"
    elif not found:
        found = report_id(title)
        if not found and has_reference(title):
            found, reason = docket_id(title, name, source_case_id)
            reason = reason or "reference format not recognised"
        elif not found:
            found = only(report_id(row["citation"]) for row in same_name)
    if found == source_case_id:
        return None, "the reference points to this judgment itself"
    return found, "" if found else reason


def add_ids(case_id: str, citations: list[dict]) -> tuple[list[dict], list[str]]:
    """Fill cited_case_id and list the citations that need a manual check."""
    rows, checks = [], []
    for row in citations:
        found, reason = identify(case_id, row["cited_case_title"])
        rows.append({"cited_case_id": found, **row})
        if reason:
            checks.append(f"{row['cited_case_title']}: {reason}")
    return rows, checks


def full_title(row: dict) -> str:
    """Join the names and the reference, which the chunk pipeline keeps in two fields."""
    title, reference = row["cited_case_title"].strip(" ,"), (row["citation_reference"] or "").strip()
    if not reference or NOT_A_REFERENCE.fullmatch(reference) or reference.casefold() in title.casefold():
        return title
    return f"{title} {reference}"


def split_page(title: str) -> bool:
    """True when the scan seems to split the page number, as in "NLR 45 7" or "US 10-6". A wrong page gives a wrong ID."""
    for _, pattern in REPORTS:
        match = pattern.search(title)
        if match and match.groupdict().get("page"):
            rest = re.match(r"\s\d|-(\d+)", title[match.end("page"):])
            return bool(rest) and (rest[1] is None or len(rest[1]) < len(match["page"]))
    return False


def same_case(title: str, other: str) -> bool:
    return name_score(case_name(title), case_name(other)) >= SAME_NAME and same_docket(title, other)


def add_ids_to_chunks(case_id: str, text: str, citations: list[dict]) -> tuple[list[dict], list[str]]:
    """Give the merged chunk citations their IDs and list each cited case once.

    Chunks are read separately, so one case can come back with its reference from one chunk and only its name
    from another. An ID is withheld when the reference has a number that is not printed in the judgment.
    Rows with "printed" set were read from the judgment by citation_finder.py. Their spelling is kept."""
    numbers = set(re.findall(r"\d+", text))
    rows, reasons = [], []
    for row in citations:
        printed = row.get("printed", False)
        title = full_title(row)
        found, reason = identify(case_id, title)
        invented = [] if printed else [n for n in re.findall(r"\d+", title[len(case_name(title)):]) if n not in numbers]
        if found and invented:
            found, reason = None, f"{', '.join(invented)} is not printed in the judgment, so {found} was not used"
        elif found and found == report_id(title) and (split_page(title) or re.search(r"-0(?:-|$)", found)):
            found, reason = None, f"the scan may have broken a number, so {found} was not used"
        reference = row["citation_reference"] if title != row["cited_case_title"].strip(" ,") else None
        rows.append({**{key: value for key, value in row.items() if key != "printed"}, "cited_case_title": title,
                     "citation_reference": reference, "cited_case_id": found, "source": list(row["source"])})
        reasons.append((reason, bool(invented)))

    groups: list[dict] = []
    # Rows with an ID come first, then full references, so that a mention by name only can join its case.
    order = sorted(range(len(rows)), key=lambda i: (not rows[i]["cited_case_id"], reasons[i][1], not has_reference(rows[i]["cited_case_title"])))
    checks: dict[int, str] = {}
    for index in order:
        row, title = rows[index], rows[index]["cited_case_title"]
        if row["cited_case_id"]:
            matches = [g for g in groups if g["row"]["cited_case_id"] == row["cited_case_id"]]
        else:
            matches = [g for g in groups if same_case(title, g["row"]["cited_case_title"])]
        if len(matches) != 1:
            groups.append({"row": row, "first": index})
            if reasons[index][0]:
                checks[index] = f"{title}: {reasons[index][0]}"
            continue
        group = matches[0]
        kept, other = group["row"], row
        old, new = kept["citation_treatment"], row["citation_treatment"]
        if old == "REFERRED_TO" != new:
            kept, other = row, kept  # The quote must show the treatment that is kept.
        elif old == new == "REFERRED_TO" and citations[index].get("printed"):
            kept, other = row, kept  # A model quote often stops at "v.", so show the whole printed line.
        elif "REFERRED_TO" != new != old:
            checks[index] = f"{title}: treated as both {old} and {new}"
        named = group["row"]
        if citations[index].get("printed") or (has_reference(title) and not has_reference(named["cited_case_title"])):
            named = row
        group["first"] = min(group["first"], index)
        group["row"] = {
            **kept, "cited_case_id": group["row"]["cited_case_id"],
            "cited_case_title": named["cited_case_title"], "citation_reference": named["citation_reference"],
            "source": kept["source"] + [quote for quote in other["source"] if quote not in kept["source"]],
        }
    groups.sort(key=lambda group: group["first"])
    return [group["row"] for group in groups], [checks[index] for index in sorted(checks)]


def find_reviews(citations: list[tuple[str, str]]) -> list[dict]:
    """Compare every (judgment, cited title) pair and list missing or conflicting IDs."""
    reviews, by_id = [], defaultdict(list)
    for source, title in dict.fromkeys(citations):
        found, reason = identify(source, title)
        if found:
            by_id[found].append((source, title))
        else:
            reviews.append({"problem": reason, "cited_case_id": "", "source_case_id": source, "cited_case_title": title})
    names = [(found, source, title) for found, rows in by_id.items() for source, title in rows]
    for index, (found, source, title) in enumerate(names):
        for other, other_source, other_title in names[:index]:
            alike = name_score(case_name(title), case_name(other_title)) >= SAME_NAME
            if (found == other) != alike:
                problem = "same ID, different names" if found == other else "same name, different IDs"
                reviews.append({"problem": problem, "cited_case_id": f"{other} / {found}",
                                "source_case_id": f"{other_source} / {source}",
                                "cited_case_title": f"{other_title} / {title}"})
    return reviews


def main() -> int:
    citations = []
    for path in sorted((OUTPUT_ROOT / "full_cases").glob("*/*/*/*.json")):
        if not path.name.endswith(".report.json"):
            graph = read_json(path)
            citations += [(graph["case_id"], row["cited_case_title"]) for row in graph["citations"]]
    reviews = find_reviews(citations)
    output = StringIO(newline="")
    writer = csv.DictWriter(output, ["problem", "cited_case_id", "source_case_id", "cited_case_title"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(reviews)
    write_bytes(REVIEW_PATH, output.getvalue().encode("utf-8"))
    done = sum(bool(identify(*citation)[0]) for citation in citations)
    print(f"{done} of {len(citations)} citations have an ID. {len(reviews)} rows to check: {REVIEW_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
