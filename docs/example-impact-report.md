<!-- lineage-impact-report -->
## 🔎 Lineage impact report

**1** change(s) → **9** downstream column(s) impacted, **2** of them PII, **0** regulatory model(s).

### Changed columns

| Change | Column | Classification |
|---|---|---|
| ✏️ modified | `stg_loans.loan_status` | INTERNAL |

### Downstream columns

| Column | Classification | Why | Model flags |
|---|---|---|---|
| `fct_loans.loan_status` | INTERNAL | value ← `stg_loans.loan_status` | owner: `credit-risk` |
| `rpt_collections_worklist.current_balance` | CONFIDENTIAL | rows ← filter/join/group by `fct_loans.loan_status` | owner: `collections-ops` |
| `rpt_collections_worklist.district_name` | INTERNAL | rows ← filter/join/group by `fct_loans.loan_status` | owner: `collections-ops` |
| `rpt_collections_worklist.income_account` | PII ⚠️ | rows ← filter/join/group by `fct_loans.loan_status` | owner: `collections-ops` |
| `rpt_collections_worklist.income_bank` | INTERNAL | rows ← filter/join/group by `fct_loans.loan_status` | owner: `collections-ops` |
| `rpt_collections_worklist.loan_id` | INTERNAL | rows ← filter/join/group by `fct_loans.loan_status` | owner: `collections-ops` |
| `rpt_collections_worklist.monthly_payment` | CONFIDENTIAL | rows ← filter/join/group by `fct_loans.loan_status` | owner: `collections-ops` |
| `rpt_collections_worklist.owner_age_at_grant` | PII ⚠️ | rows ← filter/join/group by `fct_loans.loan_status` | owner: `collections-ops` |
| `rpt_collections_worklist.owner_client_id` | INTERNAL | rows ← filter/join/group by `fct_loans.loan_status` | owner: `collections-ops` |

### Downstream models (model-level only)

These depend on a changed model but use none of the affected columns. Usually safe, listed for completeness.

- `rpt_regional_default_rate` (🏛️ regulatory, owner: `risk-reporting`)

<details><summary>Lineage diagram</summary>

```mermaid
flowchart LR
  subgraph fct_loans
    fct_loans__loan_status["loan_status"]
  end
  subgraph loan
    loan__status["status"]
  end
  subgraph stg_loans
    stg_loans__loan_status["loan_status"]
  end
  stg_loans__loan_status --> fct_loans__loan_status
  loan__status --> stg_loans__loan_status
  rows__rpt_collections_worklist[["rpt_collections_worklist: row set"]]
  fct_loans__loan_status -.->|"filter/join"| rows__rpt_collections_worklist
  classDef rows fill:#e0e7ff,stroke:#4338ca
  class rows__rpt_collections_worklist rows
  classDef changed fill:#fde68a,stroke:#b45309
  classDef pii stroke:#dc2626,stroke-width:3px
  class stg_loans__loan_status changed
```

</details>