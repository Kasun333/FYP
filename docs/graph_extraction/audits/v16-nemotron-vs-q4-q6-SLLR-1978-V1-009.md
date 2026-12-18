# Case 009 · Nemotron E4B versus Qwen 3.5 9B Q4 and Q6

**SLLR-1978-V1-009 · Adiapathan v. Attorney-General & Another · v16 · 16 December 2026**

**Use Qwen Q4 as the baseline for the next cases.** On this judgment it covered all 12 main topics, preserved all seven tracked relationships and finished first in 10m 28s. Nemotron finished in 15m 11s and captured useful details, including the court’s currency analogy. It repeated all six tracked propositions, assigned two opposing arguments to the petitioner and retained only one of the seven key connections. Qwen Q6 took 36m 36s. It beat Nemotron on relationship coverage and reliability, but added a false citation and overstated a possible civil-law right.

## Scorecard

Percentages below measure particular checks against the [cleaned judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt). **↓** means lower is better. Full, partial and missing or unsupported items earn 1, 0.5 and 0 respectively where a score is weighted.

| Measure | Qwen Q4 | Qwen Q6 | Nemotron E4B Q4 |
|---|---:|---:|---:|
| Full and compact schemas passed | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) |
| Final records exported | 67/67 (100%) | 82/82 (100%) | 108/108 (100%) |
| Distinct first-chunk entities on checklist | 8/8 (100%) | 8/8 (100%) | 7/8 (87.5%) |
| Case-wide entity checklist | 10/10 (100%) | 10/10 (100%) | 10/10 (100%) |
| Entities participating in facts | 13/18 (72.2%) | 20/31 (64.5%) | 18/28 (64.3%) |
| Principal parties represented once as individual nodes | 3/3 (100%) | 1/3 (33.3%) | 2/3 (66.7%) |
| Recurring propositions represented exactly once | 5/6 (83.3%) | 0/6 (0%) | 0/6 (0%) |
| Facts without a repeated participant ID | 31/34 (91.2%) | 38/39 (97.4%) | 64/64 (100%) |
| **Weighted main fact coverage** | **12/12 (100%)** | **11/12 (91.7%)** | **11/12 (91.7%)** |
| Entirely missing main topics ↓ | 0/12 (0%) | 0/12 (0%) | 0/12 (0%) |
| Missing supplementary details ↓ | 3/8 (37.5%) | 6/8 (75.0%) | 2/8 (25.0%) |
| Weighted support from compact fact excerpts | 26.5/34 (77.9%) | 27.5/39 (70.5%) | 53.5/64 (83.6%) |
| Target passages cited by final facts | 23/25 (92.0%) | 23/25 (92.0%) | 24/25 (96.0%) |
| **Consistent speaker and role attribution** | **8/8 (100%)** | **7/8 (87.5%)** | **5/8 (62.5%)** |
| Correct use of FILED among facts so labeled | 1/1 (100%) | 1/2 (50%) | 3/11 (27.3%) |
| **Tracked relationships present** | **7/7 (100%)** | **4/7 (57.1%)** | **1/7 (14.3%)** |
| Fully supported exported relationships | 14/15 (93.3%) | 7/11 (63.6%) | 7/12 (58.3%) |
| Weighted relationship quality | 14.5/15 (96.7%) | 8.5/11 (77.3%) | 9/12 (75.0%) |
| Facts linked to another fact | 26/34 (76.5%) | 16/39 (41.0%) | 22/64 (34.4%) |
| False prior-case citations ↓ | 0 | 1 | 4 |
| Core extraction calls accepted | 10/10 (100%) | 10/10 (100%) | 10/10 (100%) |
| All Ollama requests accepted | 15/15 (100%) | 15/15 (100%) | 19/40 (47.5%) |
| Failed attempts ↓ | 0/15 (0%) | 0/15 (0%) | 21/40 (52.5%) |
| **Total runtime ↓** | **10m 28.29s** | **36m 36.34s** | **15m 11.04s** |
| Time relative to Qwen Q4 ↓ | 100% | 349.6% | 145.0% |

The comparison uses the [v16 source audit](v16-source-audit.md), [Q4/Q6 checklists](v16-q6-vs-q4-SLLR-1978-V1-009.md) and [compact evidence rubric](v18-vs-v16-Q4-SLLR-1978-V1-009.md). These scores describe one judgment. No independent annotated graph was available. The metrics overlap, so averaging them into a single accuracy percentage would double-count several errors.

## What the 21 failures mean

Nemotron completed all four chunks and the merge. All ten calls extracting entities, facts and links succeeded. All **21 failures were coverage checks**. Each failed response ended with `length` at 384 generated tokens, with a populated `thinking` field and empty answer content. No core extraction hit its 8,192-token cap.

