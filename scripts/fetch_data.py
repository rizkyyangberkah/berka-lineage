"""Download the Berka dataset (once), verify checksums, and load it into data/raw.duckdb.

The source is pinned to a specific commit and every file is checked against a SHA-256
in data/berka.lock.json, so everyone builds from byte-identical input.

If the mirror ever disappears, put the eight original .asc files (from any source,
e.g. Kaggle "Berka dataset") into data/raw/. They are accepted only if the checksums match.
Override the download location with BERKA_BASE_URL if needed.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "data" / "berka.lock.json").read_text())
RAW_DIR = ROOT / "data" / "raw"
RAW_DB = Path(os.environ.get("BERKA_RAW_PATH", ROOT / "data" / "raw.duckdb"))

# .asc file -> raw table name ("order" is a reserved word, so it becomes permanent_order)
TABLES = {
    "account.asc": "account", "card.asc": "card", "client.asc": "client", "disp.asc": "disp",
    "district.asc": "district", "loan.asc": "loan", "order.asc": "permanent_order", "trans.asc": "trans",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    base = os.environ.get("BERKA_BASE_URL", LOCK["base_url"]).rstrip("/")
    for name, expected in LOCK["files"].items():
        path = RAW_DIR / name
        if path.exists() and sha256(path) == expected:
            print(f"  ok      {name}")
            continue
        print(f"  fetch   {name}")
        urllib.request.urlretrieve(f"{base}/{name}", path)
        actual = sha256(path)
        if actual != expected:
            path.unlink()
            sys.exit(f"checksum mismatch for {name}: expected {expected}, got {actual}")


def load() -> None:
    RAW_DB.parent.mkdir(parents=True, exist_ok=True)
    RAW_DB.unlink(missing_ok=True)
    con = duckdb.connect(str(RAW_DB))
    for name, table in TABLES.items():
        # Everything lands as VARCHAR: type decisions are made explicitly in dbt staging models.
        con.execute(f"""
            create table {table} as
            select * from read_csv('{RAW_DIR / name}', delim=';', header=true, quote='"', all_varchar=true)
        """)
        n = con.execute(f"select count(*) from {table}").fetchone()[0]
        print(f"  loaded  {table:<16} {n:>9,} rows")
    con.close()


if __name__ == "__main__":
    print(f"Berka dataset → {RAW_DB.relative_to(ROOT) if RAW_DB.is_relative_to(ROOT) else RAW_DB}")
    fetch()
    load()
