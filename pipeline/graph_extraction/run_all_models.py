"""Extract one judgment with every available model, then save the graphs and scores.

API models with a key in .env run at the same time. The local models then run one by one.
"""

from __future__ import annotations

import argparse
import re
import sys
import threading
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pipeline.graph_extraction"

from .case_pipeline import CHUNK_TOKENS, OVERLAP_TOKENS, run_loaded_case, sized_version, uses_citation_ids
from .chunking import plan_chunks
from .common import OUTPUT_ROOT, Case, load_case, merged_graph_path, read_json, read_manifest, write_bytes
from .compare_case import compare_files, find_reference
from .model_api.api_clients import ClaudeClient, GeminiClient, GroqClient, OpenAIClient, PatientConnection
from .model_api.modal_client import ModalClient
from .model_api.run_case import ENV_PATH, modal_configuration
from .run_case import CASE_PATH, LINK_WHOLE_CASE, OLLAMA, RUN_VERSION, VERIFY_CROSS_CHUNK_LINKS
from .score_sheet import SCORES_PATH, save_scores

# Ollama tag and CSV column. These run in order. List as many as you like, or leave it empty.
LOCAL_MODELS = (
    ("qwen3.5:9b-q4_K_M", "qwen3.5_9b_q4"),
    ("nemotron:e4b", "nemotron_e4b"),
)

