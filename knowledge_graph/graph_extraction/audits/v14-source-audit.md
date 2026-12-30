# V14 compared with v8 and v12

**SLLR-1978-V1-009 · Adiapathan v. Attorney-General & Another · 15 December 2026**

**Keep v12 as the working baseline.** V14 found all eight selected first-chunk entities, including the cheque. Its two fact requests both exhausted their output budgets. It spent 15m 01.16s without completing a chunk, already 41.9% longer than v12 took to finish the judgment. No v14 graph exists to validate.

## Run performance

| Measure | v8 | v12 | v14 |
| --- | ---: | ---: | ---: |
| Text chunks created | 4/4 (100%) | 4/4 (100%) | 4/4 (100%) |
| Complete chunk extractions | 4/4 (100%) | 4/4 (100%) | 0/4 (0%) |
| Accepted replies | 10/11 (90.9%) | 15/15 (100%) | 1/3 (33.3%) |
| Failed attempts | 1/11 (9.1%) | 0/15 (0%) | 2/3 (66.7%) |
| Recovery | Chunk 3 split by record type | None needed | One larger fact retry, failed |
| Prompt / generated tokens | 26,149 / 29,519 | 32,199 / 16,070 | 9,421 / 23,130 |
| Ollama time on rejected replies | 4m 47.66s | 0s | 13m 14.08s |
| Extraction | 18m 29.06s | 10m 34.47s | 15m 01.11s incomplete |
| Total elapsed | 18m 29.24s | **10m 34.85s** | 15m 01.16s to failure |

V12 finished 42.8% faster than v8. V14 spent 88.1% of elapsed time and 89.5% of generated tokens on rejected replies. The 33.3% acceptance rate measures request completion only. A full-run time for v14 cannot be inferred.

## Final graph scorecard

N/A means the relevant output was never produced. V14 stopped before coverage, relationships, prior-case citations, consolidation and export. Assigning zero accuracy to these stages would misrepresent the failure.

| Check | v8 | v12 | v14 |
| --- | ---: | ---: | ---: |
| Full and compact JSON schema passes | 2/2 (100%) | 2/2 (100%) | N/A |
| Final records preserved in compact export | 128/128 (100%) | 66/66 (100%) | N/A |
| Entities / facts / links / citations | 32 / 59 / 37 / 0 | 17 / 33 / 16 / 0 | N/A |
| Key entity presence | 8/10 (80%) | 8/10 (80%) | N/A |
| Principal parties represented once | 0/3 (0%) | 3/3 (100%) | N/A |
| Repeated fact topics represented once | 0/6 (0%) | 5/6 (83.3%) | N/A |
| Fully covered fact topics | 11/12 (91.7%) | 11/12 (91.7%) | N/A |
| Weighted fact coverage | 11.5/12 (95.8%) | 11.5/12 (95.8%) | N/A |
| Original target passages cited by facts | 20/20 (100%) | 17/20 (85%) | N/A |
| Petitioner submissions attributed correctly | 2/2 (100%) | 2/2 (100%) | N/A |
| Affidavit attributed to respondent | 1/1 (100%) | 1/1 (100%) | N/A |
| Sender and adviser correctly identified | 2/2 (100%) | 2/2 (100%) | N/A |
| Selected relationships present | 7/7 (100%) | 7/7 (100%) | N/A |
| Fully supported exported relationships | 11/37 (29.7%) | 11/16 (68.8%) | N/A |
| Weighted relationship quality | 60.8% | 84.4% | N/A |
| Correct absence of prior-case citations | 1/1 (100%) | 1/1 (100%) | N/A |

The judgment cites no earlier decisions. The citation check measures absence of false positives in one case. Citation recall is undefined here. Constitutional provisions are entities.

## What v14 did extract

The [accepted entity stage](../../../dataset/fundamental_rights/graph_extraction/runs/v14/SLLR-1978-V1-009/extracted/stages/chunk_0001_entities.json) contained **24/24 schema-valid entities (100%)**. All **59/59 evidence spans (100%)** matched the original text at their recorded offsets. This checks structure and provenance only.

For a like-for-like look at [chunk 1](../../../dataset/fundamental_rights/graph_extraction/runs/v14/SLLR-1978-V1-009/chunks/chunk_0001.txt), I checked eight explicit names or objects from the earlier checklist. I counted a matching name or alias once, regardless of classification. V8 and v12 use their saved first-chunk records. V14 uses its intermediate entity stage.

| First-chunk entity group | v8 | v12 | v14 |
| --- | ---: | ---: | ---: |
| Adiapathan, Attorney-General, EPF Superintendent | 3/3 | 3/3 | 3/3 |
| Central Bank and Supreme Court | 0/2 | 2/2 | 2/2 |
| Article 126 and Article 22(2)(a) | 2/2 | 0/2 | 2/2 |
| Cheque | 1/1 | 0/1 | 1/1 |
| **Selected presence** | **6/8 (75%)** | **5/8 (62.5%)** | **8/8 (100%)** |

