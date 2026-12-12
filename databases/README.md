# Research databases

Each folder contains a portable PostgreSQL backup and SQL examples for its database. Both databases run on the existing workspace PostgreSQL server. Its live cluster, binaries and credentials stay together under the Git-ignored `legislation/.local` directory. The backups are local files and can be rebuilt or refreshed.

| Folder | PostgreSQL database | Schema | Contents |
|---|---|---|---|
| [legislation](legislation/README.md) | `constitution_research` | `constitution` | Constitution provisions, amendments, dated versions and import history |
| [fr_extracted](fr_extracted/README.md) | `fr_research` | `fr` | Extracted FR judgments, cited provisions, legal issues, holdings and authorities |

From the repository root, start the existing server and refresh both backups with the following commands.

```powershell
.\legislation\.venv\Scripts\python.exe legislation/scripts/local_postgres.py start
.\legislation\.venv\Scripts\python.exe databases/backup.py
```

For a new machine, follow the [legislation setup](legislation/README.md) first. To browse the live data in VS Code, create two PostgreSQL connections to `127.0.0.1:55432` using the database names above. The local username and password are in `legislation/.local/postgresql.json`. To restore a backup elsewhere, use PostgreSQL's `pg_restore --no-owner --exit-on-error --dbname=<empty_database> <file.dump>` with an empty target database.
