"""Unit tests on small hand-written graphs: no dbt or database needed."""
from lineage.classify import Registry, classify, violations
from lineage.impact import analyze

REG = Registry(
    levels=["PUBLIC", "INTERNAL", "CONFIDENTIAL", "PII", "PII_SENSITIVE"],
    default="INTERNAL",
    propagation={"hashed": "CONFIDENTIAL", "aggregated": "INTERNAL"},
    columns={"raw": {"nik": "PII_SENSITIVE", "phone": "PII"}},
    models={"mart": {"max_classification": "PII"},
            "report": {"regulatory": True},
            "summary": {"grain": "aggregated"}},
)


def col(upstream=(), transform="direct", expr=None, type_="VARCHAR"):
    return {"type": type_, "expr": expr, "transform": transform, "upstream": list(upstream)}


def model(columns, depends_on=(), filters=(), fp="x"):
    return {"unique_id": "", "resource_type": "model", "depends_on": list(depends_on),
            "columns": columns, "filters": list(filters), "fingerprint": fp}


def base_graph():
    return {"models": {
        "raw": model({"id": col(transform="source"), "nik": col(transform="source"),
                      "phone": col(transform="source"), "status": col(transform="source")}),
        "mart": model({"id": col(["raw.id"]), "nik_hash": col(["raw.nik"], "hashed"),
                       "phone": col(["raw.phone"]), "status": col(["raw.status"], expr="s")}, ["raw"]),
        "report": model({"id": col(["mart.id"]), "phone": col(["mart.phone"])}, ["mart"],
                        filters=["mart.status"]),
    }}


def test_classification_propagates_and_hashing_lowers_it():
    labels = classify(base_graph(), REG)
    assert labels["mart.phone"] == "PII"
    assert labels["report.phone"] == "PII"
    assert labels["mart.nik_hash"] == "CONFIDENTIAL"
    assert labels["mart.id"] == "INTERNAL"


def test_raw_nik_in_mart_is_a_violation():
    g = base_graph()
    g["models"]["mart"]["columns"]["nik"] = col(["raw.nik"])
    vs = violations(g, classify(g, REG), REG)
    assert [v["column"] for v in vs] == ["mart.nik"]


def test_value_and_row_level_impact():
    base, head = base_graph(), base_graph()
    head["models"]["mart"]["columns"]["status"] = col(["raw.status"], expr="changed")
    result = analyze(base, head, REG)
    assert result["changes"]["modified"] == ["mart.status"]
    # report never SELECTs mart.status, but filters on it -> every report column is row-affected
    assert set(result["impacted"]) == {"report.id", "report.phone"}
    assert all(why.startswith("rows") for why in result["impacted"].values())


def test_logic_only_change_is_detected():
    base, head = base_graph(), base_graph()
    head["models"]["mart"]["fingerprint"] = "y"  # e.g. a WHERE predicate changed
    result = analyze(base, head, REG)
    assert result["changes"]["logic_only"] == ["mart"]
    assert "report.phone" in result["impacted"]


def test_no_changes():
    result = analyze(base_graph(), base_graph(), REG)
    assert not result["impacted"] and not result["new_violations"]


def test_aggregates_lower_labels_only_at_aggregated_grain():
    g = base_graph()
    g["models"]["per_customer"] = model({"avg_phone_len": col(["raw.phone"], "aggregated")}, ["raw"])
    g["models"]["summary"] = model({"n_phones": col(["raw.phone"], "aggregated")}, ["raw"])
    labels = classify(g, REG)
    assert labels["per_customer.avg_phone_len"] == "PII"   # per-individual aggregate keeps PII
    assert labels["summary.n_phones"] == "INTERNAL"


def test_fingerprint_ignores_warehouse_database_name():
    # base and head are built into different DuckDB files in CI; that must not count as a change
    from lineage.build import _fingerprint

    sql = 'select a.x from "{db}"."main"."stg_a" as a where a.y > 1'
    idx = lambda db: {(db, "main", "stg_a"): "stg_a"}
    assert _fingerprint(sql.format(db="base"), idx("base"), "duckdb") == \
        _fingerprint(sql.format(db="head"), idx("head"), "duckdb")
    assert _fingerprint(sql.format(db="base"), idx("base"), "duckdb") != \
        _fingerprint(sql.format(db="base").replace("> 1", "> 2"), idx("base"), "duckdb")
