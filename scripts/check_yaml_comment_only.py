#!/usr/bin/env python3
"""Verify that a YAML edit changed only comments: the parsed data is identical.

Compares each changed YAML file's data at a git ref with the working tree. Use it
after adding headers and key comments, so a documentation edit cannot change a
value.

Usage::

    python scripts/check_yaml_comment_only.py                    # changed files vs origin/master
    python scripts/check_yaml_comment_only.py --base HEAD~1      # changed files vs another ref
    python scripts/check_yaml_comment_only.py PATH...            # the given files vs --base
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def data_equal(before: str, after: str) -> bool:
    """True when the two YAML texts parse to the same data (comments are ignored)."""
    return bool(yaml.safe_load(before) == yaml.safe_load(after))


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def changed_yaml(base: str) -> list[str]:
    out = _git("diff", "--name-only", "--diff-filter=M", base, "--", "clinosim/**/*.yaml", "datasets/*/spec.yaml")
    return [ln for ln in out.splitlines() if ln]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--base", default="origin/master")
    ns = ap.parse_args(argv)
    names = [str(Path(p).resolve().relative_to(ROOT)) for p in ns.paths] if ns.paths else changed_yaml(ns.base)
    bad = [n for n in names if not data_equal(_git("show", f"{ns.base}:{n}"), (ROOT / n).read_text(encoding="utf-8"))]
    print(f"comment-only check: {len(names) - len(bad)} unchanged data, {len(bad)} changed data of {len(names)} files")
    for n in bad:
        print(f"  DATA CHANGED: {n}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
