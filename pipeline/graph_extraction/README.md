# Single-case knowledge graph extraction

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
   absolute path or a repository-relative path works. Keep `STOP_AFTER = "chunks"`
   to review chunking first.
2. From the repository root, run the following command with Python 3.10 or later.

   ```powershell
   python .\pipeline\graph_extraction\run_case.py
   ```

   VS Code's **Run Python File** also works with `run_case.py`.

3. Review `chunks/chunk_*.txt` and the adjacent `.meta.json` files in
   `dataset/fundamental_rights/graph_extraction/<case_id>/`. The cleaner already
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

5. Set `STOP_AFTER = "validate"` and run the same script. Choose
   `"extract"` to stop after chunk extraction or `"merge"` to stop after merging.
   The runner sends one chunk at a time to Ollama on loopback. The initial settings
   are 1,250 estimated text tokens per chunk, up to 200 for overlap, an 8,192-token
   context window and a 4,096-token output budget with thinking disabled. The
   terminal reports token counts after each reply and prints stage timings
   and total elapsed time at the end of the run.

## Case folder

| Path | Contents |
| --- | --- |
| `chunks/` | Human-readable text, block metadata and `manifest.json` |
| `raw_outputs/qwen/<chunk_id>/` | Original Ollama response body for each attempt and separate error details |
| `extracted/` | Validated chunk JSON with evidence coordinates and raw-response checksums |
| `merged/` | `case_merged.json`, `entity_registry.json` and `id_mapping.json` |
| `validated/` | `case_final.json` when validation passes and `validation_report.json` |
| `review/` | Possible duplicate entities and facts, and proposed cross-chunk fact relationships |
| `reports/` | Stage status and settings, source, model, schema and prompt fingerprints |

Rerunning with the same settings reuses checked chunk files and successful chunk
responses. Original model replies are saved separately for every attempt. Failed
chunks stop the run before merging. To change the input text, chunking or model
settings once their outputs exist, point `CASE_OUTPUT_ROOT` at another directory
or archive the current case folder first. If a process was forcibly terminated,
remove its empty `.running` directory after checking the process has stopped.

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
