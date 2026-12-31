# Which script do I run?

What each Python script does, and which one to run for each job. All of them are in
[`pipeline/graph_extraction/`](../../pipeline/graph_extraction/).

| I want to | Run | Models | Saves to the CSV? |
| --- | --- | --- | --- |
| Run **everything for one case**: extract, validate and send to Neo4j | `knowledge_graph/run_pipeline.py` | Qwen Q4 through Ollama | `pipeline_progress.csv` |
| Run **everything for the cases not in the CSV yet** | `knowledge_graph/run_pipeline_batch.py` | Qwen Q4 through Ollama | `pipeline_progress.csv` |
| Extract one case with **one local LLM** | `run_case.py` | Qwen Q4 through Ollama | No |
| Extract one case with **all my models**, in chunks | `run_all_models.py` | Every API with a key, then the local LLMs | `extraction_scores.csv` |
| Extract one case with **API models only**, in chunks | `run_api_chunks.py` | Every API with a key | `extraction_scores.csv` |
| Extract **many full cases**, and continue later | `run_full_batch.py` | API models only | `full_case_scores.csv` and `full_case_progress.csv` |
| Extract one **full case** without chunks | `run_full_case.py` | API models only | `full_case_scores.csv` |
| See how **chunk size** changes the result | `run_all_models.py --chunk-tokens 600 1250 2500` | Same as above | `extraction_scores.csv` |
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

2. Choose the case in `CASE_PATH` in `run_case.py`, which the other single-case scripts also use.
   `run_case.py`, `run_all_models.py` and `run_full_case.py` also accept `--case <path to the .txt file>`.
3. For API models, add your keys to `pipeline/graph_extraction/.env`. The names are in
   [`.env.example`](../../pipeline/graph_extraction/.env.example).
   API runs send the judgment to that provider and are charged to your account.
4. For local models, install Ollama and the model. The scripts start Ollama if it is not running.

Run every command from the repository root. Close the score CSVs in Excel first.

## Full pipeline: extract, validate, database

```mermaid
flowchart LR
    A["Case text"] --> B["1. extract<br/>run_case.py"]
    B --> C["2. validate<br/>validator.py"]
    C --> D["3. database<br/>embeddings, then Neo4j"]
```

Both scripts use these stages and save the last finished one in `knowledge_graph/pipeline_progress.csv`.
For now `STOP_AFTER` is `extract`, because there is no database for LLM cases yet.

### One case: `run_pipeline.py`

```powershell
knowledge_graph\.venv\Scripts\python.exe knowledge_graph\run_pipeline.py
```

| Setting | Option | Meaning |
| --- | --- | --- |
| `CASE` | `--case` | The judgment to run. `CASE` is the path of its `.txt` file, starting at the script's folder, such as `../dataset/fundamental_rights/text_clean/SLLR-1978-V1-013.txt`. `--case` takes a path or just the case ID |
| `START_AT` | `--start-at validate` | Skip the extraction and use the JSON that is already there |
| `STOP_AFTER` | `--stop-after extract`, `validate` or `database` | The last stage to run |

### Cases not in the CSV: `run_pipeline_batch.py`

```powershell
knowledge_graph\.venv\Scripts\python.exe knowledge_graph\run_pipeline_batch.py --dry-run
knowledge_graph\.venv\Scripts\python.exe knowledge_graph\run_pipeline_batch.py
```

It takes the next cases in folder order and leaves out:

- cases that `pipeline_progress.csv` shows as finished up to `STOP_AFTER`
- cases that `extracted_cases/import_progress.csv` shows as already in Neo4j from Claude Code

| Setting | Option | Meaning |
| --- | --- | --- |
| `LIMIT` | `--limit 10` | Cases per run. `0` runs all that are left |
| `STOP_AFTER` | `--stop-after validate` | The last stage to run |
| `SKIP_CLAUDE_CASES` | | `False` also extracts the cases that Claude Code has done |
| `MOST_FAILURES` | | Stop after this many failures in a row, such as when Ollama is off |

