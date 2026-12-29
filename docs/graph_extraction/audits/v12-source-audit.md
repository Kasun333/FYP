# V12 compared with v8, v10 and v11

**SLLR-1978-V1-009 · Adiapathan v. Attorney-General & Another · 15 December 2026**

**Use v12 for the next multi-case trial.** It completed in **10m 34.85s**
with zero failed calls, preserved all 66 final records and captured all
seven relationships on the previous checklist. Its 16 links include 11
fully supported connections, up from seven in v11. The main remaining
risks are missing entity nodes, incomplete accounts of the respondent's
position and overuse of the label `ORDERED`. One judgment cannot establish
performance across the full collection.

## Scorecard

| Check | v8 | v10 | v11 | v12 |
| --- | ---: | ---: | ---: | ---: |
| Compact and full JSON schemas | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) |
| Final merged records in compact JSON | 128/128 (100%) | 122/122 (100%) | 66/66 (100%) | 66/66 (100%) |
| Key entity nodes | 8/10 (80%) | **10/10 (100%)** | 8/10 (80%) | 8/10 (80%) |
| Principal parties each represented once | 0/3 (0%) | 0/3 (0%) | 2/3 (66.7%) | **3/3 (100%)** |
| Six repeated propositions each represented once | 0/6 (0%) | 0/6 (0%) | 2/6 (33.3%) | **5/6 (83.3%)** |
| Fully covered fact topics | 11/12 (91.7%) | 11/12 (91.7%) | 10/12 (83.3%) | 11/12 (91.7%) |
| Weighted fact coverage | 95.8% | 95.8% | 91.7% | **95.8%** |
| Petitioner submissions correctly attributed | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) |
| Correct sender and adviser identities | 2/2 (100%) | 1/2 (50%) | 2/2 (100%) | **2/2 (100%)** |
| Affidavit account attributed to respondent | 1/1 (100%) | 1/1 (100%) | 0/1 (0%) | **1/1 (100%)** |
| Key relationships present | 7/7 (100%) | 7/7 (100%) | 4/7 (57.1%) | **7/7 (100%)** |
| Fully supported exported links | 11/37 (29.7%) | 10/31 (32.3%) | 7/10 (70.0%) | 11/16 (68.8%) |
| Weighted relationship quality | 60.8% | 56.5% | **85.0%** | **84.4%** |
| Original 20 targets cited by a fact | 20/20 (100%) | 18/20 (90%) | 17/20 (85%) | 17/20 (85%) |
| All run-specific targets cited after repairs | 20/20 (100%) | 18/20 (90%) | 19/22 (86.4%) | 22/25 (88%) |
| Accepted Ollama replies | 10/11 (90.9%) | 11/12 (91.7%) | 15/18 (83.3%) | **15/15 (100%)** |
| Elapsed time | 18m 29.24s | 19m 20.15s | 25m 52.18s | **10m 34.85s** |

I compared the saved outputs with the [cleaned judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt).
The topic and link scores follow the [v11 audit](v11-source-audit.md),
[v10 audit](v10-source-audit.md) and [v8 audit](v8-source-audit.md).
The [entity checklist](v8-batch-source-audit.md) covers ten selected nodes.
Full credit is 1, partial credit is 0.5, and missing or unsupported items
earn 0. The seven-link checklist measures presence, while the weighted
link score evaluates every exported connection. These manual scores describe
this case. No independent reference graph was available for overall F1.

## JSON, evidence and record preservation

| Check | v8 | v10 | v11 | v12 |
| --- | ---: | ---: | ---: | ---: |
| Entities, facts, links, prior citations | 32, 59, 37, 0 | 30, 61, 31, 0 | 20, 36, 10, 0 | 17, 33, 16, 0 |
| Full evidence spans matched at stored offsets | 278/278 | 263/263 | 199/199 | 204/204 |
| Compact fact and link excerpts found verbatim | 96/96 | 92/92 | 46/46 | 49/49 |
| Inline fact IDs match their link endpoints | 6/6 | 28/28 | 6/6 | 12/12 |
| Entities participating in facts | 20/32 (62.5%) | 16/30 (53.3%) | 14/20 (70.0%) | 12/17 (70.6%) |

All four versions passed `EXPORT_SCHEMA`, `TARGET_GROUNDED_SCHEMA`,
reference, hash and record projection checks. All 65 participant references
and 32 relationship endpoints in v12 resolve. The judgment cites no prior
cases, so zero citations is appropriate. All four leave `judgment_date`
null despite 19 June 1979 on line 23.

