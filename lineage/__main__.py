"""CLI: python -m lineage {build,impact,check,trace}"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import networkx as nx

from .build import write_graph
from .classify import Registry, classify, column_graph, violations
from .impact import analyze, to_markdown


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lineage")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="build lineage.json from dbt artifacts")
    b.add_argument("--project-dir", default="dbt_project")
    b.add_argument("--out", default="dbt_project/target/lineage.json")

    i = sub.add_parser("impact", help="compare base vs head lineage and write a Markdown report")
    i.add_argument("--base", required=True)
    i.add_argument("--head", required=True)
    i.add_argument("--registry", default="governance/column_registry.yml")
    i.add_argument("--out", default="impact.md")
    i.add_argument("--fail-on-violation", action="store_true")

    c = sub.add_parser("check", help="check classification policies on one lineage graph")
    c.add_argument("--graph", default="dbt_project/target/lineage.json")
    c.add_argument("--registry", default="governance/column_registry.yml")

    t = sub.add_parser("trace", help="show where a column comes from and where it flows")
    t.add_argument("column", help="model.column, e.g. raw_customers.nik")
    t.add_argument("--graph", default="dbt_project/target/lineage.json")
    t.add_argument("--registry", default="governance/column_registry.yml")

    a = p.parse_args(argv)

    if a.cmd == "build":
        g = write_graph(a.project_dir, a.out)
        n = sum(len(m["columns"]) for m in g["models"].values())
        print(f"lineage: {len(g['models'])} models, {n} columns -> {a.out}")
        for w in g["warnings"]:
            print(f"warning: {w}", file=sys.stderr)
        return 0

    reg = Registry.load(a.registry)

    if a.cmd == "impact":
        base, head = json.loads(Path(a.base).read_text()), json.loads(Path(a.head).read_text())
        result = analyze(base, head, reg)
        md = to_markdown(result, reg)
        Path(a.out).write_text(md)
        print(md)
        if a.fail_on_violation and result["new_violations"]:
            print(f"\n{len(result['new_violations'])} new policy violation(s).", file=sys.stderr)
            return 1
        return 0

    graph = json.loads(Path(a.graph).read_text())
    labels = classify(graph, reg)

    if a.cmd == "check":
        vs = violations(graph, labels, reg)
        for v in vs:
            print(f"VIOLATION {v['column']}: {v['classification']} > {v['max_allowed']}")
        print("policy check:", "FAILED" if vs else "passed")
        return 1 if vs else 0

    if a.cmd == "trace":
        g = column_graph(graph)
        if a.column not in g:
            print(f"unknown column: {a.column}", file=sys.stderr)
            return 2
        print(f"{a.column} [{labels.get(a.column)}]")
        print("  upstream  :", ", ".join(sorted(nx.ancestors(g, a.column))) or "-")
        print("  downstream:")
        for d in sorted(nx.descendants(g, a.column)):
            print(f"    {d} [{labels.get(d)}] ({g.nodes[d]['transform']})")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
