# V17 recovery and source audit · SLLR-1978-V1-010

**Palihawadana v. Attorney-General and Two Others · Supreme Court · S.C. No. 12 of 1979 · 16 December 2026**

**The restart worked. Keep v17’s recovery logic, but review this graph before using it for research.** V17 reused 17 completed chunks and the accepted entity response for chunk 18. It recovered both chunks 18 and 25 and merged all 29. Repetition still occurred during generation. In particular, the fallback for one passage attached eight unrelated claims to a sentence about voters and residence. The final graph also blurs differences between the three judges’ opinions.

[Cleaned judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-010.txt) · [Compact JSON](../../../dataset/fundamental_rights/graph_extraction/runs/v17/SLLR-1978-V1-010/merged/SLLR-1978-V1-010.json) · [Full graph](../../../dataset/fundamental_rights/graph_extraction/runs/v17/SLLR-1978-V1-010/merged/full/SLLR-1978-V1-010.json) · [All 138 relationship assessments](v17-SLLR-1978-V1-010-relationships.md)

## Scorecard

| Measure | Result | Score |
|---|---:|---:|
| Verified v16 chunk reuse | 17/17 | **100%** |
| Completed chunks | 29/29 | **100%** |
| Recovered chunks that required fact splitting | 2/2 | **100%** |
| Accepted new Ollama responses | 53/61 | 86.9% |
| Failed attempts, lower is better | 8/61 | 13.1% |
| Compact and full JSON schemas | 2/2 | 100% |
| Final merged records preserved in compact JSON | 915/915 | 100% |
| Exact full evidence offsets | 2,132/2,132 | 100% |
| Distinct targeted passages cited by a fact | 39/47 | 83.0% |
| Selected entities represented by a named node | 18/20 | 90.0% |
| Entities used as fact participants | 163/216 | 75.5% |
| Weighted coverage of 20 judgment topics | 17/20 | **85.0%** |
| Completely missing topics, lower is better | 1/20 | 5.0% |
| Selected speaker labels correct | 13/20 | **65.0%** |
| Recovered chunk 18 facts supported by their own excerpt, weighted | 25.5/41 | **62.2%** |
| Recurring propositions represented once, selected examples | 4/12 | 33.3% |
| Fully supported fact relationships | 35/138 | **25.4%** |
| Weighted relationship quality | 63.5/138 | **46.0%** |
| Facts connected to another fact | 230/537 | 42.8% |
| Numbered precedent entries represented | 21/21 | 100% |
| Distinct listed entries per exported citation | 21/24 | 87.5% |

The run used Qwen3.5 9B Q4_K_M. This is a mixed graph with v16 content for chunks 1–17 and v17 processing for the remaining 12. V16 stopped before merging, so a same-case comparison of final accuracy or full-run speed is unavailable. The scores use this judgment only. Topic, entity, duplicate and attribution checks are manual checklists. The relationship review covers every exported edge. Full credit is 1, partial credit 0.5 and unsupported or missing content 0. No independent reference graph was available to calculate overall precision, recall or F1.

## 1. Proof of resume and recovery

I compared the [resume receipt](../../../dataset/fundamental_rights/graph_extraction/runs/v17/SLLR-1978-V1-010/reports/resume_v16.json), the supplied terminal log and the saved checkpoints with the original v16 directory.

- The two chunk manifests match. The judgment hash and all v17 chunk text and metadata hashes match the manifest.
- All 17 results and their coverage reports match v16. The original input fingerprints, imported result hashes and **52 associated raw responses** passed verification. V17 recorded new input fingerprints and retained the original fingerprints for provenance.
- The separate chunk 18 entity checkpoint contains **10 entities**. Its accepted result and raw hash match v16 and the first raw response listed in v17’s completed chunk. The first new request was for facts Q1–Q8.
- Every one of the 29 completed chunk results has the correct case and chunk IDs. Their response and result hashes passed. The v16 archive remains in place.

### What happened to the repetitive generation?

V16 stopped after producing 8,192 and then 13,821 tokens for chunk 18 facts. V17 skipped that whole-chunk retry and divided the fact task. The new run recorded five fact-window limits, one repeated-description rejection and two output-length failures. All eight failed requests were in chunks 18 and 25.

| Chunk | Accepted fact groups | Failed attempts | Final chunk facts |
|---|---|---:|---:|
| 18 | Q1–8, Q9–12, Q13, Q14, Q15 compact, Q16, Q17–20, Q21–24, Q25 | 6 | 41 |
| 25 | Q1–8, Q9–12, Q13–16, Q17 | 2 | 28 |

