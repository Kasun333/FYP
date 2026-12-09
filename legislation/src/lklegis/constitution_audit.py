"""Compare replay from each previous snapshot to the next independently published snapshot.

Differences are review candidates, not adjudications of legal validity or automatic repairs.
"""
from collections import Counter
from dataclasses import replace
import re

from .constitution import DIRECTORY
from .history.engine import load_chain, text_at
from .utils.io import write_json, utc_now


def compare_snapshots():
    load_chain.cache_clear()
    chain = load_chain("LK-CONST-1978")
    reports = []
    normalized = lambda s: re.sub(r"\W+", "", s or "").lower()
    for previous, target in zip(chain.snapshots, chain.snapshots[1:]):
        replay_chain = replace(chain, snapshots=[previous])
        rows = []
        for key in sorted(set(previous["texts"]) | set(target["texts"])):
            result = text_at(replay_chain, key, target["as_of"])
            observed = target["texts"].get(key)
            match = normalized(result["text"]) == normalized(observed)
            rows.append({"provision": key, "comparison": "NORMALIZED_MATCH" if match else "DIFF_REQUIRES_REVIEW",
                         "replay_confidence": result["confidence"],
                         "instruction_results": [{"event_id": a.event_id, "status": a.status} for a in result["applied"]],
                         "pending": [a.event_id for a in result["pending"]]})
        reports.append({"from": previous["instrument_id"], "to": target["instrument_id"],
                        "cutoff": str(target["as_of"]), "counts": dict(Counter(r["comparison"] for r in rows)), "provisions": rows})
    report = {"generated_at": utc_now(), "note": "Case/spacing/punctuation-normalized text comparison only. Neither a match nor a snapshot establishes legal applicability. Differences require review; no source text was overwritten.", "comparisons": reports}
    write_json(DIRECTORY / "snapshot_comparison.json", report)
    return [{k:v for k,v in r.items() if k != "provisions"} for r in reports]
