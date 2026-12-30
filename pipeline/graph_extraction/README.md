# Knowledge graph extraction

Not sure which script to run? See the [scripts guide](../../knowledge_graph/graph_extraction/scripts_guide.md).

The [extraction pipeline guide](../../knowledge_graph/graph_extraction/extraction_pipeline.md)
shows an example judgment chunk, how its blocks become evidence in the case graph,
and where each stage writes its results.

The runner takes one cleaned Fundamental Rights judgment. Its path is set inside
`run_case.py`. The runner matches the path against the Fundamental Rights export
manifest and uses the stable `case_id` for the output directory. The court's docket
number stays in `case_metadata.case_number`. The default sample has dataset ID
`SLLR-1978-V1-009` and docket number `S.C. APPLICATION NO. 17/79`.

To run one case through every available API and local model, use `run_all_models.py`.
See [Running every model on one case](../../knowledge_graph/graph_extraction/pipeline_versions.md#running-every-model-on-one-case).
To send a whole judgment to the API models with one prompt, use `run_full_case.py`.
See [Full case with one prompt](../../knowledge_graph/graph_extraction/pipeline_versions.md#full-case-with-one-prompt).

## First trial

1. Set `CASE_PATH` in `run_case.py` to your judgment's cleaned `.txt` file. An
   absolute path or a repository-relative path works. Set `STOP_AFTER = "chunks"`
   to review chunking first.
2. From the repository root, run the following command with Python 3.10 or later.

   ```powershell
   python .\pipeline\graph_extraction\run_case.py
   ```

   VS Code's **Run Python File** also works with `run_case.py`.

3. Review `chunks/chunk_*.txt` and the adjacent `.meta.json` files in
   `dataset/fundamental_rights/graph_extraction/runs/<version>/<case_id>/`. The cleaner already
   emits one logical block per line and adds page markers. Chunking retains the
   original spelling and punctuation, splits oversized blocks and uses overlap
   when a complete preceding block fits. The token counts are estimates. Offsets
   are zero-based character positions in the decoded cleaned file, with exclusive
   end offsets. Printed page and paragraph numbers are nullable.
4. For the full trial, install the schema validation dependency and ensure
   Ollama has the model installed. Check the local tag with `ollama list`
   and update the `model` field of `OLLAMA` in
   `run_case.py` if it differs from `qwen3.5:9b-q4_K_M`.

   ```powershell
   python -m pip install -r pipeline/graph_extraction/requirements.txt
   ```

   `run_case.py` reuses Ollama at `127.0.0.1:11434`. If the port refuses the
   connection, the runner starts `ollama serve` in the background and checks
   for the configured model. It allows 30 seconds for startup and closes its
   own server on exit. For startup failures, check `reports/pipeline_report.json`
   and, if the runner launched Ollama, `reports/ollama_server.log`.

5. Use the default `STOP_AFTER = "merge"` and `RUN_VERSION = "v20"` to produce the
   final JSON named after the input file, such as `merged/SLLR-1978-V1-009.json`.
   The runner also writes the complete graph in `merged/full/`. Independent
   validation compares the final JSON with a second model's extraction.
   The runner sends one chunk at a time to Ollama on loopback. The initial settings
   are 1,250 estimated text tokens per chunk, up to 200 for overlap, a 16,384-token
   context window and an 8,192-token output budget with thinking disabled. The
   terminal reports token counts after each reply. At the end it shows the final
   path, record counts, possible duplicates, label warnings, requests, failed
   attempts and elapsed times. Check the output, then change `CASE_PATH` to
   select the next judgment.

## Case folder

Keep `RUN_VERSION = "v20"` to resume. Choose a new `v20-` label such
as `v20-trial2` for a fresh trial or changed settings. Each case and label has
its own output and reports.

| Path | Contents |
| --- | --- |
| `chunks/` | Human-readable text, block metadata and `manifest.json` |
| `raw_outputs/qwen/<request_name>/` | Original Ollama response body for each attempt and separate error details |
| `extracted/` | Validated chunk JSON with expanded evidence and raw-response checksums |
| `extracted/stages/` and `extracted/recovery/` | Accepted individual requests for resuming a partial chunk |
| `merged/` | `<source_stem>.json` is the final case graph. V16 validates it against the Neo4j schema and vocabulary. |
| `merged/full/` | The complete graph with all evidence, aliases and attribution fields. |
| `merged/entity_registry.json` and `merged/id_mapping.json` | Trace how chunk records were merged. |
| `reports/export_report.json` | Record counts, final ID mappings, evidence offsets and label warnings. |
| `reference/case_reference.json` | Optional trusted extraction for this run only. Shared ones go in `knowledge_graph/graph_extraction/references/` |
| `reports/reference_comparison.json` | Agreement scores and matched pairs from `compare_case.py` |
| `reports/coverage/` | Passages reviewed, new facts, and verbatim qualification repairs by chunk |
| `reports/invocations/` | Timing and status for each invocation |
| `review/` | Possible duplicate entities and facts, and proposed cross-chunk fact relationships |
| `review/relationship_review.json` | Relationship corrections and warnings with the original endpoints and labels |
| `reports/` | Stage status and settings, source, model, schema and prompt fingerprints |

After adding the reference, run `python pipeline/graph_extraction/compare_case.py`
with the case folder containing `merged/`.
The [reference format and scoring rules](../../knowledge_graph/graph_extraction/extraction_pipeline.md#independent-validation-after-extraction)
describe how to interpret the scores and inspect disagreements.

## Single-case extraction with v20

V20 is the v16 extraction below, followed by a Python step that finds cited cases
the model missed and gives each cited case its `cited_case_id`. See [cited case IDs](../../knowledge_graph/graph_extraction/scripts_guide.md#cited-case-ids-citation_idspy).
A version label that starts with `v16` runs without that step.

See [Graph extraction through Modal](model_api/README.md) to run this pipeline through the API.

V16 uses v12's full-chunk requests. For chunks of at least 900 estimated tokens,
it requests entities, facts and links with citations in three calls. Smaller
chunks start with a combined request. Python enriches the results after coverage
review and records unresolved links in `review/relationship_review.json`.
See the [v16 audit](../../knowledge_graph/graph_extraction/audits/v16-source-audit.md).

When run through `run_case.py` with `STOP_AFTER = "merge"`, v16 writes
the Neo4j-compatible JSON directly to `merged/<source_stem>.json`. It reads
the delivery date from the judgment when case metadata has no date. If it
cannot find a clear date, rerun with `--judgment-date YYYY-MM-DD` using the
verified delivery date. The script prints the merged JSON path
after validation passes. Pass that file to `embedding_pipeline.py --input`
when you are ready to import it.

To compare quantizations, keep the case, context and prompts fixed. Use the
installed model tag from `ollama list` in `run_case.py` under `OLLAMA` and a
separate run label such as `v16-q8`. The label selects the output directory.
The single-case runner always uses the v16 extraction rules. Restore the
original tag before resuming a Q4 run.

The shared [case pipeline](case_pipeline.py) handles coverage, merging and
reports. Older extraction experiments are available in Git at `fa8fbd8`.
To check v16 and the batch path offline, run the following from the repository root.

```powershell
python -m unittest discover -s tests -p test_graph_extraction.py
```

## Batch extraction with v8

From the repository root, run the batch with the same Python environment and local
Ollama model used for the single-case run.

```powershell
python .\pipeline\graph_extraction\run_batch.py
```

The runner discovers the judgments in `dataset/fundamental_rights/text_clean/`
and processes the first 10 one at a time in filename order. The checklist shows
the entire dataset. To expand the trial, use `--limit 50` for the first 50 cases
or `--all` for every case. The limit includes previously completed cases. You
can also change the default in `CASE_LIMIT` in `run_batch.py`.

The runner reads case titles and IDs from the manifest. Each case starts with
its own passages, requests and working directory. Python merges the chunks for
that case and writes the same final schema as the single-case runner.

Open `dataset/fundamental_rights/extracted_case_graphs/v8/extraction_progress.csv`
in Excel. The two columns are **Case Name** and **Extractor Note**. The case name
includes the stable dataset ID. The note says **Pending**, **Extracted** with a
fingerprint of the source and final JSON, or **Failed** with an error message.
The runner records **Extracted** once it has saved the final JSON and checked its
schema and references. Close the CSV in Excel before running the batch so Python
can save updates on Windows.

The versioned folder contains one Git-trackable `<case_id>.json` per completed
judgment. The local work directory under `graph_extraction/runs/v8/<case_id>/`
contains chunks, raw replies, the full merged graph, and reports. The shared
JSON is the compact final export, with all merged entities, facts, fact
relationships and citations. Independent comparison remains a separate step.

Rerun the same command after an interruption or a case failure. Completed
exports with a matching fingerprint are skipped. The runner also reuses verified
completed v8 merges and resumes unfinished cases from their accepted chunks.
If the server or model is unavailable, the batch stops and can be resumed once
Ollama is ready. If a batch was forcibly terminated, remove the empty
`.running` directory beside the CSV after confirming the process has stopped.

To refresh the checklist and copy any completed local v8 exports without
starting Ollama, run the command with `--sync-only`.

## Graph rules

The JSON represents `Case`, `Fact` and `Entity` nodes. Fact predicates retain
their original wording and description. Participation points from a fact to an
entity and carries a role and its evidence. Fact relationships use `LEADS_TO` and
`RELATES_TO`. Citation treatments are nullable and kept separately from the
citation. Citation resolution matches unique normalized titles in the export
manifest. Unresolved citations are flagged in the validation report.

Merging requires shared source evidence and compatible extracted meaning.
Entities need the same name and broad type, with the name present in the same
source occurrence. Facts need an identical evidence span and matching description,
predicate, participant roles, attribution, legal status and polarity. IDs are
case-scoped and repeatable for the same ordered chunk extractions. Possible
duplicates with insufficient evidence remain separate for review.

The merger records a bounded set of candidate fact pairs near adjacent chunk
boundaries. Set `VERIFY_CROSS_CHUNK_LINKS = True` before the first merge to have
Qwen check these pairs. The verifier must supply an exact quote for any proposed
link, and its decisions are recorded in `review/merge_review.json`. The default
leaves these candidate pairs for human review. Passing validation confirms the
schema, references and quote locations. Review whether the evidence supports the
model's interpretation when evaluating the first case.