[Chunk 18 recovery record](../../../dataset/fundamental_rights/graph_extraction/runs/v17/SLLR-1978-V1-010/reports/coverage/chunk_0018.json) · [Chunk 25 recovery record](../../../dataset/fundamental_rights/graph_extraction/runs/v17/SLLR-1978-V1-010/reports/coverage/chunk_0025.json)

All 25 chunk 18 passages appear in fact evidence. The focused coverage filter selected **zero** passages there, so the zero unresolved count says little about factual quality. The chunk had 14 record warnings.

### Chunk 18 evidence audit

I checked all 41 descriptions against their assigned excerpts, with speaker and polarity assessed separately. F-numbers refer to the compact graph.

| Evidence support | Count | Facts |
|---|---:|---|
| Full | 22 | F277–281, F283, F286, F288–294, F303–304, F309–312, F314, F317 |
| Partial | 7 | F282, F284, F287, F307–308, F313, F316 |
| Unsupported by the assigned excerpt | 12 | F285, F295–302, F305–306, F315 |

- **Q15, line 147.** Its first reply reached 8,192 tokens. The compact retry produced ten facts. Only F293 and F294 describe the voter registration and short residence stated there, giving **2/10 (20%)** support. Both are marked `NEGATED` despite the affirmative allegations. F295–302 introduce counsel, employers, institutions and other details absent from this passage. Some appear elsewhere in the judgment.
- **Other examples.** F285 repeats the two-daughters example using unrelated evidence. F286 cites the correct sentence. F287 assigns land to the father where the text says the family. F305–306 transfer the previous family’s circumstances to the next example. F307–308 blur the family relationships. F282 and F284 add a speaker to narrative statements. F313 describes 2R1 as a regulation, and F316’s excerpt supports control over forms but omits counsel’s full assertion.
- **Speaker and polarity, line 150.** F310 and F317 preserve the petitioner’s argument. F315 and F316 label related submissions as court findings. F311–F316 combine `COURT_FINDING` with internal `ALLEGED` and `NEGATED`. The court’s reasoning must be separated from what counsel claimed.

The change successfully prevents these observed failures from stopping the job. It still accepts some paraphrased repetitions and irrelevant records. A successful retry establishes that the response could be processed. It does not guarantee that each claim follows from its cited sentence.

## 2. Format, preservation and evidence

| Record type | Across 29 chunks | Full merged | Compact export |
|---|---:|---:|---:|
| Entities | 285 | 216 | 216 |
| Facts | 538 | 537 | 537 |
| Fact relationships | 245 | 138 | 138 |
| Citations | 27 | 24 | 24 |

All 285 entity and 538 fact inputs have valid final ID mappings. Of 245 candidate edges, 125 were retained, 13 corrected and 107 held for review (43.7%). None were restored. The preservation percentage is for the final export after these decisions.

I checked the stored full-graph hash, both schemas, reference integrity and the field projection of every exported record. All 682 participant references and 276 structured edge endpoints resolve. All 699 compact excerpts occur in the source. The targeted coverage reports count 42/51 passage occurrences (82.4%) with supporting fact citations, or 39/47 (83.0%) after removing overlap by source offsets. There were nine unresolved occurrences, 120 chunk warnings and 33 final fact-label warnings. These counts overlap and should not be added together.

**Stale inline IDs remain.** Of 32 fact descriptions with E-numbers, 31 mention at least one ID absent from that fact’s structured participants. This is a warning flag. For example, F175 calls Siripala E4, while the final E4 is the Supreme Court. F209 calls Anura Daniel E1, which is the petitioner. The structured references passed validation. The free text needs correction.

[Export mapping](../../../dataset/fundamental_rights/graph_extraction/runs/v17/SLLR-1978-V1-010/reports/export_report.json) · [Merge review](../../../dataset/fundamental_rights/graph_extraction/runs/v17/SLLR-1978-V1-010/review/merge_review.json) · [Candidate relationships](../../../dataset/fundamental_rights/graph_extraction/runs/v17/SLLR-1978-V1-010/review/relationship_review.json)

## 3. The judgment and the extracted facts

**The disposition is present.** The application was dismissed without costs. The main interpretive risk comes from collapsing separate opinions into a single court voice.

