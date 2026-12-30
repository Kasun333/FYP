# V15 audit against v8, v10, v12 and v14

**SLLR-1978-V1-009 · Adiapathan v. Attorney-General & Another · 15 December 2026**

**Keep v12 as the working baseline.** It completed the case in 10m 34.85s with all seven tracked relationships. V10 found all ten selected entities. V15 spent 21m 25.14s on part of chunk 1. Its 18 replies all ended normally, yet nine failed the target-passage check. The accepted drafts also include unsupported claims. There is no v15 merged JSON.

## Completion, retries and runtime

| Measure | v8 | v10 | v12 | v14 | v15 |
|---|---:|---:|---:|---:|---:|
| Complete extractions out of four chunks | 100% | 100% | 100% | 0% | 0% |
| Accepted replies | 10/11 (90.9%) | 11/12 (91.7%) | 15/15 (100%) | 1/3 (33.3%) | 9/18 (50%) |
| Failed replies | 9.1% | 8.3% | 0% | 66.7% | 50% |
| Elapsed | 18m 29.24s | 19m 20.15s | **10m 34.85s** | 14m 31.27s to failure | 21m 25.14s to failure |

V15 took 15.9% longer than v8, 10.8% longer than v10 and 102.4% longer than v12 before stopping. The [latest v14 run](../../../dataset/fundamental_rights/graph_extraction/runs/v14/SLLR-1978-V1-009/reports/pipeline_report.json) supersedes the 15m 01.16s run in the [earlier report](v14-source-audit.md). Both v14 runs hit output limits. No full runtime can be predicted for either incomplete version.

V8 and v10 each recovered one failed chunk using separate record requests. V12 had no failures. V14 retried the same fact task once with a larger budget. V15 made **one entity call and 17 distinct fact requests**. There were no same-window retries. Eight rejected windows split, one accepted window split at the 12-fact ceiling, and the ninth rejection stopped on a single passage.

## First-chunk entity comparison

| Selected nodes present | v8 | v10 | v12 | v14 | v15 |
|---|---:|---:|---:|---:|---:|
| Adiapathan, Attorney-General, EPF Superintendent | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Central Bank and Supreme Court | 0/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| Articles 22(2)(a) and 126 | 2/2 | 0/2 | 0/2 | 2/2 | 0/2 |
| Cheque | 1/1 | 0/1 | 0/1 | 1/1 | 1/1 |
| **Presence** | **75%** | **62.5%** | **62.5%** | **100%** | **75%** |

This is the v14 eight-node checklist, scored by name or alias. Completed versions use chunk 1 records. V14 and v15 use the saved model stage before Python adds missing nodes. V15 Q1 draft facts mention both articles, consistent with later enrichment, but no finished chunk proves final retention.

The [v15 entity stage](../../../dataset/fundamental_rights/graph_extraction/runs/v15/SLLR-1978-V1-009/extracted/stages/chunk_0001_entities.json) passed the entity schema for 18/18 rows and matched 51/51 evidence spans at their source offsets. E4 correctly uses COURT. E12 and E13 still split one counsel, K.M.M.B. Kutatunga, into initials and surname. E18 names the cheque. These structural checks cannot establish that every entity is correctly identified.

## Why the fact stage failed

1. **The split isolated headings.** The [first chunk](../../../dataset/fundamental_rights/graph_extraction/runs/v15/SLLR-1978-V1-009/chunks/chunk_0001.txt) contains 38 indexed passages before any trailing-fragment deferral. Q1 is “ADIAPATHAN” and Q2 is “v.”. Combined, those two windows produced 40 of 58 accepted draft rows (69.0%). The full entity list remained visible in each request.
2. **Valid IDs concealed unsupported assertions.** All 19 [Q2 rows](../../../dataset/fundamental_rights/graph_extraction/runs/v15/SLLR-1978-V1-009/extracted/stages/chunk_0001_facts_Q2_Q2.json) cite only “v.”. That text supports **0/19 (0%)** of their descriptions. F6 calls petitioner's counsel the petitioner and F14 calls the Central Bank the petitioner. Line 20 of the [judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt) identifies the actual counsel. Q1 F8–F11 also describe counsel as parties or witnesses. This is consistent with generating claims from the entity list.
3. **The rejected rows had more than an ordering problem.** Of 69 fact objects in nine rejected replies, 24 (34.8%) cited a neighboring passage first. All 24 entirely omitted their target from the fact source array. Reordering those IDs would fix none. The other 45 rows were rejected with their windows and have no guarantee of factual support.
4. **The final [Q10 reply](../../../dataset/fundamental_rights/graph_extraction/runs/v15/SLLR-1978-V1-009/raw_outputs/qwen/chunk_0001_facts_Q10_Q10/5122c9a26ad8423f83a2b9076feaa9b1.json) exhausted the split strategy.** Q10 reads “Constitution of Sri Lanka (1978).” Eight of ten rows cite only Q9, the hearing dates. Even F1, which cites Q10, describes the bench. A single target could not split further.

