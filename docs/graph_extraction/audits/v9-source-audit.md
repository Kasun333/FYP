# v9 partial extraction review against earlier runs

**SLLR-1978-V1-009 · Adiapathan v. Attorney-General & Another · 14 December 2026**

**Keep v8 as the baseline for this judgment.** It completed four chunks in
18m 29.24s. The v9 trial took 18m 55.06s and stopped during the first chunk's
coverage check. Two replies spent 13m 26.06s listing proposed entities and
neither reached the facts array. The saved v9 work consists of two accepted
stages, with 30 entities, 19 facts and one proposed citation. No relationship
request or merge ran. [v9 invocation](../../../dataset/fundamental_rights/graph_extraction/runs/v9/SLLR-1978-V1-009/reports/invocations/20261214T164045-456192Z.json)
· [v8 final graph](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/merged/SLLR-1978-V1-009.json)

## Same judgment across versions

| Version | Chunks saved | Rejected model replies | Elapsed | Fact coverage | Relationship quality |
| --- | ---: | ---: | ---: | ---: | ---: |
| v1 | 4/4 | 3/13 (23.1%) | 19m 00.26s | 87.5% | — |
| v2 | 4/4 | 3/11 (27.3%) | 18m 27.43s | 91.7% | 58.6% |
| v3 | 2/4 | 5/10 (50.0%) | 23m 32.31s to failure | — | — |
| v5 | 4/4 | 4/14 (28.6%) | 24m 19.76s | 95.8% | 56.8% |
| v6 | 4/4 | 1/11 (9.1%) | 19m 10.76s | 91.7% | 50.0% |
| v7 | 4/4 | 1/11 (9.1%) | 18m 32.86s | 91.7% | 60.8% |
| **v8** | **4/4** | **1/11 (9.1%)** | **18m 29.24s** | **95.8%** | **60.8%** |
| **v9** | **0/4** | **2/4 (50.0%)** | **18m 55.06s to failure** | — | — |

The runs share the source hash, chunk manifest, Qwen model digest, 16,384-token
context, initial 8,192-token output budget, temperature zero and disabled
thinking. Elapsed times use the fresh extraction invocation for each version.
The v3 row uses the archived failed invocation ending in a polarity error.
The earlier console transcript showed 25m 22.36s. A separate later HTTP 500
has no model reply. The v9 row excludes the earlier 2.13s offline attempt.
v4 was an offline export. [v2 invocation](../../../dataset/fundamental_rights/graph_extraction/runs/v2/SLLR-1978-V1-009/reports/invocations/20261210T155920-848928Z.json)
· [v3 invocation](../../../dataset/fundamental_rights/graph_extraction/runs/v3/SLLR-1978-V1-009/reports/invocations/20261211T062948-788373Z.json)
· [v9 settings](../../../dataset/fundamental_rights/graph_extraction/runs/v9/SLLR-1978-V1-009/reports/extraction_run.json)

Scores come from the earlier single-judgment audits. Fact coverage awards one
point per fully represented topic and half for partial coverage across 12 topics.
Relationship quality gives full or half credit for each emitted link according
to support, direction and strength. A dash means unavailable. The batch audit
used a smaller sample. [v1 and v2 scores](../../../dataset/fundamental_rights/graph_extraction/runs/v2/SLLR-1978-V1-009/reports/source_audit.md)
· [v2 through v7 comparison](v7-source-audit.md) · [v8 audit](v8-source-audit.md)

I rechecked the saved v5–v8 compact and full graphs against their schemas and
ID references. Their record counts matched across both files in all four
categories. v8 kept 128/128 records, including 32 entities, 59 facts, 37 links
and zero prior-case citations. v8 also preserved the endorsement qualification
and linked the reason for dismissal to the order as F54 → F53 (`SUPPORTS`).
v9 has no final graph to test for these properties.

## Where v9 spent the time

| Chunk 1 request | Prompt tokens | Generated tokens | Ollama time | Result |
| --- | ---: | ---: | ---: | --- |
| Entities and citations | 1,866 | 2,913 | 1m 55.60s | Accepted |
| Facts | 2,974 | 5,686 | 3m 32.17s | Accepted |
| Coverage, first attempt | 2,652 | 8,192 | 5m 03.70s | Truncated inside entity 102 |
| Coverage, retry | 2,691 | 13,476 | 8m 22.36s | Truncated after entity 190 |

The two failed calls used **71.0% of elapsed time** and **71.6% of generated
tokens**. v8 covered the same four target passages in one 236-token reply
taking 11.85s. v9 generated 21,668 coverage tokens, 91.8 times as many. Its
first chunk alone used 30,267 generated tokens, exceeding v8's 29,519 for
the whole judgment. Average decoding rates were similar at 27.04 tokens/s
for v9 and 27.29 for v8, calculated as total generated tokens divided by
total generation time. Ollama startup took 0.06s.