| Opinion | What the judgment says | Graph issue |
|---|---|---|
| Sharvananda J., lines 44–99 | The eligibility function is valid and severable. Arbitrary selection of 1,000 from the eligible class is unconstitutional. This petitioner falls outside the class. | F187–190 capture the distinction. F171–172 overstate it as invalidity of the entire scheme. |
| Wanasundera J., lines 100–178 | The scheme itself was valid. Timing, misapplication of criterion (c), family assets and the treatment of excluded electorates mattered separately. | F401–412 preserve much of this, but F401 can appear to contradict F172 when read without the judge’s identity. |
| Ismail J., lines 179–223 | The scheme continued beyond inauguration. The jurisdiction objection failed. The petitioner still failed the eligibility test. | F533 and F535–537 retain the result, but all four are exported as `ALLEGED`. F531’s eligibility language needs the surrounding temporal context. |

None of the seven checked records F187, F190, F401, F403, F409, F533 and F535 identifies its authoring judge through a participant link. Preserve the opinion heading and judge as provenance before considering cross-opinion consolidation.

### Twenty-topic checklist

| Topic | Lines | Compact IDs and assessment | Credit |
|---|---|---|---:|
| Article 126 application, Articles 12(1) and (2), requested form | 40, 46, 186 | F38, F432, F496 | 1 |
| Political affiliation and alleged exclusion | 46, 180 | F41, F414, F495 | 1 |
| January requests and interview | 105–107, 185 | F198–204, F423–426 | 1 |
| February deadline and later refusal | 185 | F427–428 distinguish delay from the subsequent response | 1 |
| MP’s August distribution and denial | 110 | F205–206 contain both, with conflicting repetitions later | 1 |
| Quota and total places | 79, 113, 170 | F218 has 1,000 per electorate. F219 gives about 168 people overall. F396 gives 168,000. Line 113 has damaged numerals. | 0.5 |
| Unemployment, age, family income and residence | 80–83 | F118–123 | 1 |
| Opportunity to be considered versus entitlement to a job | 13 | F9–10 | 1 |
| Classification and rational connection | 12, 61–65, 131 | F7, F75, F255 | 1 |
| Valid eligibility test versus invalid discretionary selection | 90–98 | F187–188 preserve severability, F171–172 lose its scope | 0.5 |
| Family means, uncontested evidence and ineligibility | 95, 215 | F503–509 | 1 |
| Standing and personal infringement | 13, 98, 215 | F15–16, F189–190, F511 | 1 |
| Priority and discretion in criterion (c) | 139–145, 163 | F269–270, F359–362 | 1 |
| Examples of allegedly unequal distribution | 146–147 | F277–309 cover examples but mix family details and supporting passages | 0.5 |
| Party distribution allegation and MP’s denial | 151 | F318–320 | 1 |
| Scheme validity and constitutional timing across opinions | 173–174, 219–222 | F401–406 and F529–535 preserve competing temporal reasoning without clear authorship, F524 assigns the objection to the wrong side | 0.5 |
| Exclusion of SLFP electorates and effect on petitioner | 170, 177, 218 | F409–410, F517–518 | 1 |
| Why the personal political claim was left undecided | 215 | F510–512 | 1 |
| Dismissal without costs | 99, 178, 222–223 | F190–191, F412, F536–537, with status warnings | 1 |
| Deputy Solicitor-General’s quotation from Holmes on administrative latitude | 145 | F273 retains the broad submission but omits the quoted authority and maxim from fact descriptions. E137 names Holmes. | 0 |

Fifteen topics received full credit, four partial and one zero. The last item is supporting reasoning, so the missing topic is less consequential than the conflicting statements of the holdings. Separately, the compact metadata omits the judgment date despite 27 April 1979 on lines 10 and 43 and in F36. Check the original scan before normalizing the inconsistent 7.9.79 and 7.9.78 dates in line 219.

### Attribution

This check compares the structured speaker group with the source for 20 selected statements across the judgment. A correct speaker can still have an incorrect status or polarity.

- **13 correct** — F41, F43, F145, F146, F205, F206, F231, F310, F318, F320, F533, F535, F536.
- **7 incorrect** — F174 assigns the respondent’s standing objection to the petitioner. F179, F209 and F210 misclassify the MP’s affidavit or denial as the petitioner’s account. F228 assigns the petitioner’s counsel to the respondent. F315 treats the political discrimination submission as a finding. F524 assigns the respondent’s timing argument to the petitioner. See lines 95, 110, 117, 150 and 218–219.

### Entities, duplicates and citations

The 18 named nodes found were the petitioner E1, Attorney-General E2, Supreme Court E4, three judges E5/E6/E31, Anura Daniel E35, the second and third respondents E95/E96, opposing counsel E9/E10, Job Bank Scheme E7, circular E103, constitutional provisions E12/E119/E210 and political parties E36/E37. Affidavits X11 and 2R3 lack independent named nodes. They are mentioned elsewhere, including F513 and E202’s description.

