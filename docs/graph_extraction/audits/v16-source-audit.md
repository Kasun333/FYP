# V16 source audit and version comparison

**SLLR-1978-V1-009 · Adiapathan v. Attorney-General & Another · 15 December 2026**

**V16 is the strongest completed version on this judgment.** It restored the missing cheque and Article 22(2)(c) nodes, captured the immediate-payment condition and the respondent’s further submission, and kept all seven previously tracked relationships. Its main gain over v12 was accuracy. It finished just 6.56 seconds sooner (1.0%). Use v16 for the next multi-case trial. One judgment cannot establish accuracy across the collection.

## Scorecard

| Measure | v8 | v10 | v12 | v16 |
|---|---:|---:|---:|---:|
| Completed chunks | 4/4 | 4/4 | 4/4 | 4/4 |
| Full and compact schema passes | 100% | 100% | 100% | 2/2 (100%) |
| Final records exported | 128/128 | 122/122 | 66/66 | 67/67 (100%) |
| Selected first-chunk entities | 75% | 62.5% | 62.5% | **8/8 (100%)** |
| Selected case-wide entities | 80% | 100% | 80% | **10/10 (100%)** |
| Principal parties represented once | 0% | 0% | 100% | 3/3 (100%) |
| Repeated propositions represented once | 0% | 0% | 83.3% | 5/6 (83.3%) |
| Weighted fact topic coverage | 95.8% | 95.8% | 95.8% | **12/12 (100%)** |
| Petitioner's two arguments correctly attributed | 100% | 100% | 100% | 2/2 (100%) |
| Sender and adviser correctly identified | 100% | 50% | 100% | 2/2 (100%) |
| Original 20 target passages cited | 100% | 90% | 85% | 18/20 (90%) |
| Run-specific targets cited | 20/20 | 18/20 | 22/25 (88%) | 23/25 (92%) |
| Seven tracked connections present | 100% | 100% | 100% | 7/7 (100%) |
| Fully supported links | 11/37 (29.7%) | 10/31 (32.3%) | 11/16 (68.8%) | **14/15 (93.3%)** |
| Weighted relationship quality | 60.8% | 56.5% | 84.4% | **96.7%** |
| Facts with at least one fact-to-fact link | 50/59 (84.7%) | 47/61 (77.0%) | 27/33 (81.8%) | 26/34 (76.5%) |
| Accepted requests | 10/11 (90.9%) | 11/12 (91.7%) | 15/15 (100%) | 15/15 (100%) |
| Elapsed | 18m 29.24s | 19m 20.15s | 10m 34.85s | **10m 28.29s** |

The entity and topic percentages refer to the selected checklists. The link score is a manual assessment of exported edges. Full support earns 1, partial 0.5 and unsupported 0. No independent reference graph was available to measure overall precision, recall or F1. The [v12 comparison](v12-source-audit.md) supplies the historical semantic scores and the [v14 audit](v14-source-audit.md) defines the eight-node first-chunk check.

## JSON and record preservation

I rechecked both schemas, source hashes, reference integrity, full-graph hashes, compact record projections and evidence offsets for all four completed versions. Their four input chunk texts matched. V16 passed EXPORT_SCHEMA and TARGET_GROUNDED_SCHEMA. All 275 full evidence spans matched the [cleaned judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt) at their stored offsets. All 49 compact fact and link excerpts occur verbatim. All 93 participant references, 30 link endpoints and six inline fact IDs resolved correctly. Both endpoint spans were cited for every exported relationship.

| Records | v8 final | v10 final | v12 final | v16 chunks | v16 final | v16 compact |
|---|---:|---:|---:|---:|---:|---:|
| Entities | 32 | 30 | 17 | 36 | 18 | 18 |
| Facts | 59 | 61 | 33 | 40 | 34 | 34 |
| Relationships | 37 | 31 | 16 | 25 | 15 | 15 |
| Prior-case citations | 0 | 0 | 0 | 0 | 0 | 0 |

