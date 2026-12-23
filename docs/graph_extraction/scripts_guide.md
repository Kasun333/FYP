# Which script do I run?

What each Python script does, and which one to run for each job. All of them are in
[`pipeline/graph_extraction/`](../../pipeline/graph_extraction/).

| I want to | Run | Models | Saves to the CSV? |
| --- | --- | --- | --- |
| Extract one case with **one local LLM** | `run_case.py` | Qwen Q4 through Ollama | No |
| Extract one case with **all my models**, in chunks | `run_all_models.py` | Every API with a key, then the local LLMs | `extraction_scores.csv` |
| Extract one **full case** without chunks | `run_full_case.py` | API models only | `full_case_scores.csv` |
| Score a result against a trusted JSON | `compare_case.py` | None | No, it writes a report |
| Extract **many cases** with the local LLM | `run_batch.py` | Qwen Q4, older v8 pipeline | Its own progress list |

```mermaid
flowchart TD
    A["One judgment"] --> B{"Which models?"}
    B -- "One local LLM" --> C["run_case.py"]
    B -- "All models, to compare them" --> D["run_all_models.py"]
    B -- "API models, whole case" --> E["run_full_case.py"]
    C --> F["Case JSON"]
    D --> G["Case JSON per model<br/>and extraction_scores.csv"]
    E --> H["Case JSON per model<br/>and full_case_scores.csv"]
```

## Before the first run

1. Install the dependencies once:

   ```powershell
   pipeline\graph_extraction\.venv\Scripts\python.exe -m pip install -r pipeline\graph_extraction\model_api\requirements.txt
   ```

2. Choose the case in `CASE_PATH` in `run_case.py`. The first three scripts all use it.
   `run_all_models.py` and `run_full_case.py` also accept `--case <path to the .txt file>`.
3. For API models, add your keys to `pipeline/graph_extraction/.env`. The names are in
   [`.env.example`](../../pipeline/graph_extraction/.env.example).
   API runs send the judgment to that provider and are charged to your account.
4. For local models, install Ollama and the model. The scripts start Ollama if it is not running.

Run every command from the repository root. Close the score CSVs in Excel first.

## 1. One local LLM: `run_case.py`

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_case.py
```

```mermaid
flowchart LR
    A["Case text"] --> B["Split into chunks"]
    B --> C["Local LLM extracts<br/>one chunk at a time"]
    C --> D["Python merges the chunks<br/>and removes duplicates"]
    D --> E["Final JSON<br/>runs/v16/case/merged/"]
```

- To use another local model, change `model` in `OLLAMA` and give `RUN_VERSION` a new
  name, such as `v16-nemotron`.
- It does not use API keys and costs nothing.

## 2. All models in chunks: `run_all_models.py`

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_all_models.py --dry-run
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_all_models.py
```

The first command lists the models without running them.

```mermaid
flowchart TD
    A["Case text"] --> B["Find the API keys in .env"]
    B --> C["All API models at the same time<br/>Gemini, ChatGPT, Claude, Modal"]
    C --> C1["Each model: split into chunks,<br/>extract each chunk, merge"]
    C1 --> D["Local LLMs one by one<br/>Qwen, then Nemotron"]
    D --> D1["Each model: split into chunks,<br/>extract each chunk, merge"]
    D1 --> E["extracted_cases/version/case/model.json"]
    D1 --> F["extraction_scores.csv"]
```

- API and local models all get the same chunks, and follow the same steps as `run_case.py`.
- The JSON and the CSV are saved after each model, not only at the end.
- An API without a key is skipped. Change the local models in `LOCAL_MODELS` in the script.
- There is no local-only option. If `.env` has a key, that API runs too.

## 3. Full case with API models: `run_full_case.py`

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_full_case.py --dry-run
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_full_case.py
```

```mermaid
flowchart TD
    A["Whole case text"] --> C["All API models at the same time<br/>one request each"]
    B["prompt_1.txt"] --> C
    C --> D["Python checks the quotes<br/>and adds page numbers"]
    D --> E["full_cases/prompt/case/model.json"]
    D --> F["full_case_scores.csv"]
