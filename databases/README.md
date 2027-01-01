# Research databases

Search uses the published FR judgments, embeddings and BM25 index on Neon.
The same Neon database holds the live relevance dataset. The workspace
PostgreSQL server holds legislation and a local FR copy for offline builds.
Local backups exclude subsequent Neon updates.

| Folder | PostgreSQL database | Schema | Contents |
|---|---|---|---|
| [legislation](legislation/README.md) | `constitution_research` | `constitution` | Constitution provisions, amendments, dated versions and import history |
| [fr_extracted](fr_extracted/README.md) | Neon via `.env`, local `fr_research` | `fr` | Extracted FR judgments, cited provisions, legal issues, holdings and authorities |
| [retrieval](../retrieval/README.md) | Neon via `.env`, local `fr_research` | `retrieval` | BGE-M3 and Legal-BERT vectors, BM25 builds and document mapping. Neon also stores the BM25 JSON bytes. |
| [fr_relevance](fr_relevance/README.md) | Neon via `.env` | `fr_relevance` | Full-facts queries, combined top-25 results and graded relevance labels |

From the repository root, start the existing server and refresh the two local backups with the following commands.

```powershell
.\legislation\.venv\Scripts\python.exe legislation/scripts/local_postgres.py start
.\legislation\.venv\Scripts\python.exe databases/backup.py
```

Use the Neon SQL Editor to inspect the published FR data. For local work,
follow the [legislation setup](legislation/README.md) first. Local databases
use `127.0.0.1:55432` and the credentials in `legislation/.local/postgresql.json`.
Restore a local backup to an empty database with
`pg_restore --no-owner --exit-on-error --dbname=<empty_database> <file.dump>`.