All 36 local entities map to 18 final IDs and all 40 local facts map to 34 final IDs. The initial merge combined five entity mentions. The later Python step consolidated 13 more entities and six facts. The 67/67 export score concerns the final graph. The [relationship review](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/review/relationship_review.json) separately accounts for withheld and replaced candidates.

No earlier judgment is cited, so the empty citation list is correct. Citation recall is unmeasurable here. Articles and sections belong in the entity list. The compact metadata still leaves judgment_date null despite 19 June 1979 on line 23.

## Entities, facts and attribution

The first chunk includes Adiapathan, Attorney-General, EPF Superintendent, Central Bank, Supreme Court, the cheque, Article 126 and Article 22(2)(a). The final graph adds the EPF and Article 22(2)(c) to complete the ten-node checklist. Only 13/18 entities participate in facts. The Central Bank, Sri Lanka, Supreme Court, Samerawickrame J. and EPF have no direct participant references. A named node alone does not prove its role was captured.

| Judgment topic | Lines | V16 findings |
|---|---|---|
| Amount, date and Sinhala cheque | 25 | F2 and F10 distinguish receipt from entitlement to Rs. 5,585.77. |
| Literacy, return and request | 25 | F3 gives the petitioner's account. F11 adds the reminders. |
| March offer and response | 26–27 | F12 restores the question about immediate payment while the procedure was under review. F13 records refusal. This closes v12's half-credit gap. |
| Filing and remedy | 28–29 | F14 preserves the approximate 20 April 1979 filing. F1 identifies the requested order. |
| Affidavit, translation and timing | 30 | F15 identifies E2 as filer and sender, E12 as adviser, and dispatch after filing. The account is attributed to the respondent. |
| Non-reliance and open question | 34 | F16 and F18 distinguish the abandoned argument from the issue left undecided. |
| Regional proviso and Colombo example | 37 | F20 preserves the respondent's conditional argument. |
| Enclosure holding | 14, 42 | F4 and F21 both capture the holding. They duplicate the same proposition. |
| Communication and language entitlement | 35, 38–39, 42 | F19 gives the petitioner's position, F30 the respondent's further submission and F21–F23 the court's reasoning. |
| Endorsement and absence of proof | 43 | F29 retains both parts of the qualification with UNCERTAIN polarity. |
| Civil-law possibility and constitutional limits | 16, 44 | F6–F9 and F24–F26 retain the alternative. F8 and F25 now describe conditional interpretations. |
| Dismissal and costs | 47–50 | F27 and F28 retain both outcomes. F31 and F32 give the separate reasons. |

**Remaining issues outside the twelve-topic checklist**

- [Chunk 1 Q21](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/reports/coverage/chunk_0001.json) concerns agreement to payment by cheque. F7 cites the adjacent rule. F24 cites the equivalent reasoning on line 44. This is primarily an evidence gap.
- [Chunk 2 Q16](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/reports/coverage/chunk_0002.json) explains why the envelope issue was set aside. F17 cites only the discussion. It omits that the petitioner had not raised the issue in the petition. The currency analogy on line 42 is also missing as a distinct proposition.
- F1 still labels the act of filing as an allegation. F14 correctly labels it FILED, but its description should say the petitioner **requested** an order. F5 and F26 describe limits on relief and merit review as findings instead of ORDERED. Zero automatic warnings do not settle these labels.
- F4/F21 remains the one flagged duplicate. Five other tracked propositions appear once. E1 appears twice in F2 and F3 under different roles. F19 repeats E9 under two provision labels. Zero shared aliases does not eliminate repeated participant references.
- The compact F12 and F14 excerpts omit the dates preserved in their descriptions and full evidence. F30 identifies the respondent in the text, yet its only participant is the cheque.

## Relationship review

