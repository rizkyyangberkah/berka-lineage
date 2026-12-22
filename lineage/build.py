"""Build a column-level lineage graph from dbt artifacts using sqlglot.

Inputs : target/manifest.json and target/catalog.json (from `dbt build` + `dbt docs generate`)
Output : a JSON file keyed by dbt model name, independent of the warehouse
         database name, so graphs from two branches can be compared directly.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError
from sqlglot.lineage import lineage
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope

HASH_FUNCS = {"SHA256", "SHA1", "MD5", "HASH", "SHA2"}

# Aggregates that summarize many rows into a statistic. Anything else (MIN, MAX, MODE,
# ARG_MAX, FIRST, ANY_VALUE, LIST, STRING_AGG ...) can return an individual's value as-is,
# so it must NOT lower a classification. Unknown aggregates fail closed.
SUMMARIZING_AGGS = (exp.Sum, exp.Avg, exp.Count, exp.Stddev, exp.StddevPop, exp.StddevSamp,
                    exp.Variance, exp.VariancePop, exp.ApproxDistinct, exp.Corr, exp.Median,
                    exp.Quantile, exp.PercentileCont)


def _load(project_dir: Path) -> tuple[dict, dict]:
    target = project_dir / "target"
    manifest = json.loads((target / "manifest.json").read_text())
    catalog = json.loads((target / "catalog.json").read_text())
    return manifest, catalog


def _schema_and_index(catalog: dict, manifest: dict) -> tuple[dict, dict[tuple, str]]:
    """sqlglot schema mapping + index from (db, schema, table) to dbt node name."""
    schema: dict = {}
    index: dict[tuple, str] = {}
    for uid, node in {**catalog["nodes"], **catalog.get("sources", {})}.items():
        md = node["metadata"]
        db, sch, name = md["database"], md["schema"], md["name"]
        schema.setdefault(db, {}).setdefault(sch, {})[name] = {
            col: info["type"] for col, info in node["columns"].items()
        }
        dbt_name = {**manifest["nodes"], **manifest.get("sources", {})}.get(uid, {}).get("name", name)
        index[(db.lower(), sch.lower(), name.lower())] = dbt_name
    return schema, index


def _transform_kind(expressions: list[exp.Expression]) -> str:
    """Classify how a column is produced, across every hop inside the model (incl. CTEs)."""
    def is_hash(e: exp.Expression) -> bool:
        return any(isinstance(f, (exp.SHA, exp.SHA2, exp.MD5)) or f.sql_name().upper() in HASH_FUNCS
                   for f in e.find_all(exp.Func))

    def unwrap(e: exp.Expression) -> exp.Expression:
        return e.this if isinstance(e, exp.Alias) else e

    if any(is_hash(e) for e in expressions):
        return "hashed"
    aggs = [a for e in expressions for a in unwrap(e).find_all(exp.AggFunc)]
    if aggs and all(isinstance(a, SUMMARIZING_AGGS) for a in aggs):
        return "aggregated"
    if aggs:
        return "derived"  # value-selecting aggregate: inherits the input's classification
    if all(isinstance(unwrap(e), (exp.Column, exp.Table)) for e in expressions):
        return "direct"
    return "derived"


def _leaf_columns(root, index: dict[tuple, str]) -> set[str]:
    out = set()
    for leaf in root.walk():
        if leaf.downstream or not isinstance(leaf.source, exp.Table):
            continue
        t = leaf.source
        model = index.get((t.catalog.lower(), t.db.lower(), t.name.lower()), t.name)
        column = leaf.name.split(".")[-1].strip('"')
        out.add(f"{model}.{column}")
    return out


def _filter_columns(sql: str, schema: dict, index: dict[tuple, str], dialect: str) -> list[str]:
    """Upstream columns used in WHERE / JOIN ON / GROUP BY / HAVING.

    These do not flow into any output column, but changing them changes which rows
    (or groups) a model produces. Projection-only lineage misses this.
    """
    tree = qualify(parse_one(sql, dialect=dialect), schema=schema, dialect=dialect)
    refs: set[str] = set()
    for scope in traverse_scope(tree):
        sel = scope.expression
        if not isinstance(sel, exp.Select):
            continue
        parts = [sel.args.get(k) for k in ("where", "group", "having")]
        parts += [j.args.get("on") for j in sel.args.get("joins") or []]
        for part in filter(None, parts):
            for col in part.find_all(exp.Column):
                src = scope.sources.get(col.table)
                if isinstance(src, exp.Table):
                    model = index.get((src.catalog.lower(), src.db.lower(), src.name.lower()), src.name)
                    refs.add(f"{model}.{col.name}")
                elif isinstance(src, Scope):  # CTE or subquery: resolve to physical columns
                    try:
                        refs |= _leaf_columns(lineage(col.name, src.expression, schema=schema,
                                                      dialect=dialect), index)
                    except SqlglotError:
                        pass
    return sorted(refs)


def _fingerprint(sql: str, index: dict[tuple, str], dialect: str) -> str:
    """Hash of the SQL with warehouse paths replaced by dbt names, so the same model
    built into different databases (e.g. base vs head in CI) gets the same fingerprint."""
    tree = parse_one(sql, dialect=dialect)
    for t in tree.find_all(exp.Table):
        key = (t.catalog.lower(), t.db.lower(), t.name.lower())
        if key in index:
            t.set("catalog", None)
            t.set("db", None)
            t.set("this", exp.to_identifier(index[key]))
    normalized = tree.sql(dialect=dialect, comments=False)
    return hashlib.sha256(normalized.encode()).hexdigest()[:16]


def build_graph(project_dir: str | Path, dialect: str = "duckdb") -> dict:
    project_dir = Path(project_dir)
    manifest, catalog = _load(project_dir)
    schema, index = _schema_and_index(catalog, manifest)

    graph: dict = {"dialect": dialect, "models": {}, "warnings": []}

    all_nodes = {**manifest["nodes"], **manifest.get("sources", {})}
    for uid, cat_node in {**catalog["nodes"], **catalog.get("sources", {})}.items():
        node = all_nodes.get(uid)
        if node is None:
            continue
        name = node["name"]
        entry = {
            "unique_id": uid,
            "resource_type": node["resource_type"],
            "depends_on": [all_nodes[d]["name"] for d in node.get("depends_on", {}).get("nodes", [])
                           if d in all_nodes],
            "columns": {},
            "filters": [],
            "fingerprint": None,
        }
        sql = node.get("compiled_code")
        if sql:
            try:
                entry["fingerprint"] = _fingerprint(sql, index, dialect)
                entry["filters"] = _filter_columns(sql, schema, index, dialect)
            except SqlglotError as e:
                graph["warnings"].append(f"{name} (filters): {e}")
        for col, info in cat_node["columns"].items():
            col_entry = {"type": info["type"], "expr": None, "transform": "source", "upstream": []}
            if sql:  # seeds and sources have no SQL: they are lineage roots
                try:
                    root = lineage(col, sql, schema=schema, dialect=dialect)
                    col_entry["expr"] = root.expression.sql(dialect=dialect, comments=False)
                    col_entry["transform"] = _transform_kind(
                        [root.expression] + [n.expression for n in root.walk() if n.downstream]
                    )
                    ups = _leaf_columns(root, index)
                    col_entry["upstream"] = sorted(ups)
                except SqlglotError as e:
                    graph["warnings"].append(f"{name}.{col}: {e}")
            entry["columns"][col] = col_entry
        graph["models"][name] = entry
    return graph


def write_graph(project_dir: str | Path, out: str | Path) -> dict:
    graph = build_graph(project_dir)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(graph, indent=2, sort_keys=True))
    return graph
