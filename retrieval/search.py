"""Command-line entry point for the same first-stage retrieval used by the UI."""
import argparse
import json
from pathlib import Path

from retrieval.service import SearchEngine, MODES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--query', required=True)
    parser.add_argument('--mode', choices=MODES, default='hybrid')
    parser.add_argument('--exclude-case', action='append', default=[])
    parser.add_argument('--through-year', type=int, help='Include judgments decided in this year or earlier')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = SearchEngine().search(args.query, args.mode, args.exclude_case, through_year=args.through_year)
    raw = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(raw, encoding='utf-8')
    else:
        print(raw)


if __name__ == '__main__':
    main()