New cases come first, then the ones that failed before.

### For both

- `--status` shows every case and its last finished stage.
- Run it again to continue. Extraction reuses its saved chunks, and a result that is already in Neo4j is not sent again.

### Database for LLM cases

Claude Code cases and LLM cases use the same IDs, such as `SLLR-1978-V1-009_F1`, so they need separate databases.

| Cases | Settings in `knowledge_graph/.env` | Script |
| --- | --- | --- |
| Claude Code | `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` | `run_all_cases.py` |
| Qwen and other LLMs | the same names with `NEO4J_LLM_`, such as `NEO4J_LLM_DATABASE` | `run_pipeline.py`, `run_pipeline_batch.py` |

- For another database on the same server, only `NEO4J_LLM_DATABASE` is needed. For another server, fill in all four.
  [`.env.example`](../.env.example) shows the lines.
- When the database exists, set `STOP_AFTER = "database"`. Cases that are already extracted reuse their saved chunks.
- Without these settings, or if they point to the main database, the scripts stop before any work.
- To keep each LLM in its own database, change `DATABASE_SETTINGS` in `run_pipeline.py`, for example to `NEO4J_GEMINI`.
- A case that the LLM database already has from an older result is not written again, because its facts would mix.

## 1. One local LLM: `run_case.py`

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_case.py
```

```mermaid
flowchart LR
    A["Case text"] --> B["Split into chunks"]
    B --> C["Local LLM extracts<br/>one chunk at a time"]
    C --> D["Python merges the chunks<br/>and removes duplicates"]
    D --> E["Final JSON<br/>runs/v20/case/merged/"]
```

- To use another local model, change `model` in `OLLAMA` and give `RUN_VERSION` a new
  name, such as `v20-nemotron`.
- To use another chunk size, change `CHUNK_TOKENS`. The normal size is 1250. A size of 600 is
  saved in `runs/v20-c600/`, so it never replaces the normal results.
- `run_all_models.py` does not read `CHUNK_TOKENS`. It uses `--chunk-tokens`. For Qwen Q4, both
  scripts share the same saved work.
- It does not use API keys and costs nothing.

### Links across the whole case (experimental, off)

A chunk request sees only its own facts, so facts from different chunks are rarely linked. `case_links.py` sends the
facts of the whole case after the merge and asks for the missing links. Python then turns or drops links that do not fit
who says what.

Set `LINK_WHOLE_CASE = True` in `run_case.py` to use it. Saved chunks are reused, so a finished case only sends the new
requests. `run_all_models.py` uses the same setting. The report gives `relationships_from_whole_case`.

Score the step before using it. This compares it with the links in the Claude Code extractions and changes no results:

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\evaluate_links.py --cases 6 --targets 0 4
```

Do not run it while another case is using the local model.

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
    D1 --> E["extracted_cases/version/case/<br/>one JSON per model"]
    D1 --> F["extraction_scores.csv"]
```

- API and local models all get the same chunks, and follow the same steps as `run_case.py`.
- The JSON and the CSV are saved after each model, not only at the end.
- An API without a key is skipped. Change the local models in `LOCAL_MODELS` in the script.
- There is no local-only option. If `.env` has a key, that API runs too.

### API models only: `run_api_chunks.py`

The same run without the local models. It takes the same options, such as `--case`, `--chunk-tokens` and `--dry-run`.

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_api_chunks.py --dry-run
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_api_chunks.py
```

### Chunk size experiment

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_all_models.py --chunk-tokens 600 1250 2500 --dry-run
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_all_models.py --chunk-tokens 600 1250 2500
```

```mermaid
flowchart TD
    A["Same case, same models, same prompts"] --> B["600 tokens<br/>v20-c600"]
    A --> C["1250 tokens, the normal size<br/>v20"]
    A --> D["2500 tokens<br/>v20-c2500"]
    B --> E["extraction_scores.csv<br/>one group of rows per size"]
    C --> E
    D --> E
