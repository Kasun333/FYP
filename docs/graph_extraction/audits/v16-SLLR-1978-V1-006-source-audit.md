# V16 source audit · SLLR-1978-V1-006

**Gnanatilleke and Sirimane v. Attorney-General & Another · Supreme Court · Applications 47 and 48 of 1979**

**Keep v16 for testing. This graph needs correction before research use.** V16 finished 5m 23.17s sooner than v8 and found all ten selected entities. It lost the first-round selection history, repeated two material factual errors from v8 and weakened the treatment of the only precedent. Only three of its ten exported relationships earned full credit.

## Comparison with v8 on the same judgment

| Check | v8 | v16 |
|---|---:|---:|
| Completed chunks | 3/3 (100%) | 3/3 (100%) |
| Compact and full schemas | 2/2 (100%) | 2/2 (100%) |
| Final records preserved in compact export | 113/113 (100%) | 86/86 (100%) |
| Selected entity presence | 9/10 (90%) | **10/10 (100%)** |
| Weighted fact topics | **6.5/8 (81.3%)** | 6/8 (75%) |
| Six evenly spaced relationships, weighted | 1.5/6 (25%) | **2.5/6 (41.7%)** |
| All exported relationships, weighted | 5.5/26 (21.2%) | **4.5/10 (45%)** |
| Fully supported relationships | 3/26 (11.5%) | 3/10 (30%) |
| Facts appearing in a fact-to-fact relationship | **37/53 (69.8%)** | 18/47 (38.3%) |
| Listed precedents identified | 1/1 (100%) | 1/1 (100%) |
| Correct precedent treatment | **1/1 (100%)** | 0/1 (0%) |
| Accepted model replies | 8/10 (80%) | **10/11 (90.9%)** |
| Elapsed | 19m 42.75s | **14m 19.59s** |

The [earlier v8 audit](v8-batch-source-audit.md) defines the ten entities, eight fact topics and six-position sample. This report also reviews every exported relationship in both versions. Each topic or link receives 1 for full support, 0.5 for a partial account or defensible connection with an imperfect label, and 0 for a missing, reversed or unsupported claim. These are manual source checks on [this judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-006.txt). No independent reference graph was available for overall precision, recall or F1. The scores for case 009 use a different judgment and checklist.

## JSON and record preservation

| Item | v8 final | v16 extracted | v16 merged | v16 compact |
|---|---:|---:|---:|---:|
| Entities | 33 | 33 | 28 | 28 |
| Facts | 53 | 47 | 47 | 47 |
| Relationships | 26 | 23 | 10 | 10 |
| Citations | 1 | 1 | 1 | 1 |

Both versions passed EXPORT_SCHEMA, TARGET_GROUNDED_SCHEMA, reference, source hash, full-graph hash and record projection checks. The source, three chunk texts and model digest matched across versions. V16 had **219/219** exact evidence spans and **58/58** verbatim compact excerpts. All 61 participant references and 20 relationship endpoints resolve. Every exported link cites evidence from both endpoints. Evidence location alone cannot establish that an interpretation is correct.

I traced 33 local entities to 28 final IDs and 47 local facts to 47 final IDs. The [review file](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-006/review/relationship_review.json) accounts for all 23 candidate links. Ten were retained, 13 held (56.5%) and none restored. All 86 records that reached the final graph survived export.

## Entity identity and duplicate handling

The ten selected referents are Gnanatilleke (E1), Sirimane (E2), Attorney-General (E3), Government Agent (E4), farm (E5), Article 12(1) (E9), Article 126(2) (E10), Supreme Court (E11), Crown Lands Ordinance (E18) and Land Commissioner (E25). V8 missed the court. V16 records the joint case number, but judgment_date remains null. Line 21 gives 17 October 1979. Line 10 gives the earlier hearing date.

