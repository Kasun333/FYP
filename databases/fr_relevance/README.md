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
The labeler needs Neon access and a key for the selected provider to run a live batch.

The initial migration has already run. For a fresh destination only,
`python -m databases.fr_relevance.migrate_neon --copy` copies the five tables
from local `fr_research`, recreates the view and checks the rows before committing.
It refuses to overwrite an existing schema. The read-only `--verify` option checks
for exact equality with the local snapshot. Differences are expected once new
labels are saved on Neon.

## Build or verify against Neon

From the repository root, use the existing [retrieval environment](../../retrieval/README.md)
and published Neon indexes. These commands do not call either model.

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

Only the combined top 25 enter the dataset and labeling queue. Combined uses
reciprocal rank fusion over the eligible BM25 and BGE-M3 rankings with constant
60. A result can qualify even if neither individual method ranked it in its top
25. A to B and B to A are separate comparisons. The combined dataset contains
754 queries and 18,850 distinct pairs. Its dataset ID changed when the pooled
results were filtered. Use the current Neon ID for commands that specify one.

* `dataset` records the retrieval recipe and index identifiers. Identical builds
  verify the existing rows. Different inputs or rankings create a separate snapshot.
* `query` stores frozen facts once per case and its excluded IDs. `result` stores each
  combined pair once. BM25 and BGE-M3 ranks and scores are recorded only when
  the pair also appears in that method's top 25.
* `pairs` joins both texts to the result. `protocol` records model, prompt and settings.
  `label` stores a grade, short justification, response ID, usage and timestamp.

## Labeling with Groq or Gemini

Groq remains the default. Both providers use the same facts-only rubric and
deterministic candidate order. Each provider saves independent grades and
justifications. Gemini includes pairs already judged by Groq. The protocol ID
separates progress, labels, claims and oversized pairs in Neon. Both commands
can run concurrently. Repeating a command skips its own completed pairs.

A live run sends both complete
facts sections, which may contain identifying or sensitive information. It sends
no separate IDs, ranks, scores, treatment labels or case metadata. API charges and
account limits may apply. Check progress in PowerShell at the repository root.
Without `--send` this command only reads Neon.

```powershell
$python = '.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe'
& $python -m databases.fr_relevance.label
```

### Gemini

The [Gemini adapter](gemini.py) uses
[Gemini 3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite)
with structured JSON output. Set `GEMINI_API_KEY` in the environment or root
`.env`. The file also accepts `Gemini: "your-key"` and `GOOGLE_API_KEY`.
With one key, use one worker (the default). For up to 10 workers supply
distinct `GEMINI_API_KEY_1` through `GEMINI_API_KEY_N` values.

Check progress first. The second command sends up to ten pairs to Gemini.

```powershell
& $python -m databases.fr_relevance.label --provider gemini
& $python -m databases.fr_relevance.label --provider gemini --send --limit 10 --skip-oversized
```

The Gemini protocol appears in SQL after its first live batch starts.
[queries.sql](queries.sql) compares both models on the pairs they have both
judged. A blocked or malformed response leaves the pair pending and stops the batch.

### Groq

Use `GROQ_API_KEY_1` through `GROQ_API_KEY_24` in the Git-ignored project `.env`
or process environment. Both `NAME=value` and `NAME:"value"` work in the file.
An environment variable overrides the same name in the file. Each worker uses
its own numbered key for the entire run. A single worker (the default) accepts
`GROQ_API_KEY` when `GROQ_API_KEY_1` is absent. Multiple workers ignore the
unnumbered variable.

Finish or stop batches using the previous limiter before restarting with the
updated command. Previous successful labels are automatically skipped.

The following command attempts up to 50 pairs **total** across 24 workers.
Repeat to resume. Set `--workers` to a number from 1 to 24 and provide one
distinct numbered key per worker, starting with slot 1. The command checks
the selected slots for missing or duplicate keys before sending any pairs.

```powershell
& $python -m databases.fr_relevance.label --send --workers 24 --limit 50 --skip-oversized
```

### Rate limits and retries

Workers send each new pair immediately. Only an HTTP 429 triggers a
rate-limit pause. The affected worker respects `Retry-After` and Gemini's
`retryDelay`, using the longer interval when both are present. The wait is
rounded up to whole seconds with a 60-second fallback when neither is usable.
Other workers continue. The worker retries the same pair with the same key. After four
rate-limit responses for one pair, that worker stops. The pair stays pending
until its cooldown expires. Other workers finish their work before the command
reports the incomplete batch. Temporary network errors and selected server
errors get two retries. Persistent failures or invalid responses stop the batch.
Completed labels are retained. A timeout or crash after the provider
accepted a request can cause another charge when the pair is retried.

### Recovery and concurrency

The first live run installs [workers.sql](workers.sql) in Neon and imports
any existing local HTTP 413 deferrals for this dataset and protocol.
Stop older single-worker scripts before using the new queue. Workers claim
different pairs with `FOR UPDATE SKIP LOCKED` and commit the claim before
making an API call. Each claim expires after five minutes and is renewed during
long retry waits. An expired claim can be picked up by a subsequent worker.
Only the current owner can commit the label. Successful labels are skipped on
later runs. Use `--dataset <full-id>` when multiple snapshots exist.

With `--skip-oversized`, HTTP 413 pairs count toward the batch limit and stay
unjudged. Neon records them so all machines skip them on future flagged runs.
Omit the flag to retry them when the limit allows it. No facts are truncated.
A change to the prompt or model starts a separate protocol.

The default model is `openai/gpt-oss-120b` with
[Groq structured outputs](https://console.groq.com/docs/structured-outputs).
The [shared rubric](judgment.py) compares material facts and the underlying rights dispute.

| Grade | Label | Meaning |
|---|---|---|
| 3 | Highly relevant | Close analogy in conduct, circumstances and rights dispute |
| 2 | Relevant | Shared dispute and significant parallels with meaningful differences |
| 1 | Partially relevant | Limited material connection |
| 0 | Not relevant | No meaningful analogy |

Review a sample against human judgments before treating model labels as evidence.
Unjudged pairs have **no grade**. These labels cover the combined top 25 only.
Evaluating standalone BM25 or BGE-M3 top-25 lists requires judging any additional
pairs they return. These labels cannot establish corpus recall or whether a
precedent supports a ruling.

## Tests

The optional PostgreSQL tests use local synthetic rows and remove them after
each test. Both providers’ responses are simulated. No test requires an API key.

```powershell
$env:FR_TEST_DB = '1'
& $python -m unittest databases.fr_relevance.test_relevance retrieval.test_retrieval
```