```

The sizes run one after another, and every model runs at every size. Each size is saved
as its own version, such as `extracted_cases/v20-c600/`. Number of chunks per case:

| Case | 600 | 1250 | 2500 |
| --- | ---: | ---: | ---: |
| SLLR-1978-V1-006 | 7 | 3 | 2 |
| SLLR-1978-V1-009 | 7 | 4 | 2 |
| SLLR-1978-V1-013 | 6 | 3 | 1 |
| SLLR-2013-V1-P0367 | 40 | 17 | 8 |

- The overlap stays at up to 200 tokens, and sizes must be above 400.
- Normally, the pipeline sends a chunk under 900 tokens as one combined request. The other sizes always use
  separate requests, so mostly the size differs. At 1250, a short last chunk can still be combined.
- Small chunks need more requests. Large chunks are more likely to hit the local model's output limit.
- More facts does not mean better. Small chunks can repeat or split a fact. Compare F1 with a
  trusted JSON, or check the facts by hand.
- Use several cases before choosing a size.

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
    D --> E["full_cases/prompt/case/<br/>one JSON per model"]
    D --> F["full_case_scores.csv"]
```

- Usually one run per prompt and case is enough. Running it again reuses the saved answer.
- For a new prompt, save `prompt_2.txt` in `prompts/full_case/` and add `--prompt prompt_2`.

### Many full cases: `run_full_batch.py`

