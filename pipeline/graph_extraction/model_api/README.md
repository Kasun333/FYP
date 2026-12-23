# Graph extraction through Modal

The API runner uses the same V16 prompts, chunking, recovery, merge, and Neo4j
validation as the local single-case runner. It sends the selected judgment to
the Modal endpoint and saves the API replies under `raw_outputs/modal/`.

Open PowerShell in `pipeline/graph_extraction`. Fill in `.env` using
[`.env.example`](../.env.example) as a guide. Keep each setting on one line.
Use the endpoint URL ending in `/v1` and the exact model ID from the
dashboard's request example. The template uses the supplied Kimi model ID.
For another model, use the URL and model ID of the endpoint serving it.
[Modal Model API documentation](https://modal.com/docs/guide/model-apis)

Install the dependencies if needed and run the case.

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\model_api\requirements.txt
.\.venv\Scripts\python.exe .\model_api\run_case.py
```

The default case is `SLLR-1978-V1-009`. Use `--case` with a cleaned judgment
path from the repository root to select another. Add `--stop-after chunks`
to prepare chunks offline, or `--stop-after extract` to stop after extraction.
If the merge requires a verified delivery date, pass `--judgment-date YYYY-MM-DD`.

The default run writes to `dataset/fundamental_rights/graph_extraction/runs/model-api/`.
Repeat the command to resume. Use a fresh `--run-label` such as `model-api-gemini`
when changing endpoints, models, or extraction versions. The final graph is saved in the case's
`merged/` directory.