- **Duplicate entities.** E9 and E22 both name Article 12(1). E5 and E16 name the same farm with different hyphenation. E12 “Petitioners” and E24 “Petitioner” obscure identity. F20, F21 and F23 all use E12 despite referring to different applications. Keep the two applicants distinct. Avoid assigning one person's allegation to both.
- **Typing and participation.** E6 classifies a judicial precedent as a legal provision. E17 describes the Land Kachcheri as an organization even though the judgment describes a selection method. E7 and E8 identify counsel, but F22 links the State Counsel role to E3, the Attorney-General. Only 21/28 entities (75%) participate in a fact.
- **Repeated facts.** The automatic check flagged zero pairs. F5/F44 repeat the good-faith holding. F35/F37 describe adoption of the same method, and F36/F38 overlap on publication of the first notice. F46/F47 record the same disposition at different levels of detail. F7 summarizes conditions expanded in F8–F12. Preserve the additional qualifications and evidence when consolidating.

## Fact coverage and attribution

| Source topic | Lines | v8 | v16 | V16 assessment |
|---|---|---:|---:|---|
| Scheme and first-round selections | 23, 31 | 1 | 0.5 | F1–F2 and F14–F15 cover the scheme and final failure. Missing are the initial non-selection of No. 47, selection of No. 48 and cancellation on 27 October 1978. V8 F9–F11 capture these events. |
| Rejection and denial of ownership | 12, 35–36, 43 | 0.5 | 0.5 | F3 and F24 capture the denials. F42 reverses them by saying the petitioners alleged that they owned land. |
| Shortage of available land | 13, 36, 43 | 1 | 1 | F6, F26–F27 and F41 capture why even some qualified applicants received nothing. |
| State Counsel's correction | 35–36 | 0 | 0 | F22 repeats v8 F27's error. The former allegation concerns No. 48 succeeding to his father's permitted plot. It does not concern UNP support. |
| Political allegation withdrawn | 32, 36 | 1 | 1 | F16–F18 and F28–F29 preserve the allegation, withdrawal and continuing equality claim. |
| Delegated authority | 39, 42 | 1 | 1 | F34 identifies section 2(4) of the Crown Lands Ordinance. F37–F38 cover the method and sanction. |
| Good-faith factual error and equality | 15, 43 | 1 | 1 | F5 and F44 capture the holding. F45 adds the limit on relief under Article 126. |
| Disposition and costs | 43–46 | 1 | 1 | F46 states dismissal of both applications without a costs order. F47 repeats refusal. |

**The weighted total is 6/8 (75%).** Topic scores measure the content captured. Several correct descriptions still carry incorrect labels.

**Other material issues**

- F20–F23 should preserve the Government Agent's account and the later correction. The OCR around the fractions on lines 35–36 is damaged. Treat the precise acreage in F21 and F23 as unverified until checked against the scan.
- F43 assigns part of the court's reasoning to the petitioners and conflates the equality provision in Article 12(1) with the remedy under Article 126. The petitioners' argument is clearer in F32–F33. F43's cited passage is the judge's response.
- F8–F13 classify notice conditions as petitioner allegations. F31 labels the constitutional text FILED. The wording in F40 also bundles a change in policy with the eventual list of 120 people.
- The judges' separate concurrences on lines 44–45 and the second selection dates in April 1979 are absent as distinct facts.

## The ten record warnings and one final label warning

The [first chunk](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-006/reports/coverage/chunk_0001.json) flags F3 because rejection occurred while the petitioners denied possession. One polarity field is carrying both statements. Separate the rejection event from the denial. The final export warning is this same F3 issue.

The [second chunk](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-006/reports/coverage/chunk_0002.json) flags nine uses of ORDERED. Its local IDs F8, F13–F16, F20–F22 and F27 map to final **F15, F20–F23, F27–F29 and F34**. These describe non-selection, disputed facts, a correction, a shortage, litigation steps and delegated authority. None is a court order. F35 has the same issue even though the automatic check missed it. In total **10 of 11 ORDERED records** need relabeling. F46 is the actual disposition.

The [third chunk](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-006/reports/coverage/chunk_0003.json) checked just one target, Q17 on dismissal and costs. Chunks 1 and 2 had zero targets. Therefore 1/1 checked passages was covered. The zero unresolved count says nothing about the missed selections or mistaken attribution.

## Relationship quality

