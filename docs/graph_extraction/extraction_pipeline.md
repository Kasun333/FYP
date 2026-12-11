# Legal Lens knowledge graph extraction

The first trial processes one cleaned Sri Lankan Supreme Court Fundamental Rights
judgment per run. It turns the text into a case graph with facts, participants,
fact relationships and citations. Each extracted item carries evidence that can
be traced to the cleaned judgment.

## From judgment to case graph

```mermaid
flowchart TD
    J["Case text"] --> C["Split into chunks"]
    C --> C1["Chunk 1 with passage IDs"] --> E1["Qwen extracts and reviews coverage"]
    C --> CN["Chunk n with passage IDs"] --> EN["Qwen extracts and reviews coverage"]
    E1 --> M["Merge the chunk JSONs and consolidate duplicates"]
    EN --> M
    M --> L["Final JSON and full evidence graph"]
```

Python assigns passage IDs before the first Qwen request. After extracting a
chunk, Qwen reviews passages that contain cues for conditional reasoning,
exceptions, evidentiary limits or orders. It sees existing facts and can add
missing propositions with supporting passage IDs. For example, the endorsement
passage in SLLR-1978-V1-009 should capture both the condition that might have
changed the result and the Court's finding that the evidence did not establish
it. The review targets selected passages and leaves full-case evaluation to the
separate comparison workflow.

v3 gives the initial extraction, fallback and coverage review the same fact
labeling instructions. A party submission retains its speaker and legal status.
The polarity describes the proposition, so a filing, receipt or dismissal that
occurred is affirmative. Python checks for court findings supported only by
party-statement passages and for negative labels without negative wording in
the fact description. An invalid whole-chunk reply goes to the existing
record-type fallback. These targeted checks supplement the independent review.

| Stage | Python module | What it does |
| --- | --- | --- |
| Chunking | [chunking.py](../../pipeline/graph_extraction/chunking.py) | Uses the cleaned export's line breaks and page markers. Splits oversized blocks and overlaps adjacent chunks when a complete preceding block fits. |
| Extraction | [extract.py](../../pipeline/graph_extraction/extract.py) | Sends chunks to Ollama one at a time. Saves every raw reply and checks the JSON schema, IDs and exact quotes before accepting a chunk. |
| Merging | [merge.py](../../pipeline/graph_extraction/merge.py) | Reconciles repeated observations using shared evidence, assigns case-scoped IDs and retains possible duplicates or cross-chunk links for review. |

### Independent validation after extraction

The merged JSON is the local model's output for comparison. Separately, a second
model such as ChatGPT reads the same cleaned judgment and produces its own case
JSON using the same schema and extraction instructions. Give the second model
only the judgment and instructions so its extraction is independent of Qwen's.

Save that model's JSON as `reference/case_reference.json` in the case folder.
Use the same `case_id` and the four arrays below. A full graph in the merger's
format works as well. The reference can choose its own entity and fact IDs.
Use an empty array for a category with no records.

| Array | Fields used by the comparison |
| --- | --- |
| `entities` | `entity_id`, `name`, `aliases` (array), `canonical_entity_type` |
| `facts` | `fact_id`, `description`, `legal_status`, `polarity`, `attribution` (text or null), `participants` (each with `entity_id` and `raw_role`), `source` (at least one object with verbatim `evidence_text`) |
| `fact_relationships` | `source_fact_id`, `target_fact_id`, `canonical_relationship` |
| `citations` | `cited_case_title`, `citation_reference`, `citation_treatment` (last two may be null) |

Use the entity types, legal statuses, polarities and relationship types listed in
[the schema](../../pipeline/graph_extraction/schema.py). Keep facts distinct, including
who asserted them, and cite the judgment for each fact. The comparison accepts
the reference without local chunk IDs, page numbers or character offsets.

Run the comparison when both files are ready. For the default sample case:

```powershell
python .\pipeline\graph_extraction\compare_case.py
```

For another case or a versioned run, pass the case folder containing `merged/`
and `reference/` as the argument. The comparison reads both JSON files locally
and writes `reports/reference_comparison.json`.

The report scores one-to-one record agreement. Entities match by name or alias
and type. Facts match on normalized description, legal status, polarity,
attribution and participant roles after aligning entity IDs. Relationships match
on type and directed, aligned fact endpoints. Citations match on title, reference
and treatment. Case and whitespace differences are normalized. Ambiguous matches
remain uncredited. Paraphrased facts may score as different even when both are
correct. Unmatched facts sharing an evidence quote are listed for manual review.