# Adding a key to .env turns the provider on. The *_MODEL setting accepts several names separated by commas.
API_PROVIDERS = (
    # family, key setting, model setting, default model, client
    ("gemini", "GEMINI_API_KEY", "GEMINI_MODEL", "gemini-helium", GeminiClient),
    ("chatgpt", "OPENAI_API_KEY", "OPENAI_MODEL", "gpt-6.2-sol", OpenAIClient),
    ("claude", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "claude-opus-5-6", ClaudeClient),
    ("groq", "GROQ_API_KEY", "GROQ_MODEL", "openai/gpt-oss-120b", GroqClient),
)
# Groq names can start with the maker, as in openai/gpt-oss-120b.
MODEL_NAME = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9._-]*/)?[A-Za-z0-9][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class Model:
    name: str
    column: str
    family: str
    client_factory: Callable | None = None  # None means local Ollama.

    def result_path(self, case_folder: Path) -> Path:
        """Group Gemini, ChatGPT, Claude and Groq models by provider. Other models go directly in the case folder."""
        providers = {provider[0] for provider in API_PROVIDERS}
        folder = case_folder / self.family if self.family in providers else case_folder
        return folder / f"{self.column}.json"


def env_settings(path: Path) -> dict[str, str]:
    """Read .env only, so a key set elsewhere on this computer is never charged by surprise."""
    if not path.is_file():
        return {}
    try:
        from dotenv import dotenv_values
    except ImportError as exc:
        raise RuntimeError("Install model_api/requirements.txt in the graph extraction virtual environment.") from exc
    entries = dotenv_values(path, encoding="utf-8-sig", interpolate=False)
    return {key: (value or "").strip() for key, value in entries.items()}


def is_set(value: str | None) -> bool:
    return bool(value) and "your-" not in value.casefold()


def find_api_models(path: Path) -> tuple[list[Model], list[str]]:
    settings = env_settings(path)
    models, skipped = [], []
    for family, key_name, model_name, default, client in API_PROVIDERS:
        key = settings.get(key_name)
        if not is_set(key):
            skipped.append(f"{family}: no {key_name} in .env")
            continue
        names = dict.fromkeys(n.strip() for n in (settings.get(model_name) or default).split(",") if n.strip())
        for name in names:
            if MODEL_NAME.fullmatch(name) and ("/" not in name or family == "groq"):
                models.append(Model(name, name.rsplit("/", 1)[-1], family, partial(client, api_key=key)))
            else:
                skipped.append(f"{family}: {model_name} contains an invalid model name")
    if is_set(settings.get("MODAL_PROXY_TOKEN_SECRET")):
        try:
            base_url, name, token = modal_configuration()
            models.append(Model(name, name.rsplit("/", 1)[-1], "other_llm",
                                partial(ModalClient, base_url=base_url, token=token)))
        except ValueError as exc:
            skipped.append(f"modal: {exc}")
    else:
        skipped.append("modal: no MODAL_PROXY_TOKEN_SECRET in .env")
    return models, skipped


def run_label(model: Model, version: str) -> str:
    """Give each model its own folder. The run_case.py model keeps its folder, so its saved work is reused."""
    if (model.client_factory is None and model.name == OLLAMA.model
            and re.fullmatch(rf"(?:v\d+|{re.escape(RUN_VERSION)})(-c\d+)?", version)):
        return version
    label = f"{version}-{re.sub(r'[^A-Za-z0-9]+', '-', model.column).strip('-')}"
    if len(label) > 64:
        raise ValueError(f"The run label for {model.name} is longer than 64 characters.")
    return label


class LabelledOutput:
    """Start each line from a worker thread with its model, because parallel output is mixed together."""

    def __init__(self, stream):
        self.stream = stream
        self.local = threading.local()
        self.lock = threading.Lock()

    def write(self, text: str) -> int:
        label = getattr(self.local, "label", None)
        if label is None:
            with self.lock:
                return self.stream.write(text)
        *lines, self.local.partial = (getattr(self.local, "partial", "") + text).split("\n")
        with self.lock:
            for line in lines:
                self.stream.write(f"[{label}] {line}\n" if line else "\n")
        return len(text)

    def flush(self) -> None:
        self.stream.flush()

    def __getattr__(self, name):
        return getattr(self.stream, name)


@contextmanager
def labelled_output():
    original = sys.stdout
    sys.stdout = LabelledOutput(original)
    try:
        yield sys.stdout
    finally:
        sys.stdout = original


def extract(model: Model, case: Case, rows: list[dict], version: str, stop: threading.Event,
            judgment_date: str | None, chunk_tokens: int | None = None) -> Path:
    options = {"auto_start_ollama": True}
    if model.client_factory is not None:
        def connect(settings, case_dir):
            client = model.client_factory(settings, case_dir)
            client.connection = PatientConnection(client.connection, client.service_name, stop)
            return client

        options = {"client_factory": connect}
    return run_loaded_case(
        case, rows, version=run_label(model, version), settings=replace(OLLAMA, model=model.name),
        output_root=OUTPUT_ROOT, stop_after="merge", verify_cross_chunk_links=VERIFY_CROSS_CHUNK_LINKS,
        judgment_date=judgment_date, chunk_tokens=chunk_tokens, citation_ids=uses_citation_ids(version),
        link_whole_case=LINK_WHOLE_CASE and uses_citation_ids(version), **options,
    )


def collect(model: Model, case: Case, version: str, case_dir: Path) -> dict:
    """Copy the final graph beside the other models' graphs and calculate its scores."""
    final_path = merged_graph_path(case_dir, case.case_id, case.metadata["source_file"])
    graph = read_json(final_path)
    saved = model.result_path(OUTPUT_ROOT / "extracted_cases" / version / case.case_id)
    saved.parent.mkdir(parents=True, exist_ok=True)
    write_bytes(saved, final_path.read_bytes())
    # A resumed run needs the time from its earlier invocations too.
    seconds = sum(read_json(path).get("total_elapsed_seconds", 0)
                  for path in (case_dir / "reports" / "invocations").glob("*.json"))
    names = {"entities": "entities", "facts": "facts", "relationships": "fact_relationships", "citations": "citations"}
    result = {
        "column": model.column, "family": model.family, "saved": saved,
        "scores": {**{row: len(graph[key]) for row, key in names.items()}, "minutes": round(seconds / 60, 1)},
    }
    if find_reference(case.case_id, case_dir):
        try:
            categories = read_json(compare_files(case_dir))["categories"]
        except ValueError as exc:
            print(f"Comparison skipped for {model.name}: {exc}", flush=True)
        else:
            result["reference"] = {row: categories[key]["reference_count"] for row, key in names.items()}
            for row, key in names.items():
                f1 = categories[key]["f1"]
                result["scores"][f"{row}_f1"] = None if f1 is None else round(f1, 3)
    return result


def run_together(models: list[Model], work: Callable, record: Callable, stop: threading.Event,
                 output: LabelledOutput) -> None:
    """Run work(model) for every API model at once and record each one as it finishes."""
    def in_thread(model: Model):
        output.local.label = model.column
        return work(model)

    with ThreadPoolExecutor(max_workers=len(models)) as pool:
        pending = {pool.submit(in_thread, model): model for model in models}
        try:
            while pending:
                # The short timeout lets Windows deliver Ctrl+C.
                done, _ = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
                for future in done:
                    record(pending.pop(future), future.result)
        except KeyboardInterrupt:
            stop.set()
            print("Stopping after the requests already sent. Finished work is saved.", flush=True)
            raise


def run_all(case: Case, rows: list[dict], api_models: list[Model], local_models: list[Model], *,
            version: str, judgment_date: str | None = None, chunk_tokens: int | None = None) -> dict[str, str]:
    """Return a one-line outcome for each model. One failure does not stop the others."""
    results: list[dict] = []
    outcomes: dict[str, str] = {}
    sheet_message = ""
    stop = threading.Event()

    def record(model: Model, work: Callable[[], Path]) -> None:
        nonlocal sheet_message
        try:
            result = collect(model, case, version, work())
        except Exception as exc:  # Any problem with one model must leave the others running.
            outcomes[model.name] = f"FAILED: {exc or type(exc).__name__}"
            print(f"{model.name} failed: {exc}", flush=True)
            return
        results.append(result)
        s = result["scores"]
        outcomes[model.name] = (f"{s['entities']} entities, {s['facts']} facts, {s['relationships']} relationships, "
                                f"{s['citations']} citations | {result['saved']}")
        try:
            # Save after every model, so a long local run cannot lose the API results.
            sheet_message = "\n".join(save_scores(SCORES_PATH, version, case.case_id, results))
        except OSError as exc:
            sheet_message = (f"The CSV was not updated: {exc}. Close it in Excel and run this command again. "
                             "Finished extractions are reused.")

    with labelled_output() as output:
        if api_models:
            print(f"\nRunning {len(api_models)} API model(s) at the same time", flush=True)
            run_together(api_models, lambda model: extract(model, case, rows, version, stop, judgment_date, chunk_tokens),
                         record, stop, output)
        for number, model in enumerate(local_models, 1):
            print(f"\nLocal model {number}/{len(local_models)}: {model.name}", flush=True)
            record(model, partial(extract, model, case, rows, version, stop, judgment_date, chunk_tokens))
    if sheet_message:
        print(f"\n{sheet_message}", flush=True)
    return outcomes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, default=CASE_PATH, help="Cleaned judgment. Defaults to CASE_PATH in run_case.py")
    parser.add_argument("--version", default=RUN_VERSION, help="Pipeline version for the folders and the CSV")
    parser.add_argument("--chunk-tokens", type=int, nargs="+", metavar="N",
                        help=f"Run once per chunk size, such as 600 {CHUNK_TOKENS} 2500. The normal size is {CHUNK_TOKENS}")
    parser.add_argument("--judgment-date", metavar="YYYY-MM-DD", help="Verified delivery date for the merged graphs")
    parser.add_argument("--api-only", action="store_true", help="Leave out the local models")
    parser.add_argument("--dry-run", action="store_true", help="List the models that would run, then stop")
    args = parser.parse_args(argv)
    try:
        api_models, skipped = find_api_models(ENV_PATH)
        local_models = [Model(tag, column, column) for tag, column in (() if args.api_only else LOCAL_MODELS)]
        rows = read_manifest()
        case = load_case(args.case, rows)
        columns = [model.column for model in (*api_models, *local_models)]
        if len(set(columns)) != len(columns):
            raise ValueError("Two models share a CSV column. Give each one its own name.")
        print(f"Case: {case.case_id}")
        for title, models in (("API models, together", api_models), ("Local models, one by one", local_models)):
            print(f"{title}: {', '.join(m.name for m in models) or 'none'}")
        for reason in skipped:
            print(f"  Skipped {reason}")
        runs = [sized_version(args.version, size) for size in dict.fromkeys(args.chunk_tokens or [None])]
        for version, size in runs:
            print(f"Version {version}: {len(plan_chunks(case, size or CHUNK_TOKENS, OVERLAP_TOKENS))} chunks "
                  f"of up to {size or CHUNK_TOKENS} tokens")
        if args.dry_run:
            return 0
        if not columns:
            raise ValueError(f"No models to run. Add an API key to {ENV_PATH} or a tag to LOCAL_MODELS.")
        outcomes = {}
        for version, size in runs:
            outcomes[version] = run_all(case, rows, api_models, local_models, version=version,
                                        judgment_date=args.judgment_date, chunk_tokens=size)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Extraction stopped: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Extraction interrupted. Run the same command to continue.", file=sys.stderr)
        return 130
    for version, results in outcomes.items():
        print(f"\nResults for {case.case_id}, {version}")
        for name, outcome in results.items():
            print(f"  {name}: {outcome}")
    print(f"Scores: {SCORES_PATH}")
    return int(any(outcome.startswith("FAILED") for results in outcomes.values() for outcome in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