| Coverage stage | Qwen Q4 | Qwen Q6 | Nemotron |
|---|---:|---:|---:|
| Initial grouped requests accepted | 5/5 | 5/5 | 0/5 |
| Additional individual requests | 0 | 0 | 25 |
| Individual requests accepted | — | — | 9/25 (36%) |
| Target decisions returned | 25/25 (100%) | 25/25 (100%) | 9/25 (36%) |
| Unresolved after Python checks ↓ | 2/25 (8%) | 2/25 (8%) | 14/25 (56%) |
| Time in archived coverage requests | 12.64s | 28.01s | 3m 09.06s |

Five failed groups triggered 25 smaller calls. Sixteen individual calls also failed. Python subsequently resolved chunk 3 Q5 and Q16, leaving 14 unresolved. **A failed coverage check does not prove a missing fact.** Nemotron had already cited 24 of 25 targets in its final full graph. The sole uncited target was the repeated closing dismissal at chunk 4 Q6. F55 and F61 already cover it from line 47. Removing overlapping targets gives 22/23 unique passages for Nemotron versus 21/23 for each Qwen run.

The model configurations differ in one important respect. Both Qwen runs sent `think=false`. The Nemotron request omitted the option, and all 40 archived replies contained a thinking field. A useful follow-up is to test a single coverage request with thinking disabled if the local model accepts that option, then check the actual answer and token count. Increasing the overall context window would leave the separate 384-token limit unchanged.

## Entities and duplicates

The first-chunk checklist covers Adiapathan, the Attorney-General, the EPF Superintendent, Central Bank, Supreme Court, cheque, Article 126 and Article 22(2)(a). Nemotron initially used the combined caption “Attorney-General & Another”. It earned the separate Attorney-General point only in the final graph, which also includes the EPF and Article 22(2)(c). The 10/10 score measures presence only.

- **Q4** has one node for each principal party. **Q6** repeats the petitioner and second respondent, leaving only the Attorney-General unique.
- **Nemotron** has one standalone petitioner E1 and Attorney-General E18. E28 is an extra combined caption. E7/E13 repeat the second respondent, E10/E15/E24 the cheque and E9/E16/E26 Article 22(2)(a). E22 states that the cheque was drawn in Colombo, although line 37 gives a hypothetical. E25 describes legal tender as the petitioner’s preference without source support.

| Selected proposition | Qwen Q4 | Qwen Q6 | Nemotron |
|---|---|---|---|
| November receipt | F2 | F1, F10 | F14, F18 |
| Return and Tamil request | F3 | F2, F11 | F16, F19 |
| Petitioner’s communication argument | F19 | F7, F19, F21 | F4, F32, F35 |
| Enclosure holding | F4, F21 | F3, F25 | F6, F44 |
| Dismissal | F27 | F32, F34 | F55, F61 |
| No costs against petitioner | F28 | F33, F37 | F57, F62 |

A compound record counts if it repeats the proposition. A score of 0/6 means all six selected propositions repeated, not that every fact was duplicated. Nemotron also repeats reminders in F17/F20 and the application in F1/F25/F26. Its 64 accepted chunk facts remained 64 after merging. The absence of repeated participant IDs inside a fact is a separate improvement.

## Facts, qualifications and missing information

| Main topic and judgment lines | Q4 | Q6 | Nemotron | Nemotron evidence and exceptions |
|---|---:|---:|---:|---|
| Amount, date and Sinhala receipt (25) | 1 | 1 | 1 | F13–F14, F18 |
| Literacy, return and request (25) | 1 | 1 | 1 | F15–F16, F19 |
| March offer, immediate payment and refusal (26–27) | 1 | 1 | 1 | F21–F24 collectively |
| Filing date and requested remedy (28–29) | 1 | 1 | 1 | F26 clearly says the petitioner sought an order. |
| Affidavit, advice, translation and timing (30) | 1 | 1 | 1 | F27–F28 |
| Non-reliance and two reserved questions (34) | 1 | 0.5 | 0.5 | F31 gives both questions but omits counsel’s decision to stop relying on (c). Q6 does the opposite. |
| Regional proviso and conditional example (37) | 1 | 1 | 0.5 | F37–F40 give the example. F38 drops the limit “for certain purposes”. |
| Cheque as enclosure (14, 42) | 1 | 1 | 1 | F6, F43–F44 |
| Communication and language entitlement (35–42) | 1 | 1 | 1 | F32–F36, F43–F47, F58. Speaker conflicts scored separately. |
| Endorsement condition and absence of evidence (43) | 1 | 1 | 1 | F48 preserves both and uses uncertain polarity. |
| Possible civil-law entitlement and Article 126 limits (16, 44) | 1 | 0.5 | 1 | F8, F49 and F51–F54 preserve the qualified rule. F12 alone overstates it. |
| Dismissal, reasons and costs (47–50) | 1 | 1 | 1 | F55–F57, F59–F62 |

