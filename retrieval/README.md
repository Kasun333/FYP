# First-stage case search: BM25 + BGE-M3

A local UI, JSON API and Python service search the existing FR facts indexes and
return **up to 25 unique cases**. Choose BM25, BGE-M3 or Combined. The default is
Combined. This stage does not run Legal-BERT reranking, graph retrieval, benchmark
evaluation or supporting-authority classification.

## Start the UI

From the repository root, using the existing embedding environment:

```powershell
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe -m retrieval.server
```

Open **http://127.0.0.1:8765**. Keep the terminal running; Ctrl+C stops the app.
Use `--port 8766` if the default port is occupied. The server binds only to the
local loopback address. No frontend framework, package download or build is needed.

The existing dependencies in `databases/fr_extracted/requirements-embeddings.txt`
and `requirements-bm25.txt` are sufficient. Search reads the published `fr` and
`retrieval` schemas on the same Neon database as the relevance dataset. Use the
single Neon URL in the Git-ignored repository `.env` or set the process variable
`FR_RELEVANCE_DATABASE_URL`. Use a role with read access for search. Connections
verify TLS and searches run inside read-only transactions. Check `database` in
`/api/status` to see which source the running process uses.

Keep the matching local manifest and extracted JSONs for source validation.
Neon supplies the saved BM25 JSON from `retrieval.bm25_artifact` and the indexed
vectors. Semantic and combined searches still need the
[local BGE model files](../databases/fr_extracted/BGE_README.md) for new queries.
PDF links also use local files.

To search a local offline build, start the workspace PostgreSQL server and set
`$env:FR_RETRIEVAL_SOURCE = 'local'` before launching the app. This mode uses the
local BM25 file and `fr_research`. Set `$env:FR_RETRIEVAL_SOURCE = 'neon'` and
restart to switch back. A Neon connection error never silently switches sources.

The UI provides a query field, three search modes, ranked case titles/IDs, facts
previews, expandable full facts, local judgment PDFs, component scores and CSV
download. Exported CSVs are search results, not benchmark scores or relevance labels.
When a catalogue title is a court-file slug, the UI displays the recorded parties
as its title; the original `case_name` and canonical `case_id` remain in the API/export.

## Limit results by judgment year

Enter **2005** in **Through year** to search judgments decided through
31 December 2005. Clear it for all years. The cutoff uses the recorded
judgment date. A case reported in 2007 may have been decided in 2005.
The result card shows the decision year, which may differ from the year
in the case ID. A cutoff excludes cases with unknown decision years.

All three modes apply the cutoff and explicit case exclusions before ranking.
For a year-limited search BM25 recalculates IDF and average document length
in memory from the eligible cases' saved term counts. BGE compares the query
only with eligible case vectors. Fewer than 25 results can be returned.
The stored indexes remain unchanged.

Use the CLI option `--through-year 2005` or pass the optional integer
`through_year` in the API. Omit it or use JSON `null` for all years.
The API keeps the catalogue year in `year` and provides `judgment_year`
for each result. CSV exports include `judgment_year` and `through_year`.

For citation checks, the cutoff includes the entire year and can include
the query case itself. Pass its source and duplicate IDs in `exclude_case_ids`
and restrict expected labels to the same eligible cases when scoring.
The existing retrospective benchmarks are unchanged.

## Retrieval recipe

1. Validate that the active BGE and BM25 builds use the same current source corpus.
   Read the saved BM25 artifact and the case-level BGE vectors from the selected database.
2. **BM25:** use the saved tokenizer, document mapping and Okapi parameters.
   All-years searches use the saved IDF and average length.
   Rank cases by descending score. Omit non-positive scores; a query with no lexical
   hits returns no BM25 results rather than 25 arbitrary IDs.