The v12 chunks contained **28 entities, 39 facts and 25 relationships**.
The first Python merge produced 25 entities and retained all 39 facts.
Consolidation then combined eight more entity records and six fact records.
I traced every chunk entity and fact through the [ID mapping](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/merged/id_mapping.json)
and checked that all source spans survived consolidation. The
[registry](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/merged/entity_registry.json) retains all 28 mentions.

Of 25 reviewed links, seven were unchanged, seven were revised, two
were replaced and nine remain outside the final graph for review.
This gives 16/25 (64%) exported, up from 10/25 (40%) in v11.
The **100% export preservation** score applies after those decisions.
[Graph before consolidation](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/review/before_reconciliation.json) ·
[Relationship decisions](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/review/relationship_review.json) ·
[Export checks](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/reports/export_report.json)

## Duplicate identities and facts

**Entities.** The petitioner, Superintendent and Attorney-General each
have a single node, E1, E2 and E10. V11's four Attorney-General IDs are
now one. The court is correctly typed as `COURT` at E6. Shared name or
alias warnings fell from 6 in v8, 9 in v10 and 2 in v11 to **0**.
The normalized name/type keys are 17/17 distinct, including when ignoring
punctuation. E4 and E12 still appear to describe the same Constitution
under short and long titles. Their identity merits review.

V12 still lacks separate nodes for the cheque and Article 22(2)(c).
Both appear in fact text. V10 had all ten key nodes. E3 (Central Bank),
E5 (Sri Lanka), E6 (court), E7 (presiding judge) and E11 (EPF) do not
participate directly in any v12 fact.

**Facts.** The six-item check below counts a proposition once when only
one record expresses it. IDs are examples of occurrences, including
overlap between a compound fact and a shorter fact. This checklist targets
known repetitions and does not estimate the duplicate rate across all facts.

| Proposition | v8 | v10 | v11 | v12 |
| --- | --- | --- | --- | --- |
| November receipt | F5, F19 | F2, F11 | F2, F11 | F2 |
| Cheque return | F6, F20 | F3, F12 | F3, F12 | F3 |
| Petitioner's communication argument | F4, F37 | F29, F32 | F21, F22 | F19 |
| Enclosure holding | F9, F43 | F4, F39 | F4, F24 | **F4, F21** |
| Dismissal | F49, F53, F59 | F52, F55, F61 | F30 | F27 |
| No costs against petitioner | F50, F56 | F54, F58 | F31 | F28 |

All 33 v12 description/speaker/status keys are distinct. The
[merge review](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/review/merge_review.json) correctly flags F4/F21 as a
possible repeat. The headnote and judgment supply different excerpts for the
same holding. F1/F14 also overlap on the application, and F7/F24 overlap
on legal tender, with different details. F27 and F28 no longer repeat the
petitioner role. F2 and F3 each list E1 twice, once as a party and once
in an event-specific role. A downstream graph should distinguish roles
when counting participation.

## Fact coverage, attribution and omissions

| Topic and judgment lines | v8 | v10 | v11 | v12 | V12 evidence |
| --- | --- | --- | --- | --- | --- |
| Amount, language and November receipt (25) | Full | Full | Full | Full | F2 preserves Rs. 5,585.77, Sinhala and the approximate receipt date. |
| Inability to read, return and request (25) | Full | Full | Full | Full | F3 retains the petitioner's account. F11 records reminders. |
| March communication and payment procedure (26–27) | Full | Full | Partial | Partial | F12 restores March 1979 and the offer. F13 captures the refusal. The immediate-payment condition is missing from the propositions. |
| Article 126 filing date and remedy (28–29) | Full | Partial | Full | Full | F14 preserves “On or about the 20th April, 1979” with NEUTRAL / FILED. F1 describes the requested order. |
| Affidavit, translation, adviser and timing (30) | Full | Full | Full | Full | F15 preserves both sentences, the parties and post-filing dispatch. |
| Counsel's non-reliance and open issue (34) | Full | Full | Full | Full | F16 and F18 are now explicitly linked. |
| Regional proviso and conditional Colombo example (37) | Partial | Full | Partial | Full | F20 restores the limited use of Tamil in the Northern and Eastern provinces and the conditional comparison. |
| Cheque as enclosure (14, 42) | Full | Full | Full | Full | F4 and F21 preserve the holding. |
| Article 22(2)(a) and language entitlement (35, 42) | Full | Full | Full | Full | F19 attributes the claim to the petitioner. F22–F23 capture the court's reasoning and rejection. |
| Endorsement condition and lack of proof (43) | Full | Full | Full | Full | Python restored the entire qualification in F29 with UNCERTAIN polarity. |
| Civil-law possibility and Article 126 limits (16, 44) | Full | Full | Full | Full | F6–F9 and F24–F26 cover both points. F25 overstates a hypothetical as an order. |
| Dismissal and costs (47–50) | Full | Full | Full | Full | F27–F28 retain both results. F30–F31 give the separate reasons. |

