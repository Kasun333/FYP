# Knowledge graph extraction

The [extraction pipeline guide](../../docs/graph_extraction/extraction_pipeline.md)
shows an example judgment chunk, how its blocks become evidence in the case graph,
and where each stage writes its results.

The runner takes one cleaned Fundamental Rights judgment. Its path is set inside
`run_case.py`. The runner matches the path against the Fundamental Rights export
manifest and uses the stable `case_id` for the output directory. The court's docket
number stays in `case_metadata.case_number`. The default sample has dataset ID
`SLLR-1978-V1-009` and docket number `S.C. APPLICATION NO. 17/79`.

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
4. For the full trial, install the schema validation dependency and start local
   Ollama. Check the local tag with `ollama list` and set `OLLAMA.model` in
   `run_case.py` if it differs from `qwen3.5:9b-q4_K_M`.

   ```powershell
   python -m pip install -r pipeline/graph_extraction/requirements.txt
   ```

5. Use the default `STOP_AFTER = "merge"` and `RUN_VERSION = "v8"` to produce the
   final JSON named after the input file, such as `merged/SLLR-1978-V1-009.json`.
   The runner also writes the complete graph in `merged/full/`. Independent
   validation compares that full graph with a second model's extraction.
   The runner sends one chunk at a time to Ollama on loopback. The initial settings
   are 1,250 estimated text tokens per chunk, up to 200 for overlap, a 16,384-token
   context window and an 8,192-token output budget with thinking disabled. The
   terminal reports token counts after each reply and prints stage timings
   and total elapsed time at the end of the run.

## Case folder

Set `RUN_VERSION` to choose the run folder. The sample defaults to `v8`.
Keep the label to resume, and choose a new one for a fresh run or changed
settings. Each label has its own output and reports.

| Path | Contents |
| --- | --- |
| `chunks/` | Human-readable text, block metadata and `manifest.json` |
| `raw_outputs/qwen/<chunk_id>/` | Original Ollama response body for each attempt and separate error details |
| `extracted/` | Validated chunk JSON with expanded evidence and raw-response checksums |
| `merged/` | `<source_stem>.json` is the final case graph in the shared format. |
| `merged/full/` | The complete graph with all evidence, aliases and attribution fields. |
| `merged/entity_registry.json` and `merged/id_mapping.json` | Trace how chunk records were merged. |
| `reports/export_report.json` | Record counts, final ID mappings, evidence offsets and label warnings. |
| `reference/case_reference.json` | Manually supplied independent extraction of the same judgment |
| `reports/reference_comparison.json` | Agreement scores and differences from running `compare_case.py` separately |
| `reports/coverage/` | Passages reviewed, new facts, and verbatim qualification repairs by chunk |
| `reports/invocations/` | Timing and status for each invocation |
| `review/` | Possible duplicate entities and facts, and proposed cross-chunk fact relationships |
| `review/relationship_review.json` | Relationship corrections and warnings with the original endpoints and labels |
| `reports/` | Stage status and settings, source, model, schema and prompt fingerprints |

After adding the reference, run `python pipeline/graph_extraction/compare_case.py`
with the version directory containing `merged/` and `reference/`.
The [reference format and scoring rules](../../docs/graph_extraction/extraction_pipeline.md#independent-validation-after-extraction)
describe how to interpret the scores and inspect disagreements.

Rerunning the same version with the same settings reuses accepted chunk files.
Python supplies passage IDs with the first extraction request and expands the
IDs into exact source records. A focused follow-up reviews selected passages
for missed conditional reasoning, evidentiary limits, exceptions and orders.
When `RUN_VERSION = "v3"`, fact-producing requests also use the attribution
and polarity checks. v7 introduced the v5 prompts and final schema with
v6's retry handling. The Python merge checks for reversed cause and outcome,
and relabels links with evidence of a sequence, legal support or a contradiction.
It preserves the original cited passages and flags uncertain claims. The final
projection keeps all merged records. Invalid graph references go straight to
the smaller recovery passes, which supply previously accepted IDs. Coverage
additions choose one required target and can include extra evidence passages.
v8 keeps that workflow. It restores an explicit judicial condition and its
finding of absent evidence from the original passage, and maps IDs mentioned
in relationship descriptions through the chunk's fact map to the final IDs.
If a whole-graph reply hits its output
limit or fails an enabled check or evidence lookup, the
runner requests entities, facts, and then relationships
and citations in three passes over the same complete chunk. Python assigns
passage IDs to exact source text. Accepted passes are saved in
`extracted/recovery/` and reused on resume. A truncated pass can retry once
using the remaining context budget, allowing room for the retry instruction.
If a process was forcibly terminated,
remove its empty `.running` directory after checking the process has stopped.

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
