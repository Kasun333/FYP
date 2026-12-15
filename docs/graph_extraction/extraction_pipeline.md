# Legal Lens knowledge graph extraction

The first trial processes one cleaned Sri Lankan Supreme Court Fundamental Rights
judgment per run. It turns the text into a case graph with facts, participants,
fact relationships and citations. Each extracted item carries evidence that can
be traced to the cleaned judgment.

## From judgment to case graph

`run_case.py` reads the one judgment selected by `CASE_PATH`. The branches in
the diagram show how the files relate. Python processes them in sequence.

```mermaid
flowchart TD
    subgraph Run["Single judgment · run_case.py"]
        J["One cleaned judgment"] --> C["Python splits text and numbers passages"]
        C --> C1["Chunk 1"] --> E1["Qwen extraction 1"] --> F1["Chunk JSON 1"]
        C --> C2["Chunk 2"] --> E2["Qwen extraction 2"] --> F2["Chunk JSON 2"]
        C --> CN["Chunk n"] --> EN["Qwen extraction n"] --> FN["Chunk JSON n"]
        F1 --> M["Python merges records and resolves duplicates"]
        F2 --> M
        FN --> M
        M --> L["Final case JSON"]
        M --> G["Full evidence graph"]
    end
    style Run stroke:#d42f2f,stroke-width:3px
    G -. Later .-> V["compare_case.py scores agreement"]
    R["Independent reference JSON"] --> V
```

### How Qwen receives a chunk

The default single-case runner uses **v16**. At 900 estimated tokens or more,
Python sends the full chunk for each of three [record requests](../../pipeline/graph_extraction/prompts/extract_by_record_v1.txt).
Qwen extracts entities, then facts, then relationships and prior citations.
Smaller chunks start with one combined request and can fall back to these steps.
The terminal may say “Recovering” even when the runner selected three calls
from the start. Check the failed-attempt count in the run report.

After the focused coverage check, Python adds grounded provisions and instruments,
repairs selected qualifications and attributions, then merges the chunks.
It checks link direction and evidence, keeps uncertain candidates for review
and verifies the compact and full schemas. The [v16 audit](audits/v16-source-audit.md)
documents the results and remaining gaps on the sample judgment.

### Earlier versions and the v8 batch

The v8 batch first asks for all four record types in one response using the
[extraction prompt](../../pipeline/graph_extraction/prompts/extract_passages_v1.txt)
and [label rules](../../pipeline/graph_extraction/prompts/final_json_labels_v5.txt).
It can fall back to three requests after a failure. It then checks selected
passages for missing facts. In the [v8 audit](audits/v8-batch-source-audit.md),
case 010 exhausted the facts output budget and case 012 reused an existing
fact ID during coverage review.

The v9 single-case trial starts with focused requests. Each Ollama call has a
system message with one task, a user message with JSON data, and a response
schema. Each call gets its own messages. Python supplies the earlier records
needed for that task in the same chunk.

| Request in order | Input and instructions | What Python does next |
| --- | --- | --- |
| [Entities and citations](../../pipeline/graph_extraction/prompts/entities_v9.txt) | Read all numbered passages. Inspect each entry in a list of cited cases. Distinguish courts, parties, statutes and provisions. | Assign `E1`, `E2`, … and ground every source ID in the text. |
| [Facts](../../pipeline/graph_extraction/prompts/facts_v9.txt) | Use the passages and entity list. Identify the speaker, proposition and polarity. Preserve dates, conditions and orders. | Restrict participant references to the entity list and assign `F1`, `F2`, … in order. |
| [Coverage](../../pipeline/graph_extraction/prompts/coverage_v9.txt) | Check selected passages and their neighbors against existing facts for missing qualifications, findings or orders. | Skip this call when there are no cues. Assign the next available fact IDs to additions. Restore explicit unproved conditions from source text when needed. |
| [Relationships](../../pipeline/graph_extraction/prompts/links_v9.txt) | Read the complete chunk and updated facts. Check both speakers and the direction of each connection. A reason can support a dismissal. Chronology alone supports at most `PRECEDES`. | Skip this call for fewer than two facts. Restrict endpoints to accepted IDs, check references and write one chunk JSON. |

For example, a facts request might carry this illustrative user message.

```json
{
  "case_id": "SLLR-DEMO-001",
  "case_title": "Applicant v Agency",
  "chunk_id": "chunk_0001",
  "blocks": [{"block_id": "b00001", "page": 1, "passages": [
    {"id": "Q1", "text": "The applicant argued that notice was required."},
    {"id": "Q2", "text": "We find that the rule imposed no such requirement."}
  ]}],
  "entities": [{"entity_id": "E1", "name": "Applicant", "aliases": [], "canonical_entity_type": "PERSON"}],
  "target_passages": ["Q1", "Q2"]
}
```

