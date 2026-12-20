# Offline Legal-BERT embeddings for fundamental rights cases

This is the pretrained baseline from the proposal’s §§3.3.7–3.3.8, 3.4.6 and 3.4.12.
It supports later fact reranking and legal issue similarity. Domain adaptation,
cross-encoder training and runtime retrieval are separate experiments.

The source is `dataset/fundamental_rights/extracted/*.json`. The builder checks all
extracted fields against the `fr` schema in PostgreSQL database `fr_research`.
Only the model preparation script contacts the model host. Inference is local on CPU.
The [build report](legalbert_build_report.json) records model, input, package and
representation details. The report contains no vectors or case text.

## What is stored

| Current data in schema `retrieval` | Contents |
|---|---|
| `active_legalbert_fact_case` | One normalized facts vector per case and its exact ordered narrative |
| `active_legalbert_fact_chunk` | Ordered spans with character offsets, original fact ordinals, tokens and vectors |
| `active_legalbert_issue` | One normalized vector per extracted issue question, keyed by case and original ordinal |
| `legalbert_build_health` | Expected and stored coverage, activation and source freshness |

Use [legalbert_queries.sql](schemas/retrieval/legalbert_queries.sql) to inspect the results. Physical
tables are named `legalbert_fact_case`, `legalbert_fact_chunk` and `legalbert_issue`.
They also retain older builds, so use the active views for retrieval.
Holdings can be joined from `fr.legal_issue` on `(case_id, ordinal)`.
Cases without issues retain their facts vector with zero issue rows.

## Representation

- [nlpaueb/legal-bert-base-uncased](https://huggingface.co/nlpaueb/legal-bert-base-uncased/tree/15b570cbf88259610b082a167dacc190124f60f6)
  produces 768-dimensional float32 representations here. The preparer pins file
  hashes and the encoder validates them before loading local weights.
- The facts use the same newline-joined source text as BGE and BM25. The shared
  splitter uses Legal-BERT’s tokenizer with at most 510 content tokens plus
  `[CLS]` and `[SEP]`. It prefers fact and sentence boundaries and keeps exact
  non-overlapping source spans. Offsets are zero-based with an exclusive end.
- Mean pooling uses the final hidden layer and masks out padding and special
  tokens. Chunk vectors are L2-normalized. A case vector is the L2-normalized
  mean of these vectors weighted by their content token counts.
- Each question is encoded independently, excluding its holding. An oversized
  question uses the same chunking and aggregation within that question.
- Compare query facts and questions with their corresponding representations
  using the same checkpoint and recipe. Unit vectors allow cosine scoring by
  dot product. Evaluate ranking quality separately on judged examples.

## Run from the repository root in PowerShell

The existing embeddings environment and pinned dependencies are described in
[BGE_README.md](BGE_README.md). A BGE model download or completed BGE build is
unnecessary for this pipeline. Use the workspace PostgreSQL setup described in
[the legislation guide](../../legislation/README.md) on a fresh machine.
The credentials stay in the ignored `legislation/.local/postgresql.json`.

```powershell
$python = '.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe'
& $python legislation/scripts/local_postgres.py start
& $python databases/fr_extracted/manage.py verify
& $python databases/fr_extracted/prepare_legalbert.py
& $python databases/fr_extracted/embed_legalbert.py plan
& $python databases/fr_extracted/embed_legalbert.py build
& $python databases/fr_extracted/embed_legalbert.py status
& $python databases/fr_extracted/embed_legalbert.py verify
& $python -m unittest discover -s databases/fr_extracted/tests -v
```

For a new database, run `manage.py import` before `verify`. The plan reads the local
model files and extraction data without changing the database. The build uses
four CPU threads by default. Use `build --limit 3` for a trial. Repeating `build`
checks completed cases and resumes missing cases. Each case and its chunks and
issues commit together. Only a verified complete build becomes active. Changes
to source files, model or representation configuration produce a separate build.

Verification checks the source files, database fields, exact chunk boundaries,
question order and counts, vector dimensions, norms, SHA-256 digests and case
aggregation. The active views check database extraction hashes and counts.
Run `verify` after changes to files on disk, which SQL views cannot detect.

## PostgreSQL storage and portability

A fresh installation defaults to pgvector. When the server cannot load pgvector,
use the following command for the first build. This was the option used on this
laptop, where Windows blocked the unsigned extension.

```powershell
& $python databases/fr_extracted/embed_legalbert.py build --storage array
```

Subsequent runs auto-detect storage. PostgreSQL `real[]` preserves all 768 float32
values. A check constraint enforces one-dimensional, unit-length vectors. These
arrays can be loaded into NumPy for scoring. pgvector operators and indexes require
a working server extension.

The array installation can run independently of the BGE and BM25 builds. On an
array-only database, migrate before initializing BGE or its dependent BM25 build.
With a backup and a server that supports pgvector, the optional command below
converts the three columns in one transaction, verifies the stored checksums and
installs the shared BGE schema if needed. It does not regenerate embeddings.

```powershell
& $python databases/fr_extracted/migrate_legalbert_pgvector.py
& $python databases/fr_extracted/embed_legalbert.py verify
```

## Restore the committed backup

[fr_research.dump](fr_research.dump) contains the 754 extracted judgments and all
4,274 Legal-BERT vectors in native PostgreSQL arrays. The BGE vectors and BM25
index are absent from this snapshot. The live database, credentials, model weights
and virtual environment remain local.

Using PostgreSQL 18 tools and an account with permission to create a database,
run these commands from the repository root on the destination machine. Choose
a new database name if `fr_research` already exists.

```powershell
createdb -T template0 -E UTF8 fr_research
pg_restore --no-owner --no-privileges --single-transaction --dbname=fr_research databases/fr_extracted/fr_research.dump
psql -d fr_research -c "SELECT * FROM retrieval.legalbert_build_health"
```

Expect 754 cases, 1,586 chunks, 1,934 issues and a ready, active build. Restoring
these vectors requires neither pgvector nor model inference. Run the preparation
script to obtain the matching model for query encoding or pipeline verification.
