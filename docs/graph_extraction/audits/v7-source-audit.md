# v7 source audit and comparison with v2, v5 and v6

The links to generated graphs and run reports refer to local case artifacts.

Case SLLR-1978-V1-009, *Adiapathan v. Attorney-General & Another*. This audit
checks the [v7 final JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v7/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) and
[full merged graph](../../../dataset/fundamental_rights/graph_extraction/runs/v7/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json) against the
[cleaned judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt). Earlier
scores come from the [v2 audit](../../../dataset/fundamental_rights/graph_extraction/runs/v2/SLLR-1978-V1-009/reports/source_audit.md),
[v5 audit](../../../dataset/fundamental_rights/graph_extraction/runs/v5/SLLR-1978-V1-009/reports/source_audit.md), and
[v6 audit](../../../dataset/fundamental_rights/graph_extraction/runs/v6/SLLR-1978-V1-009/reports/source_audit.md).

## Summary

| Measure | v2 | v5 | v6 | v7 |
| --- | ---: | ---: | ---: | ---: |
| Expected final JSON schema | Original extraction schema | Pass | Pass | **Pass** |
| Merged records represented in final-format JSON | — | 127/127 (100%) | 135/135 (100%) | **128/128 (100%)** |
| Exact evidence at stored locations in the full graph | 368/368 (100%) | 274/274 (100%) | 283/283 (100%) | **278/278 (100%)** |
| Exact excerpts in the final-format JSON | — | 95/95 (100%) | 98/98 (100%) | **96/96 (100%)** |
| Fact topics fully covered | 10/12 (83.3%) | **11/12 (91.7%)** | 10/12 (83.3%) | 10/12 (83.3%) |
| Fact coverage with half credit for partial topics | 91.7% | **95.8%** | 91.7% | 91.7% |
| Key petitioner submissions correctly attributed throughout the graph | 0/2 (0%) | 2/2 (100%) | 2/2 (100%) | **2/2 (100%)** |
| Fully supported relationships | 11/29 (37.9%) | 9/37 (24.3%) | 6/37 (16.2%) | **11/37 (29.7%)** |
| Relationship quality with half credit for partial links | 58.6% | 56.8% | 50.0% | **60.8%** |
| Relationships labeled `LEADS_TO` | 21/29 (72.4%) | 28/37 (75.7%) | 37/37 (100.0%) | **24/37 (64.9%)** |
| Rejected replies / total Qwen replies | 3/11 (27.3%) | 4/14 (28.6%) | **1/11 (9.1%)** | **1/11 (9.1%)** |
| Full elapsed time | **18m 27.43s** | 24m 19.76s | 19m 10.76s | **18m 32.86s** |

These are case-specific scores. Fact coverage measures selected topics
present in the graph, and the relationship score measures the quality of
emitted records. Evidence checks measure traceability. The score for v2
`LEADS_TO` uses its broad canonical label. v5–v7 use their final labels.

## Format and record preservation

Both v7 files passed schema and graph reference checks. The SHA-256 in the
[export report](../../../dataset/fundamental_rights/graph_extraction/runs/v7/SLLR-1978-V1-009/reports/export_report.json) matches the saved full graph.
The [final JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v7/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) contains exactly the same
**32 entities, 59 facts, 37 relationships and zero prior case citations**
as the full graph. The 128 records were checked through the ID maps, and
participant IDs, relationship endpoints, descriptions and quoted evidence
were checked against their corresponding records. All original evidence
spans, aliases, offsets, attribution and polarity remain in the full graph.
This preservation check compares v7's two outputs. Fact coverage across
versions is assessed separately.

## Dismissal direction and relationship labels

| Version | Dismissal reasoning |
| --- | --- |
| v2 | Edge 26 correctly links the denial of constitutional entitlement to dismissal. It does not emit the specific complaint-to-dismissal edge found in later versions. |
| v5 | Edge 34 describes dismissal as based on the complaint being unsustainable, but points from dismissal to the reason. |
| v6 | Edge 32 repeats the reversal with the wording “is the consequence of.” |
| **v7** | Edge 34 points **F54 (the complaint could not be sustained) → F53 (application dismissed)** and is labeled `SUPPORTS`. Both judgment passages are in the full edge evidence. Edge 33 separately connects the Article 126 reasoning to dismissal. |

The [relationship review](../../../dataset/fundamental_rights/graph_extraction/runs/v7/SLLR-1978-V1-009/review/relationship_review.json) applied five
corrections and logged 22 warnings. It changed the reminder sequence in
edge 5 to `PRECEDES`, changed three causal links to legal support and
corrected the reversed dismissal link. The final distribution is **24
`LEADS_TO`, 9 `SUPPORTS`, 2 `OPPOSED_BY`, 1 `PRECEDES`, and 1
`CAUSES`**. The dismissal direction is correct in the endpoint fields. Its
description still contains chunk-local references “F1” and “F2,” which
do not refer to the current final IDs.

The [v5 relationship rubric](../../../dataset/fundamental_rights/graph_extraction/runs/v5/SLLR-1978-V1-009/reports/source_audit.md)
gives one point for a supported connection with the correct direction and
strength, half a point for an overstated but related connection, and zero
for an unsupported edge. Edge numbers are one-based array positions.

