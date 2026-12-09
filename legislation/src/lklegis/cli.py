"""Command line entry point:  python -m lklegis <stage> [options]

Stages (each is restartable and idempotent):
  discover   find the prototype sample documents and amendment-chain members at their sources
  download   store originals immutably (skips already verified files)
  extract    text layer / OCR per page
  build      instrument metadata, classification, volume segmentation
  parse      legal structure (Parts, Sections, Subsections ...)
  relate     amendment / repeal / made-under relationships
  history    point-in-time versions of provisions (amendment chains in config/chains.yaml)
  validate   quality checks, inventories and reports
  all        everything above in order

Point-in-time queries:
  python -m lklegis at LK-ACT-2006-10 7 2015-06-15 [--sub b xvii] [--known-on 2015-06-15]
  python -m lklegis case LK-ACT-2006-10 7 --event-date 2016-05-01 --filing-date 2018-06-01

Local HTML interface:
  python -m lklegis serve [--port 8765]
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import date

from .utils.config import ensure_dirs
from .utils.logging_setup import setup_logging

log = logging.getLogger("lklegis")
STAGES = ["discover", "download", "extract", "build", "parse", "relate", "history", "validate"]


def run_stage(stage: str, args) -> dict:
    if stage == "discover":
        from .collectors import discover_chains, discover_samples
        return {"samples": discover_samples(only=args.only), "chains": discover_chains()}
    if stage == "download":
        from .downloaders.downloader import download_all
        return download_all(only_samples=args.only)["summary"]
    if stage == "extract":
        from .extractors.pdf_text import extract_all
        return extract_all(force=args.force)
    if stage == "build":
        from .extractors.build_instruments import build_all
        return build_all()
    if stage == "parse":
        from .parsers.structure import parse_all
        return parse_all(force=args.force)
    if stage == "relate":
        from .relationship_extraction.relations import extract_all_relationships
        return extract_all_relationships()
    if stage == "history":
        from .history.query import build_history
        return build_history()
    if stage == "validate":
        from .validators.validate import validate_all
        return validate_all()
    raise SystemExit(f"unknown stage {stage}")


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def main(argv: list[str] | None = None) -> None:
    import sys
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "serve":
        from .explorer import main as serve
        serve(argv[1:])
        return
    if argv and argv[0] in ("at", "case"):
        p = argparse.ArgumentParser(prog=f"lklegis {argv[0]}")
        p.add_argument("principal")
        p.add_argument("section")
        if argv[0] == "at":
            p.add_argument("date")
            p.add_argument("--known-on")
        else:
            p.add_argument("--event-date")
            p.add_argument("--filing-date")
            p.add_argument("--decision-date")
        p.add_argument("--sub", nargs="*", help="sub-provision labels, e.g. --sub 1 b xvii")
        a = p.parse_args(argv[1:])
        from .history.query import case_lookup, provision_at
        try:
            if argv[0] == "at":
                res = provision_at(a.principal, a.section, _d(a.date), _d(a.known_on), a.sub)
            else:
                res = case_lookup(a.principal, a.section, event_date=_d(a.event_date), filing_date=_d(a.filing_date),
                                  decision_date=_d(a.decision_date), sub=a.sub)
        except (ValueError, KeyError) as exc:
            p.error(str(exc))
        print(json.dumps(res, indent=2, ensure_ascii=False, default=str))
        return
    p = argparse.ArgumentParser(prog="lklegis", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("stage", choices=STAGES + ["all"])
    p.add_argument("--only", nargs="*", help="limit discover/download to these sample keys")
    p.add_argument("--force", action="store_true", help="recompute outputs even if up to date")
    args = p.parse_args(argv)
    setup_logging()
    ensure_dirs()
    for stage in (STAGES if args.stage == "all" else [args.stage]):
        log.info("=== stage: %s ===", stage)
        result = run_stage(stage, args)
        print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
