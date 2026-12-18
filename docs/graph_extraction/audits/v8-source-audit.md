# v8 source audit and comparison with v7

The links to generated graphs and run reports refer to local case artifacts.

Case SLLR-1978-V1-009, *Adiapathan v. Attorney-General & Another*. This audit
checks the [v8 final JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json),
[v8 full merged graph](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json), and
[v7 final JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v7/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json)
against the [cleaned judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt).
The fact and relationship scores use the [v7 audit's rubric](../../../dataset/fundamental_rights/graph_extraction/runs/v7/SLLR-1978-V1-009/reports/source_audit.md).

## Scorecard

| Measure | v7 | v8 |
| --- | ---: | ---: |
| Expected final JSON schema and graph references | Pass | **Pass** |
| Merged records represented in the final JSON | 128/128 (100%) | **128/128 (100%)** |
| Exact evidence at stored locations in the full graph | 278/278 (100%) | **278/278 (100%)** |
| Verbatim evidence excerpts in the final JSON | 96/96 (100%) | **96/96 (100%)** |
| Endorsement qualification, two components | 1/2 (50.0%) | **2/2 (100%)** |
| Inline relationship IDs pointing to the intended final facts | 0/6 (0.0%) | **6/6 (100%)** |
| Fact topics fully covered | 10/12 (83.3%) | **11/12 (91.7%)** |
| Fact coverage with half credit for partial topics | 91.7% | **95.8%** |
| Relationship quality with half credit for partial links | 60.8% | 60.8% |
| Relationships labeled `LEADS_TO` | 24/37 (64.9%) | 24/37 (64.9%) |
| Rejected replies / total Qwen replies | 1/11 (9.1%) | 1/11 (9.1%) |
| Full elapsed time | 18m 32.86s | **18m 29.24s** |

These are case-specific measures. Fact coverage scores topic presence.
Relationship quality scores the connection, direction and strength of
emitted edges. Inline ID accuracy separately checks whether the labels
inside prose refer to the intended final facts.

## Endorsement qualification

The endorsement passage has two parts. The Court said the position might
have differed if the cheque required endorsement in the official language.
It then said there was no material showing that endorsement was required.
v7's F52 captured the lack of material with an unsupported restriction to
a cheque drawn in Colombo. It omitted the possible effect on the outcome.

v8 repaired **F52 in place** using the complete verbatim passage
(`b00034`, printed page 63). It preserves “might have been different,” the
endorsement condition, and the Court's statement that there was no material
showing the requirement applied. It also removes the unsupported Colombo
restriction from F52. The [chunk 3 coverage report](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/reports/coverage/chunk_0003.json)
records the original wording, predicate and polarity under local fact
`F12` and passage `Q16` so they can be traced to the repair.

This moves one topic from partial to full. The respondent's Article 22(1)
submission remains partial because v8 still omits the regional qualification
about Tamil administration. The separate assertion in F51 that the cheque
was drawn in Colombo also remains unsupported.

## Relationship descriptions

I traced the six inline IDs from the original chunk's fact map to the final
ID map. In v7 those tokens happened to be valid final IDs for different
facts. v8 points them to the intended facts. The
[relationship review](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/review/relationship_review.json) logs four
pre-review mappings and zero unresolved IDs. Edge 35's description was
then rewritten as prose without IDs, so it is outside the six-token check.

| Edge | v7 inline IDs, in description order | v8 inline IDs, in description order |
| --- | --- | --- |
| 34, reason for dismissal | F1, F2 | **F53, F54** |
| 36, Judge Thamotheram's concurrence | F5, F1 | **F57, F53** |
| 37, Judge Ismail's concurrence | F6, F1 | **F58, F53** |

Edge 34's structured direction remains **F54 (the complaint could not be
sustained) → F53 (application dismissed)** with `SUPPORTS`. The description
mentions the dismissal first because it says the dismissal is based on the
finding. The IDs now agree with those roles. All 37 endpoint pairs,
relationship labels and quoted excerpts match v7. The review still shows
the same 22 relationship warnings and five earlier corrections.

## Format and preservation

The v8 final JSON and full graph passed their respective schemas. The SHA-256
in the [export report](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/reports/export_report.json) matches the saved full graph.
The ID maps account for all **32 entities, 59 facts, 37 relationships and
zero prior case citations**, with valid participant and relationship IDs.
Every compact evidence excerpt matches the full graph and the judgment.
All 278 stored evidence spans were checked against their exact source
locations. The compact fact descriptions and predicates changed only for
F52, and three relationship descriptions changed. The full copy also
records the revised F52 polarity and retains all original evidence spans.

## Retries and runtime

| Measure | v7 | v8 |
| --- | ---: | ---: |
| Accepted Qwen replies | 10 | 10 |
| Rejected Qwen replies | 1 | 1 |
| Rejected coverage replies | 0 | 0 |
| Time in the rejected reply | 4m 48.25s | 4m 47.66s |
| Extraction stage | 18m 32.68s | 18m 29.06s |
| Merge and final write | 0.086s | 0.084s |
| Full elapsed | 18m 32.86s | 18m 29.24s |

The 11 saved model response bodies matched across runs. Both rejected
chunk 3's missing entity reference once, immediately used the same
three-pass fallback, and accepted all four coverage replies on the first
attempt. The **3.62-second reduction (0.3%)** is a single-run difference
with the same request and retry counts. It does not establish a speed
improvement. [v7 timing](../../../dataset/fundamental_rights/graph_extraction/runs/v7/SLLR-1978-V1-009/reports/pipeline_report.json) · [v8 timing](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/reports/pipeline_report.json)

**Conclusion.** v8 is the stronger final output for this case. It restores
the full endorsement qualification and fixes all six stale inline IDs.
It preserves v7's record inventory, relationship labels, schema and retry
behavior.
