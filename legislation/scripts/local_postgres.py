"""Workspace-only PostgreSQL: python scripts/local_postgres.py setup|start|stop|status.

No Windows service, PATH changes or firewall changes. Only listens on 127.0.0.1.
The distribution is downloaded from EDB and checked against its SHA-256 file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
BIN = LOCAL / "postgresql-dist" / "pgsql" / "bin"
DATA = LOCAL / "postgresql-data"
CONFIG = LOCAL / "postgresql.json"
URL = "https://get.enterprisedb.com/postgresql/postgresql-18.7-3-windows-x64-binaries.zip"


def run(name, *args, check=True):
    return subprocess.run([str(BIN / f"{name}.exe"), *map(str, args)], check=check,
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)


def setup():
    LOCAL.mkdir(exist_ok=True)
    if not (BIN / "postgres.exe").exists():
        archive = LOCAL / "postgresql-binaries.zip"
        expected_text = urllib.request.urlopen(URL + ".sha256", timeout=60).read().decode()
        expected = re.search(r"\b[0-9a-fA-F]{64}\b", expected_text)
        if not expected:
            raise RuntimeError("Publisher checksum missing; download not used")
        if not archive.exists():
            print("Downloading PostgreSQL binaries from EDB...", flush=True)
            urllib.request.urlretrieve(URL, archive)
        actual = hashlib.file_digest(archive.open("rb"), "sha256").hexdigest()
        if actual.lower() != expected.group().lower():
            raise RuntimeError("PostgreSQL binary checksum mismatch")
        destination = LOCAL / "postgresql-dist"
        with zipfile.ZipFile(archive) as zipped:
            for entry in zipped.infolist():
                if not (destination / entry.filename).resolve().is_relative_to(destination.resolve()):
                    raise RuntimeError("Unsafe archive member")
            zipped.extractall(destination)
        (LOCAL / "postgresql-download.json").write_text(json.dumps({"url": URL, "sha256": actual}, indent=2))
    if not CONFIG.exists():
        if DATA.exists():
            raise RuntimeError("Existing cluster without connection settings; refusing to reinitialize")
        CONFIG.write_text(json.dumps({"host": "127.0.0.1", "port": 55432,
            "user": "constitution_admin", "password": secrets.token_urlsafe(32),
            "dbname": "constitution_research"}, indent=2), encoding="utf-8")
        # Keep credentials readable only by the current Windows user.
        if os.name == "nt":
            identity = subprocess.check_output(["whoami"], text=True).strip()
            subprocess.run(["icacls", str(CONFIG), "/inheritance:r", "/grant:r", f"{identity}:(F)"], check=True,
                           stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    if not (DATA / "PG_VERSION").exists():
        password_file = LOCAL / "init-password.txt"
        password_file.write_text(config["password"], encoding="utf-8")
        try:
            run("initdb", "-D", DATA, "-U", config["user"], "--pwfile", password_file,
                "--auth=scram-sha-256", "--encoding=UTF8", "--locale=C")
        finally:
            password_file.unlink(missing_ok=True)
        with (DATA / "postgresql.conf").open("a", encoding="utf-8") as stream:
            stream.write(f"\nlisten_addresses = '127.0.0.1'\nport = {int(config['port'])}\n")
    start()
    import psycopg
    from psycopg import sql
    with psycopg.connect(**{**config, "dbname": "postgres"}, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (config["dbname"],)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {} ENCODING 'UTF8' TEMPLATE template0").format(sql.Identifier(config["dbname"])))
    print(f"Ready: {config['host']}:{config['port']}/{config['dbname']}; credentials: {CONFIG}")


def start():
    if run("pg_ctl", "-D", DATA, "status", check=False).returncode != 0:
        run("pg_ctl", "-D", DATA, "-l", LOCAL / "postgresql.log", "-w", "start")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "start", "stop", "status"])
    action = parser.parse_args().action
    if action == "setup":
        setup()
    elif action == "start":
        start()
    else:
        run("pg_ctl", "-D", DATA, *(["-m", "fast", "-w", "stop"] if action == "stop" else ["status"]))
