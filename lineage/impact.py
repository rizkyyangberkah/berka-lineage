"""Compare two lineage graphs (base vs head) and report downstream impact as Markdown."""
from __future__ import annotations

import networkx as nx

from .classify import Registry, classify, column_graph, model_graph, violations

MARKER = "<!-- lineage-impact-report -->"


def _columns(graph: dict) -> dict[str, dict]:
    return {f"{m}.{c}": info for m, mm in graph["models"].items() for c, info in mm["columns"].items()}


def diff(base: dict, head: dict) -> dict[str, list[str]]:
    b, h = _columns(base), _columns(head)
    keys = ("expr", "type", "upstream")
    col_changed = {c.split(".", 1)[0] for c in set(b) ^ set(h)} | {
        c.split(".", 1)[0] for c in set(b) & set(h) if any(b[c][k] != h[c][k] for k in keys)
    }
    logic_only = sorted(
        m for m in set(base["models"]) & set(head["models"])
        if base["models"][m].get("fingerprint") != head["models"][m].get("fingerprint")
        and m not in col_changed
    )
    return {
        "added": sorted(set(h) - set(b)),
        "removed": sorted(set(b) - set(h)),
        "modified": sorted(c for c in set(b) & set(h) if any(b[c][k] != h[c][k] for k in keys)),
        "logic_only": logic_only,  # SQL changed (e.g. a WHERE predicate) but no output column did
    }