### Draft quality and cost

- Seven accepted fact windows covering Q1–Q9 contain **58 rows** before deduplication. This excludes the superseded Q1–Q8 parent. All 58 passed the grounded fact record schema and all 59 fact-level evidence spans matched the text. These percentages measure structure and location only.
- **7/58 (12.1%)** descriptions repeat earlier wording exactly. **3/58 (5.2%)** rows are identical after removing fact IDs. The Q3–Q4 window repeats its first three descriptions as F4–F6. The final merge never ran, so these are draft counts.
- The run used 33,729 prompt and 33,967 generated tokens. Failed requests consumed 17,450 generated tokens (51.4%) and 10m 51.85s (50.7% of elapsed time). Including the superseded parent brings that time to 12m 22.43s (57.8%).
- No complete fact inventory reached coverage or linking. The filing date, affidavit roles, endorsement qualification, dismissal and costs cannot be scored for v15. No final citation list exists.

## Completed graph comparison

N/A means no final output. Missing output does not establish zero semantic accuracy.

| Check | v8 | v10 | v12 | v14 | v15 |
|---|---:|---:|---:|---:|---:|
| Full and compact schemas | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) | N/A | N/A |
| Entities / facts / links / citations | 32 / 59 / 37 / 0 | 30 / 61 / 31 / 0 | 17 / 33 / 16 / 0 | N/A | N/A |
| Final records exported | 128/128 (100%) | 122/122 (100%) | 66/66 (100%) | N/A | N/A |
| Ten key entities present | 80% | **100%** | 80% | N/A | N/A |
| Three principal parties represented once | 0% | 0% | **100%** | N/A | N/A |
| Six repeated propositions represented once | 0% | 0% | **83.3%** | N/A | N/A |
| Weighted fact coverage | 95.8% | 95.8% | 95.8% | N/A | N/A |
| Original 20 target passages cited by facts | 100% | 90% | 85% | N/A | N/A |
| Two petitioner arguments attributed correctly | 100% | 100% | 100% | N/A | N/A |
| Sender and adviser correctly identified | 100% | 50% | 100% | N/A | N/A |
| Seven tracked relationships present | 100% | 100% | 100% | N/A | N/A |
| Fully supported links | 11/37 (29.7%) | 10/31 (32.3%) | 11/16 (68.8%) | N/A | N/A |
| Weighted relationship quality | 60.8% | 56.5% | **84.4%** | N/A | N/A |
| Correct absence of prior cases | 1/1 (100%) | 1/1 (100%) | 1/1 (100%) | N/A | N/A |

All three completed versions cover 11 of 12 fact topics fully and one partially. V8 weakens the regional proviso, v10 omits the filing date and confuses sender and adviser, and v12 misses the immediate-payment condition. V12 also misses the respondent's separate argument and repeats the enclosure holding. The judgment contains no prior-case citations, so citation recall needs a different judgment.

## Recommendation and method

Return to v12's full-chunk fact request. Keep entity extraction separate. At the next test, group captions and appearances as metadata, allow an empty fact list, and limit the visible entity list to relevant names and roles. Split only after a genuine size failure, keeping sentences with their supporting context. For evidence mismatches, review the individual row and preserve independently supported rows. Never force a target ID onto an unrelated claim.

I inspected the [run report](../../../dataset/fundamental_rights/graph_extraction/runs/v15/SLLR-1978-V1-009/reports/pipeline_report.json), raw replies and stage caches. The five source hashes and corresponding chunk texts matched. I rechecked both saved schemas, reference integrity and array counts for v8, v10 and v12. Semantic scores and projection checks follow the [v12 audit](v12-source-audit.md), with full, partial and unsupported items weighted 1, 0.5 and 0. The checks cover one judgment and selected propositions. No extraction was rerun.