**Entity fragmentation is substantial.** There are 148 normalized name strings for 216 nodes (68.5%). Lowercasing and stripping punctuation alone finds 15 Attorney-General, 13 Job Bank Scheme and seven Dr Colvin R. de Silva records. The petitioner appears under E1, E23, E101 and E118. A name match is a review signal. Distinct people can share a title.

**Fact duplication.** Only two exact normalized description pairs appeared (F9/F56 and F122/F128). The automatic review flagged seven possible pairs. A manual check found the following eight repeated propositions among twelve selected examples.

| Repeated proposition | Examples |
|---|---|
| No right to obtain state employment | F9, F56 |
| Job for at least one person in an unemployed family | F122, F128 |
| August completion of distribution | F205, F209 |
| Denial of discrimination | F206, F210 |
| Two daughters received forms | F285, F286 |
| No application without the MP’s approval | F316, F317 |
| Exclusion concerned implementation | F409, F429 |
| Exclusion had no direct effect on this petition | F410, F430 |

The four single examples were the shop shareholding F288, family running a hotel F309, denial of party-branch distribution F320 and dated February reply F428. This deliberately checks recurring details. It is not a population estimate of the percentage of duplicate facts. Keep conflicting sources and different judges’ reasons separately traceable.

**Citations.** The 21 numbered entries on lines 15–39 are represented, allowing OCR variants. Positions 22, 23 and 24 repeat entries 13, 18 and 19 respectively. The last uses “T raux” instead of “Traux”. This counts the printed list entries, without assuming each entry denotes a different authority. All 24 have a null case ID and `REFERRED_TO` treatment. Line 95 uses the Raich authority to support a proposition, which warrants treatment review. The list score does not establish complete identification of body-only references, accurate modern case names or correct legal treatment.

## 4. Relationship quality

| Label | Full | Partial | Unsupported | Weighted |
|---|---:|---:|---:|---:|
| SUPPORTS | 32 | 47 | 34 | 49.1% |
| OPPOSED_BY | 3 | 5 | 7 | 36.7% |
| CONTRADICTS | 0 | 3 | 4 | 21.4% |
| LEADS_TO | 0 | 2 | 1 | 33.3% |
| **Total** | **35** | **57** | **46** | **46.0%** |

The [edge-by-edge appendix](v17-SLLR-1978-V1-010-relationships.md) gives a reason for each score. Reliable examples include F189 → F190 (ineligibility supporting dismissal), F318 → F320 (allegation and denial) and F509 → F511 (ineligibility and personal infringement). F289 → F290 connects two brothers’ jobs as evidence for each other. F202 → F203 treats a sequence as causation. F160 → F161 mistakes a breach and the governing standard for contradictory statements.

The final graph lacks a direct link from F535 to F536, despite Ismail J.’s explicit reasoning on line 222. The separate Sharvananda dismissal link survives. Of 537 facts, 307 have no exported fact-to-fact edge. Not every fact needs a link. Prioritize the reasons for each judge’s conclusion.

## 5. Runtime and next decision

| Measurement | Result |
|---|---:|
| Previous v16 attempt, stopped on chunk 18 | 1h 26m 14.36s |
| V17 resumed extraction | 50m 53.20s |
| V17 merge | 2.78s |
| V17 resumed elapsed | **50m 56.61s** |
| Combined time spent across the two attempts | **2h 17m 10.97s** |
| New generated tokens | 122,120 |
| Generated tokens in failed attempts | 35,568 (29.1%) |
| Sum of failed Ollama response durations | 14m 26.99s (28.4% of resumed time) |
| Chunk 18 new Ollama time, 16 requests | 15m 17.66s |

The time comparison uses the [v16 failure report](../../../dataset/fundamental_rights/graph_extraction/runs/v16/SLLR-1978-V1-010/reports/pipeline_report.json) and [v17 completion report](../../../dataset/fundamental_rights/graph_extraction/runs/v17/SLLR-1978-V1-010/reports/pipeline_report.json). Reused outputs are excluded from new-request timing. The total includes both attempts’ unsuccessful work. A clean v17 run was not measured.

**Recommendation.** Keep the recovery mechanism. Before batch extraction, prioritize evidence support in overproductive single-passage replies, opinion-level attribution, and relationship labels. Review the ten Q15 facts first. Preserve separate records for different speakers while linking repeats to a common identity. Repair stale IDs and normalize citations with reference to the scan. This audit used the saved outputs only. No pipeline execution or graph edits were made.
