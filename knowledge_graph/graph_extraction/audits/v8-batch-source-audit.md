# v8 batch source audit

This snapshot covers the four published v8 graphs available on 12 December
2026. The source is the corresponding cleaned judgment in the dataset. The
first ten judgments had four completed exports, two failed extractions, one
case in progress, and three cases waiting when checked.

## Whole-file checks

| Case | Chunks | Entities | Facts | Relationships | Citations | Merged records kept | Full evidence spans | Final evidence excerpts | Elapsed time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| SLLR-1978-V1-006 | 3 | 33 | 53 | 26 | 1 | 113/113 | 243/243 | 80/80 | 19m 42.75s |
| SLLR-1978-V1-009 | 4 | 32 | 59 | 37 | 0 | 128/128 | 278/278 | 96/96 | 18m 29.24s |
| SLLR-1978-V1-011 | 12 | 132 | 242 | 103 | 1 | 478/478 | 1,207/1,207 | 346/346 | 104m 16.13s |
| SLLR-1978-V1-013 | 3 | 30 | 59 | 25 | 0 | 114/114 | 283/283 | 84/84 | 24m 15.53s |
| **Total** | **22** | **227** | **413** | **191** | **2** | **833/833 (100%)** | **2,011/2,011 (100%)** | **606/606 (100%)** | |

All four compact JSONs passed the expected export schema, case identity checks,
and checks for duplicate IDs and broken participant or relationship endpoints.
The published files match the archived exports byte for byte and match their
CSV fingerprints. The full graphs passed their schema and source-coordinate
checks against the cleaned text. All 222 `F…` references in relationship
descriptions resolve to an existing final fact ID. The source review below
checks whether selected facts and links convey the right meaning.

## Source accuracy scores

| Case | Key entity coverage | Key fact coverage and accuracy | Relationship quality sample | Listed precedent coverage |
| --- | ---: | ---: | ---: | ---: |
| SLLR-1978-V1-006 | **90.0%** (9/10) | **81.3%** (6.5/8) | **25.0%** (1.5/6) | **100%** (1/1) |
| SLLR-1978-V1-009 | **80.0%** (8/10) | **93.8%** (7.5/8) | **75.0%** (4.5/6) | No listed precedents |
| SLLR-1978-V1-011 | **100%** (10/10) | **87.5%** (7/8) | **16.7%** (1/6) | **16.7%** (1/6) |
| SLLR-1978-V1-013 | **85.0%** (8.5/10) | **81.3%** (6.5/8) | **33.3%** (2/6) | No listed precedents |
| **Pooled score** | **88.8%** (35.5/40) | **85.9%** (27.5/32) | **37.5%** (9/24) | **28.6%** (2/7) |

Entity coverage uses ten case-specific source referents. Fact coverage uses
eight source topics. Each earns one point if captured accurately, half if
incomplete, conflated, or inconsistently attributed, and zero if missing or
materially wrong. Relationship scores use six links at evenly spaced positions
in each final array, including the first and last link. One point requires
supported endpoints, direction, and relation strength. Half credit means a
defensible connection with a weaker or different label. A link receives zero
if the connection is unsupported, reversed, or redundant as a causal claim.
The citation score compares dedicated citation records with the case lists
printed with the judgments. These are manual coverage and sample scores. The
previous Adiapathan audit used 12 fact topics and reviewed all 37 links.

### SLLR-1978-V1-006 — Gnanatilleke and Sirimane

- **Entities.** Both petitioners, the Attorney-General, the Government Agent,
  the farm, Articles 12(1) and 126(2), the Crown Lands Ordinance, and the Land
  Commissioner appear. The Supreme Court has no node. E9 puts a cited decision
  in the `LEGAL_PROVISION` class, even though the citation record identifies it
  as a case.
