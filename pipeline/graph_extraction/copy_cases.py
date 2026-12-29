"""Copy each extracted case to knowledge_graph/extracted_cases/<CASE_ID>.json.

Run it again after extracting more cases: new and changed cases are copied, the rest are left alone.

  python pipeline/graph_extraction/copy_cases.py
  python pipeline/graph_extraction/copy_cases.py --model gemini-helium --output knowledge_graph/gemini_cases
"""

import argparse
import sys
from pathlib import Path

FYP_DIR = Path(__file__).resolve().parents[2]
SOURCE = FYP_DIR / "dataset" / "fundamental_rights" / "graph_extraction" / "full_cases" / "prompt_1"
OUTPUT = FYP_DIR / "knowledge_graph" / "extracted_cases"
MODEL = "claude-opus-5-6-claude-code"


def copy_cases(source: Path, output: Path, model: str) -> dict[str, list[str]]:
    result = {"new": [], "updated": [], "unchanged": []}
    for graph in sorted(source.glob(f"*/*/{model}.json")):
        case_id = graph.parents[1].name
        target = output / f"{case_id}.json"
        data = graph.read_bytes()
        if not target.exists():
            state = "new"
        elif target.read_bytes() != data:
            state = "updated"
        else:
            state = "unchanged"
        if state != "unchanged":
            output.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        result[state].append(case_id)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy extracted cases into one folder, one file per case.")
    parser.add_argument("--model", default=MODEL, help=f"file name of the model's graph, without .json (default: {MODEL})")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="folder to copy to (use another one for another model)")
    args = parser.parse_args()

    if args.model != MODEL and args.output.resolve() == OUTPUT.resolve():
        parser.error("give --output another folder for this model, so the two models do not mix")

    result = copy_cases(SOURCE, args.output, args.model)
    total = sum(len(cases) for cases in result.values())
    if not total:
        print(f"No {args.model}.json files found in {SOURCE}")
        return 1
    for state in ("new", "updated"):
        for case_id in result[state]:
            print(f"{state}: {case_id}")
    print(f"{total} cases: {len(result['new'])} new, {len(result['updated'])} updated, "
          f"{len(result['unchanged'])} unchanged -> {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
