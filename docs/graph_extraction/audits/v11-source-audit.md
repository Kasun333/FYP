# V11 compared with v8 and v10

**SLLR-1978-V1-009 · Adiapathan v. Attorney-General & Another · 15 December 2026**

**Keep v8 as the batch baseline for now.** V11 restored the filing date, separated
the adviser from the sender and consolidated the dismissal and costs orders.
Its 10 exported relationships scored **85.0%**, but only four of seven key
connections present in both earlier graphs survive. Three failed requests
consumed **15m 30.23s**. V11 took **25m 52.18s**, 39.9% longer than v8.

## Scorecard

| Measure | v8 | v10 | v11 |
| --- | ---: | ---: | ---: |
| Completed chunks | 4/4 (100%) | 4/4 (100%) | 4/4 (100%) |
| Compact and full schemas | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) |
| Final merged records projected into compact JSON | 128/128 (100%) | 122/122 (100%) | 66/66 (100%) |
| Full evidence spans matched at source offsets | 278/278 (100%) | 263/263 (100%) | 199/199 (100%) |
| Compact fact and link excerpts found verbatim | 96/96 (100%) | 92/92 (100%) | 46/46 (100%) |
| Key entities present as nodes | 8/10 (80.0%) | **10/10 (100%)** | 8/10 (80.0%) |
| Distinct normalized name/type keys | 28/32 (87.5%) | 24/30 (80.0%) | **20/20 (100%)** |
| Three principal parties represented once each | 0/3 (0%) | 0/3 (0%) | **2/3 (66.7%)** |
| Dismissal and costs each represented once | 0/2 (0%) | 0/2 (0%) | **2/2 (100%)** |
| Filing date and approximate wording | 1/1 (100%) | 0/1 (0%) | **1/1 (100%)** |
| Correct sender and adviser IDs | 2/2 (100%) | 1/2 (50.0%) | **2/2 (100%)** |
| Key petitioner submissions attributed to the party | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) |
| Fact topics fully represented | 11/12 (91.7%) | 11/12 (91.7%) | 10/12 (83.3%) |
| Weighted fact coverage | **11.5/12 (95.8%)** | **11.5/12 (95.8%)** | 11/12 (91.7%) |
| Fully supported exported relationships | 11/37 (29.7%) | 10/31 (32.3%) | **7/10 (70.0%)** |
| Weighted quality of exported relationships | 22.5/37 (60.8%) | 17.5/31 (56.5%) | **8.5/10 (85.0%)** |
| Seven common connections present | 7/7 (100%) | 7/7 (100%) | 4/7 (57.1%) |
| Coverage targets cited by a fact after all repairs | 20/20 (100%) | 18/20 (90.0%) | 19/22 (86.4%) |
| Successful first combined attempts | 3/4 (75.0%) | 3/4 (75.0%) | 1/4 (25.0%) |
| Accepted Ollama replies | 10/11 (90.9%) | **11/12 (91.7%)** | 15/18 (83.3%) |
| Total runtime | **18m 29.24s** | 19m 20.15s | 25m 52.18s |

The [judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt)
is the reference for this manual review. The [v7 rubric](v7-source-audit.md),
[v8 audit](v8-source-audit.md), [v10 audit](v10-source-audit.md) and
[ten-entity checklist](v8-batch-source-audit.md) provide the comparison.
Full credit is 1, partial credit is 0.5, and an unsupported or missing item
earns 0. Topic coverage measures the presence of information. Speaker and
status errors are assessed separately. These are single-case scores, with
no independent reference graph for overall precision, recall or F1.

## JSON and the reduction in records

| Stage | Entities | Facts | Relationships | Prior citations |
| --- | ---: | ---: | ---: | ---: |
| v8 final | 32 | 59 | 37 | 0 |
| v10 final | 30 | 61 | 31 | 0 |
| v11 four accepted chunks after coverage | 28 | 39 | 25 | 0 |
| v11 after the standard Python merge | 25 | 39 | 25 | 0 |
| v11 after consolidation and relationship review | 20 | 36 | 10 | 0 |
| v11 compact export | 20 | 36 | 10 | 0 |

The compact and full JSON files passed `EXPORT_SCHEMA` and
`TARGET_GROUNDED_SCHEMA` for all versions. I verified the saved hashes,
record projections, evidence offsets, participant IDs and endpoints.
All 69 v11 participant references, 20 link endpoints and six inline
relationship IDs resolve correctly. There are no prior judgments cited in
the source. All three versions leave `judgment_date` null despite line 23
giving 19 June 1979. That date is separate from the filing date.