**V12 received 11.5/12 (95.8%).** The March topic earns half credit
because the offer applied if immediate payment was wanted, pending a
decision on the payment procedure. F12's excerpt contains more information
than the extracted description. V8 and v10 expressed the condition as a
fact. V8 also included an erroneous March cheque in F16, which v12 avoids.

**The earlier F21 attribution issue is resolved in F15.** V10 F21 gave
the Superintendent both roles. V11 F17 separated the parties but classified
their affidavit account as a court order. V12 F15 identifies E2 as the
filer and sender and E10 as adviser. It carries `RESPONDENT_ARGUMENT /
RECORDED` with internal attribution to the respondent. The compact excerpt
covers the affidavit. The full evidence and edge 16 establish the timing.

Three limitations remain outside the topic score.

- **Missing argument.** Lines 38–39 give the respondent's own submission
  against treating the cheque as communication and against a language
  entitlement. F20 stops at the regional argument. F21 and F23 express the
  court's conclusions. The separate respondent argument is missing. V10
  F36 preserved at least its first part. The currency analogy on line 42
  is also absent as a distinct fact.
- **Labels.** Zero automatic warnings coexist with incorrect labels.
  F10 (benefit entitlement) and F11 (reminders) are marked `ORDERED`.
  F25 records conditional reasoning as an affirmative order. F1 treats the
  filing as a contention even though F14 describes it procedurally.
- **Evidence selection.** The compact excerpts for F12 and F14 omit
  their dates. The full graph preserves both source lines. F17 correctly
  reports that the court set the envelope issue aside, but its linked
  quotation covers only the discussion. The following sentence establishes
  both the decision and the reason.

### Focused coverage

The five coverage calls returned decisions for 25 chunk-local targets,
including overlap. Of these, 21 pointed to a fact citing the target,
three pointed elsewhere and one returned `NONE`. A later Python repair
raised direct citation coverage to **22/25 (88%)**. On the 20 targets
shared with v8, v12 remains level with v11 at **17/20 (85%)**.

| Passage | What happened |
| --- | --- |
| [Chunk 1 Q21](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/reports/coverage/chunk_0001.json) | F7 cites the neighboring default-payment rule. The specific consequence of no agreement is less explicit. |
| [Chunk 2 Q9](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/reports/coverage/chunk_0002.json) | The model chose NONE for the immediate-payment question. This explains why the three warnings do not list every omission. |
| [Chunk 2 Q16](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/reports/coverage/chunk_0002.json) | F17 cites Q15 instead of the court's refusal to decide the issue in Q16. |
| [Chunk 3 Q16](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/reports/coverage/chunk_0003.json) | Initially mapped to F23. The later endorsement repair added F29. This warning was resolved in the graph. |

## Relationships

V12 contains 12 `SUPPORTS`, three `PRECEDES` and one `OPPOSED_BY`.
All 16 directed endpoint/label combinations are distinct. No causal
labels survived. V8 had 24 `LEADS_TO` and one `CAUSES`, v10 had 15
`LEADS_TO`, and v11 had no causal labels.

### Seven connections tracked in the v11 audit

Numbers below are one-based positions in each compact relationship array.

| Connection | v8 | v10 | v11 | v12 |
| --- | ---: | ---: | ---: | --- |
| Enclosure → constitutional relief unavailable | 6 | 2 | 1 | 1 · F4 → F5 |
| Offer → refusal | 17 | 10 | 5 | 5 · F12 → F13 |
| Petitioner's position → contrary holding | 27 | 21 | 6 | 6 · F19 → F21 |
| Non-reliance → question left open | 23, 26 | 17 | Missing | 15 · F16 → F18 |
| Article 126 reasoning → dismissal | 33 | 26 | 10 | 10 · F26 → F27 |
| Unsustainable complaint → dismissal | 34 | 28 | Missing | 11 · F30 → F27 |
| Grievance → costs decision | 35 | 29 | Missing | 12 · F31 → F28 |

