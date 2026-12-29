"""Run graph extraction on one cleaned judgment via the Modal API."""

import argparse
import os
import re
import sys
from dataclasses import replace
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    __package__ = "pipeline.graph_extraction.model_api"

from ..case_pipeline import run_loaded_case
from ..common import OUTPUT_ROOT, load_case, read_manifest
from ..run_case import CASE_PATH, OLLAMA, VERIFY_CROSS_CHUNK_LINKS
from .modal_client import ModalClient

ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
RUN_LABEL = "model-api"


def modal_configuration() -> tuple[str, str, str]:
    try:
        from dotenv import dotenv_values
    except ImportError as exc:
        raise RuntimeError("Install model_api/requirements.txt in the graph extraction virtual environment.") from exc

    entries = dotenv_values(ENV_PATH, encoding="utf-8-sig", interpolate=False)
    examples = {
        "MODAL_BASE_URL": "https://YOUR-ENDPOINT-URL/v1",
        "MODAL_MODEL": "YOUR-MODEL-NAME",
        "MODAL_PROXY_TOKEN_ID": "wk-your-token-id",
        "MODAL_PROXY_TOKEN_SECRET": "ws-your-token-secret",
    }
    values = {key: (os.environ.get(key, entries.get(key)) or "").strip() for key in examples}
    missing = [key for key, value in values.items() if not value or value.rstrip("/") == examples[key]]
    if missing:
        raise ValueError(f"Set {', '.join(missing)} in {ENV_PATH}.")

    base_url = values["MODAL_BASE_URL"].rstrip("/")
    try:
        url = urlsplit(base_url)
        valid_url = (
            url.scheme == "https" and url.hostname and url.path.endswith("/v1")
            and url.username is None and not url.query and not url.fragment
            and not any(character.isspace() for character in base_url) and "\\" not in base_url
        )
    except ValueError:
        valid_url = False
    if not valid_url:
        raise ValueError("Set MODAL_BASE_URL to the HTTPS endpoint from Modal, ending in /v1.")

    token_id = values["MODAL_PROXY_TOKEN_ID"]
    token_secret = values["MODAL_PROXY_TOKEN_SECRET"]
    if not re.fullmatch(r"wk-[A-Za-z0-9_-]+", token_id) or not re.fullmatch(r"ws-[A-Za-z0-9_-]+", token_secret):
        raise ValueError("Set the Modal proxy token ID and secret as separate values without trailing backslashes.")
    return base_url, values["MODAL_MODEL"], f"{token_id}.{token_secret}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, default=CASE_PATH, help="Path to a cleaned judgment in the manifest")
    parser.add_argument("--stop-after", choices=("chunks", "extract", "merge"), default="merge")
    parser.add_argument("--run-label", default=RUN_LABEL, help="Output label, for example model-api-kimi or model-api-gemini")
    parser.add_argument("--judgment-date", metavar="YYYY-MM-DD", help="Verified delivery date for the merged graph")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"model-api(?:-[A-Za-z0-9_-]+)?", args.run_label):
        parser.error("--run-label must be model-api or start with model-api- and use letters, digits, hyphens or underscores")

    try:
        settings = OLLAMA
        client_factory = None
        if args.stop_after != "chunks":
            base_url, model, token = modal_configuration()
            settings = replace(settings, model=model)
            client_factory = partial(ModalClient, base_url=base_url, token=token)
        rows = read_manifest()
        run_loaded_case(
            load_case(args.case, rows), rows, version=args.run_label, settings=settings,
            output_root=OUTPUT_ROOT, stop_after=args.stop_after, judgment_date=args.judgment_date,
            verify_cross_chunk_links=VERIFY_CROSS_CHUNK_LINKS, client_factory=client_factory,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Graph extraction stopped: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Graph extraction interrupted.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