The 15 exported edges comprise ten SUPPORTS, four PRECEDES and one OPPOSED_BY. No CAUSES or LEADS_TO edges remain. The earlier comparison had 16 links in v12. V16 removed two bare concurrences and one weak link between separate statutory grounds, then added two connections.

| Edge position | Direction | Manual assessment |
|---|---|---|
| 1 | F4 → F5 | Full. The enclosure finding supports denial of constitutional relief. |
| 2 | F6 → F9 | Full. Ordinary-law reasoning explains the source of a possible entitlement. |
| 3 | F7 → F8 | Full. The revised wording preserves the conditional alternative to legal tender. |
| 4 | F3 → F11 | Full. Return and request preceded reminders. |
| 5 | F12 → F13 | Full. Offer preceded refusal. |
| 6 | F19 → F21 | Full. The court rejected the petitioner's communication argument. |
| 7 | F22 → F23 | Full. The interpretation supports the language holding. |
| 8 | F24 → F25 | Partial. The payment rule supports the conditional alternative. F24 omits the statutory exception and alone cannot establish the separate constitutional distinction bundled into F25. |
| 9 | F26 → F27 | Full. Article 126 reasoning supports dismissal. |
| 10 | F31 → F27 | Full. The unsustainable complaint supports dismissal in the correct direction. |
| 11 | F32 → F28 | Full. The grievance explains the costs decision. |
| 12 | F16 → F18 | Full. Non-reliance explains the question left open. |
| 13 | F14 → F15 | Full. Filing preceded the reported dispatch. |
| 14 | F2 → F3 | Full. Receipt preceded return. |
| 15 | F25 → F26 | Full. The civil-law distinction explains the constitutional remedy limit. |

**Weighted score = (14 + 0.5) / 15 = 96.7%.** The seven tracked connections are edges 1, 5, 6, 9, 10, 11 and 12. This measures quality among exported edges. A graph can gain precision while leaving useful links unrepresented.

Of 25 candidates, 4 were retained, 7 corrected, 3 replaced and 11 held. The four reported restorations include the three replacements plus the new judicial reasoning edge. Thus 4 + 7 + 4 = 15 exported edges.

| Held positions in the review file | Assessment |
|---|---|
| 1, 16 | The evidence does not establish the proposed opposition. |
| 5, 8, 10, 12, 14, 20 | Causation is unsupported. Candidate 20 deserves review as legal reasoning, with potential overlap with edge 15. |
| 17 | Separate statutory grounds do not automatically support each other. |
| 24, 25 | The two judges agreed without giving independent reasons for dismissal. |

Eight facts have no fact-to-fact link. F1, F10, F17, F20, F29, F30, F33 and F34 are isolated under this measure. **Prioritize F19 → F30 as a possible OPPOSED_BY link** and review F29's qualification of the holding. Do not infer an unconditional contradiction from a hypothetical. The two bare concurrences can remain separate.

## Runtime and next decision

All 15 archived Ollama response texts match v12 for the same requests. Both runs used 32,199 prompt tokens and 16,070 generated tokens. The improvements came from Python processing of the same model output. V16 spent 10m 27.68s extracting and 0.51s merging. Starting separate record requests for chunks 1–3 was planned. No requests failed or required retry.

V16 saved 43.4% against v8, 45.8% against v10 and 1.0% against v12. The small difference from v12 could be normal timing variation. [V14](v14-source-audit.md) exhausted its fact budget and [v15](v15-source-audit.md) failed on target passages. Both completed 0/4 chunks and have no final quality scores.

**Recommendation.** Keep v16 as the single-case baseline. Test a judgment with known prior citations, such as SLLR-1978-V1-011, and the earlier failed cases before extending it to the full batch. Track citation recall, relationships involving opposing parties and unsupported participant roles.

Reviewed the [compact JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json), [full graph](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json), [export mapping](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/reports/export_report.json), [merge review](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/review/merge_review.json) and [run timing](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-009/reports/pipeline_report.json). No extraction was rerun.
