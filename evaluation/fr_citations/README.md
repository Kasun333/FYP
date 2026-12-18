# FR citation-recovery evaluation

The completed dataset is in
[`dataset/fundamental_rights/evaluation/citation_facts_v1`](../../dataset/fundamental_rights/evaluation/citation_facts_v1/README.md).
It uses the existing extracted cases as the searchable corpus. No separate case
collection, new embeddings or database changes are required.

The user selected **extractive summaries**: queries contain selected original
fact sentences rather than model-generated paraphrases. Generation is offline,
deterministic and independent of citation labels. No local-model output is used
in the released dataset. The Ollama pilot was stopped.

## Rebuild or verify

From the repository root, using the existing Python environment with Psycopg:

```powershell
# Verify frozen sources, code, outputs, labels and summary evidence; no database needed.
python evaluation/fr_citations/build_dataset.py verify

# Tests for summary filtering, sentence boundaries, duplicate grouping and scoring.
python -m unittest evaluation.fr_citations.test_dataset -v

# Build a NEW version against the current database and current source files.
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe evaluation/fr_citations/build_dataset.py build --output dataset/fundamental_rights/evaluation/citation_facts_v2
```

The builder refuses to overwrite an existing directory, including reviewed CSVs.
It reads PostgreSQL in a read-only, repeatable-read transaction, checks the active
BGE, Legal-BERT facts and BM25 case sets and source hashes, and verifies the BM25
artifact's checksum. It does not mutate cases, indexes or database tables.

Another developer can reproduce v1 without PostgreSQL using its frozen index
snapshot and the exact repository inputs listed in `manifest.json`:

```powershell
python evaluation/fr_citations/build_dataset.py build --snapshot dataset/fundamental_rights/evaluation/citation_facts_v1/index_snapshot.json --output legislation/.local/citation_facts_reproduction
```

Verification of that frozen snapshot does not prove another machine's *current*
indexes match it. Compare build IDs/source hashes or build a new benchmark snapshot
before evaluating changed indexes. The snapshot contains build identifiers and
hashes, not database credentials or vector values.

## Query recipe

Only `facts` enters summary selection. Short fact bullets remain intact; longer
ones are split into sentences, preserving titles and initials. Units containing
recognized report citations, court file numbers, case-name references or judicial
disposition language are excluded. Within each document, a deterministic score
combines token frequency, factual dispute/action words, position, length and a
redundancy penalty. Selected units are restored to source order, capped at 150
words without cutting a selected unit. Short source material is not padded.

The fixed action-word heuristic is visible in `build_dataset.py`. It is not a
trained relevance model and never consults the expected cited cases, other cases'
facts, embeddings, legal issues, holdings or outcome fields. Metadata stores the
exact fact ordinal and character span of every selected unit. Personal names and
dates may remain because the user chose preservation of source wording.

Pattern filtering is conservative, not a guarantee of semantic completeness or
perfect citation/outcome detection. Long-case compression, short queries and
filtered facts are flagged for human review. Review source facts, not just the
selected sentences, to decide whether a summary preserves the dispute.

## Score a run

Your retrieval pipeline should produce a CSV with:

```csv
query_id,case_id,rank
```

Populate it with actual query IDs from the selected split and ranked case IDs;
ranks start at 1 and are contiguous within each query. Optional score/model
columns are allowed. Exclude the query's source family **before** selecting the
top 200; do not simply drop it after scoring without refilling candidates.

```powershell
python evaluation/fr_citations/score.py path/to/bge_bm25_dev.csv --split dev --output legislation/.local/bge_bm25_dev_metrics.json
python evaluation/fr_citations/score.py path/to/reranked_test.csv --split test --output legislation/.local/reranked_test_metrics.json
```

The scorer reports macro-averaged Recall@10/20/200, MRR@10 and binary nDCG@10.
Missing queries count as zero; they are never silently dropped. It rejects source
or duplicate-family results, unknown corpus IDs, wrong-split query IDs, duplicate
results and malformed ranks. Qrels are incomplete citation labels: these metrics
measure citation recovery rather than exhaustive legal relevance.

Use the first-stage top-200 run for Recall@200. Use the complete reranked candidate
list for final ranking metrics. If you submit only the top 10, the scorer cannot
recover the first-stage Recall@200 from those ten results. Do not label a metric
from a truncated run as candidate-generation performance.

For a graph-assisted run, the retrieval pipeline must implement `graph_policy.json`
before constructing graph features. Scoring a CSV cannot verify which graph edges
or source-case fields were used to produce it. Tune on development queries, freeze
the settings, then run the held-out test once for the final comparison.
