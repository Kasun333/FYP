# Legal Lens knowledge graph extraction

The first trial processes one cleaned Sri Lankan Supreme Court Fundamental Rights
judgment per run. It turns the text into a case graph with facts, participants,
fact relationships and citations. Each extracted item carries evidence that can
be traced to the cleaned judgment.

## From judgment to case graph

```text
One cleaned judgment (.txt) and its manifest entry
  |
  v
Identify headings, paragraphs, numbered items, lists and table rows
  |
  v
Preserve page references and source offsets, then group blocks into chunks
  |
  +-- Chunk 1 -> local Qwen -> chunk JSON + raw response
  +-- Chunk 2 -> local Qwen -> chunk JSON + raw response
  +-- Chunk n -> local Qwen -> chunk JSON + raw response
  |
  v
Merge observations about the same facts and entities within the case
  |
  v
Validate references and evidence -> case_final.json + validation_report.json
```

| Stage | Python module | What it does |
| --- | --- | --- |
| Chunking | [chunking.py](../../pipeline/graph_extraction/chunking.py) | Uses the cleaned export's line breaks and page markers. Splits oversized blocks and overlaps adjacent chunks when a complete preceding block fits. |
| Extraction | [extract.py](../../pipeline/graph_extraction/extract.py) | Sends chunks to Ollama one at a time. Saves every raw reply and checks the JSON schema, IDs and exact quotes before accepting a chunk. |
| Merging | [merge.py](../../pipeline/graph_extraction/merge.py) | Reconciles repeated observations using shared evidence, assigns case-scoped IDs and retains possible duplicates or cross-chunk links for review. |
| Validation | [validate.py](../../pipeline/graph_extraction/validate.py) | Checks required fields, references, case identity and quote locations. Writes the final graph when those checks pass. |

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

Python adds the case ID, chunk ID, source line, page and character offsets
after finding the quote in the block. Offsets are zero-based with exclusive end
positions. Printed page and paragraph numbers are nullable.

## First trial

1. Edit `CASE_PATH` in [run_case.py](../../pipeline/graph_extraction/run_case.py).
   Set it to one cleaned `.txt` path listed in the Fundamental Rights manifest.
   The configured sample is `SLLR-1978-V1-009`. Its docket number is
   `S.C. APPLICATION NO. 17/79`.
2. Keep `STOP_AFTER = "chunks"` and run the script from the repository root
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

5. Set `STOP_AFTER = "validate"` and run the same script. Set it to
   `"extract"` or `"merge"` to stop at either intermediate stage.

The initial settings use 1,250 estimated text tokens per chunk, up to 200 for
overlap, an 8,192-token model context and a 4,096-token output budget. Thinking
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
dataset/fundamental_rights/graph_extraction/<case_id>/
  chunks/                        Readable chunks, metadata and manifest
  raw_outputs/qwen/              Original replies and errors from each attempt
  extracted/                     Accepted chunk JSON with evidence coordinates
  merged/
    case_merged.json
    entity_registry.json
    id_mapping.json
  validated/
    case_final.json
    validation_report.json
  review/
    merge_review.json
  reports/                       Stage status and source/model settings
```

Rerunning with the same settings reuses verified chunks and accepted responses.
Each failed attempt remains available under `raw_outputs/qwen/`. To change the
input or settings for an existing case run, archive its output folder or set
another `CASE_OUTPUT_ROOT`.

## Reading the graph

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
