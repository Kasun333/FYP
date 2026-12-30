"""Score one extracted case graph against a trusted graph of the same judgment.

Facts are paired by shared wording and shared evidence, so a paraphrase can match.
This is a word-based score, not a legal reading. Check the listed pairs by hand
before you report a number.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .case_pipeline import sized_version
from .common import FYP_DIR, digest, load_case, merged_graph_path, read_json, read_manifest, write_json
from .merge import normalized
from .run_case import CASE_OUTPUT_ROOT, CASE_PATH, CHUNK_TOKENS, RUN_VERSION
from .schema import TEXT, array, schema_issues
from .validate import validate_references

METHOD = "one-to-one wording and evidence match v2"
REFERENCE_DIR = FYP_DIR / "knowledge_graph" / "graph_extraction" / "references"
CATEGORIES = ("entities", "facts", "fact_relationships", "citations")

NAME_THRESHOLD = 0.75
FACT_THRESHOLD = 0.45
REVIEW_THRESHOLD = 0.3
WORDING_WEIGHT = 0.7  # The rest of a fact's score comes from shared evidence.

STOPWORDS = frozenset(
    "a an and are as at be been being by for from had has have he her his in into is it its of on or "
    "she that the their them there these they this those to under upon was were which who whom with would".split()
)
NEGATIONS = frozenset(
    "cannot declined denied failed neither never no none nor not overruled refused rejected "
    "unable without".split()
)
HONORIFICS = frozenset("mr mrs ms miss dr hon honourable justice judge j cj pj prof rev the".split())
SUFFIXES = ("ations", "ation", "ments", "ment", "ings", "ing", "ies", "ed", "es", "s", "e", "y")


def fields(**properties):
    """Require the comparison fields while accepting extra extraction metadata."""
    return {"type": "object", "properties": properties, "required": list(properties)}


COMPARISON_SCHEMA = fields(
    case_id=TEXT,
    entities=array(fields(entity_id=TEXT, name=TEXT)),
    facts=array(fields(
        fact_id=TEXT, description=TEXT, participants=array(fields(entity_id=TEXT)),
        source={"type": ["object", "array"]},
    )),
    fact_relationships=array(fields(source_fact_id=TEXT, target_fact_id=TEXT, raw_relationship=TEXT)),
    citations=array(fields(cited_case_title=TEXT)),
)


def load_graph(path: Path) -> tuple[dict, str]:
    """Read a final graph (the samplecase.json format) or a full graph."""
    if not path.is_file():
        raise ValueError(f"Missing input file: {path}")
    raw = path.read_bytes()
    try:
        graph = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError) as exc:
        raise ValueError(f"{path}: {exc}") from exc
    issues = schema_issues(graph, COMPARISON_SCHEMA) or validate_references(graph)
    if issues:
        raise ValueError(f"{path}: {issues[0]}")
    return graph, digest(raw)


def metrics(matches: int, local: int, reference: int) -> dict:
    return {
        "matched": matches, "local_count": local, "reference_count": reference,
        "precision": matches / local if local else None,
        "recall": matches / reference if reference else None,
        "f1": 2 * matches / (local + reference) if local + reference else None,
    }


def words(text: str | None) -> list[str]:
    return re.findall(r"[^\W_]+", normalized(text).replace("’", "'").replace("'s", ""))


def stem(word: str) -> str:
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[:-len(suffix)]
    return word


def dice(first: set, second: set, weight=lambda item: 1.0) -> float:
    total = sum(map(weight, first)) + sum(map(weight, second))
    return 2 * sum(map(weight, first & second)) / total if total else 0.0


def pair_up(local: list, reference: list, score, threshold: float) -> tuple[dict[int, int], dict]:
    """Pair each record at most once, taking the strongest remaining match first."""
    scores = {(i, j): score(left, right) for i, left in enumerate(local) for j, right in enumerate(reference)}
    pairs: dict[int, int] = {}
    taken = set()
    for (i, j), value in sorted(scores.items(), key=lambda item: (-item[1], item[0])):
        if value >= threshold and i not in pairs and j not in taken:
            pairs[i] = j
            taken.add(j)
    return pairs, {
        **metrics(len(pairs), len(local), len(reference)),
        "matched_pairs": [
            {"local": i, "reference": j, "score": round(scores[i, j], 3)} for i, j in sorted(pairs.items())
        ],
        "local_only": [i for i in range(len(local)) if i not in pairs],
        "reference_only": [j for j in range(len(reference)) if j not in taken],
    }


def name_score(first: str, second: str) -> float:
    if normalized(first) == normalized(second):
        return 1.0
    left, right = set(words(first)), set(words(second))
    # Article 12(1) and Article 12(2) are different provisions.
    if {w for w in left if any(map(str.isdigit, w))} != {w for w in right if any(map(str.isdigit, w))}:
        return 0.0
    return 0.99 * dice(left - STOPWORDS, right - STOPWORDS)


def person_score(first: str, second: str) -> float:
    """Match "SHARVANANDA, J." with "Justice S. Sharvananda", but not two initials that differ."""
    left, right = set(words(first)) - HONORIFICS, set(words(second)) - HONORIFICS
    initials = [{w for w in name if len(w) == 1} for name in (left, right)]
    if all(initials) and not initials[0] & initials[1]:
        return 0.0
    left, right = left - initials[0], right - initials[1]
    return 0.95 if left and right and (left <= right or right <= left) else 0.0


def entity_score(first: dict, second: dict) -> float:
    names = [[e["name"], *e.get("aliases", [])] for e in (first, second)]
    best = max(name_score(a, b) for a in names[0] for b in names[1])
    if first.get("canonical_entity_type") == second.get("canonical_entity_type") == "PERSON":
        best = max(best, person_score(first["name"], second["name"]))
    return best


def quotes(record: dict) -> str:
    source = record["source"]
    return " ".join(q.get("evidence_text", "") for q in (source if isinstance(source, list) else [source]))


def fact_profile(fact: dict) -> dict:
    tokens = words(fact["description"])
    evidence = words(quotes(fact))
    return {
        "terms": {stem(w) for w in tokens if w not in STOPWORDS and w not in NEGATIONS},
        # "Application No. 73" is a number, not a denial.
        "negated": bool(NEGATIONS.intersection(words(re.sub(r"\bnos?\.?\s*(?=\(?\d)", " ", normalized(fact["description"]))))),
        # Runs of four words show that two quotations overlap in the judgment.
        "evidence": {tuple(evidence[k:k + 4]) for k in range(max(1, len(evidence) - 3))} if evidence else set(),
    }


def fact_scorer(profiles: list[dict]):
    """Rare words count for more than words that appear in most facts of the case."""
    frequency = Counter(term for profile in profiles for term in profile["terms"])

    def weight(term: str) -> float:
        return math.log(1 + len(profiles) / frequency[term])

    def score(first: dict, second: dict) -> float:
        wording = dice(first["terms"], second["terms"], weight)
        smaller = min(len(first["evidence"]), len(second["evidence"]))
        shared = len(first["evidence"] & second["evidence"]) / smaller if smaller else 0.0
        return WORDING_WEIGHT * wording + (1 - WORDING_WEIGHT) * shared

    return score


def link_type(link: dict) -> str:
    raw = link.get("relationship_type") or link["raw_relationship"]
    return {"OPPOSED_BY": "CONTRADICTED_BY", "LED_TO": "LEADS_TO"}.get(raw, raw)


def compare(local: dict, reference: dict) -> dict:
    if local["case_id"] != reference["case_id"]:
        raise ValueError(f"Case IDs differ: {local['case_id']} and {reference['case_id']}")
    groups = {}
    le, re_ = local["entities"], reference["entities"]
    pairs, groups["entities"] = pair_up(le, re_, entity_score, NAME_THRESHOLD)
    groups["entities"]["same_type"] = sum(
        le[i].get("canonical_entity_type") == re_[j].get("canonical_entity_type") for i, j in pairs.items()
    )

    lf, rf = local["facts"], reference["facts"]
    local_profiles, reference_profiles = [[fact_profile(f) for f in rows] for rows in (lf, rf)]
    similarity = fact_scorer(local_profiles + reference_profiles)
    pairs, groups["facts"] = pair_up(
        local_profiles, reference_profiles,
        # "allowed" and "not allowed" share most words, so opposite wording never matches automatically.
        lambda a, b: similarity(a, b) if a["negated"] == b["negated"] else 0.0,
        FACT_THRESHOLD,
    )
    groups["facts"]["same_legal_status"] = sum(
        lf[i].get("legal_status") == rf[j].get("legal_status") for i, j in pairs.items()
    )
    for pair in groups["facts"]["matched_pairs"]:
        pair["local_description"] = lf[pair["local"]]["description"]
        pair["reference_description"] = rf[pair["reference"]]["description"]
    groups["facts"]["near_misses_for_review"] = [
        {"local": i, "reference": j, "score": round(value, 3),
         "opposite_wording": local_profiles[i]["negated"] != reference_profiles[j]["negated"],
         "local_description": lf[i]["description"], "reference_description": rf[j]["description"]}
        for i in groups["facts"]["local_only"] for j in groups["facts"]["reference_only"]
        if (value := similarity(local_profiles[i], reference_profiles[j])) >= REVIEW_THRESHOLD
    ]
    facts = {lf[i]["fact_id"]: rf[j]["fact_id"] for i, j in pairs.items()}

    def endpoints_match(a: dict, b: dict) -> bool:
        return (facts.get(a["source_fact_id"]) == b["source_fact_id"]
                and facts.get(a["target_fact_id"]) == b["target_fact_id"])

    links = local["fact_relationships"], reference["fact_relationships"]
    _, groups["fact_relationships"] = pair_up(
        *links, lambda a, b: float(endpoints_match(a, b) and link_type(a) == link_type(b)), 1.0,
    )
    untyped, _ = pair_up(*links, lambda a, b: float(endpoints_match(a, b)), 1.0)
    groups["fact_relationships"]["matched_ignoring_type"] = len(untyped)

    cited = local["citations"], reference["citations"]

    def title(citation: dict) -> str:
        return " ".join(w for w in words(citation["cited_case_title"])
                        if w not in {"v", "vs", "versus", "another", "others", "ltd", "co"})

    pairs, groups["citations"] = pair_up(*cited, lambda a, b: name_score(title(a), title(b)), NAME_THRESHOLD)
    groups["citations"]["same_treatment"] = sum(
        cited[0][i].get("citation_treatment") == cited[1][j].get("citation_treatment") for i, j in pairs.items()
    )
    overall = metrics(*(sum(g[k] for g in groups.values()) for k in ("matched", "local_count", "reference_count")))
    return {"case_id": local["case_id"], "method": METHOD, "overall_micro": overall, "categories": groups}


def find_reference(case_id: str, case_dir: Path | None = None) -> Path | None:
    """Use a reference saved with the run, then the one shared by every model."""
    options = [case_dir / "reference" / "case_reference.json"] if case_dir else []
    return next((path for path in (*options, REFERENCE_DIR / f"{case_id}.json") if path.is_file()), None)


def compare_files(case_dir: Path, reference_path: Path | None = None) -> Path:
    pipeline_report = case_dir / "reports" / "pipeline_report.json"
    run = read_json(pipeline_report) if pipeline_report.is_file() else {}
    case_id = run.get("case_id", case_dir.name)
    local_path = merged_graph_path(case_dir, case_id, run.get("source_file"))
    reference_path = reference_path or find_reference(case_id, case_dir)
    if reference_path is None:
        raise ValueError(f"No trusted graph for {case_id}. Save one as {REFERENCE_DIR / f'{case_id}.json'}")
    local, local_hash = load_graph(local_path)
    reference, reference_hash = load_graph(reference_path)
    report = compare(local, reference)
    report["inputs"] = {
        "local": {"file": local_path.relative_to(case_dir).as_posix(), "sha256": local_hash},
        "reference": {"file": reference_path.name, "sha256": reference_hash},
    }
    output = case_dir / "reports" / "reference_comparison.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, report)
    for category, counts in {**report["categories"], "overall": report["overall_micro"]}.items():
        score = "n/a" if counts["f1"] is None else f"{counts['f1']:.1%}"
        print(f"{category}: {counts['matched']} matched, {counts['local_count']} local, "
              f"{counts['reference_count']} reference | F1 {score}")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_dir", nargs="?", type=Path,
                        help="Run directory containing merged/. Defaults to the configured run.")
    parser.add_argument("--reference", type=Path, help="Trusted graph. Defaults to knowledge_graph/graph_extraction/references/")
    args = parser.parse_args()
    try:
        case_dir = args.case_dir
        if case_dir is None:
            case = load_case(CASE_PATH, read_manifest())
            case_dir = CASE_OUTPUT_ROOT / "runs" / sized_version(RUN_VERSION, CHUNK_TOKENS)[0] / case.case_id
        print(f"Comparison saved to {compare_files(case_dir, args.reference)}")
    except (OSError, ValueError) as exc:
        print(f"Comparison stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
