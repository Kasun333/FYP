# Legal Lens knowledge graph pipeline

The pipeline turns a cleaned Sri Lankan Supreme Court Fundamental Rights judgment into a case graph with entities,
facts, relationships and citations. Every record has a quote from the judgment.

To choose a script, see the [scripts guide](scripts_guide.md). This page explains what happens inside.

## The whole pipeline

```mermaid
flowchart LR
    A["Judgment text<br/>.txt"] --> B["1. extract<br/>Qwen and Python"]
    B --> C["2. validate<br/>validator.py"]
    C --> D["3. database<br/>Legal-BERT embeddings,<br/>then Neo4j"]
```

`run_pipeline.py` runs one case and `run_pipeline_batch.py` runs the cases that are not in the CSV yet. `STOP_AFTER`
sets the last stage. It is `extract` for now, because LLM cases need [their own database](scripts_guide.md#database-for-llm-cases).

## Stage 1: extraction (v20)

```mermaid
flowchart TD
    A["Judgment text"] --> B["Python splits it into chunks<br/>and numbers the sentences Q1, Q2, Q3"]
    B --> C["Qwen reads one chunk at a time"]
    C --> C1["Entities"] --> C2["Facts, using those entities"] --> C3["Links and citations, using those facts"]
    C3 --> D["Qwen checks the chunk for missing facts"]
    D --> E["Python repairs dates, roles, laws and labels"]
    E --> F["Python merges all chunks<br/>and removes duplicates"]
    F --> G["Python checks every link"]
    G --> H["Python finds cited cases<br/>and gives them IDs"]
    H --> I["Python checks the result<br/>against the Neo4j format"]
    I --> J["Final case JSON"]
```

| Step | Who does it | Script |
| --- | --- | --- |
| Split into chunks of up to 1,250 tokens, with up to 200 repeated from the previous chunk | Python | `chunking.py` |
| Extract entities, facts, links and citations | Qwen | `extract.py`, `case_pipeline.py` |
| Look for facts that were missed | Qwen | `case_pipeline.py` |
| Replace the Q numbers with exact quotes and pages | Python | `validate.py` |
| Replace IDs such as E1 in the sentences with names | Python | `description_ids.py` |
| Merge the chunks and remove duplicates | Python | `merge.py`, `case_pipeline.py` |
| Find cited cases that Qwen missed | Python | `citation_finder.py` |
| Give each cited case an ID | Python | `citation_ids.py` |
| Write and check the final JSON | Python | `export_case.py` |

- Qwen never writes a quote. It gives a sentence number, and Python copies the sentence.
- Each chunk numbers its own entities, and the merge gives them new numbers. So "the petitioner (E1)" becomes "the
  petitioner", and "the arrest of E1" gets the name. An ID that is also printed in that chunk, such as an exhibit, is kept
  and listed in `pipeline_report.json` under `description_ids_to_check`.
- A chunk under 900 tokens starts with one request for everything instead of three.
- Every accepted answer is saved, so a stopped run continues where it was.

## How a cited case gets its ID

Qwen does not choose the ID. Python does this after all chunks are merged.

```mermaid
flowchart TD
    A["Citations from Qwen"] --> C["One list of cited cases"]
    B["Citations that Python reads from the text:<br/>the 'Cases referred to' list, and<br/>'A v. B' followed by a reference"] --> C
    C --> D1{"1. Checked by hand before?"}
    D1 -- Yes --> Z["Use that ID"]
    D1 -- No --> D2{"2. Reviewed link for this judgment?"}
    D2 -- Yes --> Z
    D2 -- No --> D3{"3. Sri Lanka Law Reports page<br/>in our phonebook, with the same name?"}
    D3 -- Yes --> Z
    D3 -- No --> D4{"4. Another known law report?"}
    D4 -- Yes --> Y["Build the ID from the reference"]
    D4 -- No --> D5{"5. Court case number<br/>of one of our judgments?"}
    D5 -- Yes --> Z
    D5 -- No --> X["No ID: null, and listed for a person to check"]
```

| Step | Looks in | Size on 30 December 2026 | Example |
| --- | --- | ---: | --- |
| 1 | `confirmed_citations.csv`, checked by hand | 225 rows | Ireland v. United Kingdom → `ECHR-5310-71` |
| 2 | `case_citations.csv`, links already matched or reviewed for the same judgment | 1,352 links with an ID | Gamaethige vs. Siriwardene, name only → `SLLR-1988-V1-036` |
| 3 | `case_identifiers.csv`, report pages of Sri Lankan cases | 2,995 cases | [1988] 1 S.L.R. 384 → `SLLR-1988-V1-036` |
| 4 | Nothing. The reference itself becomes the ID | | (1974) 78 NLR 123 → `NLR-78-123` |
| 5 | Court case numbers of our 813 judgments | 772 numbers | S.C.F.R. 362/2017 → `SLLR-2018-X-scfr-362-2017-8658f414` |

- Step 2 is used for a Sri Lanka Law Reports reference, or a name without a reference.
- Steps 3 and 5 also compare the names of the parties, so a misprinted number does not give another case's ID.
- A Sri Lanka Law Reports page that is not in step 3 gets no ID. Steps 4 and 5 are only for other references.
- If the judgment gives the full reference once and only the name later, both become one citation with the same ID.
- An ID is not used if Qwen's reference has a number that is not printed in the judgment, or if the scan broke a number.

### Is it a phonebook?

Yes. Steps 1, 2, 3 and 5 are lookups in lists that were made **before** the extraction. Step 4 needs no list.

The phonebook does **not** grow by itself. When no ID is found, the citation is kept with its name, `cited_case_id` stays
`null`, and the reason goes to `citations_to_check` in the case's `reports/pipeline_report.json`. The next run gives the
same result until a person adds the answer. An automatic guess could link two different cases.

```mermaid
flowchart LR
    A["No ID found"] --> B["Listed in<br/>citations_to_check"]
    B --> C["A person checks it"]
    C --> D["Add a row to<br/>confirmed_citations.csv"]
    D --> E["Run the case again:<br/>step 1 finds it"]
```

A row in [`confirmed_citations.csv`](confirmed_citations.csv) has these columns:

| Column | What to write |
| --- | --- |
| `source_case_id` | The judgment that cites the case, or `ANY` for every judgment |
| `case_name` | The cited name, as printed |
| `cited_case_id` | The correct ID |
| `confirmed_reference` | The correct reference |
| `checked_in`, `source`, `note` | Where it was checked, for the record |

Running the case again reuses Qwen's saved answers, so it takes seconds.

In Neo4j, a cited case with an ID links to that case's node. If that case is not imported yet, a placeholder is made and
filled in later. A cited case without an ID becomes a separate `CaseReference` node.

## Details of the extraction

### How Qwen receives a chunk

The default single-case runner uses **v20**, which extracts in the same way as v16. At 900 estimated tokens or more,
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

### Batch extraction with v8

The v8 batch first asks for all four record types in one response using the
[extraction prompt](../../pipeline/graph_extraction/prompts/extract_passages_v1.txt)
and [label rules](../../pipeline/graph_extraction/prompts/final_json_labels_v5.txt).
It can fall back to three requests after a failure. It then checks selected
passages for missing facts. In the [v8 audit](audits/v8-batch-source-audit.md),
case 010 exhausted the facts output budget and case 012 reused an existing
fact ID during coverage review.

### Example request

The [record prompt](../../pipeline/graph_extraction/prompts/extract_by_record_v1.txt)
and [label rules](../../pipeline/graph_extraction/prompts/final_json_labels_v5.txt)
form the system message. Each record request includes the numbered passages
and a task. The facts request includes the accepted entities. The links request
includes the accepted facts. Python checks each reply against its schema.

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
  "task": "facts"
}
```

The first proposition belongs to the applicant (`PETITIONER_ALLEGATION`, `Q1`).
The second belongs to the court (`COURT_FINDING`, `Q2`). The relationship pass
can connect the two facts with `CONTRADICTS`. Python replaces the Q IDs with
verbatim passages and source coordinates. The compact export records one
excerpt per fact, and the full graph retains all its passages.

[Chunking](../../pipeline/graph_extraction/chunking.py) uses line breaks and
page markers. [Case processing](../../pipeline/graph_extraction/case_pipeline.py)
uses the shared [Ollama client](../../pipeline/graph_extraction/extract.py).
The [Python merger](../../pipeline/graph_extraction/merge.py) reconciles records
across overlapping chunks when their evidence and identifying fields match.
It keeps ambiguous records for review.

### Independent validation after extraction

The merged JSON is the local model's output for comparison. Separately, a second
model such as ChatGPT reads the same cleaned judgment and produces its own case
JSON using the same schema and extraction instructions. Give the second model
only the judgment and instructions so its extraction is independent of Qwen's.

Check that JSON against the judgment, then save it as
`knowledge_graph/graph_extraction/references/<case_id>.json`. Every model's run uses that file.
A `reference/case_reference.json` inside a case folder takes priority for that run.

The reference uses the same format as `samplecase.json`, and can choose its own
entity and fact IDs. The comparison reads these fields and accepts extra ones.
Use an empty array for a category with no records.

| Array | Required fields | Also compared when present |
| --- | --- | --- |
| `entities` | `entity_id`, `name` | `aliases`, `canonical_entity_type` |
| `facts` | `fact_id`, `description`, `participants` (each with `entity_id`), `source` with verbatim `evidence_text` | `legal_status` |
| `fact_relationships` | `source_fact_id`, `target_fact_id`, `raw_relationship` | `relationship_type` |
| `citations` | `cited_case_title` | `citation_treatment` |

Run the comparison when both files are ready. For the default sample case:

```powershell
python .\pipeline\graph_extraction\compare_case.py
```

For another run, pass its case folder as the argument. Use `--reference` for a
trusted file saved elsewhere. The report is `reports/reference_comparison.json`.

The matching rules and their limits are in
[Scoring against a trusted extraction](pipeline_versions.md#scoring-against-a-trusted-extraction).
Each category reports precision (matches / local count), recall (matches /
reference count), and F1 (twice the matches / combined count). The overall
score uses counts pooled across categories. Undefined values are null. Matched
pairs and difference lists use zero-based positions in the input arrays.
The score measures agreement with the supplied reference.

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

## Run one case step by step

1. Edit `CASE_PATH` in [run_case.py](../../pipeline/graph_extraction/run_case.py).
   Set it to one cleaned `.txt` path listed in the Fundamental Rights manifest.
   You can also give the file with `--case`.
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

5. Set `STOP_AFTER = "merge"` and `RUN_VERSION = "v20"` to produce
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
    case_reference.json          Optional reference for this run only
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

Keep `RUN_VERSION = "v20"` to resume. For a fresh trial or a prompt change,
use a label beginning with `v20-`, such as `v20-trial2`. Each version
stores its own JSON, replies and reports. The original passage-first run is
archived as `v2`. To compare it after adding its reference JSON, run

```powershell
python .\pipeline\graph_extraction\compare_case.py .\dataset\fundamental_rights\graph_extraction\runs\v2\SLLR-1978-V1-009
```

### Recovery within a v16 chunk

If the combined request fails with a recoverable error, Python retries the
chunk in three steps covering entities, facts and links. Each step receives
the full chunk. The v16 runner does not split a failed facts request into
smaller windows. Earlier experiments are archived in Git at `fa8fbd8`.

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
attribution and polarity. The comparison script reads the final JSON. The ID mapping and any wording-based label warnings are recorded in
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

In v16, Python checks the extracted relationships after merging.
For SLLR-1978-V1-009, check both the hypothetical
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
stated treatment and a case ID from the [steps above](#how-a-cited-case-gets-its-id).

The merger retains possible duplicates when evidence for identity is
insufficient. Review those candidates and proposed links across chunk
boundaries in `review/merge_review.json`. Set
`VERIFY_CROSS_CHUNK_LINKS = True` before the first merge to have Qwen evaluate
these links using quoted evidence. Structural validation checks schema and
traceability. Comparing the extracted legal meaning with the source judgment
is a separate manual step.