This subset excludes the separate EPF institution and Article 22(2)(c). V14's E24 denotes benefits. It does not establish a separate EPF institution. Article 22(2)(c) is discussed later. V14 labeled the Supreme Court E5 as ORGANIZATION despite the more precise COURT type. Line 21's K.M.M.B. Kutatunga was split into E13 and E14. E15 and E17 also treat counsel titles as separate people. The merge never had a chance to reconcile them.

## Why the fact stage failed

I decoded only complete leading objects inside each truncated Ollama message for diagnosis. Neither message supplied a complete fact array. Draft IDs are local to each attempt. The counts must not be combined or imported as accepted facts.

| First-chunk facts | [Initial reply](../../../dataset/fundamental_rights/graph_extraction/runs/v14/SLLR-1978-V1-009/raw_outputs/qwen/chunk_0001_facts/a01c6a0ba5cf41d6a907fb5882fc4d42.json) | [Retry](../../../dataset/fundamental_rights/graph_extraction/runs/v14/SLLR-1978-V1-009/raw_outputs/qwen/chunk_0001_facts/00b8551a86e5484dbcf2d6c500677c11.json) |
| --- | ---: | ---: |
| Output budget consumed | 8,192/8,192 (100%) | 12,516/12,516 (100%) |
| Stop reason | length | length |
| Complete leading objects | 30 | 46 |
| Repeated descriptions beyond first occurrence | 2/30 (6.7%) | 2/46 (4.3%) |
| Two petitioner arguments correctly attributed | F3, F4 (100%) | F2, F3 (100%) |
| Enclosure holding attributed to court | F8 (100%) | F4 (100%) |

- **Repetition.** The first draft repeats the Sinhala cheque and inability to read Sinhala in F20/F29 and F22/F30. The retry repeats the judges' attendance in F14/F45 and F15/F46. These exact-text counts miss paraphrases. Both drafts also restate parts of earlier compound facts. V8 and v12 accepted 17 and 9 facts respectively for this chunk.
- **Wrong participant.** The first draft uses E24 (benefits) for the cheque in F6, F8, F20, F21, F23 and F27–F29. E23 is the cheque. The retry uses E23 for that role. Both IDs exist, so checking ID existence alone would miss this error.
- **Meaning.** Initial F26 describes receipt of payment. Line 25 distinguishes entitlement to payment from receiving a cheque that was returned. Both drafts classify the filing itself as a petitioner allegation in F1. The procedural event should be distinguished from the requested remedy.
- **Missing material.** No fact was accepted. The later filing date, affidavit, endorsement condition and absence of proof, dismissal and costs were never tested. The trace establishes an output limit and repeated generation. It cannot isolate which prompt change caused the behavior.

## Remaining gaps and next test

V8 missed separate Central Bank and Supreme Court nodes and only partly covered the regional proviso. It captured the immediate-payment condition but introduced an erroneous March cheque. V12 omitted standalone cheque and Article 22(2)(c) nodes, the immediate-payment condition, the respondent's distinct argument on lines 38–39 and the currency analogy as a separate fact. Both leave the judgment date blank despite line 23.

V12 still duplicates the enclosure holding in F4/F21. It preserves the endorsement qualification in F29 and the affidavit roles in F15. Its five partial links include two bare concurrences treated as reasons for dismissal. V8 used 24 LEADS_TO links and one CAUSES link. Both versions have 11 fully supported links.

**Recommended experiment.** Keep v12's fact stage as a control and test v14's entity changes independently. On a length failure, split the requested facts by passage range with adjacent context and a shared entity list. Require each fact to originate in its assigned range. Check participant names against their roles before linking. Compare completed outputs on this judgment and a citation-bearing case before changing the batch.

## Evidence and scoring

I compared the [judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt), [v14 run report](../../../dataset/fundamental_rights/graph_extraction/runs/v14/SLLR-1978-V1-009/reports/pipeline_report.json) and archived replies. All three source hashes matched and all four chunk files were identical across versions. I rechecked both saved graphs for v8 and v12 against EXPORT_SCHEMA and TARGET_GROUNDED_SCHEMA, checked references and compared array counts. All passed.

The final semantic scores and export-preservation checks come from the [v12 comparison and linked evidence](v12-source-audit.md) and [v8 audit](v8-source-audit.md). Weighted checks award 1 for full support, 0.5 for partial and 0 for missing or unsupported items. These are selected checks on one judgment. No independent reference graph or overall accuracy score was used. No extraction was rerun.