V12 recovered all three missing connections. The log says **two restored**
because the final repair step specifically replaced candidates 13 and 11
with edges 15 and 16. Edge 16 adds **F14 PRECEDES F15**, outside the
seven-link checklist. The earlier relationship pass already corrected the
dismissal and costs links from chunk 4. The nine held candidates remain
in the review file. Candidate 6, receipt followed by return, merits a
chronology check. Candidate 20 connects the language holding to Article
126 relief and merits a reasoning check. Neither should be accepted as
causation solely on its original label.

### All 16 exported links

| Credit | V12 edge positions | Assessment |
| --- | --- | --- |
| Full | 1, 2, 4, 5, 6, 8, 10, 11, 12, 15, 16 | 11/16 (68.8%). Correct direction and strength, including the new filing sequence. |
| Partial | 3, 7, 9, 13, 14 | 5/16 (31.3%). Edge 3 calls a conditional alternative an order. Edge 7 overstates the dependency between two grounds. Edge 9 compresses conditions on payment. Edges 13–14 treat concurrence as independent support for dismissal. |
| Unsupported | None | 0/16 (0%). This assessment applies only to exported links. |

The weighted score is **(11 + 5 × 0.5) / 16 = 84.4%**. V11 scored
85.0% on ten edges. The 0.6 percentage point difference accompanies four
more fully supported links and two more partial links. The seven selected
connections were present in v8 and v10 by design. Their coverage measures
regressions on those connections only.

## Retries and elapsed time

| Measure | v8 | v10 | v11 | v12 |
| --- | ---: | ---: | ---: | ---: |
| Failed replies / requests | 1/11 (9.1%) | 1/12 (8.3%) | 3/18 (16.7%) | **0/15 (0%)** |
| Chunks needing fallback after failure | 1/4 (25%) | 1/4 (25%) | 3/4 (75%) | **0/4 (0%)** |
| Prompt / generated tokens | 26,149 / 29,519 | 26,195 / 30,359 | 39,252 / 40,733 | 32,199 / 16,070 |
| Ollama time in rejected replies | 4m 47.66s | 5m 17.03s | 15m 30.23s | **0s** |
| Ollama coverage time | 40.97s | 12.94s | 11.77s | 12.66s |
| Extraction | 18m 29.06s | 19m 19.87s | 25m 51.75s | 10m 34.47s |
| Merge and export | 0.084s | 0.125s | 0.366s | 0.295s |
| Total | 18m 29.24s | 19m 20.15s | 25m 52.18s | **10m 34.85s** |
| V12 time saved | 7m 54.39s (42.8%) | 8m 45.30s (45.3%) | 15m 17.33s (59.1%) | — |

Chunks 1–3 started directly with separate entity, fact and link requests
because each exceeded the 900-token routing threshold. All nine replies
matched v11's accepted model response content exactly. Chunk 4 used one
combined request. Five coverage calls brought the total to 15. Every
request succeeded on its first attempt. The word “Recovering” in the log
comes from the reused extraction function.

V11 spent 930.23 seconds on three 8,192-token failed generations. V12
skipped them. Accepted Ollama calls took 633.88s in v12 versus 620.71s in
v11, so the net gain came from avoiding failed work. These observations
use one saved run per version with matching judgment and chunk hashes,
model digest, 16,384-token context and 8,192-token initial output limit.
No extraction was rerun.

## Evidence files

| Version | Compact JSON | Full graph | Runtime |
| --- | --- | --- | --- |
| v8 | [Compact](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) | [Full](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json) | [Report](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/reports/pipeline_report.json) |
| v10 | [Compact](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) | [Full](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json) | [Invocation](../../../dataset/fundamental_rights/graph_extraction/runs/v10/SLLR-1978-V1-009/reports/invocations/20261214T185330-646413Z.json) |
| v11 | [Compact](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) | [Full](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json) | [Invocation](../../../dataset/fundamental_rights/graph_extraction/runs/v11/SLLR-1978-V1-009/reports/invocations/20261214T194604-287791Z.json) |
| v12 | [Compact](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json) | [Full](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/merged/full/SLLR-1978-V1-009.json) | [Invocation](../../../dataset/fundamental_rights/graph_extraction/runs/v12/SLLR-1978-V1-009/reports/invocations/20261214T212842-284792Z.json) |

Generated files are local to the workspace. For the next trial, include the
cases that failed in the original batch and track the same omission and
attribution checks alongside runtime.
