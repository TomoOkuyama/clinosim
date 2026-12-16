#!/usr/bin/env python3
"""Open the issues of the scheduled terminology update watch with the ``gh`` CLI.

Usage (the workflow does exactly this)::

    clinosim terminology update --check --json > results.json
    python scripts/terminology_update_watch.py --results results.json [--dry-run]

It writes the job summary ($GITHUB_STEP_SUMMARY when set, else stdout), makes sure the ``terminology-update``
label exists, lists the existing issues with that label and creates or updates the ones
``clinosim.codes.update_watch.plan`` asks for. ``gh`` needs ``GH_TOKEN`` and, outside a checkout, ``GH_REPO``.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

from clinosim.codes import update_watch as uw
from clinosim.codes.sources import load_sources


def _gh(*args: str) -> str:
    """Run ``gh`` and return its stdout; a failure stops the job."""
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout  # noqa: S603,S607


def _existing() -> list[uw.ExistingIssue]:
    """Every issue (open or closed) that carries the watch label."""
    rows = json.loads(
        _gh(
            "issue",
            "list",
            "--label",
            uw.LABEL,
            "--state",
            "all",
            "--limit",
            "1000",
            "--json",
            "number,title,state,author,body",
        )
    )
    return [
        uw.ExistingIssue(
            r["number"], r["title"], r["state"], (r.get("author") or {}).get("login", ""), r.get("body") or ""
        )
        for r in rows
    ]


def main(argv: list[str] | None = None) -> int:
    """Read the check results, then create or update the watch issues."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", required=True, help="JSON written by `clinosim terminology update --check --json`")
    parser.add_argument("--dry-run", action="store_true", help="Print what would be done; call gh for nothing")
    args = parser.parse_args(argv)

    results = json.loads(Path(args.results).read_text(encoding="utf-8"))["sources"]
    manifest = load_sources().sources
    by_id = {s.id: s for s in manifest}
    repository = os.environ.get("GITHUB_REPOSITORY", uw.DEFAULT_REPOSITORY)
    today = datetime.datetime.now(datetime.UTC).date()

    text = uw.summary(results)
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text)

    wanted = uw.newer_issues(results, by_id, repository) + uw.reminder_issues(manifest, today, repository)
    if args.dry_run:
        for w in wanted:
            print(f"wanted: {w.title}")
        return 0
    if not wanted:
        print("nothing to open")
        return 0
    _gh(
        "label",
        "create",
        uw.LABEL,
        "--description",
        "A bundled upstream file has a newer edition or is due a check",
        "--force",
    )
    create, update = uw.plan(wanted, _existing())
    for w in create:
        print(_gh("issue", "create", "--title", w.title, "--body", w.body, "--label", uw.LABEL).strip())
    for number, w in update:
        _gh("issue", "edit", str(number), "--body", w.body)
        print(f"updated #{number}")
    print(f"created {len(create)}, updated {len(update)}, left alone {len(wanted) - len(create) - len(update)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