Each category reports precision (matches / local count), recall (matches /
reference count), and F1 (twice the matches / combined count). The overall
score uses counts pooled across categories. Undefined values are null. Difference
lists and matched pairs use zero-based positions in the corresponding input arrays.
Use these to inspect disagreements against the judgment. The score measures
agreement with the supplied reference.

### Example document blocks

This illustrative excerpt uses the same block types as the supplied chunking example.

```text
[page 1 | printed ?]
IN THE SUPREME COURT OF SRI LANKA
SC/FR/123/2020

The petitioner filed an application under Article 12(1) of the Constitution.

1. The petitioner is a resident of Colombo.
2. The petitioner alleges that the respondent acted contrary to the Constitution.

DETAILS OF THE APPLICATION

| Date       | Event                 |
|------------|-----------------------|
| 01/01/2020 | Application submitted |
| 10/02/2020 | Permit issued         |

- First submission
- Second submission
```

| Block kind | Example | What is retained |
| --- | --- | --- |
| Heading | `IN THE SUPREME COURT OF SRI LANKA` | Heading text and its location |
| Paragraph | `The petitioner filed an application…` | The full line from the cleaned export |
| Numbered paragraph | `2. The petitioner alleges…` | Paragraph number `2` and the original wording |
| Table row | `10/02/2020 \| Permit issued` | The row text, including column separators |
| List item | `- First submission` | The item text and its marker |

A fact record describing the allegation would include the following fields.
The block ID identifies the numbered paragraph, and the quote preserves what
the petitioner alleged.

```json
{
  "legal_status": "ALLEGED",
  "attribution": "The petitioner",
  "source": [
    {
      "block_id": "b00005",
      "evidence_text": "The petitioner alleges that the respondent acted contrary to the Constitution."
    }
  ]
}
```

Python assigns an ID such as `Q1` to each passage before calling Qwen. The fact
and its participants can each cite `"source": ["Q1"]`. Python resolves the ID to
the exact source text and its case ID, chunk ID, source line, page and character
offsets. Offsets are zero-based with exclusive end positions. Printed page and
paragraph numbers are nullable.

## First trial

1. Edit `CASE_PATH` in [run_case.py](../../pipeline/graph_extraction/run_case.py).
   Set it to one cleaned `.txt` path listed in the Fundamental Rights manifest.
   The configured sample is `SLLR-1978-V1-009`. Its docket number is
   `S.C. APPLICATION NO. 17/79`.
2. To preview the chunks first, set `STOP_AFTER = "chunks"` and run from the repository root
   with Python 3.10 or later.

   ```powershell
   python .\pipeline\graph_extraction\run_case.py
   ```

   You can also open `run_case.py` in VS Code and use **Run Python File**.

3. Review the generated `chunks/chunk_*.txt` files and adjacent `.meta.json`
   files in VS Code. Check that paragraphs remain readable, splitting and overlap
   retain relevant context, and page references match the cleaned text.
4. For the full trial, start Ollama and install the schema validation dependency.
   Check the installed model tag with `ollama list`. The configured tag is
   `qwen3.5:9b-q4_K_M`.

   ```powershell
   python -m pip install -r pipeline/graph_extraction/requirements.txt
   ```

5. Use the default `STOP_AFTER = "merge"` to produce `merged/<source_stem>.json`
   for independent validation.

The initial settings use 1,250 estimated text tokens per chunk, up to 200 for
overlap, a 16,384-token model context and an 8,192-token output budget. Thinking
is disabled. Ollama receives requests on loopback. The terminal shows chunk
progress and reported token counts. At the end it prints the wall time for
each stage that ran and the total for that invocation. Extraction time includes
any retries and cache checks during that run. The same durations are saved in
`reports/pipeline_report.json`, and the raw replies contain Ollama's detailed
timings.

## Output files

The runner uses the manifest's stable case ID as the folder name. The docket
number is stored in `case_metadata.case_number`.

```text
dataset/fundamental_rights/graph_extraction/runs/<version>/<case_id>/
  chunks/                        Readable chunks, metadata and manifest
  raw_outputs/qwen/              Original replies and errors from each attempt
  extracted/                     Accepted chunk JSON with evidence coordinates
  merged/
    <source_stem>.json            Same filename as the source, with .json
    entity_registry.json
    id_mapping.json
  reference/
    case_reference.json          Added manually after independent extraction
  review/
    merge_review.json
    relationship_review.json     Relationship corrections and warnings
  reports/                       Stage status and source/model settings
    coverage/                    Target passages and facts added per chunk
    invocations/                 Timing and status for every invocation
    reference_comparison.json    Written when compare_case.py is run separately
```

