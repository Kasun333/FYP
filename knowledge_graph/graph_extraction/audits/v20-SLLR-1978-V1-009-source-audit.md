# V20 source audit · SLLR-1978-V1-009

**Adiapathan v. Attorney-General & Another · run of 30 December 2026, 19:05 · Qwen 3.5 9B Q4**

**Score: 82 out of 100.** This is the average F1 for entities, facts and relationships. If a fact's quote and labels
must also be right, it is 78.

Claude read every final record against the [cleaned judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt)
and matched it by meaning to the [source inventory](SLLR-1978-V1-009-source-inventory.md). The inventory is a proposed
reading, not an expert-approved answer, and there was no second reviewer. One case does not give a score for v20 overall.
Audited file: `runs/v20/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json`, SHA-256 starts with `dbf3bcebae0e0201`.

## Scorecard

| Part | Precision | Recall | F1 |
| --- | ---: | ---: | ---: |
| Entities | 18/18 (100%) | 18/21 (85.7%) | 92.3 |
| Facts, by meaning | 31/34 (91.2%) | 44.5/52 (85.6%) | 88.3 |
| Facts, with quote and labels also right | 24/34 (70.6%) | 42/52 (80.8%) | 75.3 |
| Relationships | 15/15 (100%) | 16/32 (50.0%) | 66.7 |
| Citations | None listed | None in the judgment | Correct |

- Fact recall counts 42 full matches and 5 partial matches at half credit. The strict row counts full matches only.
- Repeated facts are not removed from precision. A repeated match counts once in recall.
- 15 links cover 16 reference links, because one compound fact can cover two of them.

## Checks by script

- All fact and link quotes are in the judgment, and the file passes Neo4j validation with no warnings.
- The court, the date (19 June 1979) and the case number are correct.
- 8 of 34 facts have no link. 5 entities are in no fact: Central Bank, Sri Lanka, Supreme Court, Samerawickrame J. and
  Employees' Provident Fund.
- F2, F3 and F19 list the same entity twice as a participant. 3 link descriptions show raw fact IDs.

## Mistakes

Fact IDs in this section are from the v20 result.

| Problem | Facts |
| --- | --- |
| The quote does not prove the fact | F17 quotes the envelope discussion, not that the Court left it undecided. F24 is about legal tender, but quotes the sentence on the cheque's language |
| Unclear wording | F14 omits that the petitioner was asking for the order. F15 says "Sinhala and Tamil translation" for a Sinhala cheque with a Tamil translation. F19 mixes counsel's two arguments |
| Wrong label | F1 is a filing, not a contention. F5 and F26 should be HELD, not ORDERED. F3, F13 and F15 should be ALLEGED |
| Repeated | F1 and F14, F4 and F21, F5 and F26, F7 and F24. F25 repeats F8 and F9. Most pairs come from the headnote and the judgment |

The entity description of the Central Bank also calls it an "employer", which the judgment does not say.

## Missing

IDs in this section are from the source inventory.

| Part | Missing | Partly covered |
| --- | --- | --- |
| Entities | E16 Colombo, E17 Northern Province, E18 Eastern Province | |
| Facts | F16, F23, F32, F35, F36 | F13, F15, F20, F24, F42 |
| Relationships | R4, R6, R8, R9, R10, R12, R13, R16, R17, R18, R19, R22, R23, R25, R27, R29 | |

The missing links are mostly the respondent's replies to the petitioner's arguments, and the reasons for the
Article 22(2)(a) ruling.
