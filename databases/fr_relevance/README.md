# FR facts relevance dataset

Use [queries.sql](queries.sql) in the Neon SQL Editor for the database in `.env`. The
`fr_relevance` schema stores all query facts, candidates, method rankings and judgments.
For example, this returns the combined top 25 for one case in the latest build.

```sql
SELECT hybrid_rank, result_id, query_facts, result_facts
FROM fr_relevance.pairs
WHERE query_id = 'SLLR-1978-V1-013' AND hybrid_rank IS NOT NULL
  AND dataset_id = (SELECT dataset_id FROM fr_relevance.dataset ORDER BY created_at DESC LIMIT 1)
ORDER BY hybrid_rank;
```

## Database configuration

The builder, progress command and labeler use Neon for `fr_relevance`. Provide
one Neon PostgreSQL URL in the repository's Git-ignored `.env` file, or set
`FR_RELEVANCE_DATABASE_URL` in the process environment to select a connection.
The client verifies TLS using `certifi`. If the connection fails the command stops.
The pre-migration copy on local PostgreSQL stays intact and receives no new labels.
The labeler needs only Neon access and the Groq key to run a live batch.

The initial migration has already run. For a fresh destination only,
`python -m databases.fr_relevance.migrate_neon --copy` copies the five tables
from local `fr_research`, recreates the view and checks the rows before committing.
It refuses to overwrite an existing schema. The read-only `--verify` option checks
for exact equality with the local snapshot. Differences are expected once new
labels are saved on Neon.

## Build from local indexes or verify against Neon

From the repository root, use the existing [retrieval environment](../../retrieval/README.md)
and active local PostgreSQL indexes. These commands do not call Groq.

```powershell
$python = '.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe'
& $python -m databases.fr_relevance.build
& $python -m databases.fr_relevance.build --verify
& $python -m databases.fr_relevance.label
```

Every extracted judgment supplies one full query. The builder uses the ordered facts
joined by newlines, the saved BM25 scorer and the same normalized BGE-M3 facts
vector stored for that case. This avoids truncation and repeated model inference.
It searches the entire indexed collection across all years, including undated cases.
It removes the source and its duplicate family before ranking, using the existing
[duplicate detection rules](../../evaluation/fr_citations/build_dataset.py).

Each method contributes 25 cases. Combined uses reciprocal rank fusion over the
full eligible component rankings with constant 60. The union is taken separately
for each query. A to B and B to A are separate comparisons. The initial build
has 754 queries, 18,850 ranks per method and 30,850 distinct pairs.

* `dataset` records the retrieval recipe and index identifiers. Identical builds
  verify the existing rows. Different inputs or rankings create a separate snapshot.
* `query` stores frozen facts once per case and its excluded IDs. `result` stores each
  pair once, with ranks and scores for methods that returned it in their top 25.
  A null rank means the method did not return this case in its top 25.
* `pairs` joins both texts to the result. `protocol` records model, prompt and settings.
  `label` stores a grade, short justification, response ID, usage and timestamp.

## Label only when ready to send facts to Groq

The default label command reads progress from Neon. A live run sends both complete
facts sections, which may contain identifying or sensitive information. It sends
no separate IDs, ranks, scores, treatment labels or case metadata. API charges and
account limits may apply. In PowerShell at the repository root, set up the current
session using the single Groq key in the Git-ignored `.env` file and check progress.

```powershell
$python = '.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe'
$env:GROQ_API_KEY = [regex]::Match((Get-Content -Raw .env), 'gsk_[A-Za-z0-9_-]+').Value
& $python -m databases.fr_relevance.label
```

Run this command once per batch. Change 10 to the desired number of pairs.

```powershell
& $python -m databases.fr_relevance.label --send --limit 10 --skip-oversized
```

Each run attempts at most the requested number of distinct pairs. Saved labels
are skipped automatically. With `--skip-oversized`, HTTP 413 responses leave
the full pair unjudged and count toward the current batch limit. The worker
records those pair IDs in a dataset- and protocol-specific file under
`legislation/.local/fr_relevance_413_*.jsonl` and skips them on later flagged
runs on this machine. They still count as pending. Omit the flag to retry them
when the account limit allows it. No facts are truncated.

Use `--dataset <full-id>` when multiple snapshots exist. The single worker uses
a deterministic shuffled order, one pair per request and a separate commit for
each successful response on Neon. A transaction-scoped lock and a fresh check
for the pair prevent duplicate judgments on pooled connections.
It backs off on rate limits and stops on persistent
errors, invalid responses or timeouts. If Groq processed a request before its
response was lost, that unsaved pair may incur another charge on retry.
A change to the prompt or model starts a separate protocol.

The default model is `openai/gpt-oss-120b` with
[Groq structured outputs](https://console.groq.com/docs/structured-outputs).
The [rubric](label.py) compares material facts and the underlying rights dispute.

| Grade | Label | Meaning |
|---|---|---|
| 3 | Highly relevant | Close analogy in conduct, circumstances and rights dispute |
| 2 | Relevant | Shared dispute and significant parallels with meaningful differences |
| 1 | Partially relevant | Limited material connection |
| 0 | Not relevant | No meaningful analogy |

Review a sample against human judgments before treating model labels as evidence.
Unjudged pairs have **no grade**. Even after labeling the pool, cases outside it
remain unjudged. The resulting data can compare top-25 ranking quality within this
pool. It cannot establish complete corpus recall or whether a precedent supports a ruling.

## Tests

The optional PostgreSQL test uses simulated responses and rolls back its fixtures.
No test requires an API key.

```powershell
$env:FR_TEST_DB = '1'
& $python -m unittest databases.fr_relevance.test_relevance retrieval.test_retrieval
```