**The export preserved every record it received.** Of the 25 fewer
facts compared with v10, 22 were already absent from the chunk count
(39 versus 61) and three were consolidated. Chunk 2 produced 12 facts
instead of 21 and chunk 3 produced 11 instead of 24. This includes
compression of several propositions into single facts. A count difference
alone cannot establish how many propositions were lost.

Every v11 chunk entity and fact maps to a final ID. The registry retains
all 28 entity mentions and the combined facts and entities retain their
original evidence spans. Of 25 candidate links, nine were retained, one
was relabeled and 15 were held for review. The final JSON contains 40.0%
of those candidates. All 25 are traceable through the
[pre-consolidation graph](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/review/before_reconciliation.json),
[relationship decisions](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/review/relationship_review.json) and
[ID mapping](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/merged/id_mapping.json).

## Filing date and the old F21 attribution

| Source check | v8 | v10 | v11 |
| --- | --- | --- | --- |
| Filing, lines 28–29 | F27 has the date but inconsistent labels | F19 omits the date | **F16** has “On or about the 20th April, 1979” and `NEUTRAL / FILED` |
| Affidavit, line 30 | F30 separates E16 sender and E15 adviser | F21 assigns E13 to both roles | **F17** separates E3, the Superintendent, from E11, the Attorney-General |
| Source of the advice account | Respondent | Respondent | **Incorrectly labeled** `COURT_FINDING / ORDERED` |

Python joined the date in chunk 2 Q11 with the application in Q12. Both
quotes survive in the full graph. F16's compact excerpt shows only Q12,
so the date is visible in its description and verifiable in the full graph.

The old F21 event moved to **F17**. The role collision is fixed. The
Superintendent's affidavit reports the action, and the graph should retain
that attribution. F17 cites only the first sentence of line 30. The next
sentence establishes that the dispatch followed filing. V11 F21 now
describes the petitioner's argument and substantially repeats F22.
[Chunk 2 corrections and warnings](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/reports/coverage/chunk_0002.json)

## Duplicate entities and facts

- **Identities.** E1 represents the petitioner and E3 the Superintendent.
  Each appeared under three IDs in v8 and v10. V11 merges four petitioner
  mentions and three Superintendent mentions into those two nodes.
  The Attorney-General still has four nodes, E2, E11, E16 and E20, across
  three types. E11's description also mentions the second respondent.
  The identity rule reads both ordinals and leaves the group unresolved.
  E5 and E13 also appear to denote the same Constitution.
- **Exact matching.** Case and whitespace normalization yields 20/20
  distinct name/type keys. Ignoring punctuation reduces that to 19/20
  (95.0%). Neither check resolves the four Attorney-General records.
  Shared alias groups fell from six in v8 and nine in v10 to two in v11.
- **Missing nodes.** V11 keeps the Central Bank and Supreme Court but
  lacks separate nodes for the cheque and Article 22(2)(c). Both appear
  in fact text. E7 still classifies the court as an organization.
  14/20 entities participate in facts (70.0%), versus 20/32 (62.5%) in
  v8 and 16/30 (53.3%) in v10.
- **Orders.** Three dismissal records became F30 and two costs records
  became F31. Both retain two participant entries for E1 with differently
  worded petitioner roles. The dismissal is correctly affirmative.
- **Remaining repetition.** All 36 description/speaker/status keys are
  distinct, as are all 10 directed link/label keys. Python flagged only
  F21/F22. Manual review also found F2/F11 (receipt), F3/F12 (return and
  request) and F4/F24 (enclosure). At least four records repeat a core
  proposition, 4/36 or **11.1%**. Differing evidence, details and speaker
  labels require review before combining them.
  [Merge review](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/review/merge_review.json) · [Registry](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/merged/entity_registry.json)

## Fact coverage against the judgment

