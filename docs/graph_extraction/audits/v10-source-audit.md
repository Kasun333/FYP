# V10 compared with v8 and v9

**SLLR-1978-V1-009 · Adiapathan v. Attorney-General & Another · 15 December 2026**

**Keep v8 as the comparison baseline.** V10 finished the judgment, found two
more key entities and resolved v9's repetitive coverage failure. It took
50.91 seconds longer than v8, missed the application date and introduced an
incorrect participant assignment in F21. Its weighted relationship score
fell from 60.8% to 56.5%. The strongest v10 gains were cheaper coverage
checks, correct dismissal polarity and removal of the false March cheque.

## Scorecard

| Measure | v8 | v9 | v10 |
| --- | ---: | ---: | ---: |
| Completed chunk JSONs | 4/4 (100%) | 0/4 (0%) | 4/4 (100%) |
| Compact and full graph schemas | 2/2 (100%) | — | 2/2 (100%) |
| Merged records represented in compact export | 128/128 (100%) | — | 122/122 (100%) |
| Exact full-graph evidence locations | 278/278 (100%) | — | 263/263 (100%) |
| Exact compact excerpts | 96/96 (100%) | — | 92/92 (100%) |
| Key entities present | 8/10 (80.0%) | — | **10/10 (100%)** |
| Fact topics fully present | 11/12 (91.7%) | — | 11/12 (91.7%) |
| Weighted fact coverage | 11.5/12 (95.8%) | — | 11.5/12 (95.8%) |
| Key petitioner submissions attributed to the party throughout | 2/2 (100%) | — | 2/2 (100%) |
| Dismissal records with affirmative polarity | 1/3 (33.3%) | — | **3/3 (100%)** |
| Fully supported relationships | 11/37 (29.7%) | — | 10/31 (32.3%) |
| Weighted relationship quality | **22.5/37 (60.8%)** | — | 17.5/31 (56.5%) |
| Distinct normalized entity name/type keys | **28/32 (87.5%)** | — | 24/30 (80.0%) |
| Rejected replies | 1/11 (9.1%) | 2/4 (50.0%) | 1/12 (8.3%) |
| Total elapsed time | **18m 29.24s** | 18m 55.06s to failure | 19m 20.15s |

The scores use the cleaned judgment, the previous 12-topic and all-link
rubric, and the batch audit's ten key entities. Full credit is 1, partial
credit is 0.5. Topic scores measure whether the graph expresses a point.
Relationship scores assess emitted links. No independent reference graph was
available for precision, recall or F1. Dashes indicate that v9 stopped before
producing a case graph. [Judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt)
· [Fact and link rubric](v7-source-audit.md) · [Entity checklist](v8-batch-source-audit.md)
· [V8 audit](v8-source-audit.md) · [V9 partial audit](v9-source-audit.md)

## Format and record preservation

| Record category | v8 chunks → merged → exported | v10 chunks → merged → exported |
| --- | ---: | ---: |
| Entities | 33 → 32 → 32 | 31 → 30 → 30 |
| Facts | 59 → 59 → 59 | 61 → 61 → 61 |
| Relationships | 37 → 37 → 37 | 31 → 31 → 31 |
| Prior judgments cited | 0 → 0 → 0 | 0 → 0 → 0 |

I checked both completed versions against `EXPORT_SCHEMA` and
`TARGET_GROUNDED_SCHEMA`, verified source and full-graph hashes, traced chunk
and export mappings, and compared each projected record with the full graph.
All 88 v10 participant references and 62 relationship endpoints resolve.
All 28 fact IDs in v10 relationship descriptions match the endpoint pairs,
as do 6/6 in v8. The lower relationship count originates in the extracted
chunks. Both exports correctly contain zero prior cases. Citation recall is
undefined because this judgment cites none. Both leave `judgment_date` null
despite 19 June 1979 on line 23.
[V10 compact JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json)
· [V10 full graph](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json)
· [Export mapping](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/reports/export_report.json)
· [V8 compact JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json)

## Entities and participant identity

V10 represents Adiapathan, the Attorney-General, the EPF Superintendent,
the fund, Articles 126, 22(2)(a) and 22(2)(c), the cheque, the Central Bank
and the Supreme Court. V8 missed the last two. V10 eliminated the four date
entities v8 classified as people. E7 represents the Supreme Court as
`S.C.` with type `ORGANIZATION`, although the schema supports `COURT`.
E3, E13 and E20 identify the second respondent with three different types.
Only 16/30 v10 entities (53.3%) participate in facts, compared with 20/32
(62.5%) in v8. Both new key entities, E4 and E7, lack participant links.

