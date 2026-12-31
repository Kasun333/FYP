# Pipeline versions

What each extraction version does. The scores for each version are in
[extraction_scores.csv](extraction_scores.csv). The full guide to running the
pipeline is [extraction_pipeline.md](extraction_pipeline.md).

**Current version: v20 with `qwen3.5:9b-q4_K_M`.** It is the v16 flow below plus cited case IDs and
sentences without temporary IDs.

## v16 flow

```mermaid
flowchart TD
    A["Cleaned case text"] --> B["Python splits it into chunks<br/>1,250 tokens, up to 200 overlap"]
    B --> C["Python numbers every sentence<br/>Q1, Q2, Q3 ..."]
    C --> D{"Chunk has 900+ tokens?"}
    D -- Yes --> E1["LLM call 1: entities"]
    E1 --> E2["LLM call 2: facts, using those entities"]
    E2 --> E3["LLM call 3: links and citations, using those facts"]
    D -- No --> F["One LLM call for everything"]
    F -- "Fails" --> E1
    E3 --> G["LLM coverage check<br/>finds and adds missing facts"]
    F --> G
    G --> H["Python repairs dates, roles,<br/>provisions and labels"]
    H --> I["Chunk JSON: e1, e2, e3 ..."]
    I --> J["Python merges the chunks"]
    J --> K["Python removes duplicate entities and facts,<br/>then checks each link"]
    K --> L["Full graph<br/>merged/full/case.json"]
    L --> M["Final JSON in the samplecase.json format<br/>merged/case.json"]
    K -. "uncertain records" .-> R["review/ folder"]
    L -.-> S["compare_case.py"]
    T["Trusted reference JSON"] -.-> S
    S -.-> U["Score"]
```

Solid lines run automatically. Dotted lines are for manual review, or run when
a trusted reference exists. Each chunk is processed in turn, and the model does not see results
from earlier chunks.

### What happens to the numbers on case 009

| Record | Sum of chunk JSONs | After merge and duplicate removal |
| --- | ---: | ---: |
| Entities | 36 | 18 |
| Facts | 40 | 34 |
| Relationships | 25 | 15 |

Another 11 relationships were held in `review/relationship_review.json`.

## Version history

All versions used Qwen 3.5 9B Q4 unless the CSV column says otherwise.

