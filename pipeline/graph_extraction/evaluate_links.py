"""Score the whole-case linking step against the links in the cases extracted in Claude Code.

The model gets the facts of those cases, so this tests the linking only, not the fact extraction. It uses the local
model from run_case.py and changes no results. Replies are saved, so running the same test again is quick.

  evaluate_links.py --cases 6                  default step
  evaluate_links.py --cases 6 --targets 0 3 6  compare request sizes (0 = all links in one request)

Those links are not a complete list, so a proposed link that is not in them can still be right.
"""

import argparse
import random
import sys
import time
from collections import Counter
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .case_links import TARGETS_PER_REQUEST, ask_links, fit_links
from .case_pipeline import coverage_request, single_case_ollama
from .common import OUTPUT_ROOT
from .run_case import OLLAMA
from .save_extraction import ANSWER_DIR, read_answer

GROUPS = {"CONTRADICTS": "against", "CONTRADICTED_BY": "against", "PRECEDES": "time", "LEADS_TO": "time", "CAUSES": "time",
          "RESULTS_IN": "time"}


def score(links: list[dict], known: list[dict]) -> Counter:
    pairs = {frozenset((row["source_fact_id"], row["target_fact_id"])): row for row in known}
    counts = Counter(known=len(pairs))
    for pair, link in {frozenset((link["source"], link["target"])): link for link in links}.items():
        counts["proposed"] += 1
        row = pairs.get(pair)
        if row:
            counts["found"] += 1
            counts["right"] += (row["source_fact_id"] == link["source"]
                                and GROUPS.get(row["relationship_type"]) == GROUPS.get(link["type"]))
    return counts


def summary(counts: Counter) -> str:
    precision = counts["found"] / max(1, counts["proposed"])
    recall = counts["found"] / max(1, counts["known"])
    f1 = 2 * precision * recall / max(0.001, precision + recall)
    return (f"proposed {counts['proposed']}, known {counts['known']}, same pair {counts['found']} "
            f"(with the same type and direction {counts['right']}) | precision {precision:.0%}, recall {recall:.0%}, F1 {f1:.0%}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", type=int, default=6)
    parser.add_argument("--seed", type=int, default=1, help="Change it to test on other cases")
    parser.add_argument("--targets", type=int, nargs="+", default=[TARGETS_PER_REQUEST])
    args = parser.parse_args()
    paths = sorted(ANSWER_DIR.glob("*.txt"))
    random.Random(args.seed).shuffle(paths)
    chosen = []
    for path in paths:
        answer = read_answer(path)
        if len(answer["facts"]) >= 15 and len(answer["fact_relationships"]) >= 10:
            chosen.append((path.stem, answer))
        if len(chosen) == args.cases:
            break
    folder = OUTPUT_ROOT / "link_tests"
    for name in ("raw_outputs", "extracted", "reports"):
        (folder / name).mkdir(parents=True, exist_ok=True)
    print("Cases:", ", ".join(case_id for case_id, _ in chosen))
    with single_case_ollama(OLLAMA, folder) as client:
        def request(key, prompt, payload, schema, budget):
            return coverage_request(client, key, prompt, payload, schema, budget, lambda reply: reply)["result"]

        for targets in args.targets:
            before, after, started = Counter(), Counter(), time.time()
            for case_id, answer in chosen:
                try:
                    links = ask_links(request, f"t{targets}_{case_id}", answer["facts"], targets)
                except RuntimeError as exc:
                    print(f"{case_id} failed: {exc}", file=sys.stderr)
                    continue
                before += score([link for link in links if link["source"] != link["target"]], answer["fact_relationships"])
                after += score(fit_links(links, answer["facts"]), answer["fact_relationships"])
            print(f"\nTargets per request: {targets or 'all'} | {(time.time() - started) / len(chosen):.0f}s per case")
            print(f"  Model alone:     {summary(before)}\n  With the rules:  {summary(after)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
