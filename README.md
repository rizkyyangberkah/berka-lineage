# berka-lineage

**Column-level lineage, classification propagation, and pull-request impact analysis for dbt, on real bank data.**

When someone opens a pull request that changes a dbt model, this repo answers before the merge:

- Which downstream columns change **in value** (through `SELECT`)?
- Which downstream models change **in rows** (through `WHERE` / `JOIN` / `GROUP BY`)? Plain lineage tools usually miss these.
- Which of those columns hold **personal data**, and which feed a **regulatory report**?
- Does the change break a **classification policy**, for example a national ID reaching a mart? If so, CI fails.

## The data

The [PKDD'99 Financial dataset](https://relational.fel.cvut.cz/dataset/Financial) ("Berka") contains real,
anonymized data from a Czech bank for 1993–1998. It has 8 tables: 5,369 clients, 4,500 accounts,
682 loans, and 1,056,320 transactions.

It is a good fit for a governance demo because `client.birth_number` (the Czech *rodné číslo*) is a
national identifier that encodes birth date and sex, much like an Indonesian NIK.

The raw files are **not stored in this repo**. `make data` downloads them once from a mirror pinned
to a specific commit and verifies every file against a SHA-256 in
[`data/berka.lock.json`](data/berka.lock.json), so every build starts from byte-identical input.
If the mirror ever goes away, put the original eight `.asc` files from any source into `data/raw/`;
they are accepted only if the checksums match.

Source: P. Berka, *Guide to the Financial Data Set*, PKDD'99 Discovery Challenge.

## Quickstart (about 2 minutes, no cloud account needed)

**Option A: GitHub Codespaces.** Click *Code → Codespaces → Create*. Dependencies and data install automatically.

**Option B: local.** Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
make setup                   # install pinned dependencies from uv.lock
make check                   # download data → build dbt → build lineage → enforce policies
make trace COL=trans.account # where does a counterparty account number flow?
make demo                    # simulate 4 pull requests, reports in demo/output/
make help                    # list all commands
```

### Test your own change locally, before pushing

```bash
# edit any model, then:
make impact                  # compare working tree (incl. uncommitted) vs main, writes impact.md
make impact BASE=my-branch   # or compare against any git ref
make query SQL="select * from fct_loans limit 5"   # inspect the built tables
```

`make impact` runs the same analysis as the PR bot and exits non-zero on a new policy violation,
so it also works as a pre-push check.

## What the demo shows

| Scenario | Change | What the report catches |
|---|---|---|
| `status-relabel` | Rename loan status `running_in_debt` to `running_overdue` | The collections worklist filters on that label and would **silently become empty**. 9 columns (2 PII) are flagged at row level. |
| `default-definition` | Count only finished loans as default | `default_rate` in the **regulatory** report changes |
| `date-macro-refactor` | Reimplement the date-parsing macro | One macro, **36 columns** across the warehouse, including filters in `fct_loans` |
| `pii-leak` | Expose `birth_number` in `dim_clients` | ❌ Policy violation: `PII_SENSITIVE` above the model's max of `PII` |

See [`docs/example-impact-report.md`](docs/example-impact-report.md) for a full report as it appears in a PR comment.

## Models

```mermaid
flowchart LR
  subgraph raw ["raw (all VARCHAR)"]
    client
    account
    disp
    loan
    trans
    district
  end
  client --> stg_clients
  disp --> stg_dispositions
  account --> stg_accounts
  loan --> stg_loans
  trans --> stg_transactions
  district --> stg_districts
  stg_dispositions & stg_clients --> int_account_owners
  stg_transactions --> int_account_monthly_balances
  stg_clients & stg_districts --> dim_clients
  stg_loans & int_account_owners & stg_accounts & stg_districts & int_account_monthly_balances --> fct_loans
  fct_loans --> rpt_regional_default_rate
  fct_loans & int_account_monthly_balances & stg_transactions --> rpt_collections_worklist
```

Some details worth noting:

- Raw tables are loaded as `VARCHAR`. Every type decision happens visibly in staging.
- Czech codes are translated in staging (e.g. `PRIJEM` → `credit`, `SIPO` → `household`).
- `fct_loans` uses only balances from the 6 months **before** the loan was granted, avoiding the
  look-ahead leakage that is common with this dataset.

## How it works

```mermaid
flowchart LR
  A[dbt build + docs generate<br/>DuckDB] --> B[manifest.json<br/>catalog.json]
  B --> C[sqlglot<br/>column lineage + filter columns]
  C --> D[lineage.json<br/>per branch]
  R[column_registry.yml] --> E
  D --> E[classify + diff<br/>base vs head]
  E --> F[Markdown report<br/>PR comment + job summary]
  E --> G{new policy<br/>violation?}
  G -- yes --> H[CI fails]
```

1. **Build** ([`lineage/build.py`](lineage/build.py)). For every column of every source and model,
   `sqlglot.lineage` traces the compiled SQL back to upstream columns, using `catalog.json` as the
   schema. The build also records:
   - columns used in `WHERE` / `JOIN ON` / `GROUP BY` / `HAVING`, including inside CTEs
   - a SQL fingerprint per model
   - how each column is produced: `direct`, `derived`, `aggregated`, or `hashed`

   Warehouse paths are normalized to dbt names, so graphs built into different databases (base vs head) compare cleanly.
2. **Classify** ([`lineage/classify.py`](lineage/classify.py)). Only root columns are labeled in
   [`governance/column_registry.yml`](governance/column_registry.yml). Every downstream column inherits
   the most sensitive upstream label. A label can only be lowered in three ways:
   - **Hashing** lowers it to `CONFIDENTIAL`.
   - **Summarizing aggregates** (`SUM`, `AVG`, `COUNT`, …) lower it to `INTERNAL`, but only in models
     declared `grain: aggregated`. A per-customer average is still personal data. Value-selecting
     aggregates (`MIN`, `MAX`, `MODE`, `ARG_MAX`) never lower a label, because they return an
     individual's actual value. Unknown aggregates fail closed.
   - **An explicit, reviewed registry entry** on the derived column, e.g. `stg_clients.birth_date`
     is `PII` even though it comes from the `PII_SENSITIVE` birth number.
3. **Diff and propagate** ([`lineage/impact.py`](lineage/impact.py)). A model counts as changed if a
   column was added or removed, a column's expression, type, or upstream changed, or its SQL logic
   changed while no column did. Changes then propagate until nothing new is reached:
   - **value impact**: column descendants in the lineage graph
   - **row impact**: a model that filters, joins, or groups on an affected column has all its columns affected

## CI

- [`ci.yml`](.github/workflows/ci.yml) runs lint, unit tests, policy check, and the full demo on every
  push. Downloaded data is cached, keyed on the checksum lockfile.
- [`lineage-impact.yml`](.github/workflows/lineage-impact.yml) runs on PRs touching `dbt_project/` or
  `governance/`. It builds the base and head branches with the head branch's tooling, posts or
  updates a sticky PR comment, writes the job summary, and fails on new policy violations.
- [`dependabot.yml`](.github/dependabot.yml) opens monthly upgrade PRs, and CI validates each one.

## Design decisions

- **Why not OpenMetadata or DataHub?** At company scale, that is what I would use. Here they would
  mean many containers for a reviewer who wants to try the project in two minutes. Building on
  sqlglot keeps everything behind one `make` command and shows how lineage actually works.
- **Why DuckDB?** Zero setup, and it handles 1M transactions in seconds. The lineage logic only reads
  dbt artifacts, so moving to BigQuery means changing the adapter and the sqlglot `dialect`.
- **Why a separate raw database?** Raw data is loaded once into `data/raw.duckdb` and attached
  read-only. Every build (local, base, head, demo scenarios) shares it, and no build can modify it.
- **Why dbt Core 1.x?** dbt Core v2 (Rust engine) is still alpha. The `<2.0` pin keeps the repo
  stable until adapters and artifact formats settle.

## Limitations (known and deliberate)

- Lineage is static, from SQL text. Python models and dynamic SQL are opaque.
- Detection is syntactic. A semantically equivalent refactor (like `date-macro-refactor`) is still
  flagged. The natural next step is a data diff that compares base and head output tables row by row.
- Row-level impact is conservative. A model that joins on `account_id` is flagged whenever
  `account_id` changes, even if the join result happens to be identical.

## Stack (all free and open source)

| Tool | Role | License |
|---|---|---|
| dbt Core + dbt-duckdb | transformations, artifacts | Apache 2.0 |
| DuckDB | local warehouse | MIT |
| sqlglot | SQL parsing and column lineage | MIT |
| networkx | graph traversal | BSD-3 |
| uv | dependency management | Apache 2.0 / MIT |
| GitHub Actions, Codespaces | CI, dev environment | free tier |
