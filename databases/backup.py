"""Export both local databases as individual PostgreSQL custom-format backups."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
LOCAL = HERE.parent / "legislation/.local"
BIN = LOCAL / "postgresql-dist/pgsql/bin"


def main():
    config = json.loads((LOCAL / "postgresql.json").read_text(encoding="utf-8"))
    env = {**os.environ, "PGHOST": config["host"], "PGPORT": str(config["port"]),
           "PGUSER": config["user"], "PGPASSWORD": config["password"]}
    for folder, database in (("legislation", config["dbname"]), ("fr_extracted", "fr_research")):
        target = HERE / folder / f"{database}.dump"
        with TemporaryDirectory(dir=target.parent) as work:
            archive = Path(work) / target.name
            subprocess.run([BIN / "pg_dump.exe", "--format=custom", "--file", archive,
                            "--no-password", "--dbname", database], env=env, check=True)
            subprocess.run([BIN / "pg_restore.exe", "--list", archive],
                           stdout=subprocess.DEVNULL, check=True)
            archive.replace(target)
        print(f"{target.relative_to(HERE.parent)} ({target.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
