"""Antiplatelet aspirin beside celecoxib is not an NSAID stack (Issue #4764):
the home medication derivation gives both, so it no longer refuses an aspirin
that the discharge prescription then lists."""

from __future__ import annotations

import pytest

from clinosim.modules import drug_safety

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(("first", "second"), [("Aspirin", "Celecoxib"), ("Celecoxib", "Aspirin")])
def test_aspirin_and_celecoxib_are_allowed(first: str, second: str) -> None:
    assert drug_safety.check_candidate_against_active(second, [first]) == []


@pytest.mark.parametrize("nsaid", ["Ibuprofen", "Loxoprofen", "Naproxen", "Ketorolac"])
def test_aspirin_and_another_nsaid_are_still_refused(nsaid: str) -> None:
    [verdict] = drug_safety.check_candidate_against_active(nsaid, ["Aspirin"])
    assert verdict.rule_id == "nsaid-stacking"


def test_celecoxib_and_another_nsaid_are_still_refused() -> None:
    [verdict] = drug_safety.check_candidate_against_active("Ibuprofen", ["Celecoxib"])
    assert verdict.rule_id == "nsaid-stacking"
