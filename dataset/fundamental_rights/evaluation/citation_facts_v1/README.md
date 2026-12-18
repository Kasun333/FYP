# Facts-summary citation evaluation dataset, v1

Created from the existing fundamental-rights collection on **18 December 2026**.
This is a **silver-label, retrospective citation-recovery benchmark**. It is ready
for experimental evaluation, with human review still pending. It is not a separate
collection of judgments and is not an expert-validated relevance gold standard.

| Component | Count |
|---|---:|
| Indexed retrieval corpus | 754 cases |
| Facts-summary queries | 382 |
| Development queries | 76 |
| Held-out test queries | 306 |
| Positive query–case labels | 1,113 |
| Extracted cases without eligible labels | 372 |

The original 383 potentially eligible source cases became 382 because one had
only a link to a target with a later extracted judgment date:
`SLLR-1998-V1-040` → `SLLR-2001-V2-037`. This link is excluded here and recorded
in the audit; the original extraction and citation mapping were not changed.

## Start here

1. Read only `dev/queries.jsonl` initially. Each row has `query_id` and `text`.
   Send **only `text`** to BGE/BM25 and to any query-side issue-generation step.
2. Search the existing indexed cases listed in `corpus.jsonl`. Apply the query's
   `excluded_case_ids` in `candidate_masks.jsonl` before taking the top 200 unique
   cases. These remove the source case and detected duplicate/related judgments.
3. Rerank those candidates with Legal-BERT and your other permitted evidence.
   Do not retrieve the source case's original issues, holdings or citations to
   enrich the query; those would disclose information withheld from the user query.
4. Save ranked results with CSV columns `query_id,case_id,rank`, starting at rank 1.
   Use the [scorer](../../../../../evaluation/fr_citations/README.md#score-a-run).
5. Tune settings on the 76 development queries. Freeze settings before accessing
   test labels or using the 306 test queries for the final comparison.

For graph-assisted retrieval, first remove all nodes in `graph_policy.json` and
all their incident edges from the evaluation graph. The list covers query sources
and their detected duplicate/related families across **both** splits. It prevents
their original citation edges from exposing expected results. Indexing their case
documents is still allowed; the per-query source mask governs document retrieval.

## Files

| File | Purpose |
|---|---|
| `dev/queries.jsonl`, `test/queries.jsonl` | Facts-summary query inputs, without source IDs or labels |
| `dev/qrels.tsv`, `test/qrels.tsv` | Standard headerless `query_id 0 case_id relevance` labels, tab separated |
| `qrels.csv` | Combined labels, citation treatments, ordinals and resolution provenance; evaluation only |
| `candidate_masks.jsonl` | Per-query source/duplicate-family exclusions |
| `corpus.jsonl` | Eligible indexed case IDs, source paths, dates and fingerprints |
| `query_metadata.jsonl` | Source IDs, splits, quality flags and exact selected fact spans; audit only |
| `graph_policy.json` | Required node/edge holdout for graph-assisted evaluation |
| `review_queue.csv` | Queries and labels with blank human-review fields |
| `source_audit.csv` | Inclusion/exclusion outcome for every extracted case |
| `citation_exclusions.csv` | Excluded citation occurrences and reasons |
| `omitted_fact_units.jsonl` | Fact units omitted by the summary filters |
| `duplicate_group_evidence.json` | Evidence for detected duplicate/related-case groups |
| `index_snapshot.json` | Active BGE, Legal-BERT facts and BM25 build IDs and source hashes |
| `manifest.json`, `summary.json` | Frozen inputs/output checksums and counts |

No database or embeddings are copied into this directory. `corpus.jsonl` references
the existing repository cases, and the snapshot records which local index versions
were checked. The builder and verification commands are documented
[here](../../../../../evaluation/fr_citations/README.md).

## How queries and labels were made

Queries are **extractive** summaries selected solely from each case's `facts`,
using a fixed within-document sentence-selection recipe. They preserve source
wording, including names and dates. They are capped at 150 words; four are shorter
than 80 words. Each selected passage has a source fact ordinal and character span.
No language-model output is included. Facts that match recognized citation,
case-number or judicial-disposition patterns are omitted.

Labels use the existing canonical `cited_case_id`. A label is included only when
its target is present in all three current retrieval indexes, is outside the
source's duplicate family, and is not demonstrably later than the source using
the extracted ISO judgment dates. Repeated targets are deduplicated. Every label
has relevance **1**; citation treatments are retained as metadata, not converted
into unsupported relevance grades.

The broad task is retrieving cited precedents, including cases distinguished,
doubted or disapproved. A positive label therefore does not mean the case supports
the claimant or the judgment. Uncited cases are **unjudged**, not proven irrelevant.

Excluded citation occurrences:

| Reason | Count |
|---|---:|
| Outside Sri LR / SLR / SLLR scope | 2,407 |
| Resolved target absent from the common index | 238 |
| Unresolved citation | 83 |
| Target judgment date later than source | 1 |

The 754-case candidate pool is **static and retrospective**: it can contain cases
decided after a query's source case. This benchmark measures recovery within your
current collection, not historical availability of precedents. A historical-only
benchmark would need date-filtered candidate pools and separately recomputed
eligible labels and coverage. Non-ISO/missing dates are not treated as verified
chronology, and extracted dates themselves may require checking against PDFs.

Development/test allocation is approximately 20/80, ordered by the latest query
date in each duplicate/related-case group. Missing or non-ISO dates fall back to
the source report year. Exact PDF/facts hashes, court file numbers and very high
fact five-gram overlap identify families; 14 families were detected across the
full corpus. All query variants in a family remain in one split. Detection is
conservative and does not establish that every related case was discovered.

## Review and interpretation

All 382 queries and all relevance labels remain **pending human review**. Automated
validation checks source provenance, leakage patterns, labels, indexes and split
consistency. It cannot establish legal relevance or semantic completeness.

Prioritize the 147 queries flagged for retaining less than one quarter of the
original facts and the 64 with filter omissions; these sets overlap. Review the
full source facts to ensure that the main dispute and necessary context survive.
The four short queries also have explicit flags. Conservative filters can remove
useful procedural context, and automatic summaries can retain background details
or omit a legally significant circumstance.

Make a working copy of `review_queue.csv` for review. Keep the released files
frozen: verification detects any modification. Apply reviewed changes in a new
version instead of silently changing v1 or its held-out test after seeing scores.

Copied wording can inflate lexical/embedding performance relative to genuine
user-written queries. Citation labels are incomplete, and some citations concern
legal issues absent from a facts-only query. Report results as **citation recovery
on extractive facts queries**, alongside these limitations. Do not interpret a
score as overall legal accuracy or proof that uncited results are irrelevant.

Use Recall@200 for candidate generation, and Recall@10/20, MRR@10 and nDCG@10 for
ranking. Compare BM25, BGE, their fusion, Legal-BERT reranking and graph-assisted
reranking under the same candidate masks and frozen corpus. No system performance
has been measured merely by creating this dataset.
