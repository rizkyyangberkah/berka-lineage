"""Propagate classifications through the column graph and check policies."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import networkx as nx
import yaml


@dataclass
class Registry:
    levels: list[str]
    default: str
    propagation: dict[str, str]
    columns: dict[str, dict[str, str]]
    models: dict[str, dict]

    @classmethod
    def load(cls, path: str) -> Registry:
        raw = yaml.safe_load(Path(path).read_text())
        return cls(raw["levels"], raw["default"], raw.get("propagation", {}),
                   raw.get("columns", {}), raw.get("models", {}))

    def rank(self, level: str) -> int:
        return self.levels.index(level)


def column_graph(graph: dict) -> nx.DiGraph:
    g = nx.DiGraph()
    for model, m in graph["models"].items():
        for col, c in m["columns"].items():
            node = f"{model}.{col}"
            g.add_node(node, model=model, column=col, transform=c["transform"])
            for up in c["upstream"]:
                g.add_edge(up, node)
    return g


def model_graph(graph: dict) -> nx.DiGraph:
    g = nx.DiGraph()
    for model, m in graph["models"].items():
        g.add_node(model)
        for dep in m["depends_on"]:
            g.add_edge(dep, model)
    return g


def classify(graph: dict, reg: Registry) -> dict[str, str]:
    g = column_graph(graph)
    labels: dict[str, str] = {}
    for node in nx.topological_sort(g):
        model, col = node.split(".", 1)
        explicit = reg.columns.get(model, {}).get(col)
        if explicit:
            labels[node] = explicit
            continue
        ups = [labels.get(u, reg.default) for u in g.predecessors(node)]
        inherited = max(ups, key=reg.rank) if ups else reg.default
        transform = g.nodes[node].get("transform", "")
        # Aggregates only lower a label when the model's grain is above the individual
        # (e.g. per region). A per-customer average is still personal data.
        if transform == "aggregated" and reg.models.get(model, {}).get("grain") != "aggregated":
            transform = "derived"
        cap = reg.propagation.get(transform)
        if cap and reg.rank(inherited) > reg.rank(cap):
            inherited = cap
        labels[node] = inherited
    return labels


def violations(graph: dict, labels: dict[str, str], reg: Registry) -> list[dict]:
    out = []
    for node, label in labels.items():
        model = node.split(".", 1)[0]
        max_level = reg.models.get(model, {}).get("max_classification")
        if max_level and reg.rank(label) > reg.rank(max_level):
            out.append({"column": node, "classification": label, "max_allowed": max_level})
    return sorted(out, key=lambda v: v["column"])
