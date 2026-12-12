"""Re-format extracted JSON files with consistent indentation.

Usage: python scripts/format_extracted.py [DIR]
Default DIR: dataset/fundamental_rights/extracted
Only whitespace changes; key order and content are preserved.
"""
import json
import sys
from pathlib import Path

folder = Path(sys.argv[1] if len(sys.argv) > 1 else "dataset/fundamental_rights/extracted")
changed = bad = 0
for p in sorted(folder.glob("*.json")):
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        print("SKIP (invalid JSON):", p.name, e)
        bad += 1
        continue
    out = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    if p.read_text(encoding="utf-8") != out:
        p.write_text(out, encoding="utf-8", newline="\n")
        changed += 1
print(f"formatted {changed} files, skipped {bad}")