- **Facts.** The land scheme and selections (F1, F9–F11), the shortage (F4,
  F31–F32), withdrawal of the political claim (F33), delegated authority
  (F39), the bona fide mistake holding (F7, F49), and dismissal without costs
  (F51) are covered. Rejection and denial of land ownership receive half
  credit (F2, F29) because F47 reverses who said the petitioners owned land.
  F27 receives zero for the correction by State Counsel. The judgment's
  “former allegation” concerns succession to the father's land, and the
  graph attributes the correction to a claim about UNP support.
- **Relationships.** One-based edges 1, 6, 11, 16, 21 and 26 scored
  0, 1, 0, 0.5, 0 and 0. Edge 11 says alleged possession supports the claim that
  the allegation of possession was false. Edge 26 makes the dismissal cause
  the refusal, two descriptions of the same outcome.
- **Citation.** The graph captures the listed Wijesinghe authority and marks
  it `FOLLOWED`. The cited case ID is unresolved.

### SLLR-1978-V1-009 — Adiapathan

- **Entities.** Adiapathan, the Attorney-General, the EPF Superintendent, the
  EPF, Articles 126, 22(2)(a) and 22(2)(c), and the cheque appear. The Central
  Bank and Supreme Court lack nodes. Four dates are typed as `PERSON`.
- **Facts.** The application and requested relief (F1–F2), Sinhala cheque and
  return (F5–F6), response and Tamil translation (F23–F24, F30), treatment of
  Article 22(2)(a) and (c) (F35, F38, F44–F45), civil-law payment reasoning
  (F12–F15), endorsement qualification (F52), and dismissal (F53) are covered.
  The Article 22(1) submission gets half credit. F42 omits the regional Tamil
  administration qualification, and F51 separately asserts that the cheque
  was drawn in Colombo without clear evidence.
- **Relationships.** Edges 1, 8, 15, 23, 30 and 37 scored 0.5, 0.5, 0.5, 1, 1
  and 1. The first three overstate causation in a filing, overlapping
  legal-tender reasoning, and the sequence of a request and reply.
  The [full v8 case audit](v8-source-audit.md) covers all 37 links.

### SLLR-1978-V1-011 — Wijesinghe

- **Entities.** Nimala Wijesinghe, Indra Ranjini, the Attorney-General,
  Postmaster General, Cabinet, Political Victimization Committee, G. P.
  Thambiah, and Articles 12(2), 55(1), and 126 appear. Several identities are
  split across nodes. Postmaster General also appears under multiple
  inconsistent classes.
- **Facts.** The appointment and termination (F1–F3, F167), complaint about a
  lack of hearing and claimed equality rights (F4–F5), Ranjini's separate
  inquiry (F38, F127), Cabinet power subject to rights review (F49, F214),
  procedural defects (F54, F192), common-law dismissal and contractual remedy
  (F10–F11), and dismissal without costs (F155–F156, F238–F239) are covered.
  The quoted precedent's findings receive zero for attribution. F69 presents
  a passage from *Budhan Chowdhary* as a finding about the Sri Lankan case
  itself.
- **Relationships.** Edges 1, 21, 42, 62, 83 and 103 scored 0.5, 0, 0, 0.5, 0
  and 0. Appointment precedes termination in edge 1. The absence of a
  hearing in edge 21 fails to support the general rule limiting fundamental
  rights jurisdiction. Edge 103 treats two records of one dismissal as
  cause and effect.
- **Citations.** The judgment lists six decisions. The graph includes one
  recognizable, truncated title for *State of Jammu and Kashmir v. Ghulam
  Rasool*, with an unresolved case ID. The dedicated citations for
  *Siddappa*, *Budhan Chowdhary*, *Snowden*, *Fernando*, and *R v. H.K.
  (Infant)* are missing, even where their reasoning appears elsewhere.

### SLLR-1978-V1-013 — Ranatunga

- **Entities.** Ranatunga, the fifth respondent, the Post Office, the
  Superintendent, the Grama Sevaka, Document 1R2, Article 126(2), and the
  Supreme Court appear. Jayawardena receives half credit because the node
  groups Jayawardena “and Others” as one person. Article 17 is missing as
  an entity. F34 calls Article 17 `E10`, which is Article 126(1) in the
  final export. F29 and F30 likewise use `E11` for Document 1R2, although
  the document is `E22`.