```

- Usually one run per prompt and case is enough. Running it again reuses the saved answer.
- For a new prompt, save `prompt_2.txt` in `prompts/full_case/` and add `--prompt prompt_2`.

## 4. Score against a trusted JSON: `compare_case.py`

First save the trusted JSON as `docs/graph_extraction/references/<case_id>.json`.

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\compare_case.py
```

```mermaid
flowchart LR
    A["Extracted case JSON"] --> C["compare_case.py"]
    B["Trusted case JSON"] --> C
    C --> D["Precision, recall and F1<br/>reports/reference_comparison.json"]
```

`run_all_models.py` does this by itself when the trusted JSON exists. Run it by hand
for a result from `run_case.py`.

## How the scores are made

The LLM does not count anything. Python counts the records in the final JSON.

| Score | List counted | Chunk pipeline | Full case |
| --- | --- | --- | --- |
| Entities | `entities` | `collect()` in `run_all_models.py` | `extract_full_case()` in `run_full_case.py` |
| Facts | `facts` | same | same |
| Relationships | `fact_relationships` | same | same |
| Citations | `citations` | same | same |

The numbers already in `extraction_scores.csv` came from the earlier manual audits.
A count shows how much was extracted, not whether it is correct.

## Scripts you do not run yourself

The scripts above use these. This is the order in which the chunk pipeline uses them:

```mermaid
flowchart TD
    A["run_case.py or run_all_models.py"] --> B["case_pipeline.py<br/>controls all the steps"]
    B --> C["chunking.py<br/>splits the case"]
    C --> D["extract.py<br/>sends requests and saves the replies"]
    D --> E["merge.py<br/>joins the chunks"]
    E --> F["relationship_review.py<br/>corrects the links"]
    F --> G["export_case.py<br/>writes and validates the final JSON"]
```

| Script | What it does |
| --- | --- |
| `case_pipeline.py` | Runs all the chunk steps in order, and checks each chunk for missing facts |
| `chunking.py` | Splits the judgment into chunks and records where each one came from |
| `extract.py` | Sends requests to the model, retries failures and saves every reply. Contains the Ollama client |
| `merge.py` | Joins the chunk results and removes duplicates |
| `relationship_review.py` | Corrects clear mistakes in the relationships |
| `fact_labels.py` | Checks who said a fact, and whether it is positive or negative |
| `qualifications.py` | Keeps conditions the court said were not proved |
| `validate.py` | Checks that quotes and record IDs are real |
| `schema.py` | Defines the JSON format and the allowed labels |
| `export_case.py` | Writes the final JSON in the `samplecase.json` format |
| `score_sheet.py` | Updates `extraction_scores.csv` without replacing recorded values |
| `common.py` | Finds cases and reads and writes files |
| `model_api/api_clients.py` | Connects to Gemini, ChatGPT and Claude |
| `model_api/modal_client.py` | Connects to Modal |

`model_api/run_case.py` is an older script that runs one case through Modal only.
`run_all_models.py` now includes Modal.

The final JSON is checked with `knowledge_graph/validator.py`, which the scripts call for you.

## Where the results are

| Result | Folder or file |
| --- | --- |
| Chunk results, one JSON per model | `dataset/fundamental_rights/graph_extraction/extracted_cases/` |
| Full-case results, one JSON per model | `dataset/fundamental_rights/graph_extraction/full_cases/` |
| Working files, raw replies and reports | `dataset/fundamental_rights/graph_extraction/runs/` |
| Scores | `docs/graph_extraction/extraction_scores.csv` and `full_case_scores.csv` |

Git ignores the three dataset folders, so back them up yourself. The result folders and
`full_case_scores.csv` appear after the first successful run.

## Read more

- [pipeline_versions.md](pipeline_versions.md): what changed in each version, and the scoring rules
- [extraction_pipeline.md](extraction_pipeline.md): the chunk pipeline in detail, with an example