3. **BGE-M3:** use the same pinned `BAAI/bge-m3` model, CLS pooling, float32 CPU
   inference and 512-token chunking recipe used to create the stored vectors.
   Long queries are chunked without truncation and token-weighted, then normalized.
   No instruction prefix is added. Compare the query vector with every eligible
   normalized case vector by exact cosine similarity. This searches stored
   **case-level facts vectors**, not chunks, issues or citation labels.
4. **Combined:** apply equal-weight reciprocal rank fusion to the complete eligible
   component rankings: `1 / (60 + bm25_rank) + 1 / (60 + bge_rank)`. A missing
   lexical match contributes zero. Sort by fused score, break ties by case ID, and
   return the top 25. Raw BM25 and cosine values are not added together.

The output limit is always 25; fewer are returned if fewer eligible matches exist.
The fusion constant 60 is unrelated to the result limit. Fusion uses full component
rankings over this small corpus, not just the union of each component's top 25.
The settings are fixed implementation defaults; they have not been tuned using
development or test queries. Scores are not probabilities or evidence of legal
support. BGE has no calibrated relevance cutoff and can return 25 weak matches for
an unrelated but valid query.

The BGE encoder loads lazily on the first semantic/combined search; BM25 does not
load the model. Subsequent queries reuse the encoder, and the last 16 query vectors
are cached only in memory. A maximum of 6,000 query characters and eight model
chunks prevents accidental excessively long interactive searches. Query text is
not saved to disk by the service and is not sent to a model API.

Sources for the chosen encoding/fusion conventions:
[BGE-M3 model card](https://huggingface.co/BAAI/bge-m3) and
[reciprocal rank fusion](https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking).

## Programmatic use

```python
from retrieval.service import SearchEngine

engine = SearchEngine()  # Reuse this object for multiple searches.
result = engine.search(
    'A person was arrested without being told why and detained without judicial supervision.',
    mode='hybrid',  # 'bm25' or 'bge' also supported
    through_year=2005,
    exclude_case_ids=[],
)
```

For later evaluation, pass that query's source/duplicate mask through
`exclude_case_ids`. Exclusions are applied **before** ranking and fusion, and the
top 25 are refilled from the remaining eligible cases. No benchmark files or labels
are loaded by the service. All three modes share the same service/interface.

```powershell
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe -m retrieval.search --mode bm25 --query "Police detained a person without explaining the reason for arrest." --output legislation/.local/bm25_search.json
```

HTTP requests:

```text
GET  /api/status
POST /api/search
     {"query":"Describe the facts here", "mode":"hybrid", "through_year":2005, "exclude_case_ids":[]}
GET  /api/cases/<case_id>
GET  /api/cases/<case_id>/pdf
```

Search responses include ordered results, component scores/ranks, corpus and
eligible counts, elapsed time, query chunk count and exact index build IDs. Errors
return an `error` field: 400 for invalid input, 429 for a concurrent search, 503 for
unavailable/stale indexes or the model. Unknown cases/PDFs return 404. The app
accepts local same-origin requests; it does not enable cross-origin access.

## Integrity and operation

All database connections are read-only. Startup checks stored vector hashes,
dimensions/norms, BM25 artifact/mapping, model metadata, and source agreement.
Each search rechecks current builds and original extraction/database agreement;
the source comparison uses per-table digests to minimize network traffic.
Restart after publishing a new build. BM25 data is checked against the
registered checksum. Local model files are fully verified before
loading and must match the files recorded for the indexed model.

With 754 cases, an in-memory matrix loaded from PostgreSQL is small and exact
search avoids approximate-neighbor recall loss. For a much larger collection,
this layer can be replaced with a pgvector nearest-neighbor query while preserving
the API. Current searches use the loaded snapshot and report its build IDs.

```powershell
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe -m unittest retrieval.test_retrieval -v
```

Tests check ranking, score-scale independence, top-25 behavior, exclusions before
fusion, empty lexical matches, input validation and the HTTP interface. Live
smoke checks use ordinary example queries only. Benchmark evaluation is a separate
next step and has not been performed as part of this implementation.