**F21 contains a Python-introduced identity error.** Line 30 names two people.
The Superintendent sent the cheque on the Attorney-General's advice. Qwen
correctly returned separate participants, local E3 and E2. The correction
rule saw “2nd respondent” in their shared evidence and changed E2 to E3.
The final graph gives E13 both roles. The adviser should be E12, while E13
is the sender. V8 F30 kept them distinct. This error passed the ID checks.
[Accepted chunk 2 response](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/extracted/stages/chunk_0002.json)
· [Recorded correction to local F12](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/reports/coverage/chunk_0002.json)
· [Respondent rule](../../../pipeline/graph_extraction/run_case.py#L289)

In the first chunk, v8 identified none of the four expected entities for the
court and the three judges. V9 and v10 each found 4/4 (100%). V9 incorrectly
listed the current judgment as a precedent and assigned five Superintendent
roles to the Attorney-General. V10's first chunk correctly used E3 for the
Superintendent in F2, F3, F4 and F8. Its first chunk had nine facts compared
with v9's 19, so these are different sets of role observations.

## Fact coverage against the judgment

IDs refer to the compact v10 graph. The v8 and v10 partial credits arise
from different omissions.

| Topic and source lines | v8 | v10 | V10 evidence and limitations |
| --- | --- | --- | --- |
| Sinhala cheque, Rs. 5,585.77, around 6 November 1978 (25) | Full | Full | F2 and F11 record amount, date and language. |
| Inability to read Sinhala, return and request for Tamil (25) | Full | Full | F3 and F12–F13. |
| March 1979 communication and payment procedure (26–27) | Full | Full | F15–F18. V10 removed v8 F16's false March cheque. F15's own excerpt stops at “received a” and needs the continuation on line 27. |
| Article 126 application around 20 April 1979 and relief sought (28–29) | Full | Partial | F1 and F19 identify the application and remedy. Neither records the filing date. V8 F27 includes it. |
| Affidavit, translation and timing after filing (30) | Full | Full | F20–F22 contain the account. F21 has the participant error detailed above. |
| Counsel's non-reliance on Article 22(2)(c) and questions left open (34) | Full | Full | F25–F28 capture the issue. F26 attributes counsel's statement directly to the petitioner. |
| Respondent's administration argument, regional proviso and conditional Colombo example (37) | Partial | Full | F34–F35 restore the regional comparison and preserve “if”. F34 omits “certain purposes” and labels the statutory recital a court finding. V8 F51 asserted an actual Colombo cheque. |
| Cheque as enclosure outside the communication (14, 42) | Full | Full | F4, F37 and F39 distinguish the holding from the petitioner's F29 and F32. |
| No entitlement to a cheque in the chosen language under Article 22(2)(a) (35, 42) | Full | Full | F44 distinguishes the court's conclusion from F30 and F33. |
| Possible change in outcome if endorsement were required and absence of proof (43) | Full | Full | F45 contains both points. Its full-graph polarity is NEGATED although the outcome is conditional. |
| Possible civil-law entitlement and limits on Article 126 relief (16, 44) | Full | Full | F6–F9 and F46–F51. The graph lacks a direct F50 → F51 reasoning link. |
| Dismissal without costs against the petitioner (47–50) | Full | Full | F52, F55 and F61 agree on dismissal. F54 and F58 repeat the costs disposition. |

The four chunk warnings map to three final facts. F23 marks an actual
discussion as negated. F28 marks a deferred question as negated. F31 drew
two speaker warnings from the same mixed passage, which contains both
statutory text and a submission. F31 describes the provision, while F32–F33
preserve the submissions as party arguments. The export warning rate fell
from 6/59 (10.2%) to 3/61 (4.9%). The warnings miss other problems such as
F21's participant assignment.

## Relationship review

Each one-based edge position was checked against the facts, wording, direction
and judgment. A half point indicates a real association with overstated
strength or an inaccurate description. Unsupported or reversed connections
receive zero.

| Credit | V10 edge positions | Count |
| --- | --- | ---: |
| Full | 2, 3, 10, 17, 21, 24, 25, 26, 28, 29 | 10/31 (32.3%) |
| Partial | 4–9, 11–13, 15–16, 18–19, 30–31 | 15/31 (48.4%) |
| Zero | 1, 14, 20, 22, 23, 27 | 6/31 (19.4%) |

The weighted score is **(10 + 15 × 0.5) / 31 = 56.5%**. V8 had 11 full,
23 partial and three unsupported links. V10 reduced `LEADS_TO` from 24/37
(64.9%) to 15/31 (48.4%). Only edges 10 and 17 earned full credit among
those 15. Many others encode sequence or reported content as causation.
Python flagged 13 edges in v10 and 22 in v8.

- **Correct reasoning.** Edge 21 captures the conflict between the submission
  and the court's holding. Edge 26 links unavailable relief to dismissal.
  Edge 28 correctly directs the unsustainable complaint toward dismissal,
  F56 → F55. Edge 29 relates the grievance to the costs decision.
- **Incorrect opposition.** Edge 1 treats the original cheque as opposing the
  application. Edge 20 treats statutory wording and the petitioner's reading
  as opposed. Edge 22 labels F36 and F37 `CONTRADICTS` although both say the
  cheque was outside the communication.
- **Incorrect direction or dependency.** Edge 14 connects sending the cheque
  to a restatement of its timing. The supported order is F19 before F21.
  Edge 23 points from F40 to F41 while its description asserts the inverse.
  Edge 27 makes costs depend on dismissal despite the court's grievance
  reasoning. Edges 30–31 get partial credit for capturing the judges'
  agreement with the result. They overstate its role in the court's reasoning.

[Relationship corrections and warnings](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/review/relationship_review.json)

## Duplicates

| Check | v8 | v10 |
| --- | ---: | ---: |
| Entity records consolidated across chunks | 1/33 (3.0%) | 1/31 (3.2%) |
| Fact records consolidated across chunks | 0/59 (0%) | 0/61 (0%) |
| Shared name or alias groups flagged | 6 | 9 |
| Distinct fact description, source type and status combinations | 59/59 (100%) | 61/61 (100%) |
| Distinct directed endpoint and label combinations | 37/37 (100%) | 31/31 (100%) |

The exact keys normalize case and whitespace. Python reported zero candidate
fact pairs in both runs. A manual check still finds repeated meanings.
V10 represents the petitioner as E1/E11/E27, the Attorney-General as
E2/E12/E19/E28 and the Superintendent as E3/E13/E20. These three identities
occupy ten nodes. Receipt appears twice (F2/F11), each key submission twice
(F29/F32 and F30/F33), dismissal three times and costs twice. These five
propositions alone account for at least six repeated fact records out of 61
(9.8%). The different IDs and wording explain why exact-key checks pass.
[Merge review](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/review/merge_review.json)
· [Chunk ID mapping](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/merged/id_mapping.json)

## Coverage, retries and runtime

| Measure | v8 | v9, incomplete | v10 |
| --- | ---: | ---: | ---: |
| Accepted requests | 10/11 (90.9%) | 2/4 (50.0%) | 11/12 (91.7%) |
| Successful combined first passes | 3/4 (75%) | Separate stages | 3/4 (75%) |
| Successful coverage calls | 4/4 (100%) | 0/2 (0%) | 5/5 (100%) |
| Coverage output tokens | 818 | 21,668 | 189 |
| Coverage time reported by Ollama | 40.97s | 13m 26.06s | 12.94s |
| Targets cited by a fact after coverage | 20/20 (100%) | — | 18/20 (90%) |
| Facts added by coverage | 4 | — | 0 |
| Prompt / generated tokens, all calls | 26,149 / 29,519 | 10,183 / 30,267 | 26,195 / 30,359 |
| Time in rejected replies | 4m 47.66s | 13m 26.06s | 5m 17.03s |
| Extraction stage | 18m 29.06s | 18m 54.97s | 19m 19.87s |
| Merge and export | 0.084s | — | 0.125s |

V10 assigned a valid existing fact ID to all 20 targets. Two assignments
relied on neighboring evidence. Chunk 1 Q21 maps to F7, which cites Q20.
Chunk 2 Q9 maps to F17, which cites the preceding offer. Chunk 2 Q16 also
illustrates a semantic gap. F24 covers the petitioner's failure to raise the
envelope issue, but omits the court's express decision to leave it aside.
The filing date on line 28 fell outside the targeted review. Zero unresolved
items means the coverage calls returned decisions for every target.
[Chunk 1 coverage](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/reports/coverage/chunk_0001.json)
· [Chunk 2 coverage](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/reports/coverage/chunk_0002.json)

V10 used **76.9% fewer coverage output tokens** and **68.4% less coverage
time** than v8. Both had one rejected request followed by three successful
recovery requests. V8 had a missing entity reference in chunk 3. V10 reached
8,192 tokens while writing chunk 1 facts, before relationships. That call
alone used 27.3% of elapsed time. The four combined requests together took
995.89s in v10 versus 917.15s in v8, offsetting the coverage savings.
V9 spent both coverage replies generating repeated entities in chunk 1.

All three runs share a source hash, chunk manifest, model digest, 16,384-token
context and initial 8,192-token output budget. Timings reflect one observed
invocation per version. V9's elapsed time ends at failure.
[V8 timing](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/reports/pipeline_report.json)
· [V9 timing](../../../dataset/fundamental_rights/graph_extraction/runs/v9/SLLR-1978-V1-009/reports/invocations/20261214T164045-456192Z.json)
· [V10 timing](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/reports/invocations/20261214T185330-646413Z.json)