| Topic and source lines | v8 | v10 | v11 | V11 findings |
| --- | --- | --- | --- | --- |
| Sinhala cheque, amount and November 1978 date (25) | Full | Full | Full | F2, F10–F11 cover Rs. 5,585.77 and the approximate date. F11 incorrectly calls receipt an order. |
| Cannot read Sinhala, return and Tamil request (25) | Full | Full | Full | F3 and F12. F13 adds reminders. |
| March 1979 communication and payment procedure (26–27) | Full | Full | Partial | F14–F15 retain the review, offer and refusal. The March date and pending-decision detail are missing. V8 also contains a false March cheque in F16. |
| Article 126 filing, date and request (28–29) | Full | Partial | Full | F1 and F16 identify the relief sought and restore the date. |
| Affidavit, translation, advice and timing (30) | Full | Full | Full | F17 contains these points. Its attribution and evidence need correction as described above. |
| Counsel's non-reliance on Article 22(2)(c) and open question (34) | Full | Full | Full | F18 and F20 preserve both points. |
| Administration, regional proviso and conditional Colombo example (37) | Partial | Full | Partial | F23 omits the limited use of Tamil in the Northern and Eastern provinces and flattens counsel's hypothetical. The quoted evidence still contains the comparison. |
| Cheque as enclosure outside the communication (14, 42) | Full | Full | Full | F4 and F24 record the holding. F21–F22 attribute the competing view to the petitioner. |
| No constitutional entitlement to cheque language under Article 22(2)(a) (35, 42) | Full | Full | Full | F25–F26 distinguish the court's view from the petitioner's argument. |
| Endorsement condition and absence of proof (43) | Full | Full | Full | F32 preserves both parts with `UNCERTAIN` polarity after Python's repair. |
| Civil-law possibility and Article 126 limits (16, 44) | Full | Full | Full | F6–F9 and F27–F29. F28 presents a conditional observation as an affirmative order. |
| Dismissal and no order for costs against petitioner (47–50) | Full | Full | Full | F30–F31 preserve both outcomes. F33–F34 retain the grievance reasoning. |

V11 has 10 full and two partial topics, **(10 + 2 × 0.5) / 12 = 91.7%**.
A zero count of export label warnings does not establish correct attribution.
For example, F10, F11, F13, F14 and F17 describe background events or
reported actions but carry `ORDERED`. The full graph also marks F33 and
F34 as both court findings and internally alleged.

## Relationship direction, strength and coverage

The table scores every v11 link by its one-based position in the compact
JSON. It uses the same credit as the earlier audits for equivalent links.

| Edge | Source → target | Label | Credit | Reason |
| ---: | --- | --- | ---: | --- |
| 1 | F4 → F5 | SUPPORTS | 1 | The enclosure finding supports the denial of constitutional relief. |
| 2 | F6 → F9 | SUPPORTS | 1 | The possible ordinary-law right supports the distinction from a constitutional right. |
| 3 | F7 → F8 | SUPPORTS | 0.5 | The payment rule is relevant, but the description calls a conditional alternative a specific order. |
| 4 | F12 → F13 | PRECEDES | 1 | The request preceded the reminders. |
| 5 | F14 → F15 | PRECEDES | 1 | The offer preceded the refusal. Python corrected the causal label. |
| 6 | F22 → F24 | OPPOSED_BY | 1 | The court rejected the petitioner's premise that the cheque formed part of the communication. |
| 7 | F24 → F25 | SUPPORTS | 0.5 | The enclosure analysis and interpretation of transacting business are related but separate grounds. |
| 8 | F25 → F26 | SUPPORTS | 1 | The interpretation supports the rejection of the claimed language right. |
| 9 | F27 → F28 | SUPPORTS | 0.5 | The payment rule is relevant. The description skips the conditions on agreement and payment. |
| 10 | F29 → F30 | SUPPORTS | 1 | The Article 126 reasoning points correctly toward dismissal. |

The weighted score is **(7 + 3 × 0.5) / 10 = 85.0%**. V11 has seven
fully supported links, compared with 11 in v8 and 10 in v10. The higher
percentage applies to a smaller set. The final graph contains seven
`SUPPORTS`, two `PRECEDES` and one `OPPOSED_BY`. The `LEADS_TO` share
fell from 24/37 (64.9%) in v8 and 15/31 (48.4%) in v10 to 0/10 (0%).
Before the final review, v11 still proposed 11 `LEADS_TO` and one `CAUSES`.

### Which connections survived?

This separate check tracks seven useful connections found in both earlier
graphs. It measures whether an explicit edge survives, irrespective of label
quality. The selection favors the two earlier runs and cannot estimate
recall across the entire judgment. Numbers below are edge positions.

| Connection | v8 | v10 | v11 |
| --- | ---: | ---: | --- |
| Enclosure finding → unavailable constitutional relief | 6 | 2 | 1 |
| Offer → refusal | 17 | 10 | 5 |
| Petitioner's position → opposing holding | 27 | 21 | 6 |
| Non-reliance → issue left open | 23, 26 | 17 | Missing F18 → F20 |
| Article 126 reasoning → dismissal | 33 | 26 | 10 |
| Unsustainable complaint → dismissal | 34 | 28 | Missing F33 → F30 |
| Grievance → costs decision | 35 | 29 | Missing F34 → F31 |

**Four of seven survive (57.1%).** The old reversed dismissal link
has no reversed counterpart in v11. The more specific complaint-to-dismissal
link is absent. The same-position contradiction and unsupported dependency
of costs on dismissal from v10 are gone, but v11 also omits the respondent's
separate submission on lines 38–39 that the cheque was outside the
communication. This explains why the earlier false contradiction disappeared.