- **Facts.** The acting appointment (F1), 27 June 1978 selection and notice
  (F42), resolution on a preliminary objection (F33), pre-commencement bar
  (F45–F46), and late filing and dismissal without costs (F49, F54–F55)
  are covered. The selection allegation gets half credit because F41 labels
  it a court finding. The conditional deadline gets half credit because F48
  preserves the correct 1978 start date while F15 uses 1979 by following the
  inconsistent headnote. Interpretation of “thereof” gets half credit. F51
  and F52 report the ruling, while F44 and F50 mark party submissions as
  `COURT_FINDING`.
- **Relationships.** Edges 1, 6, 11, 15, 20 and 25 scored 0.5, 0.5, 0, 0.5,
  0.5 and 0. Edge 11 labels a procedural disposition as support for Article
  17. Edge 25 treats concurrence as causing dismissal and quotes Ismail
  even though its source endpoint is Wanasundera.

## Duplicate handling

| Case | Entity IDs consolidated by Python | Fact IDs consolidated by Python | Distinct entity name/type keys | Distinct fact description/label keys | Distinct directed relationship keys |
| --- | ---: | ---: | ---: | ---: | ---: |
| SLLR-1978-V1-006 | 0 (33 → 33) | 0 (53 → 53) | 31/33 (93.9%) | 52/53 (98.1%) | 26/26 (100%) |
| SLLR-1978-V1-009 | 1 (33 → 32) | 0 (59 → 59) | 28/32 (87.5%) | 59/59 (100%) | 37/37 (100%) |
| SLLR-1978-V1-011 | 3 (135 → 132) | 0 (242 → 242) | 90/132 (68.2%) | 240/242 (99.2%) | 103/103 (100%) |
| SLLR-1978-V1-013 | 2 (32 → 30) | 0 (59 → 59) | 28/30 (93.3%) | 59/59 (100%) | 25/25 (100%) |

Consolidation counts come from the saved maps from chunk IDs to final IDs.
The distinct-key rates use normalized entity name plus type, normalized fact
description plus source type and legal status, and directed endpoints plus
relationship label. Equal keys flag possible duplicates. A semantic duplicate
can use different words, and a generic title can denote two different people.

Confirmed repetitions include the Attorney-General and F51/F53's dismissal
in 006, the same cheque receipt in F5/F19 and the same return in F6/F20 in 009,
Indra Ranjini and the repeated submissions F221/F228 and F222/F229 in 011,
and the fifth respondent across E11, E13 and E27 in 013. The merge preserved
all 833 records that reached export. Its conservative overlap rules still
left repeated meanings in the merged graph.

## Incomplete extractions

| Case | Progress and saved error | Elapsed before stop |
| --- | --- | ---: |
| SLLR-1978-V1-010 | 17 of 29 chunk JSONs saved. Recovery facts for chunk 18 exhausted both budgets. The first response stopped at 8,192 generated tokens. The expanded retry stopped at 13,821. Both ended with `done_reason: length`. | 107m 34.95s |
| SLLR-1978-V1-012 | 2 of 4 chunk JSONs saved. Chunk 3's coverage call returned complete JSON three times, but each reply reused fact ID `F013`. The last two replies each contained only one proposed fact, which isolates the collision with the base graph. | 29m 25.79s |

Case 014 had a running pipeline report, with 3 of 21 chunk files present
at the last check. Cases 015, 017 and 018 were pending. The failed cases
have no final graph to score. Their saved replies and accepted chunks
remain under `dataset/fundamental_rights/graph_extraction/runs/v8/`.

For 010, use a smaller facts-only request for that recovery chunk, sharing its
already accepted entities and retaining the same evidence IDs. For 012,
assign unused IDs in Python to coverage additions before merging, while
still checking their evidence and referenced entities. Both repairs can
target the failed stage and reuse the completed chunks.