| Edge | Direction and type | Credit | Source assessment |
|---:|---|---:|---|
| 1 | F4 OPPOSED_BY F5 | 1 | The holding rejects the equality contention. |
| 2 | F19 SUPPORTS F20 | 0.5 | The notes explain where the succession allegation came from. The later correction undermines it. |
| 3 | F20 SUPPORTS F21 | 0 | Succession and encroachment were separate allegations. Neither establishes the other. |
| 4 | F19 SUPPORTS F23 | 0.5 | The notes are the source of the contested possession claim. The inquiry alone does not establish possession. |
| 5 | F30 SUPPORTS F31 | 0 | Direction reversed. The statutory text forms the basis for counsel's reliance. |
| 6 | F35 SUPPORTS F36 | 0.5 | The method and publication are connected, but SUPPORTS is weak and the connection overlaps edge 7. |
| 7 | F37 LEADS_TO F38 | 1 | The affidavit explicitly connects adopting the method with publication after sanction. |
| 8 | F40 LEADS_TO F41 | 0 | Land scarcity explains exclusion. The modified notice and list are not established causes. |
| 9 | F42 LEADS_TO F43 | 0 | Both endpoint descriptions distort the speakers' positions. The causal claim is unsafe. |
| 10 | F45 SUPPORTS F46 | 1 | The court's reasoning supports dismissal. |

**V16 received (3 + 3 × 0.5) / 10 = 45%.** The six-position sample uses edges 1, 3, 5, 6, 8 and 10. For v8, full credit went to 6, 17 and 25, half to 4, 8, 10, 16 and 24, and zero to the remaining 18. The original sample used 1, 6, 11, 16, 21 and 26. Positions are one-based in each compact JSON.

**Quality improved mainly by filtering.** The number of fully supported links stayed at three. V16 reduced causal labels from 13 to 3, but just 18 of 47 facts remain connected by fact-to-fact links. The 13 withheld candidates break down as follows.

| Candidate positions | Review finding |
|---|---|
| 1, 2, 9 | Insufficient support for opposition or contradiction. Candidate 9 rests on the F22 error. |
| 4, 8, 12 | Missing endpoint evidence. For 12, consider F31 SUPPORTS F33 after checking the basis of counsel's argument. |
| 10, 15, 16, 18, 20, 21, 23 | No explicit causation. Candidate 23 would make dismissal cause refusal. These are the same disposition. |

A useful missing connection is the State Counsel correction challenging the succession allegation, once F22 is corrected. A second is the contrast between initial selection and cancellation, once those facts are restored.

## Citation audit

The report lists **Wijesinghe v. Attorney-General & Others**. Both versions find the one listed authority. V16 preserves the full printed reference in its excerpt. However, line 15 expressly says the decision was followed. V8 correctly uses FOLLOWED. V16 uses REFERRED_TO. Both leave cited_case_id null.

Do not resolve this ID by title alone. Line 17 prints page 65, while the local [Wijesinghe text](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-011.txt) starts at printed page 102 and [Palihawadana](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-010.txt) starts at 65. Check the original reporter before assigning an ID.

## Runtime and next steps

| Measure | v8 | v16 |
|---|---:|---:|
| Requests / failed attempts | 10 / 2 | 11 / 1 |
| Prompt / generated tokens | 26,011 / 31,480 | 29,937 / 21,652 |
| Time in failed replies | 8m 05.73s | 3m 12.29s |
| Extraction | 19m 42.65s | 14m 19.11s |
| Merge and export | 0.06s | 0.35s |
| Total | 19m 42.75s | **14m 19.59s** |

V16 used 31.2% fewer generated tokens and saved **27.3%** of elapsed time. The first two chunks went directly to separate record extraction. Chunk 3's combined reply linked F8 to entity E7. Both endpoints must be facts. The fallback succeeded. That one failed call consumed 22.4% of elapsed time. V8 also encountered the same endpoint error and an additional chunk 2 length failure.

**Priority for the next revision** is to preserve separate application histories, anchor corrections to the preceding allegations, and distinguish statements in affidavits and notices from court orders. Combine the headnote's citation treatment with the printed reference and review the direction of SUPPORTS. Keep the case 009 checklist as a regression test.

Reviewed the [v16 compact graph](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-006/merged/SLLR-1978-V1-006.json), [full evidence](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-006/merged/full/SLLR-1978-V1-006.json), [mapping](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-006/merged/id_mapping.json), [export checks](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-006/reports/export_report.json), [run report](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-006/reports/pipeline_report.json) and [v8 compact graph](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-006/merged/SLLR-1978-V1-006.json). No extraction was rerun.
