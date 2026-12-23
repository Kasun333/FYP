# Research databases

Legislation and the source FR judgments and indexes run on the workspace PostgreSQL server. Its live cluster, binaries and credentials stay together under the Git-ignored `legislation/.local` directory. The relevance dataset and new Groq labels live on Neon. Local backups exclude subsequent Neon updates.

| Folder | PostgreSQL database | Schema | Contents |
|---|---|---|---|
| [legislation](legislation/README.md) | `constitution_research` | `constitution` | Constitution provisions, amendments, dated versions and import history |
| [fr_extracted](fr_extracted/README.md) | `fr_research` | `fr` | Extracted FR judgments, cited provisions, legal issues, holdings and authorities |
| [fr_relevance](fr_relevance/README.md) | Neon via `.env` | `fr_relevance` | Full-facts queries, pooled top-25 results and graded relevance labels |

From the repository root, start the existing server and refresh the two local backups with the following commands.

```powershell
.\legislation\.venv\Scripts\python.exe legislation/scripts/local_postgres.py start
.\legislation\.venv\Scripts\python.exe databases/backup.py
```

For a new machine, follow the [legislation setup](legislation/README.md) first. To browse the live data in VS Code, create two PostgreSQL connections to `127.0.0.1:55432` using the database names above. The local username and password are in `legislation/.local/postgresql.json`. To restore a backup elsewhere, use PostgreSQL's `pg_restore --no-owner --exit-on-error --dbname=<empty_database> <file.dump>` with an empty target database.
