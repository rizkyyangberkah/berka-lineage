# Usage: make help
DBT     := uv run dbt
PY      := uv run python
PROJECT := dbt_project
ARGS    := --project-dir $(PROJECT) --profiles-dir $(PROJECT)
COL     ?= client.birth_number
BASE    ?= main
SQL     ?= select * from rpt_regional_default_rate order by default_rate desc

export BERKA_RAW_PATH ?= $(CURDIR)/data/raw.duckdb
export DUCKDB_PATH    ?= $(CURDIR)/berka.duckdb

.PHONY: help setup data dbt lineage check trace demo impact query test lint clean distclean

help:  ## show available commands
	@grep -E '^[a-z]+:.*##' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  make %-10s %s\n", $$1, $$2}'

setup:  ## install dependencies (uv)
	uv sync

data: $(BERKA_RAW_PATH)  ## download Berka (once, checksum-verified) and load it into DuckDB
$(BERKA_RAW_PATH): data/berka.lock.json scripts/fetch_data.py
	$(PY) scripts/fetch_data.py

dbt: data  ## build all models and generate the catalog
	$(DBT) build $(ARGS) --quiet
	$(DBT) docs generate $(ARGS) --quiet

lineage: dbt  ## build the column-level lineage graph
	$(PY) -m lineage build --project-dir $(PROJECT) --out $(PROJECT)/target/lineage.json

check: lineage  ## enforce classification policies
	$(PY) -m lineage check

trace: lineage  ## trace one column, e.g. make trace COL=trans.account
	$(PY) -m lineage trace $(COL)

demo: data  ## simulate 4 pull requests, reports in demo/output/
	$(PY) scripts/run_demo.py

impact: data  ## compare your working tree against BASE (default: main), like the PR bot
	$(PY) scripts/local_impact.py --base $(BASE)

query:  ## query the built warehouse, e.g. make query SQL="select * from fct_loans limit 5"
	$(PY) scripts/query.py "$(SQL)"

test:  ## run unit tests (no data needed)
	uv run pytest -q

lint:  ## lint Python
	uv run ruff check lineage scripts tests

clean:  ## remove build artifacts (keeps downloaded data)
	rm -rf $(PROJECT)/target $(PROJECT)/logs berka.duckdb* demo/output impact.md

distclean: clean  ## also remove downloaded data
	rm -rf data/raw data/raw.duckdb*
