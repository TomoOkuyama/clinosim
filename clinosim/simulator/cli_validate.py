"""``clinosim validate``: simulate a cohort and run the data-quality checks."""

from __future__ import annotations

import argparse
from typing import Any

from clinosim.codes.fetched import enforce_fetched_content
from clinosim.simulator.cli_common import _run_quality_checks, seed_arg
from clinosim.simulator.engine import run_beta
from clinosim.types.config import SimulatorConfig


def register(sub: argparse._SubParsersAction) -> None:
    """Add the `validate` command (data quality checks on a freshly generated population) and its options to the
    command-line parser."""
    # === validate: run quality checks on generated data ===
    val = sub.add_parser("validate", help="Run data quality checks on generated data")
    val.add_argument("-p", "--population", type=int, default=5_000, help="Population size")
    val.add_argument("-s", "--seed", type=seed_arg, default=42, help="Random seed, an integer in [0, 4294967295]")
    val.add_argument("--country", default="US", help="Country code")
    val.set_defaults(handler=run)


def run(args: Any, parser: argparse.ArgumentParser) -> None:
    """Generate a population with the given size, seed and country, then run the quality checks and the rule-based
    consistency checks on it."""
    enforce_fetched_content(args.country)
    config = SimulatorConfig(
        catchment_population=args.population,
        random_seed=args.seed,
        country=args.country,
    )
    print(f"clinosim validate: pop={args.population}, country={args.country}")
    dataset = run_beta(config)
    _run_quality_checks(dataset)
    # Issue #2208: the rule-based consistency checks of the validator
    # module (inpatient Hb at discharge, deceased status, lab / vital
    # ranges, medication holds, LOS, sex-specific conditions).
    from clinosim.modules.validator import consistency

    report = consistency.run_consistency_checks(dataset, country=args.country)
    print(f"  {report.summary()}")
    return
