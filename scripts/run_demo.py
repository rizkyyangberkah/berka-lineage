"""Simulate pull requests locally: build base + each scenario, then run impact analysis.

Usage: python scripts/run_demo.py [scenario-name ...]
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "dbt_project"
OUT = ROOT / "demo" / "output"
IGNORE = shutil.ignore_patterns("target", "dbt_packages", "logs", "*.duckdb", "*.duckdb.wal")


RAW_DB = Path(os.environ.get("BERKA_RAW_PATH", ROOT / "data" / "raw.duckdb")).resolve()


def build(project_dir: Path, graph_out: Path) -> None:
    env = {**os.environ, "DUCKDB_PATH": str(project_dir / f"{project_dir.name}.duckdb"), "BERKA_RAW_PATH": str(RAW_DB)}
    for args in (["build"], ["docs", "generate"]):
        subprocess.run(["dbt", *args, "--project-dir", str(project_dir), "--profiles-dir", str(project_dir),
                        "--quiet"], check=True, env=env)
    subprocess.run([sys.executable, "-m", "lineage", "build", "--project-dir", str(project_dir),
                    "--out", str(graph_out)], check=True, cwd=ROOT)


def main(selected: list[str]) -> int:
    if not RAW_DB.exists():
        sys.exit(f"{RAW_DB} not found: run `make data` first")
    scenarios = yaml.safe_load((ROOT / "demo" / "scenarios.yml").read_text())
    if selected:
        scenarios = [s for s in scenarios if s["name"] in selected]
    OUT.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        base_dir = tmp / "base"
        shutil.copytree(PROJECT, base_dir, ignore=IGNORE)
        print("▶ building base lineage")
        build(base_dir, tmp / "base.json")

        for s in scenarios:
            print(f"\n▶ scenario: {s['name']} — {s['description']}")
            head_dir = tmp / s["name"]
            shutil.copytree(PROJECT, head_dir, ignore=IGNORE)
            for e in s["edits"]:
                f = head_dir / e["file"]
                text = f.read_text()
                if e["find"] not in text:
                    raise SystemExit(f"edit target not found in {e['file']}: {e['find']!r}")
                f.write_text(text.replace(e["find"], e["replace"], 1))
            build(head_dir, tmp / f"{s['name']}.json")
            report = OUT / f"{s['name']}.md"
            rc = subprocess.run([sys.executable, "-m", "lineage", "impact",
                                 "--base", str(tmp / "base.json"), "--head", str(tmp / f"{s['name']}.json"),
                                 "--out", str(report), "--fail-on-violation"],
                                cwd=ROOT, capture_output=True, text=True, check=False).returncode
            print(f"  report → {report.relative_to(ROOT)}  |  CI result: {'❌ FAIL' if rc else '✅ PASS'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
