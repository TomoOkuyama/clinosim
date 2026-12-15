"""The `clinosim catalog-codes` command: it writes the catalog of every code a release can emit for a country, and can
compare it with the previous release's catalog.

Background: see Issue #3763 for the discussion behind this module."""

from __future__ import annotations

import argparse
import json
from typing import Any

from clinosim.codes.fetched import enforce_fetched_content
from clinosim.country_profile import supported_countries


def register(sub: argparse._SubParsersAction) -> None:
    """Add the `catalog-codes` command and its options to the command-line parser."""
    cc = sub.add_parser(
        "catalog-codes",
        help=(
            "Write the catalog of every code this version can emit for a country "
            "(same format as a dataset's catalog/codes-used.ndjson)"
        ),
    )
    cc.add_argument(
        "--country", required=True, choices=list(supported_countries()), help="Country whose codes are listed"
    )
    cc.add_argument("-o", "--output", required=True, help="Output NDJSON file")
    cc.add_argument("--previous", default=None, help="The same country's catalog of the previous release, to compare")
    cc.add_argument("--diff-label", default="the previous release", help="Name of the previous release in the diff")
    cc.add_argument("--diff-output", default=None, help="Write the comparison with --previous here, as Markdown")
    cc.set_defaults(handler=run)


def run(args: Any, parser: argparse.ArgumentParser) -> None:
    """Write the catalog of every code the release can emit for the chosen country; with `--previous`, also compare
    it with
    the previous release's catalog."""
    from clinosim.modules.output.fhir_r4.release_catalog import build_release_catalog, diff_catalogs, format_diff

    enforce_fetched_content(args.country)
    if args.diff_output and not args.previous:
        parser.error("--diff-output needs --previous")
    catalog = build_release_catalog(args.country)
    n = catalog.write(args.output)
    print(f"clinosim catalog-codes: {n} codes for {args.country} -> {args.output}")
    if args.previous:
        with open(args.previous, encoding="utf-8") as f:
            old = [json.loads(line) for line in f if line.strip()]
        diff = diff_catalogs(old, catalog.lines())
        text = format_diff(args.country, args.diff_label, diff)
        if args.diff_output:
            with open(args.diff_output, "w", encoding="utf-8") as f:
                f.write(text)
        else:
            print(text)
