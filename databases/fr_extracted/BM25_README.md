# Offline BM25 facts index

BM25 is the lexical component of the proposed BM25 + BGE-M3 retrieval stage.
This pipeline prepares and saves its index offline. Each extracted FR case is
one document, containing all its facts joined by newlines in their original
order, exactly matching the existing BGE facts snapshot. Cases with identical
facts retain separate case IDs. There is no chunking or truncation for BM25.

## Storage

- PostgreSQL database `fr_research`, schema `retrieval`: `bm25_build` stores
  configuration, corpus identity, artifact checksum, statistics and verification;
  `bm25_document` maps zero-based index positions to case IDs and source hashes;
  `active_bm25` selects the verified build.
- `legislation/.local/bm25/<build_id>/index.json`: actual saved index, including
  per-document term frequencies, document frequencies, IDF weights, document
  lengths and case mapping. JSON is used instead of Python pickle.
- `databases/fr_extracted/bm25_build_report.json`: latest successful build or
  verification report, suitable for recording the experiment.

The [search service](../../retrieval/README.md) reads the published JSON bytes
from Neon in `retrieval.bm25_artifact` and verifies the checksum and case
mapping before calculating BM25 scores in Python. The local offline build and
local search mode still use the Git-ignored index file at the repository-relative
path recorded in the build. Publishing a new index requires copying both the
registered build and its matching JSON.

## Recipe

The pinned `rank_bm25==0.2.2` implementation uses `BM25Okapi` with `k1=1.5`,
`b=0.75`, and `epsilon=0.25`. These are starting parameters, not values tuned
on the case dataset. Its IDF is `log(N-df+0.5)-log(df+0.5)`; negative IDFs are
replaced by `epsilon * average_idf`. This is the package's scoring variant,
and scores should not be assumed identical to another search engine's BM25.

The shared `tokenize()` function applies Unicode NFKC and case folding, keeps
Unicode combining marks, normalizes curly apostrophes, and retains numeric
legal references such as `13(1)(a)` (including spaced forms), dates and numbers.
Other punctuation separates words. It does not stem or remove stopwords, so
negation such as `not` is retained. Later query scoring must use this same
function. BM25 tokens differ from the BGE model's subword tokens.

The artifact records the recipe, package and Unicode versions, and script hash.
The build ID includes those settings, the corpus hash and linked BGE build ID.
Version changes require rebuilding. `rank_bm25` scans per-document frequency
maps when scoring: this is suitable for the current research corpus, not a
large-scale search service's compressed postings index.

## Run from the repository root

Use the existing embeddings environment. These dependencies also support a
separate BM25 environment; no BGE model or GPU is loaded by this command.

```powershell
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe -m pip install -r databases/fr_extracted/requirements-bm25.txt
.\legislation\.venv\Scripts\python.exe legislation/scripts/local_postgres.py start
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe databases/fr_extracted/build_bm25.py build
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe databases/fr_extracted/build_bm25.py verify
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe databases/fr_extracted/build_bm25.py status
```

Credentials are read from the existing ignored
`legislation/.local/postgresql.json`; no new database or password is needed.
The BGE facts build must already be current. `build` validates extracted JSON
against the relational source tables and confirms exact agreement with BGE.
It writes the artifact atomically, reloads it, checks corpus statistics and
score parity, then registers and activates it in one database transaction.
The source importer and both builders are serialized using advisory locks.
Repeating a build with unchanged inputs reuses the same build ID and artifact.
An interrupted build can leave an unregistered artifact; rerunning is safe.

`verify` independently reconstructs the expected index from current facts and
compares the saved data, database mapping and scores, without replacing the
active build. `status` reports database freshness only; it does not read the
artifact or source files. Full verification probes realistic terms, unknown
terms, and every vocabulary item in batches. These are integrity checks, not
retrieval-quality evaluation.

`bm25_build_health.source_current` checks database case counts, source hashes,
facts hashes and the active BGE linkage. `active_bm25_document` hides stale
builds. SQL cannot verify filesystem artifacts: the Python `load_active(conn)`
helper also checks the artifact checksum, configuration and document mapping.
Changes made only to JSON files are detected by `build`/`verify`, not the SQL
view. Run verification after updating source files.

When cases change, import them, refresh BGE, then rerun `build`. BM25 rebuilds
the complete corpus because document frequencies and average lengths can
change globally. Previous builds remain available as historical artifacts.
The existing BGE schema and embeddings are not modified by this pipeline.

## Inspect and back up

Use [bm25_queries.sql](schemas/retrieval/bm25_queries.sql) in a SQL connection to `fr_research`.
The PostgreSQL dump includes the registry and mappings, **not the local index
file**. Back up `legislation/.local/bm25/` with the database, or recreate the
index from matching source facts, BGE snapshot and pinned environment.

```powershell
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe -m unittest discover -s databases/fr_extracted/tests -p test_bm25.py -v
```

Legal-BERT embeddings, runtime query handling, BM25/BGE rank fusion and the
final top-200 candidate selection remain later stages. No retrieval endpoint
is installed by this offline step.
