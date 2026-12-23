# Results of Phase 1 retrieval from citation dataset

Open the PDF or the editable OpenDocument Text file for the report. Open
`phase1.ipynb` to inspect the executed analysis, figures and report generation.

## Files

| File | Content |
|---|---|
| `metrics.csv` | Overall measures by method and label set |
| `rankings.csv` | Actual top-25 results with ranks, case IDs, decision years and scores |
| `query_scope.csv` | Source, original split, inclusive cutoff year, year source, exclusions and eligible count |
| `label_audit.csv` | One row per expected citation, with the retrieved rank under each method. An empty rank means the case was absent from the top 25. |
| `per_query.csv` | Scores for each query, including recall at every depth from one to 25 |
| `candidate_pools.csv` | Recovery by number of eligible judgments and expected recall from uniform sampling |
| `run.json` | Index build IDs, ranking settings and SHA-256 hashes for the inputs, code and rankings |
| `*.png` | Four figures generated in the notebook |

## Interpretation

Both development and test rows were pooled. The primary analysis uses all 382
rows of `citation_facts_v1/review_queue.csv`, including 380 distinct texts.
Rows sharing wording retain their own masks and labels. The 302 supporting
queries are a subset scored separately against the same rankings. Their
comparison and unjudged labels are retained in the audit. Neither queue has
been manually verified for relevance. Hits describe citation recovery from
extractive facts queries. Uncited cases may still be relevant.

The cutoff includes the source judgment year, so later months within that
year can be searched. Two source dates were missing. The catalogue years for
`SLLR-2008-V2-037` and `SLLR-2019-X-scfr-660-12-2-454accfe` supply their cutoffs.
Undated candidates cannot be returned. The main metrics keep all labels,
including the five affected citation links. The `recall_reachable25` column
also shows mean Recall@25 restricted to eligible targets. Changing the
cutoff, candidate pool or exclusions changes the experiment.

## Reproduction

Run the notebook from the repository or this directory using Python with
pandas, NumPy, Matplotlib, IPython, Jupyter and ReportLab. The saved rankings
allow the analysis to run without model inference or PostgreSQL. The first cell
verifies the original inputs and code, so use the same repository revision.

To refresh the rankings on the local machine, start PostgreSQL and run the
following command from the repository root before rerunning the notebook.

```powershell
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe -m evaluation.fr_citations.phase1
```

The runner uses the current search engine, checks the frozen BM25 and BGE
builds and retains local query vectors under `legislation/.local/phase1_queries`
by BGE build and query text hash. The notebook's REFRESH switch runs the same
command. A refresh replaces the ranking files. Copy this directory first if
you intend to retain multiple experiments.
