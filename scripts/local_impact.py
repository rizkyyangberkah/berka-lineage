"""Compare your working tree (including uncommitted changes) against a git ref, locally.

Same analysis as the PR workflow, without pushing anything:
    python scripts/local_impact.py --base main
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from run_demo import IGNORE, RAW_DB, ROOT, build  # same build steps as the demo


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="main", help="git ref to compare against (default: main)")
    a = p.parse_args()

    if not RAW_DB.exists():
        sys.exit(f"{RAW_DB} not found: run `make data` first")
    try:
        sha = git("rev-parse", "--verify", f"{a.base}^{{commit}}")
    except subprocess.CalledProcessError:
        sys.exit(f"git ref '{a.base}' not found (is this a git repo with at least one commit?)")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        base_tree = tmp / "base_tree"
        git("worktree", "add", "--detach", str(base_tree), sha)
        try:
            print(f"▶ base: {a.base} ({sha[:8]})")
            shutil.copytree(base_tree / "dbt_project", tmp / "base", ignore=IGNORE)
            build(tmp / "base", tmp / "base.json")
        finally:
            git("worktree", "remove", "--force", str(base_tree))

        print("▶ head: working tree (incl. uncommitted changes)")
        shutil.copytree(ROOT / "dbt_project", tmp / "head", ignore=IGNORE)
        build(tmp / "head", tmp / "head.json")

        rc = subprocess.run([sys.executable, "-m", "lineage", "impact",
                             "--base", str(tmp / "base.json"), "--head", str(tmp / "head.json"),
                             "--out", str(ROOT / "impact.md"), "--fail-on-violation"],
                            cwd=ROOT, check=False).returncode
    print(f"\nreport → impact.md  |  CI would: {'❌ FAIL' if rc else '✅ PASS'}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
