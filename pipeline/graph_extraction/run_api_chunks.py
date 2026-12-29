"""Extract one judgment in chunks with every API model that has a key in .env. No local models.

The same as run_all_models.py without the local models, so results and scores go to the same places.
"""

import subprocess
import sys
from pathlib import Path

# VS Code's Run button may use another .venv. Run again with this pipeline's own Python.
VENV = Path(__file__).resolve().parent / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
if __name__ == "__main__" and VENV_PYTHON.is_file() and Path(sys.prefix).resolve() != VENV:
    print(f"Switching to {VENV_PYTHON}", flush=True)
    raise SystemExit(subprocess.call([str(VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]]))

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .run_all_models import main

if __name__ == "__main__":
    raise SystemExit(main(["--api-only", *sys.argv[1:]]))