**Eight supplementary details.** A check requires an explicit description. Quoted text alone earns no credit. The table lists the three runs’ final fact IDs.

| Detail | Q4 | Q6 | Nemotron |
|---|---|---|---|
| Initial reliance on Article 22(2)(c) | F16 | Missing | Missing |
| Drawing as execution of a document left open | F18 | Missing | F31 |
| Obtaining the cheque itself in a chosen language left open | F18 | Missing | F31 |
| Legal provision as an alternative to an agreement | F7 | Missing | F10, F51 |
| Ordinary-law entitlement only possible | F6 | Missing | F8, F49 |
| Transacting business as an additional basis for the petitioner’s claim | Missing | F22 | Missing |
| Envelope question absent from petition | Missing | F17 | F30 |
| Analogy with receipt of currency | Missing | Missing | F46 |

Nemotron F32 and F34 mention transacting business. Neither explicitly connects that limb to the **additional** entitlement argument. F46 is a real gain over both Qwen runs. Both Qwen Q4 and Nemotron retained useful qualifications elsewhere even when individual excerpts were incomplete.

### Fact evidence and attribution

I compared each compact description to its single exported quote. Ordinary name resolution and paraphrases count. Missing dates, qualifications or other material details receive half credit when the excerpt still supports part of the proposition. A bare date without the asserted event or a different proposition receives zero. The judgment and full graph can supply context that the compact quote omits. This score includes repeated facts.

| Model | Full | Partial, by final fact ID | Zero |
|---|---:|---|---|
| Q4 | 20 | F5, F11–F12, F14–F15, F17–F22, F25, F30 | F24 |
| Q6 | 17 | F1, F4–F6, F8–F9, F12–F13, F15–F17, F20–F26, F29–F30, F33 | F35 |
| Nemotron | 44 | F1, F9, F12, F21–F23, F26–F28, F30, F33, F36, F38, F41–F42, F44–F45, F50, F58 | F25 |

For example, Nemotron F25 cites only the date on line 28. F26 cites the filing on line 29 without the date in its compact excerpt. Q4 F24 quotes a possible language entitlement for a payment rule. Q6 F35 cites dismissal for the reason the complaint failed.

**Attribution is Nemotron’s most consequential error.** Lines 37–39 continue the respondent’s submissions. F41 and F42 assign both denials to the petitioner. F58 gets the speaker right, leaving contradictory positions in the same graph. On the eight-check rubric the conflict affects three checks, namely the petitioner’s two arguments and the respondent’s further submission. Nemotron passes literacy, the respondent’s regional argument, the court’s enclosure finding, sender and adviser. Q6 loses the literacy check because F2 labels the petitioner’s account as a court order while F11 attributes it correctly. Q4 passes all eight selected checks.

- All three name Thamotheram and Ismail in concurrence facts. Q4 F33–F34 correctly link the judges. Q6 F38–F39 link nodes typed as courts. Nemotron F63–F64 use judge participants but label the source neutral. None links the lead judge to a substantive finding through a participant role.
- Nemotron properly uses FILED for F1, F25 and F26, all referring to the same application. It also uses FILED for F13–F14, F20–F21, F23 and F28–F30, including receipt of a cheque and discussion of the envelope. Q6 misuses it for reminders at F9. Q4 still labels F1 as an allegation despite correctly marking F14 as filed.
- The judgment cites no prior case. Q6 produced one and Nemotron four references to the current judgment. Nemotron’s reference fields contain Q8, STATUTE, LEGAL_PROVISION and REFERRED_TO. All four should be excluded from a precedent graph. Citation recall is undefined for this case.

## Relationships

| Tracked connection | Q4 edge | Q6 edge | Nemotron edge |
|---|---:|---:|---:|
| Enclosure finding → denial of relief | 1 | 1 | 3 |
| Offer → refusal | 5 | — | — |
| Petitioner’s communication argument opposed by court | 6 | 2 | — |
| Counsel’s non-reliance → questions left open | 12 | — | — |
| Article 126 reasoning → dismissal | 9 | 8 | — |
| Complaint unsustainable → dismissal | 10 | — | — |
| Grievance → no costs | 11 | 9 | — |

Edge numbers follow each compact JSON array, starting at one. Nemotron captured the disposition and costs as facts but did not connect them to the reasons. Its 12 exported edges include two repeated sequences. The quality score below counts each exported edge, while the seven-item checklist measures coverage of specific connections.