The first proposition belongs to the applicant (`PETITIONER_ALLEGATION`, `Q1`).
The second belongs to the court (`COURT_FINDING`, `Q2`). The relationship pass
can connect the two facts with `CONTRADICTS`. Python replaces the Q IDs with
verbatim passages and source coordinates. The compact export records one
excerpt per fact, and the full graph retains all its passages.

[Chunking](../../pipeline/graph_extraction/chunking.py) uses line breaks and
page markers. [Staged extraction](../../pipeline/graph_extraction/staged.py)
uses the shared [Ollama client](../../pipeline/graph_extraction/extract.py).
The [Python merger](../../pipeline/graph_extraction/merge.py) reconciles records
across overlapping chunks when their evidence and identifying fields match.
It keeps ambiguous records for review.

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
4. For the full trial, install Ollama and the schema validation dependency.
   Check the installed model tag with `ollama list`. The configured tag is
   `qwen3.5:9b-q4_K_M`.

   ```powershell
   python -m pip install -r pipeline/graph_extraction/requirements.txt
   ```

   The single-case runner checks the local Ollama server and model before
   extraction. It starts a temporary server if the port refuses the connection
   and stops that server on exit. The terminal reports startup time separately.
   A chunks-only preview skips Ollama.

5. Set `STOP_AFTER = "merge"` and `RUN_VERSION = "v16"` to produce
   `merged/<source_stem>.json`. Review that judgment before changing `CASE_PATH`
   to the next file. Each case has its own run directory.

The initial settings use 1,250 estimated text tokens per chunk, up to 200 for
overlap, a 16,384-token model context and an 8,192-token output budget. Thinking
is disabled. Ollama receives requests on loopback. The terminal shows progress
and token counts per reply. After a merge it prints the final path, verified
record counts, possible duplicate groups and label warnings. Inspect the
flagged records in `review/merge_review.json` and `reports/export_report.json`.

`reports/pipeline_report.json` records the elapsed time per stage, total time,
chat requests and failed attempts for this invocation. A failed request that
triggers recovery counts as a failed attempt. Cached stages cost zero chat
requests. Compare fresh runs of the same case when measuring speed.

## Output files

The runner uses the manifest's stable case ID as the folder name. The docket
number is stored in `case_metadata.case_number`.

```text
dataset/fundamental_rights/graph_extraction/runs/<version>/<case_id>/
  chunks/                        Readable chunks, metadata and manifest
  raw_outputs/qwen/              Original replies and errors by chunk and task
  extracted/                     Accepted chunk JSON with evidence coordinates
    stages/                      Accepted task replies for resuming a partial chunk
  merged/
    <source_stem>.json           Final compact graph
    full/<source_stem>.json      Complete graph with all evidence
    entity_registry.json
    id_mapping.json
  reference/
    case_reference.json          Added manually after independent extraction
  review/
    merge_review.json
    relationship_review.json     Relationship corrections and warnings
  reports/                       Stage status and source/model settings
    pipeline_report.json         Latest status, timings and request counts
    export_report.json           Schema, record counts, ID mappings and warnings
    coverage/                    Target passages and facts added per chunk
    invocations/                 Timing and status for every invocation
    reference_comparison.json    Written when compare_case.py is run separately
```

Keep `RUN_VERSION = "v16"` to resume. For a fresh v16 trial or a prompt change,
use a label beginning with `v16-` or `v16_`, such as `v16-trial2`. Each version
stores its own JSON, replies and reports. The original passage-first run is
archived as `v2`. To compare it after adding its reference JSON, run

```powershell
python .\pipeline\graph_extraction\compare_case.py .\dataset\fundamental_rights\graph_extraction\runs\v2\SLLR-1978-V1-009
```

### Recovery within a v9 chunk

If the facts reply reaches the output limit and the chunk has multiple
passages, Python divides the target IDs into smaller groups, aiming for up to
400 estimated tokens per group. Each group sees the full chunk and the same
entity list. Qwen extracts facts whose primary passage belongs to that group.
The original chunk files and passage IDs stay together, and Python combines
all groups before coverage and relationship extraction. A truncated group
can retry once with the remaining context after a 256-token allowance.

Rerunning reuses verified chunks and accepted stages. Each failed attempt is
archived under `raw_outputs/qwen/`. A failure after the allowed retries stops
the run before merging. A completed run verifies that every record in the full
merged graph has a counterpart in the compact export. Source coverage and
interpretation require a separate review against the judgment or reference.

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

In v9, the relationship prompt receives the fact list after coverage and
qualification repairs. For SLLR-1978-V1-009, check both the hypothetical
endorsement requirement and the court's finding that it lacked evidence of
that requirement. The coverage report identifies any repair and its source.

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
