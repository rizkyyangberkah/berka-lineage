"""Run a SQL query against the built warehouse, with the raw data attached.

    python scripts/query.py "select * from rpt_regional_default_rate"
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import duckdb

if len(sys.argv) != 2:
    sys.exit('usage: python scripts/query.py "<sql>"')
db = Path(os.environ.get("DUCKDB_PATH", "berka.duckdb"))
if not db.exists():
    sys.exit(f"{db} not found: run `make check` (or `make dbt`) first")
con = duckdb.connect(str(db), read_only=True)
con.execute(f"attach '{os.environ.get('BERKA_RAW_PATH', 'data/raw.duckdb')}' as raw (read_only)")
con.sql(sys.argv[1]).show(max_rows=50)