def _propagate(changes: dict, head: dict, base: dict) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Return (impacted column -> reason, row-affected model -> reason), iterated to a fixpoint.

    Two kinds of impact:
      * value  : the column derives (via SELECT) from a changed column
      * rows   : the model filters/joins/groups on an affected column, so its row set changes,
                 which affects every column it outputs
    """
    cg_head, cg_base = column_graph(head), column_graph(base)
    changed = set(changes["added"] + changes["modified"] + changes["removed"])
    impacted: dict[str, str] = {}
    row_models: dict[str, list[str]] = {m: [] for m in changes["logic_only"]}  # [] = own logic changed

    frontier = set(changed)
    for m in row_models:
        frontier |= {f"{m}.{c}" for c in head["models"][m]["columns"]}
        impacted.update({f"{m}.{c}": "rows: SQL logic changed" for c in head["models"][m]["columns"]})

    while frontier:
        new: set[str] = set()
        for col in frontier:
            g = cg_base if col in changes["removed"] else cg_head
            if col not in g:
                continue
            for d in nx.descendants(g, col):
                if d not in impacted and d not in changed:
                    impacted[d] = f"value ← `{col}`"
                    new.add(d)
        affected = changed | set(impacted)
        for model, m in head["models"].items():
            if model in row_models:
                continue
            hits = sorted(set(m.get("filters", [])) & affected)
            if hits:
                row_models[model] = hits
                via = ", ".join(f"`{h}`" for h in hits)
                for c in m["columns"]:
                    node = f"{model}.{c}"
                    if node not in impacted and node not in changed:
                        impacted[node] = f"rows ← filter/join/group by {via}"
                        new.add(node)
        frontier = new
    return impacted, row_models


def analyze(base: dict, head: dict, reg: Registry) -> dict:
    changes = diff(base, head)
    labels_head, labels_base = classify(head, reg), classify(base, reg)
    impacted, row_models = _propagate(changes, head, base)

    changed = changes["added"] + changes["modified"] + changes["removed"]
    touched = {c.split(".", 1)[0] for c in changed} | set(changes["logic_only"])
    mg = model_graph(head)
    downstream_models = set().union(*(nx.descendants(mg, m) for m in touched if m in mg)) if touched else set()
    model_only = sorted(downstream_models - {c.split(".", 1)[0] for c in impacted} - touched)

    reclassified = sorted(c for c in set(labels_base) & set(labels_head) if labels_base[c] != labels_head[c])
    v_head, v_base = violations(head, labels_head, reg), violations(base, labels_base, reg)
    base_keys = {v["column"] for v in v_base}
    return {
        "changes": changes, "impacted": impacted, "row_models": row_models, "model_only": model_only,
        "labels": labels_head, "labels_base": labels_base, "reclassified": reclassified,
        "new_violations": [v for v in v_head if v["column"] not in base_keys],
        "graph": column_graph(head),
    }


def _mermaid(result: dict, reg: Registry) -> str:
    g: nx.DiGraph = result["graph"]
    value_hits = {c for c, why in result["impacted"].items() if why.startswith("value")}
    focus = set(result["changes"]["added"] + result["changes"]["modified"]) | value_hits
    focus = {n for n in focus if n in g}
    rows = {m: hits for m, hits in result["row_models"].items() if hits}
    if not focus and not rows:
        return ""
    nodes = set(focus) | {h for hits in rows.values() for h in hits if h in g}
    for n in list(focus):
        nodes |= set(g.predecessors(n))  # show the direct inputs too
    sid = lambda n: n.replace(".", "__")
    by_model: dict[str, list[str]] = {}
    for n in sorted(nodes):
        by_model.setdefault(n.split(".", 1)[0], []).append(n)
    lines = ["```mermaid", "flowchart LR"]
    for model, cols in by_model.items():
        lines.append(f"  subgraph {model}")
        for c in cols:
            lines.append(f'    {sid(c)}["{c.split(".", 1)[1]}"]')
        lines.append("  end")
    for u, v in g.edges():
        if u in nodes and v in nodes:
            lines.append(f"  {sid(u)} --> {sid(v)}")
    for m, hits in rows.items():
        lines.append(f'  rows__{m}[["{m}: row set"]]')
        lines += [f"  {sid(h)} -.->|\"filter/join\"| rows__{m}" for h in hits if h in nodes]
    if rows:
        lines += ["  classDef rows fill:#e0e7ff,stroke:#4338ca",
                  "  class " + ",".join(f"rows__{m}" for m in rows) + " rows"]
    changed = set(result["changes"]["added"] + result["changes"]["modified"])
    pii = {n for n in nodes if reg.rank(result["labels"].get(n, reg.default)) >= reg.rank("PII")}
    lines += ["  classDef changed fill:#fde68a,stroke:#b45309", "  classDef pii stroke:#dc2626,stroke-width:3px"]
    if changed & nodes:
        lines.append("  class " + ",".join(sid(n) for n in sorted(changed & nodes)) + " changed")
    if pii:
        lines.append("  class " + ",".join(sid(n) for n in sorted(pii)) + " pii")
    lines.append("```")
    return "\n".join(lines)


def to_markdown(result: dict, reg: Registry) -> str:
    ch, labels = result["changes"], result["labels"]
    sensitive = lambda c: reg.rank(labels.get(c, result["labels_base"].get(c, reg.default))) >= reg.rank("PII")

    def model_flags(model: str) -> str:
        meta = reg.models.get(model, {})
        flags = ["🏛️ regulatory"] if meta.get("regulatory") else []
        if meta.get("owner"):
            flags.append(f"owner: `{meta['owner']}`")
        return ", ".join(flags) or "–"

    out = [MARKER, "## 🔎 Lineage impact report", ""]
    n_changed = len(ch["added"]) + len(ch["modified"]) + len(ch["removed"]) + len(ch["logic_only"])
    if n_changed == 0:
        out.append("No column-level changes detected. ✅")
        return "\n".join(out)

    pii_hits = [c for c in result["impacted"] if sensitive(c)]
    reg_models = sorted({c.split(".", 1)[0] for c in result["impacted"]
                         if reg.models.get(c.split(".", 1)[0], {}).get("regulatory")})
    out.append(f"**{n_changed}** change(s) → **{len(result['impacted'])}** downstream column(s) "
               f"impacted, **{len(pii_hits)}** of them PII, **{len(reg_models)}** regulatory model(s).")
    out.append("")

    if result["new_violations"]:
        out += ["### ❌ Policy violations (new in this PR)", "",
                "| Column | Classification | Max allowed in model |", "|---|---|---|"]
        out += [f"| `{v['column']}` | {v['classification']} | {v['max_allowed']} |" for v in result["new_violations"]]
        out.append("")

    out += ["### Changed columns", "", "| Change | Column | Classification |", "|---|---|---|"]
    for kind, icon in (("added", "➕"), ("modified", "✏️"), ("removed", "➖")):
        for c in ch[kind]:
            label = labels.get(c) or result["labels_base"].get(c, reg.default)
            out.append(f"| {icon} {kind} | `{c}` | {label} |")
    for m in ch["logic_only"]:
        out.append(f"| 🔀 logic only | `{m}` (WHERE/JOIN/GROUP BY changed) | – |")
    out.append("")

    if result["impacted"]:
        out += ["### Downstream columns", "",
                "| Column | Classification | Why | Model flags |", "|---|---|---|---|"]
        for c in sorted(result["impacted"]):
            label = labels.get(c, reg.default)
            mark = " ⚠️" if sensitive(c) else ""
            out.append(f"| `{c}` | {label}{mark} | {result['impacted'][c]} | {model_flags(c.split('.', 1)[0])} |")
        out.append("")

    if result["model_only"]:
        out += ["### Downstream models (model-level only)", "",
                ("These depend on a changed model but use none of the affected columns. "
                 "Usually safe, listed for completeness."), ""]
        out += [f"- `{m}` ({model_flags(m)})" for m in result["model_only"]]
        out.append("")

    if result["reclassified"]:
        out += ["### Classification changes", ""]
        out += [f"- `{c}`: {result['labels_base'][c]} → **{labels[c]}**" for c in result["reclassified"]]
        out.append("")

    mermaid = _mermaid(result, reg)
    if mermaid:
        out += ["<details><summary>Lineage diagram</summary>", "", mermaid, "", "</details>"]
    return "\n".join(out)