| Version | What changed | Result |
| --- | --- | --- |
| v1 | First baseline | Finished case 009 |
| v2 | Numbered passages, so the model cites IDs rather than copying quotes | Finished |
| v3 | Strict checks on attribution and polarity | Failed after 2 of 4 chunks |
| v4 | Offline export of the v2 graph to the final format. No model run | Export only |
| v5 | Model picks the final labels while extracting | Finished |
| v6 | New retry handling | Finished, with every link labelled `LEADS_TO` |
| v7 | v5 prompts, v6 retries, and Python correction of link labels | Finished |
| v8 | Repairs qualifications and fixes fact IDs in descriptions | Finished. Still used by the batch runner |
| v9 | Separate focused requests per record type | Failed in chunk 1 |
| v10 | Cheaper coverage checks | Finished |
| v11 | Restores filing dates and consolidates repeated orders | Finished, but lost links |
| v12 | Large chunks go straight to three calls | Finished with no failed calls, much faster |
| v14 | Entity changes | Failed. Facts hit the output limit |
| v15 | Facts split into small passage windows | Failed. Windows contained only headings |
| **v16** | v12 plus Python enrichment of provisions, instruments and context | **Best on case 009.** Failed on case 010 at chunk 18 |
| v17 | Resumes v16 and splits the fact task when output repeats | Finished case 010 (29 chunks) |
| v18 | The model reviews its own facts and links | Rejected every fact in the last two chunks |
| v19 | Context rules and bounded gap checks, no self-review | Better quotes, weaker links |
| **v20** | v16 extraction, then Python adds cited cases the model missed, gives each an ID and lists it once. It also replaces IDs such as E1 in the sentences with names | See [v20 citations](#v20-citations). Entities, facts and relationships are the same as v16, except for those IDs |

There is no v13 audit in this folder. The code for v17 to v19 is in Git at
`fa8fbd8`.

### v20 citations

The finder was compared with the 236 judgments extracted in Claude Code, which list 2,008 citations. No model was used.
These judgments were also used to improve the finder, so expect a little less on others.

| Check | Result |
| --- | --- |
| Citations found | 93% |
| Listed cases that are also in the Claude Code extraction | 98%. Many of the others are real citations that it missed |
| IDs that are the same as in that extraction | 97.5% of 1,377 |

Judgments from 2015 on have no printed list, so the finder reads the citations in their text. It found 1,451 in the 469
judgments, and 1,153 have an ID. There is no Claude Code extraction to compare these with. All 40 in a random sample looked
like real cases. A case whose reference is only in a footnote is not found.

| Full v20 run with Qwen Q4 | Cited in the text | Qwen alone | v20 |
| --- | ---: | ---: | ---: |
| SLLR-1978-V1-009 | 0 | 0 | 0 |
| SLLR-1995-V1-029 | 6 | 6 | 6 |
| SLLR-2010-V2-002 | 5 | 2 | 5 |
| SLLR-2024-X-sc-fr-412-2015-pdf-7e663c89 | 9 | 0 | 8, the ninth has its reference in a footnote |

The full result for case 009 scored 82 out of 100 in the [v20 source audit](audits/v20-SLLR-1978-V1-009-source-audit.md).

v20 also accepts the case IDs of the judgments from 2015 on. Earlier versions stopped with "Invalid dataset case ID".

A label for the Court's treatment was also tried, with one Qwen request per cited case. On 100 citations that were not
used to write the prompt, it agreed with the Claude Code label 36% of the time. Always writing `REFERRED_TO` gives 34%,
so this step was not added. Treat the labels as unchecked.

### Whole-case links

`case_links.py` was tested with Qwen Q4 on the facts of 6 judgments extracted in Claude Code, which have 177 links.

| Facts asked about per request | Proposed links that match | Known links found | F1 |
| --- | ---: | ---: | ---: |
| All | 48% | 23% | 31% |
| 4 | 34% | 31% | 32% |

These are the results after the Python rules. With all facts in one request, 19 of 24 PRECEDES links matched, but only
17 of 47 SUPPORTS links. One fact per request was stopped after 4 cases, with 25% matching. The known links are not a
complete list, so some of the others can be right. The step stays off, and case 009 was not run with it.

## Running every model on one case

`run_all_models.py` runs the v16 flow above once per model.

```mermaid
flowchart TD
    A["run_all_models.py"] --> B["Read .env and find the API keys"]
    B --> C["API models, all at the same time"]
    C --> C1["Gemini"]
    C --> C2["ChatGPT"]
    C --> C3["Claude"]
    C --> C4["Modal"]
    C1 & C2 & C3 & C4 --> D["Local model 1"]
    D --> E["Local model 2, and so on"]
    E --> F["Results"]
    F --> G["extracted_cases/version/case/<br/>one JSON per model"]
    F --> H["extraction_scores.csv"]
```

The files and the CSV are saved after each model finishes.

1. Install the dependencies once:
   `pipeline\graph_extraction\.venv\Scripts\python.exe -m pip install -r pipeline\graph_extraction\model_api\requirements.txt`
2. Add the keys you have to `pipeline/graph_extraction/.env`, using the names in
   [`.env.example`](../../pipeline/graph_extraction/.env.example). A provider without a key is skipped.
   `GEMINI_MODEL`, `OPENAI_MODEL` and `ANTHROPIC_MODEL` accept several names separated by commas.
3. Set the case in `CASE_PATH` in `run_case.py`, or pass `--case`.
4. Set the local models in `LOCAL_MODELS` in `run_all_models.py`. The list can be empty.
5. Check what would run, then run it:

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_all_models.py --dry-run
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_all_models.py
```

- API runs send the judgment to that provider and are charged to your account.
- If one model fails, the others continue. Run the same command again to resume.
- Each model has its own run folder, such as `runs/v20-claude-opus-5-6/`.
  Qwen Q4 uses `runs/v20/`.
- The final graphs are copied to
  `dataset/fundamental_rights/graph_extraction/extracted_cases/<version>/<case_id>/`.
  Gemini, ChatGPT and Claude each have a folder inside it. See the [folder layout](scripts_guide.md#where-the-results-are).
  Git ignores that folder.
- After changing the pipeline, pass a new label such as `--version v21`.

## Full case with one prompt

`run_full_case.py` is a separate method for the API models. It sends the whole
judgment once, with one prompt, and has no chunks, merge or coverage check.

```mermaid
flowchart LR
    A["Whole judgment"] --> C["Gemini, ChatGPT, Claude and Modal<br/>at the same time, one request each"]
    B["prompts/full_case/prompt_1.txt"] --> C
    C --> D["Python checks every quote,<br/>adds page numbers and validates the format"]
    D --> E["full_cases/prompt_1/case/<br/>one JSON per model"]
    D --> F["full_case_scores.csv"]
```

```powershell
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_full_case.py --dry-run
pipeline\graph_extraction\.venv\Scripts\python.exe pipeline\graph_extraction\run_full_case.py
```

- It uses the same `.env` keys and the same `CASE_PATH` as the chunk pipeline. `--case` selects another judgment.
- Each answer is saved. Running the same prompt and case again makes no new request.
- To try another prompt, save it as `prompt_2.txt` in
  [`prompts/full_case/`](../../pipeline/graph_extraction/prompts/full_case/) and pass `--prompt prompt_2`.
  Editing a prompt that already has results is refused, so each CSV row keeps its meaning.
- An invalid answer is retried once, which is charged. An answer that reaches the output limit is not retried.
- The results are in `dataset/fundamental_rights/graph_extraction/full_cases/`. Git ignores that folder.

`full_case_scores.csv` is created by the first successful run. It has one row per
prompt and case, and one column per model. `E20 F50 R30 C2` means 20 entities,
50 facts, 30 relationships and 2 citations. The `expert` column stays empty until
someone has checked the case by hand.

These graphs are a provisional reference, not ground truth. `reports/full_case_report.json`
in the run folder lists quotes that are not in the judgment. A graph with such a
quote is marked as not ready for Neo4j.

Comparing the chunked graphs with the full-case graphs is the next step, and is not built yet.

## Scoring against a trusted extraction

Save the trusted JSON, in the `samplecase.json` format, as
`knowledge_graph/graph_extraction/references/<case_id>.json`. The runner then adds the `_f1`
rows and writes the matched pairs to `reports/reference_comparison.json`.

| Record | Counts as a match when |
| --- | --- |
| Entity | The names are nearly the same. Numbers must be identical, so Article 12(1) does not match 12(2) |
| Fact | The wording and the quoted evidence overlap enough (0.45 or more). Opposite wording, such as "granted" and "did not grant", never matches |
| Relationship | Both facts match, in the same direction, with the same type |
| Citation | The case titles are nearly the same |

Each record can match once, so repeated facts lower the score. F1 is 1 for full
agreement and 0 for none.

The fact score compares words, not legal meaning. It can miss a paraphrase that
uses different words and quotes a different sentence. Read `matched_pairs` and
`near_misses_for_review` before reporting a score. The 0.45 limit was set on
`samplecase.json`, where no two different facts reached it, and on 11 test
paraphrases. It has not been tested on a second model's extraction yet.

## Using the CSV

Each case has six rows per version, and each model has a column. Cases with a
trusted reference also have `_f1` rows.

| Score | Meaning |
| --- | --- |
| `entities`, `facts`, `relationships`, `citations` | Number of records in the final JSON |
| `relationships_supported` | Relationships a manual audit found fully supported by the judgment |
| `minutes` | Total run time, including resumed runs |
| `entities_f1`, `facts_f1`, `relationships_f1`, `citations_f1` | Agreement with the trusted reference, from 0 to 1 |

- An empty cell means not run or not measured. `0` means measured, and none found.
- `run_all_models.py` fills in everything except `relationships_supported`, which needs a manual audit.
- It never replaces a count or time that is already filled in. It prints the difference instead.
  Clear the cell first if you want the new value. The `_f1` rows are always updated.
- It renames an empty `(model name)` column to the exact model, and adds a column for each further model.
- Close the CSV in Excel before a run. If it was open, run the command again to save the scores.
- `trusted_reference` for case 009 is the proposed manual count in the
  [source inventory](audits/SLLR-1978-V1-009-source-inventory.md), using its 21 core entities.
  For SLLR-2013-V1-P0367 it is the count in `samplecase.json`.
- v1 to v6 are left out because the audits do not record all their counts.
  Failed runs are listed only in the table above.
- v17 on case 010 has no time because it resumed a v16 run.

**A higher count is not a better score.** On case 009 Nemotron produced 64 facts
and Qwen Q4 produced 34, but Nemotron repeated facts and had fewer supported links.
Compare counts with `trusted_reference` and `relationships_supported`.

## Next experiments

Proposed on 24 December 2026, starting from v16. Only the first is built.

| Order | Change | Evidence for it |
| ---: | --- | --- |
| 1 | Done: `compare_case.py` accepts the `samplecase.json` format and matches reworded facts | It used to reject the format, and paraphrases scored zero |
| 2 | Split a chunk's fact request when it hits the output limit, as v17 did | v16 stopped at chunk 18 of case 010. The median case is 7 chunks and the longest is 104 |
| 3 | Give each chunk the case parties and the entities already found | Chunks currently start blind. Case 009 went from 36 entities to 18 after duplicates were removed |
| 4 | Tried, not good enough, off: `case_links.py` links facts across the whole case after the merge. See [whole-case links](#whole-case-links) | 0 of 15 final links on case 009 join facts from different chunks. 48 candidate pairs were left for review |
| 5 | Ask for entity types and predicates in the sample's style | v16 passes the validator, but writes `held` and `person` where the sample has `DECIDED_NOT_TO_EXTEND` and a descriptive type |

Useful test set: cases 006, 009 and 013 (3 to 4 chunks each) and
SLLR-2013-V1-P0367 (17 chunks), which already has a JSON in the target format.

Avoid having the 9B model veto its own facts. v18 tried that and lost the ending of the judgment.

For Nemotron, raise `GAP_TOKENS` above 384 first. In a small test on 24 December
it kept thinking with `think: false`, used all 384 tokens and returned no answer.

## Adding a version

1. Change one thing, and choose a new `RUN_VERSION`.
2. Run the same cases as the previous version.
3. Add a row to the version history, and update the flow if a step changed.
4. Run `run_all_models.py --version <label>` to add its rows to the CSV.