Runs the full-case method over the cleaned judgments in order and records each result in
`full_case_progress.csv`. Run it again to continue.

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_full_batch.py --dry-run
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_full_batch.py --limit 10
```

- `PROVIDERS` at the top is Gemini only. `--providers gemini claude` picks others.
- `LIMIT` at the top of the script is 5 cases per run. `--limit 0` runs them all.
- `success` and `too_long` are not run again. `failed` is tried again next time.
- A model is left out for the rest of a run after a billing or quota error, or 3 failures in a row.

### Full cases extracted in Claude Code: `save_extraction.py`

For these, Claude reads the full judgment in a Claude Code chat, with no API call,
and writes an answer file in
`dataset/fundamental_rights/graph_extraction/manual/answers/<CASE_ID>.txt`.
The script checks that answer, saves the graph and marks the case in
`full_case_progress.csv`.

```powershell
pipeline/graph_extraction/.venv/Scripts/python.exe pipeline/graph_extraction/save_extraction.py --next 5
pipeline/graph_extraction/.venv/Scripts/python.exe pipeline/graph_extraction/save_extraction.py SLLR-1978-V1-014
```

If a file also has pages of another case, the script can read the wrong date. Give the checked date for that one case with `--judgment-date YYYY-MM-DD`.

`--next 5` lists the next cases that are not done. The results use the model name
`claude-opus-5-6-claude-code`, so they are not mixed up with API results.
`success` means that the quotes, labels and structure passed the checks. It does
not mean that an expert has agreed with the content.

### Copy cases for the knowledge graph: `copy_cases.py`

Copies each saved Claude Code case to `knowledge_graph/extracted_cases/<CASE_ID>.json`. Run it after extracting more cases:

```powershell
pipeline/graph_extraction/.venv/Scripts/python.exe pipeline/graph_extraction/copy_cases.py
```

Do not edit the copies by hand: the next run replaces them with the originals.

### Send all cases to Neo4j: `knowledge_graph/run_all_cases.py`

For each file in `knowledge_graph/extracted_cases` it validates the case, makes the embeddings and writes the case to Neo4j. Then it marks the case in `extracted_cases/import_progress.csv` and starts the next one. The Neo4j settings come from `knowledge_graph/.env`.

```powershell
knowledge_graph/.venv/Scripts/python.exe knowledge_graph/run_all_cases.py --check
knowledge_graph/.venv/Scripts/python.exe knowledge_graph/run_all_cases.py --limit 1
knowledge_graph/.venv/Scripts/python.exe knowledge_graph/run_all_cases.py
```

- `--check` only validates the files. `--limit 1` imports one case. No option imports all remaining cases.
- Finished cases are skipped. Failed, new and changed cases are done again on the next run.
- If the connection is lost, the run stops. Run it again to continue.
- A changed case is written over the old one. Facts or links that were removed from the file stay in Neo4j.
- Close the CSV in Excel before a run.

### Cited case IDs: `citation_ids.py`

Full-case results, and chunk results from v20 on, get a `cited_case_id` from fixed rules, not from the model:

| Printed reference | ID |
|---|---|
| `(1978-79-80) 1 Sri L.R. 128` | `SLLR-1978-V1-014` (our own case) |
| `S.C. 57/80, S.C. Minutes of 4.8.1980` | `SLLR-1978-V1-014` (our own case) |
| `A.I.R. 1952 (SC) 235` | `AIR-1952-SC-235` |
| `(1974) 78 NLR 123` | `NLR-78-123` |

Sri Lankan cases use the matched and reviewed links in `dataset/fundamental_rights/citation_resolution/`.
A court case number is used only when a cited party is also named at the start of that judgment.
A citation without a usable reference keeps `null` and is listed in the case report under `citations_to_check`.
An ID follows the printed reference, so a misprint in the judgment gives a wrong ID.
`confirmed_citations.csv` corrects this. It lists citations checked on the internet or in our own dataset, with the source
of each check. It applies only to the judgment and case name in the row, and it is used before the other rules.
The saved title keeps the reference from the judgment.

Run `citation_ids.py` to write `citation_review.csv`. It lists citations without an ID, one ID with different names,
and one name with different IDs. Some rows are correct, such as a High Court decision and its appeal.
Results saved before this step keep `null` until their script is run again. Saved answers are reused.

The [pipeline guide](extraction_pipeline.md#how-a-cited-case-gets-its-id) shows the order of the lookups and how to add a missing ID.

In the chunk pipeline, these rules run after the merge. That step also:

- adds cited cases that the model missed. `citation_finder.py` reads the printed "Cases referred to" list, and any
  "A v. B" in the text that is followed by a reference. These get the label `REFERRED_TO`
- lists a case once, even if several chunks cite it, and gives a later mention by name only the same ID
- ignores a record ID, such as `E6`, that the model wrote as the reference
- withholds the ID when the reference has a number that is not printed in the judgment, or the scan broke a number

Citations to check are printed and saved in `reports/pipeline_report.json` under `citations_to_check`.
`citation_review.csv` covers the full-case results only.

## 4. Score against a trusted JSON: `compare_case.py`

First save the trusted JSON as `knowledge_graph/graph_extraction/references/<case_id>.json`.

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
| `case_links.py` | Links facts from different chunks, in an optional step after the merge |
| `description_ids.py` | Replaces temporary IDs such as E1 in the sentences with names, before the merge |
| `citation_finder.py` | Finds cited cases in the judgment text, without a model |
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
| Scores | `knowledge_graph/graph_extraction/extraction_scores.csv` and `full_case_scores.csv` |

```text
extracted_cases/
  v20/                             version
    SLLR-1978-V1-009/              case
      qwen3.5_9b_q4.json           local model
      nemotron_e4b.json            local model
      claude/
        claude-opus-5-6.json
        claude-sonnet-5-6.json
      gemini/
        gemini-helium.json
      chatgpt/
        gpt-6.2-sol.json
    SLLR-1978-V1-010/
  v17/
```

`full_cases/` has the same layout, with the prompt name (`prompt_1`) in place of the
version and no local models. A Modal model is saved directly in the case folder.
To run two Claude models, list both in `.env`:
`ANTHROPIC_MODEL=claude-opus-5-6,claude-sonnet-5-6`. Gemini and ChatGPT work the same way.

Git ignores the three dataset folders, so back them up yourself. The result folders and
`full_case_scores.csv` appear after the first successful run.

## Read more

- [pipeline_versions.md](pipeline_versions.md): what changed in each version, and the scoring rules
- [extraction_pipeline.md](extraction_pipeline.md): the chunk pipeline in detail, with an example
