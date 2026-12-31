"""``clinosim check-attributes``: check the declared person attributes and print their effect in a cohort."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from clinosim.modules.clinical_course.person_attributes import load_person_attributes, person_attribute
from clinosim.simulator.attribute_check import check_person_attributes, cohort_indicators, condition_names_of


def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``check-attributes`` command to the parser."""
    # === check-attributes: declarations of person attributes, and their effect in a cohort ===
    parser = sub.add_parser(
        "check-attributes",
        help="Check the person-attribute declarations; with --cohort, print each attribute's indicators by level",
    )
    parser.add_argument("--cohort", type=Path, help="A generated cohort directory that holds cif/ (--format cif)")
    parser.add_argument("--attribute", help="Only this attribute id (default: every declared attribute)")
    parser.add_argument("--min-age", type=int, help="With --cohort: only patients of this age or older")
    parser.add_argument("--max-age", type=int, help="With --cohort: only patients of this age or younger")
    parser.set_defaults(handler=run)


def _value(value: Any) -> str:
    return "n/a" if value is None else str(value)


def run(args: Any, parser: argparse.ArgumentParser) -> None:
    """Print one line per declared attribute and every fault of the declarations (exit 1 when there is
    one); with ``--cohort``, also the declared indicators of each attribute per level."""
    try:
        attributes = load_person_attributes()
        chosen = [person_attribute(args.attribute)] if args.attribute else list(attributes.values())
    except (KeyError, ValueError) as error:
        print(f"FAIL {error.args[0]}")
        sys.exit(1)
    print(f"{len(attributes)} person attributes declared")
    for attribute in chosen:
        points = ", ".join(f"{entry.decision_point} ({entry.through})" for entry in attribute.acts_on)
        names = ", ".join(sorted(condition_names_of(attribute))) or "none"
        print(f"  {attribute.id}: acts at {points}; condition names: {names}")
    faults = check_person_attributes()
    for fault in faults:
        print(f"FAIL {fault}")
    if faults:
        sys.exit(1)
    print("PASS every acts_on line is backed by a file, every export and drawing function exists")
    if args.cohort is None:
        return
    for attribute in chosen:
        print(f"\n{attribute.id} in {args.cohort}")
        for indicator in attribute.effect_indicators:
            label = f"{indicator.measure}[{indicator.icd_code}]" if indicator.icd_code else indicator.measure
            print(f"  {label}: {indicator.description} Expected: {indicator.expected}")
        for row in cohort_indicators(args.cohort, attribute, args.min_age, args.max_age):
            numbers = "  ".join(f"{key}={_value(value)}" for key, value in row.items() if key != "level")
            print(f"  {row['level'] or '(not set)'}: {numbers}")