| Nemotron edge | Credit | Reason |
|---|---:|---|
| 1 · F16 PRECEDES F17 | 1 | Return and request preceded reminders. |
| 2 · F4 SUPPORTS F3 | 0.5 | Related argument and statutory reliance. The direction of support is only implicit. |
| 3 · F6 SUPPORTS F7 | 1 | Enclosure finding supports denial of relief. |
| 4 · F8 SUPPORTS F12 | 0.5 | The ordinary-law possibility is relevant. F12 drops its conditional wording. |
| 5 · F9 SUPPORTS F10 | 0.5 | F9 omits the legal-provision exception. |
| 6 · F19 PRECEDES F20 | 1 | Correct chronology, repeating edge 1. |
| 7 · F20 PRECEDES F21 | 1 | Reminders preceded the March response. |
| 8 · F26 PRECEDES F28 | 1 | Cheque dispatch followed filing. |
| 9 · F32 SUPPORTS F33 | 0.5 | The entitlement argument is also presented independently on line 35. |
| 10 · F29 RESULTS_IN F30 | 0 | The discussion did not cause omission from the petition. The court left the issue aside because it had not been pleaded. |
| 11 · F26 PRECEDES F27 | 1 | Chronology of dispatch is right, overlapping edge 8. |
| 12 · F53 SUPPORTS F54 | 1 | The civil-law distinction explains why constitutional relief was unavailable. |

Python held 11/25 (44.0%) Q4, 18/27 (66.7%) Q6 and 38/49 (77.6%) Nemotron link candidates for review. Nemotron retained ten and restored two, including one replacement. Earlier edge judgments are available for [Q4](v16-source-audit.md#relationship-review) and [Q6](v16-q6-vs-q4-SLLR-1978-V1-009.md#relationship-review).

## Runtime and verification

| Recorded quantity | Qwen Q4 | Qwen Q6 | Nemotron |
|---|---:|---:|---:|
| Prompt tokens | 32,199 | 32,968 | 75,259 |
| Generated tokens, including failed calls | 16,070 | 20,225 | 50,735 |
| Generated tokens per second | 27.09 | 9.44 | 58.26 |
| Extraction | 10m 27.68s | 36m 35.81s | 15m 10.82s |
| Merge | 0.51s | 0.43s | 0.13s |
| Elapsed | 10m 28.29s | 36m 36.34s | 15m 11.04s |

Nemotron generated tokens fastest, but generated 3.16 times Q4’s token count. It took **4m 42.75s longer than Q4 (+45.0%)** and **21m 25.31s less than Q6 (58.5% less time)**. The 21 failed calls used 142.41 seconds of reported Ollama duration. Even excluding all coverage calls, Nemotron’s ten core requests totaled 720.85s versus 614.66s for Q4. Rates divide summed generated tokens by summed evaluation seconds. Tokenizers and thinking settings differ, so elapsed case time is the better throughput measure.

All runs used the same source hash, chunk manifest, v16 prompts, schema, 16,384-token context, 8,192-token main output cap and temperature zero. I checked both schemas, reference integrity, full-graph hashes, local-to-final IDs, export projections and source offsets. All three still have a null judgment date despite 19 June 1979 on line 23.

| Accepted chunk records → final → compact | Qwen Q4 | Qwen Q6 | Nemotron |
|---|---:|---:|---:|
| Entities | 36 → 18 → 18 | 41 → 31 → 31 | 41 → 28 → 28 |
| Facts | 40 → 34 → 34 | 40 → 39 → 39 | 64 → 64 → 64 |
| Relationships | 25 → 15 → 15 | 27 → 11 → 11 | 49 → 12 → 12 |
| Citations | 0 → 0 → 0 | 2 → 1 → 1 | 6 → 4 → 4 |
| Full evidence spans matching original offsets | 275/275 | 398/398 | 302/302 |
| Compact fact, link and citation excerpts found verbatim | 49/49 | 51/51 | 80/80 |

### Saved files

| Run | Compact graph | Timings and counters | Link decisions |
|---|---|---|---|
| Qwen Q4 | [JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) | [Report](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/reports/pipeline_report.json) | [Review](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/review/relationship_review.json) |
| Qwen Q6 | [JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v16-q6/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) | [Report](../../../dataset/fundamental_rights/graph_extraction/runs/v16-q6/SLLR-1978-V1-009/reports/pipeline_report.json) | [Review](../../../dataset/fundamental_rights/graph_extraction/runs/v16-q6/SLLR-1978-V1-009/review/relationship_review.json) |
| Nemotron E4B | [JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v16-nemotron/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) | [Report](../../../dataset/fundamental_rights/graph_extraction/runs/v16-nemotron/SLLR-1978-V1-009/reports/pipeline_report.json) | [Review](../../../dataset/fundamental_rights/graph_extraction/runs/v16-nemotron/SLLR-1978-V1-009/review/relationship_review.json) |

**Next comparison.** Keep Q4 as the reference. Retest Nemotron’s coverage settings on one passage before another full run, then compare a longer judgment and one with genuine prior authorities. The saved results do not establish a winner for the full dataset. No extraction was rerun for this audit.
