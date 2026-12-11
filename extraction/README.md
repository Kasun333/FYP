# Legal Judgment Structured Extraction (Ollama + Qwen3)

Extracts structured 4-key JSON (`authority`, `facts`, `laws`, `legal_issues`) from cleaned Sri Lankan court judgment files in `dataset/text_clean/` using your local Ollama model (`qwen3:14b-q4_K_M`).

## Prerequisites

1. **Ollama running locally** with `qwen3:14b-q4_K_M` installed:
   ```powershell
   ollama list
   ```
   If Ollama is not running, open the Ollama desktop app or run `ollama serve`.

2. **Python dependencies** (`ollama` and `pydantic` are already installed in your environment; if using a fresh venv):
   ```powershell
   pip install -r extraction/requirements.txt
   ```

## Run on One File (Quick Check)

From the project root (`d:\ProjectsA\New folder (2)\FYP`):

- **By case ID** (e.g., a ~9 KB Supreme Court case):
  ```powershell
  python extraction/run_extract.py --case SLLR-1978-V1-005
  ```

- **By file path**:
  ```powershell
  python extraction/run_extract.py --file dataset/text_clean/SLLR-1978-V1-005.txt
  ```

- **Auto-pick the first file** in `dataset/text_clean/`:
  ```powershell
  python extraction/run_extract.py --first
  ```

This prints the validated JSON to your terminal and saves it to `dataset/extracted/<case_id>.json`.

## Run on Multiple / All Files

```powershell
# Test on the first 5 files
python extraction/run_extract.py --all --limit 5 --resume

# Run on the entire dataset/text_clean/ folder (resumable)
python extraction/run_extract.py --all --resume
```

Outputs:
- Per-case JSON: `dataset/extracted/<case_id>.json`
- Combined JSONL (batch mode): `dataset/extracted/extracted_cases.jsonl`
- Failures log (if any): `dataset/extracted/errors.jsonl`

## Useful Options

| Flag | Default | Description |
|---|---|---|
| `--model` | `qwen3:14b-q4_K_M` | Ollama model tag |
| `--num-ctx` | `16384` | Context window size (increase to `32768` for very long judgments) |
| `--temperature` | `0.0` | Deterministic extraction |
| `--think` | off | Enable Qwen3 thinking/reasoning mode (slower, off by default for fast JSON) |
| `--host` | `http://localhost:11434` | Ollama API URL |
| `--output-dir` | `dataset/extracted` | Output directory |