I decoded complete entity objects up to the truncation point in each raw
reply. The first contained 101 objects and 19 distinct names. The retry
contained 190 objects and 30 distinct names. A single name for the Tamil
cheque appeared 81 times in the retry. Ignoring only the generated entity ID,
80 objects in the first reply and 160 in the retry repeated an earlier
object in that same reply. Both replies ended inside the entities array.
The runner rejected both, keeping the partial records out of the graph.
[First reply](../../../dataset/fundamental_rights/graph_extraction/runs/v9/SLLR-1978-V1-009/raw_outputs/qwen/chunk_0001_coverage/4c3e2488c1314d7ba4599aca0791fd96.json)
· [Retry](../../../dataset/fundamental_rights/graph_extraction/runs/v9/SLLR-1978-V1-009/raw_outputs/qwen/chunk_0001_coverage/c2bc77ce195c4c65a46b9594cf7b82ba.json)

The coverage schema permits an unlimited list of new entities before the
missing facts. The retry used the same schema and raised the budget to
16,384 − 2,652 − 256 = 13,476. The length handler allows one expanded retry,
which explains the stop at attempt 2/3. The smaller passage groups apply to
fact extraction. Coverage uses a separate request. The logs show repetition
but cannot isolate which change in the prompt, schema or earlier records
triggered it. [Coverage code](../../../pipeline/graph_extraction/extract.py)
· [Stage order](../../../pipeline/graph_extraction/staged.py)
· [Coverage instructions](../../../pipeline/graph_extraction/prompts/coverage_v9.txt)

## What the accepted records got right and wrong

These checks compare chunk 1 **before coverage** in both runs. IDs below are
local to the chunk. Both v9 stage checksums and their raw reply hashes matched.
[Cleaned judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt)
· [v8 initial extraction](../../../dataset/fundamental_rights/graph_extraction/runs/v8/SLLR-1978-V1-009/extracted/before_coverage/chunk_0001.json)
· [v9 entities](../../../dataset/fundamental_rights/graph_extraction/runs/v9/SLLR-1978-V1-009/extracted/stages/chunk_0001_entities.json)
· [v9 facts](../../../dataset/fundamental_rights/graph_extraction/runs/v9/SLLR-1978-V1-009/extracted/stages/chunk_0001_facts.json)

| Targeted check | v8 | v9 |
| --- | ---: | ---: |
| Evidence occurrences matching exact source offsets | 84/84 (100%) | 179/179 (100%) |
| Participant IDs resolving to existing entities | 35/35 (100%) | 45/45 (100%) |
| Correct Superintendent in five matched respondent roles | 5/5 (100%) | **0/5 (0%)** |
| Court and three judges represented as distinct entities | 0/4 (0%) | **4/4 (100%)** |
| Coverage targets already cited by a fact | 4/4 (100%) | 4/4 (100%) |
| Current judgment incorrectly listed as a prior case | 0 | 1 |

- **Respondent identity.** Q13, Q16, Q22, Q36 and Q37 concern the Superintendent,
  the second respondent. v8 used E003 in F004, F009, F014, F007 and F008.
  v9 used E2, the Attorney-General, in F6, F8, F13, F17 and F18. E3's description
  identifies the Superintendent, but the coverage payload sends only its name
  `ANOTHER`, its ID and empty aliases.
- **Attribution and polarity.** v9 correctly separates the petitioner's argument
  in F6 from the court's contrary holding in F8. All 19 facts nevertheless use
  `ALLEGED` for both status fields and `AFFIRMED` for polarity. This includes
  ten facts whose source is `COURT_FINDING`. F8 and F9 label holdings as
  `CONTENTION`. The conditional wording in F10, F12, F13 and F14 survives in
  prose but loses its uncertainty in the labels.
- **Classification and citations.** v9 captured the court, judges and counsel.
  It also classified languages, the payment amount, dates and the docket number
  as legal provisions. Its sole citation names this judgment and cites all 38
  passages. Exact source offsets alone cannot establish that a classification
  or a cited authority is correct.
- **Shared boundary error.** Line 26 ends mid-sentence. Line 27 identifies
  the March 1979 item as a communication. v9 F19 and v8 F016 infer a cheque.
  The v8 merged graph keeps that claim in F16 alongside the correct F23.
  Its F12 and F17 also repeat the ordinary payment rule after coverage.

## Recommended next trial

1. Use v8's combined first pass as the comparison baseline. Keep Python-assigned
   IDs and stage caching as separate changes to evaluate.
2. Ask coverage for one short gap decision per target, referencing existing
   facts. Request a new fact only for a confirmed gap. Resolve any missing
   participant separately. On truncation, narrow the task to one passage and
   flag unresolved gaps explicitly. A passage can already be cited and still
   lack an important qualification.
3. Check respondent roles, contradictory status labels, self-citations and
   unfinished sentences before accepting a chunk. Retest the same judgment
   and score the full result with the earlier 12-topic and all-link rubric.
