# Extracted fundamental-rights judgments

SQL files are grouped by PostgreSQL schema. Each folder contains the table definitions and matching inspection queries.

| Schema | Definitions | Example queries |
|---|---|---|
| [fr](schemas/fr/) | [Judgments](schemas/fr/schema.sql), [citations](schemas/fr/citation_schema.sql) | [Judgments](schemas/fr/queries.sql), [citations](schemas/fr/citation_queries.sql) |
| [retrieval](schemas/retrieval/) | [BGE-M3](schemas/retrieval/bge_schema.sql), [BM25](schemas/retrieval/bm25_schema.sql), [Legal-BERT](schemas/retrieval/legalbert_schema.sql), [array support](schemas/retrieval/legalbert_array.sql) | [BGE-M3](schemas/retrieval/bge_queries.sql), [BM25](schemas/retrieval/bm25_queries.sql), [Legal-BERT](schemas/retrieval/legalbert_queries.sql) |

The [fr_relevance dataset](../fr_relevance/README.md) has its own project directory.

## Published snapshot on Neon

The [search service](../../retrieval/README.md) reads `fr` and `retrieval` from the
Neon database configured for `fr_relevance`. Inspect [coverage and index integrity](schemas/retrieval/neon_queries.sql)
in its SQL Editor. The active BM25 JSON is stored as `bytea` in `retrieval.bm25_artifact`
to preserve its exact checksum. The original build paths are local provenance.
The workspace copy and published snapshot are independent. The offline commands
below update or verify local data only. A later offline rebuild needs a separate
publication step before Neon search can use it.

## Local import and verification

Connect to `fr_research` and expand **Schemas → fr → Tables** in VS Code. [queries.sql](schemas/fr/queries.sql) includes examples for finding a case, reading its issues and holdings, and looking up cases by a cited provision.

The importer reads every JSON file in `dataset/fundamental_rights/extracted`. It joins the filename's case ID to `dataset/fundamental_rights/manifest.csv` for the case name, catalogue year, source URL, and PDF and clean-text references. PDF and clean-text paths are relative to `dataset/fundamental_rights`. The extraction path is relative to the repository root. The database stores the source JSON fingerprint and the hashes recorded in the manifest.

`fr.judgment` holds case-level details. Each related table links back through `case_id`. Use `ordinal` to read lists in source order. Each legal issue stays paired with its holding, and each provision links to the particular law entry that supplies its application. The extractor's dates, statute labels, citation treatments, and fact descriptions are preserved as supplied. `judgment_date` is nullable, and `judgment_date_text` retains the original string. The manifest year is separate from the judgment date. The extraction has no dedicated incident-date field.

Run from the repository root with the legislation virtual environment, Psycopg 3 and Pydantic 2 installed.

```powershell
# On a fresh environment:
.\legislation\.venv\Scripts\python.exe -m pip install -r databases/fr_extracted/requirements.txt

.\legislation\.venv\Scripts\python.exe legislation/scripts/local_postgres.py start
.\legislation\.venv\Scripts\python.exe databases/fr_extracted/manage.py import
.\legislation\.venv\Scripts\python.exe databases/fr_extracted/manage.py verify
```

`import` creates the database and schema on first use. Later imports add new cases and replace changed cases atomically. The importer compares every stored row with the inputs before committing. Source deletions trigger a verification mismatch and roll back the import so a missing source file cannot silently erase a stored judgment. `verify` performs the comparison without changing the data. The portable backup is `databases/fr_extracted/fr_research.dump`.

## Canonical cited-case IDs

[CITATIONS_README.md](CITATIONS_README.md) describes full-catalogue Sri LR citation
resolution, source JSON annotations, PDF-only targets and review commands.
`extraction_sha256` excludes the derived `cited_case_id` fields; full annotated-file
hashes are stored separately in `fr.case_identity.source_file_sha256`. Query
`fr.resolved_case_citation` to see each original citation and its resolved ID. See
[citation_queries.sql](schemas/fr/citation_queries.sql) for examples.

## Offline facts embeddings

[BGE_README.md](BGE_README.md) describes the local BGE-M3 pipeline, versioned case
and chunk vectors, resumable builds, source-freshness checks, and verification.
[bge_queries.sql](schemas/retrieval/bge_queries.sql) contains inspection queries for the `retrieval`
schema in this same database. Legal-BERT and online retrieval are separate stages.

## Offline Legal-BERT embeddings

[LEGALBERT_README.md](LEGALBERT_README.md) covers pretrained Legal-BERT fact chunks,
case vectors and individual issue questions. Inspect active builds using
[legalbert_queries.sql](schemas/retrieval/legalbert_queries.sql). The builder supports pgvector and
native PostgreSQL float32 arrays.

## Offline BM25 index

[BM25_README.md](BM25_README.md) describes the saved lexical index over the same
case facts, its PostgreSQL registry, verification and rebuild commands.
[bm25_queries.sql](schemas/retrieval/bm25_queries.sql) contains SQL queries for inspecting it.