Set `RUN_VERSION` in `run_case.py`. The baseline is archived as `v1` and the
original passage-first run as `v2`. Select `v3` to use the strict attribution
and polarity checks. The default `v8` run uses the v5 final format and writes it
automatically. Keep the version to resume
or use a new label for a fresh run or changed settings. Each version keeps its
own JSON, raw replies, and reports outside the old top-level case folder.
Store manual audit notes and reference comparison reports inside that version.
For example, compare `v2` after adding its reference JSON:

```powershell
python .\pipeline\graph_extraction\compare_case.py .\dataset\fundamental_rights\graph_extraction\runs\v2\SLLR-1978-V1-009
```

Rerunning with the same version and settings reuses verified chunks and accepted responses.
Each failed attempt remains available under `raw_outputs/qwen/`. For a chunk with
a recorded output-limit or evidence failure, the runner requests entities, facts, and then
relationships and citations in three passes over the complete text. The model
cites passage IDs supplied by Python and reuses the accepted entity and fact IDs.
Each accepted pass has its own cache under `extracted/recovery/`. If an individual
pass truncates, one retry can use the remaining window after reserving 256 tokens
for framing and the retry instruction. A final failure stops the run before merging.
Accepted initial extractions are also saved under `extracted/before_coverage/`
so an interrupted coverage call can resume from the existing graph.

## Reading the graph

### Final JSON

The normal runner writes `merged/<source_stem>.json` in the shared case JSON
format. It preserves each merged entity, fact, relationship and citation.
The compact schema has one evidence excerpt per fact. The corresponding
graph in `merged/full/<source_stem>.json` keeps all evidence spans, aliases,
attribution and polarity. The comparison script reads the full graph when
present. The ID mapping and any wording-based label warnings are recorded in
`reports/export_report.json`.

v7 returns to the v5 extraction prompts and keeps v6's retry handling. The
Python merge recognizes reversed wording such as “the dismissal is the
consequence of the finding,” and requires evidence that the finding and
disposition are the referenced facts. It reclassifies an explicit sequence as
`PRECEDES`, a stated judicial reason as `SUPPORTS`, or opposing propositions
as `CONTRADICTS` when the specific evidence supports that label. The review
file preserves original endpoints and labels and flags uncertain causal
claims. Every merged edge and its original evidence remain available.

v8 retains those rules and checks qualifying passages after the coverage
request. When a single court passage states a condition that might have
changed the outcome and records that no evidence established it, the full
passage is kept. An incomplete endorsement fact citing only that passage
can be repaired in place. Otherwise the passage is recorded as a separate
fact. The coverage report records the original wording of a repaired fact.

The merge resolves fact IDs in relationship descriptions using the IDs from
the originating chunk. The final JSON displays the same IDs in descriptions
and endpoint fields. The relationship review records original descriptions
and unresolved IDs.

An invalid ID in a whole-chunk response triggers the three smaller
fallback requests immediately. Those requests constrain references to the
IDs accepted in earlier passes. A coverage addition chooses its required
target separately from supplementary evidence.

### Historical v4 export

After completing extraction, run `python .\pipeline\graph_extraction\export_case.py`
to export the saved v2 graph. Pass another completed extraction folder to use
that source. The exporter uses Python and writes the example's field layout
to `runs/v4/<case_id>/merged/`, with its ID mapping and exclusions in
`reports/export_report.json`. Use the extraction graph as the input for the
existing reference comparison script.

### Extraction graph

The final JSON uses the `Case`, `Fact` and `Entity` node types. A case has facts,
and each fact stores a predicate, legal status, polarity and source evidence.
Participation connects a fact to an entity with a role and supporting quote.
`LEADS_TO` describes a supported cause or consequence, while `RELATES_TO`
records another explicit connection. Citations carry the cited title, any
stated treatment and a case ID when the title uniquely matches the manifest.

The merger retains possible duplicates when evidence for identity is
insufficient. Review those candidates and proposed links across chunk
boundaries in `review/merge_review.json`. Set
`VERIFY_CROSS_CHUNK_LINKS = True` before the first merge to have Qwen evaluate
these links using quoted evidence. Structural validation checks schema and
traceability. Comparing the extracted legal meaning with the source judgment
is part of the first trial.