| Result | v7 edges |
| --- | --- |
| Full | 3, 5–6, 17, 23, 26–27, 30, 33–35 |
| Partial | 1–2, 4, 7–10, 12, 14–16, 18–22, 24–25, 29, 31–32, 36–37 |
| Unsupported | 11, 13, 28 |
| Weighted score | 22.5/37 (60.8%) |

The `LEADS_TO` share fell **10.8 percentage points from v5** and **35.1
points from v6**. Overstatement remains. Edge 11 still draws a causal link
to a false March cheque, edge 13 says receipt led to a pre-existing
inability to read Sinhala, and edge 28 says `OPPOSED_BY` while its
description says the argument supports the Court's result. The specific
civil-law distinction → no Article 126 relief link in v2 is still absent
between v7 F47 and F48.

## Fact coverage

This table uses the same 12-topic checklist and half-credit convention.
Fact IDs refer to the v7 final file.

| Judgment topic | v2 | v5 | v6 | v7 | v7 evidence and qualification |
| --- | --- | --- | --- | --- | --- |
| Sinhala cheque for Rs. 5,585.77 received around 6 Nov 1978 | Full | Full | Full | Full | F5 and F19. |
| Petitioner says he could not read Sinhala, returned the cheque and asked for Tamil | Full | Full | Full | Full | F6–F7 and F20–F21. |
| March 1979 communication on the payment procedure | Partial | Full | Partial | Full | F23–F25 recover the date and content. F16 still misidentifies the item as a cheque. |
| Article 126 application around 20 Apr 1979 seeking a Tamil cheque | Partial | Full | Partial | Full | F27–F28 recover both date and relief. |
| Affidavit reports a Sinhala cheque with Tamil translation sent after filing | Full | Full | Full | Full | F29–F31. |
| Counsel did not pursue Article 22(2)(c) and the Court left the issue open | Full | Full | Full | Full | F34–F36 and F39. |
| Respondent's Article 22(1) submission, administration and the Colombo cheque | Full | Partial | Full | Partial | F42 omits the Northern and Eastern Provinces qualification. F51 turns the conditional Colombo point into an unsupported assertion about where the cheque was drawn. |
| Cheque was an enclosure outside the communication | Full | Full | Full | Full | F9 and F43. |
| Article 22(2)(a) gave no entitlement to a cheque in a chosen national language | Full | Full | Full | Full | F45. Both contrary submissions remain attributed to the petitioner. |
| Endorsement condition and the Court's finding of no supporting material | Full | Full | Full | Partial | F52 reports the lack of evidence but omits that the position might have differed. It adds a Colombo restriction absent from the source. |
| Ordinary-law payment possibilities and the limit on Article 126 relief | Full | Full | Full | Full | F10–F15, F17 and F46–F48. |
| Application dismissed with no order for costs | Full | Full | Full | Full | F49–F50, F53 and F55–F59. Duplicate records still disagree on dismissal polarity. |

As in v5, F23 and F27 state the recovered dates, but their fact excerpts
start in the continuation blocks after the date. The date passages occur
in the full relationship evidence for edges 15 and 18. The dates count
for topic coverage, while the fact excerpts remain incomplete. The full
graph still tags filing in F1 and dismissal in F53 and F59 as `NEGATED`.

## Retries and runtime

| Measure | v2 | v5 | v6 | v7 |
| --- | ---: | ---: | ---: | ---: |
| Accepted Qwen replies | 8 | 10 | 10 | 10 |
| Rejected Qwen replies | 3 | 4 | 1 | **1** |
| Rejected coverage replies | 2 | 2 | 0 | **0** |
| Time in rejected replies | 5m 50.26s | 10m 25.49s | 4m 58.94s | **4m 48.25s** |
| Time in accepted coverage replies | 1m 26.52s | 35.45s | 1m 40.04s | 41.18s |
| Merge and final write | 0.018s | 0.134s | 0.086s | 0.086s |
| Full elapsed | 18m 27.43s | 24m 19.76s | 19m 10.76s | **18m 32.86s** |

v7 was **5m 46.90s faster than v5 (23.8%)**, **37.90s faster than v6 (3.3%)**,
and **5.43s slower than v2 (0.5%)**. It tied v6 with one rejected reply,
which was chunk 3's missing entity reference. The runner immediately
switched to the three smaller requests, and all four coverage requests
passed on the first attempt. The original full v2 invocation is used
instead of the cached rerun. [v2 timing](../../../dataset/fundamental_rights/graph_extraction/runs/v2/SLLR-1978-V1-009/reports/invocations/20261210T155920-848928Z.json) · [v5 timing](../../../dataset/fundamental_rights/graph_extraction/runs/v5/SLLR-1978-V1-009/reports/pipeline_report.json) · [v6 timing](../../../dataset/fundamental_rights/graph_extraction/runs/v6/SLLR-1978-V1-009/reports/pipeline_report.json) · [v7 timing](../../../dataset/fundamental_rights/graph_extraction/runs/v7/SLLR-1978-V1-009/reports/pipeline_report.json)

**Conclusion.** v7 is the best balance in these runs for the expected
output format, relationship quality and runtime. v5 retains the highest
fact coverage on the checklist, and v2 remains the fastest full run.
