# Supporting-authority evaluation, v1

This separate benchmark asks whether the system retrieves authorities that support
the **source judgment**, using extracted citation treatments as provisional labels.
It does not establish support for a particular litigant's desired outcome or for
every proposition relevant to the query. The original `citation_facts_v1` is unchanged.

| Component | Count |
|---|---:|
| Queries with at least one supporting-treatment label | 302 |
| Development queries | 56 |
| Test queries | 246 |
| Supporting positive labels | 613 |
| Distinguished/negative-treatment comparison labels | 44 |
| Cited-only, unjudged pairs for included queries | 269 |
| Searchable cases | 754 |

The 80 original queries without known supporting-treatment labels are listed in
`excluded_queries.csv`. Their exclusion does not mean supporting authorities do
not exist. The remaining queries retain their original text, IDs, and development
or test membership. No source cases, database tables or embeddings were changed.

## Label policy

| Extracted treatment | Provisional class | Qrels relevance |
|---|---|---:|
| `followed`, `applied`, `approved` | `support_proxy` | 1 |
| `distinguished`, `doubted`, `disapproved`, `overruled` | `non_support_proxy` | 0 |
| `cited`, or an uncited result | `unjudged` | Omitted |
| Mixed positive/negative or unknown treatment | `ambiguous_needs_review` | Omitted |

**These are silver labels, not verified support judgments.** A distinguished case
can support a different principle even if its result does not apply. A followed
case can concern a procedural question missing from the facts summary. Extraction
errors can also misstate treatment. All label pairs remain pending human review.

Non-support cases remain in the searchable corpus. Removing them would make it
impossible to test whether the system selects them incorrectly as support. Do not
give treatment labels or expected case IDs to retrieval or reranking at evaluation
time. Candidate cases' legitimately available text/features may be used, but not
the hidden source judgment's citation treatments, issues or holdings.

## Inspect and review

- `review_queue.csv` shows each query with separate supporting, non-support and
  unjudged case-ID lists.
- `label_review_queue.csv` contains one query–case pair per row, treatment evidence,
  citation ordinal, and blank fields for a human support decision, proposition and
  evidence location. Check the cited passage in the source judgment and the target
  judgment. Record the proposition being supported, not merely similarity of facts.
- `treatment_labels.csv` contains all 926 pairs for the included queries.
- `qrels.csv` and each split's `qrels.tsv` contain only the 613 positive and 44
  provisional non-support judgments. Unjudged pairs have no zero-relevance label.
- `all_original_treatment_labels.csv` retains classifications for all 1,113 pairs
  in the parent benchmark, including excluded queries.

Copy a review sheet before editing it. Keep v1 frozen, and publish reviewed label
corrections as a new version. Merely filling review columns does not automatically
change the qrels used by the scorer.

## Run the evaluation

Use `dev/queries.jsonl` first, then freeze settings before evaluating
`test/queries.jsonl`. Apply `candidate_masks.jsonl` before selecting the top 200,
and apply `graph_policy.json` before constructing graph features. The original
754-case retrospective candidate pool and the original graph holdout are retained.
The graph holdout also retains excluded parent-query nodes to keep runs comparable.

Save actual ranked results as a CSV with `query_id,case_id,rank` (1-based contiguous
ranks per query). Use only queries in the selected supporting-authority split;
the scorer rejects extra query IDs from the original larger benchmark.

From the repository root:

```powershell
python evaluation/fr_citations/supporting_authorities.py verify

python evaluation/fr_citations/supporting_authorities.py score --run path/to/support_dev_results.csv --split dev --metrics-output legislation/.local/support_dev_metrics.json

python evaluation/fr_citations/supporting_authorities.py score --run path/to/support_test_results.csv --split test --metrics-output legislation/.local/support_test_metrics.json
```

The scorer measures:

| Metric | Interpretation |
|---|---|
| Recall@10/20/200 | Fraction of known supporting positives recovered |
| MRR@10, nDCG@10 | How highly known supporting positives are ranked |
| Judged support fraction@k | Supporting proxies / all assessed support-or-non-support results in the top k |
| Judgment coverage@k | Assessed support-or-non-support results / all returned results in the top k |
| Non-support fraction of returned@k | Distinguished/negative-treatment proxies / all returned results in the top k |

For example, a top 10 with two supporting labels, one non-support label and seven
unjudged cases has a judged support fraction of **2/3**, judgment coverage of
**3/10**, and non-support fraction of **1/10**. It does **not** have verified
supporting precision of 2/10 or 2/3. Review the seven unjudged cases to establish
their status. A run with no judged results has a null judged support fraction,
not a perfect score. Empty query results contribute zero to recall/ranking scores.

Recall/ranking metrics are macro-averaged across all queries in the selected split;
treatment fractions are reported per query and pooled across returned results.
Always report judgment coverage, returned counts and missing-result query counts
alongside treatment fractions. An empty or very short run cannot establish good
support selection merely by avoiding negative labels.

For the strict claim “only supporting authorities,” manually assess **every
top-k result** against the query's relevant legal proposition. Then supporting
precision@k can be calculated on fully assessed results. The current proxy scores
alone cannot establish that claim. Pool results from compared systems, review
without showing system names, freeze the resulting judgments, and rescore all
systems against the same reviewed version.

Extractive wording and incomplete citation labels retain the limitations documented
in [the parent dataset](../citation_facts_v1/README.md). No actual retrieval-system
performance has been measured by generating this derived dataset or testing its scorer.

## Reproduce

```powershell
python evaluation/fr_citations/supporting_authorities.py build --dataset legislation/.local/supporting_authorities_reproduction
python -m unittest evaluation.fr_citations.test_supporting_authorities evaluation.fr_citations.test_dataset
```

The builder refuses to overwrite an existing benchmark or review directory. The
manifest records the parent inputs, builder fingerprint and derived file hashes.
