"""Run one cleaned judgment with v20 Qwen Q4: the v16 extraction, then an ID for each cited case."""

import argparse
import subprocess
import sys
from pathlib import Path

# VS Code's Run button may use another .venv. Run again with this pipeline's own Python.
VENV = Path(__file__).resolve().parent / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
if __name__ == "__main__" and VENV_PYTHON.is_file() and Path(sys.prefix).resolve() != VENV:
    print(f"Switching to {VENV_PYTHON}", flush=True)
    raise SystemExit(subprocess.call([str(VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]]))

# Make the package available when Python or VS Code launches this file directly.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .case_pipeline import V16Settings, run_loaded_case, sized_version, uses_citation_ids
from .common import OUTPUT_ROOT, load_case, read_manifest
from .extract import OllamaUnavailableError

# Change this path to select a different case. Paths start at the repository root.
CASE_PATH = Path("dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt")
STOP_AFTER = "merge"  # "chunks", "extract" or "merge"
CASE_OUTPUT_ROOT = OUTPUT_ROOT
RUN_VERSION = "v20"  # Resume saved chunks. Use "v20-trial2" for a fresh run, or "v16" for no citation IDs.
CHUNK_TOKENS = 1250  # Largest chunk size. 1250 is normal. Another size, such as 600, is saved as "v20-c600".
VERIFY_CROSS_CHUNK_LINKS = False
LINK_WHOLE_CASE = False  # Extra requests that link facts from different chunks. Off, because too many of the links were wrong with Qwen Q4.
OLLAMA = V16Settings(
    model="qwen3.5:9b-q4_K_M",
    context_tokens=16384,
    output_tokens=8192,
    target_labels=True,
    review_relationships=True,
    refine_relationships=True,
    preserve_qualifications=True,
)


def run_case(*, judgment_date: str | None = None, case_path: Path | None = None, size: int | None = None) -> None:
    rows = read_manifest()
    case = load_case(case_path or CASE_PATH, rows)
    version, chunk_tokens = sized_version(RUN_VERSION, size or CHUNK_TOKENS)
    run_loaded_case(
        case, rows,
        version=version,
        chunk_tokens=chunk_tokens,
        settings=OLLAMA,
        output_root=CASE_OUTPUT_ROOT,
        stop_after=STOP_AFTER,
        verify_cross_chunk_links=VERIFY_CROSS_CHUNK_LINKS,
        auto_start_ollama=True,
        judgment_date=judgment_date,
        citation_ids=uses_citation_ids(version),
        link_whole_case=LINK_WHOLE_CASE and uses_citation_ids(version),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, help="Cleaned judgment .txt file. Defaults to CASE_PATH")
    parser.add_argument("--chunk-tokens", type=int, metavar="N", help="Largest chunk size. Defaults to CHUNK_TOKENS")
    parser.add_argument(
        "--judgment-date", metavar="YYYY-MM-DD",
        help="Verified delivery date for this run if the judgment date cannot be read automatically",
    )
    args = parser.parse_args(argv)
    try:
        run_case(judgment_date=args.judgment_date, case_path=args.case, size=args.chunk_tokens)
    except OllamaUnavailableError as exc:
        print(f"Graph extraction stopped: {exc}", flush=True)
        return 1
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Graph extraction stopped: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Graph extraction interrupted.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
