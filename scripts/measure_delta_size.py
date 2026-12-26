"""Measure how large the delta of a resume is against the full output (one-off, kept for reruns).

For each country: a first run over 2024 with ``--save-state``, then two independent resumes of a copy of the saved
state, one to 2025-01-31 (a month) and one to 2025-12-31 (a year). Prints, for each resume, the resources and records
that are new, changed and deleted (and of them the Immunization resources), the CIF keys that differ in the changed
records, and the bytes of ``fhir_r4/``, ``cif/`` and ``csv/`` of the delta against the full
output (one run over the whole period, which the equivalence tests show the first output with the delta applied
equals). Everything is written under a timestamped directory inside ``--scratch`` and that directory is deleted at
the end, also on failure.

Usage: PYTHONPATH=. python scripts/measure_delta_size.py --scratch DIR [--countries US JP] [--population 1000]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from clinosim.simulator import cli

FIRST_START, FIRST_END = "2024-01-01", "2024-12-31"
RESUMES = (("one month", "2025-01-31"), ("one year", "2025-12-31"))


def _run_cli(*args: str) -> None:
    sys.argv = ["clinosim", "simulate", *args]
    cli.main()


def _size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file()) if path.is_dir() else 0


def _mb(n: int) -> str:
    return f"{n / 1e6:.1f} MB"


def _record_keys(root: Path) -> set[str]:
    return {p.stem for p in (root / "cif" / "structural" / "patients").glob("*.json")}


def _immunization_counts(first: Path, delta: Path) -> str:
    """How many Immunization resources of the delta are new, replace one of the first output, or delete one."""

    def ids(path: Path) -> list[dict]:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []

    before = {r["id"] for r in ids(first / "fhir_r4" / "Immunization.ndjson")}
    sent = [r["id"] for r in ids(delta / "fhir_r4" / "Immunization.ndjson")]
    gone = [r for r in ids(delta / "fhir_r4" / "_deleted.ndjson") if r["resourceType"] == "Immunization"]
    new = sum(i not in before for i in sent)
    return f"Immunization resources: {new} new, {len(sent) - new} replaced, {len(gone)} deleted"


def _changed_fields(first: Path, delta: Path) -> str:
    """The top-level CIF keys that differ in the records the delta rewrites, with the number of records each."""
    tally: Counter[str] = Counter()
    for path in (delta / "cif" / "structural" / "patients").glob("*.json"):
        old_path = first / "cif" / "structural" / "patients" / path.name
        if old_path.is_file():
            old = json.loads(old_path.read_text(encoding="utf-8"))
            new = json.loads(path.read_text(encoding="utf-8"))
            tally.update(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    return "changed record keys: " + (", ".join(f"{k} {n}" for k, n in tally.most_common()) or "-")


def measure(country: str, population: int, work: Path) -> list[str]:
    """Run one country and return the lines to print."""
    home = work / f"{country}-H"
    _run_cli(
        "--country", country, "-p", str(population), "-s", "42", "--start", FIRST_START, "--end", FIRST_END,
        "--format", "fhir-r4", "csv", "--save-state", str(home),
    )  # fmt: skip
    first = home / "deltas" / FIRST_END
    lines = [f"{country} -p {population}: first run {FIRST_START}..{FIRST_END}, output {_mb(_size(first))}"]
    first_keys = _record_keys(first)
    for label, end in RESUMES:
        copy = work / f"{country}-{end}"
        shutil.copytree(home, copy)
        _run_cli("--resume", str(copy), "--end", end)
        delta = copy / "deltas" / end
        inc = json.loads((delta / "fhir_r4" / "manifest.json").read_text(encoding="utf-8"))["incremental"]
        sent = _record_keys(delta)
        deleted_file = delta / "cif" / "structural" / "_deleted_records.txt"
        deleted = len(deleted_file.read_text(encoding="utf-8").split()) if deleted_file.is_file() else 0
        lines.append(f"    {_immunization_counts(first, delta)}")
        lines.append(f"    {_changed_fields(first, delta)}")
        full = work / f"{country}-{end}-full"
        _run_cli(
            "--country", country, "-p", str(population), "-s", "42", "--start", FIRST_START, "--end", end,
            "--format", "fhir-r4", "csv", "-o", str(full),
        )  # fmt: skip
        lines.append(
            f"  {label} (to {end}): resources {inc['new']} new, {inc['changed']} changed, {inc['deleted']} deleted; "
            f"records {len(sent - first_keys)} new, {len(sent & first_keys)} changed, {deleted} deleted"
        )
        for sub in ("fhir_r4", "cif", "csv"):
            d, f = _size(delta / sub), _size(full / sub)
            lines.append(f"    {sub}: delta {_mb(d)} of full {_mb(f)} ({100 * d / f:.1f}%)" if f else f"    {sub}: -")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scratch", required=True, type=Path, help="directory to create the timestamped work dir in")
    parser.add_argument("--countries", nargs="+", default=["US", "JP"])
    parser.add_argument("--population", type=int, default=1000)
    args = parser.parse_args()
    work = args.scratch / f"measure_delta_{datetime.now():%Y%m%d_%H%M%S}"
    work.mkdir(parents=True)
    try:
        for country in args.countries:
            for line in measure(country, args.population, work):
                print(line, flush=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        print(f"removed {work}")


if __name__ == "__main__":
    main()