Of the 15 held candidates, input 11 could be recovered as F16
`PRECEDES` F17 using the second sentence on line 30. Input 13 needs
counsel's **non-reliance** as the reason for deferral. Input 22 became a
self-link after merging the dismissals. Inputs 24–25 describe concurrence,
which supplies no independent reason for dismissal. F33 → F30 and F34 → F31
were absent even before review. Releasing the held links would leave those
two gaps.

## Coverage, retries and runtime

| Measure | v8 | v10 | v11 |
| --- | ---: | ---: | ---: |
| Rejected replies / all calls | 1/11 (9.1%) | 1/12 (8.3%) | 3/18 (16.7%) |
| Chunks requiring recovery | 1/4 (25%) | 1/4 (25%) | 3/4 (75%) |
| Recovery requests accepted | 3/3 (100%) | 3/3 (100%) | 9/9 (100%) |
| Coverage requests accepted | 4/4 (100%) | 5/5 (100%) | 5/5 (100%) |
| Coverage output tokens | 818 | 189 | 198 |
| Ollama coverage time | 40.97s | 12.94s | **11.77s** |
| Prompt / generated tokens, all calls | 26,149 / 29,519 | 26,195 / 30,359 | 39,252 / 40,733 |
| Ollama time in rejected replies | 4m 47.66s | 5m 17.03s | **15m 30.23s** |
| Extraction | 18m 29.06s | 19m 19.87s | 25m 51.75s |
| Merge and export | 0.084s | 0.125s | 0.366s |
| Total | 18m 29.24s | 19m 20.15s | 25m 52.18s |

**Coverage.** V11 added the filing date and filing passage to the previous
20 targets. These are chunk-level counts, including overlap. Of 22 decisions,
18 pointed to a fact citing the target, three pointed to another passage
and one returned `NONE`. The three flagged cases were chunk 1 Q21
(agreement and legal tender), chunk 2 Q16 (the court leaving the envelope
issue aside) and chunk 3 Q16 (endorsement). Python restored the last one
as F32. That gives **19/22 (86.4%)** cited after repair. The remaining
uncited target, chunk 2 Q9, asked about immediate payment. On the original
20 targets alone, v11 cites **17/20 (85%)**, versus 18/20 in v10 and 20/20
in v8. Eight record warnings comprise six ambiguous participant checks in
chunk 2 and two label conflicts in chunk 4.
[Chunk 1](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/reports/coverage/chunk_0001.json) ·
[Chunk 2](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/reports/coverage/chunk_0002.json) ·
[Chunk 3](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/reports/coverage/chunk_0003.json) ·
[Chunk 4](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/reports/coverage/chunk_0004.json)

**Runtime.** V8 rejected a missing entity reference in chunk 3. V10 hit
the output limit in chunk 1. V11 hit 8,192 tokens in each of chunks 1–3.
Each failure triggered three separate entity, fact and link requests.
All nine succeeded. The three discarded outputs consumed **24,576/40,733
generated tokens (60.3%)** and **59.9% of total elapsed time**.
V11 took **7m 22.94s longer than v8 (+39.9%)** and **6m 32.03s longer
than v10 (+33.8%)**. All three runs share the source hash, chunk manifest,
Qwen 3.5 9B Q4_K_M model digest, 16,384-token context and initial 8,192-token
output limit. Each timing is from one run. No extraction was rerun.

## Next experiment

1. Keep the filing repair, separate adviser identity and order consolidation.
   Correct the source type of reported affidavit content. Resolve the
   Attorney-General by the entity's own name and ordinal.
2. Test direct record-type extraction on chunks likely to overflow. Compare
   the resulting fact coverage as well as elapsed time. The failed replies
   show where time was spent, without guaranteeing an equivalent speedup.
3. Check the three missing reasoning links and the filing sequence against
   their source sentences before publishing. Review the March date and
   regional proviso alongside the other mandatory topics.

### Saved artifacts

| Run | Compact JSON | Full graph | Timing |
| --- | --- | --- | --- |
| v8 | [Compact](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) | [Full](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json) | [Report](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/reports/pipeline_report.json) |
| v10 | [Compact](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) | [Full](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json) | [Invocation](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/reports/invocations/20261214T185330-646413Z.json) |
| v11 | [Compact](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) | [Full](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json) | [Invocation](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/reports/invocations/20261214T194604-287791Z.json) |

[Export checks and final IDs](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/reports/export_report.json) ·
[Extraction settings](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/reports/extraction_run.json).
Generated artifacts are local to this workspace.
