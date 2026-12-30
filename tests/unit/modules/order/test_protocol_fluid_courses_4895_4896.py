"""Every protocol crystalloid is a bounded course, not an order that runs to discharge (Issues #4895, #4896).

A first-line fluid entry that stated no ``regimen`` was never stopped by the maintenance-fluid
rule (and, being the same ingredient, replaced the admission line that did), so the DKA saline
ran at one fixed rate and the ileus lactated Ringer's at 250 mL/h until discharge.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml

import clinosim
from clinosim.modules.order.crystalloid_course import load_crystalloid_course_rules
from clinosim.modules.order.engine import place_admission_orders

pytestmark = pytest.mark.unit

_DIR = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"
_FLUIDS = {"normal_saline", "lactated_ringer_solution", "dextrose_5_sodium_chloride_045"}
_START = datetime(2025, 3, 1, 9)


def _fluids(disease: str, country: str) -> list:
    protocol = yaml.safe_load((_DIR / f"{disease}.yaml").read_text(encoding="utf-8"))
    placed = place_admission_orders(
        protocol, "P1", "E1", _START, country, np.random.default_rng(0), patient_weight_kg=70.0
    )
    return [o for o in placed if o.drug_id in _FLUIDS and o.dose_unit == "mL/h"]


@pytest.mark.parametrize("country", ["japan", "us"])
def test_dka_saline_is_two_steps_the_first_ending_at_four_hours(country: str) -> None:
    fluids = sorted(
        _fluids("diabetic_ketoacidosis", country), key=lambda o: o.administration_start or o.ordered_datetime
    )
    assert [o.dose_quantity for o in fluids] == [500.0, 250.0]
    first, second = fluids
    assert first.administration_end == first.ordered_datetime + timedelta(hours=4)
    assert second.administration_start == first.administration_end
    assert second.administration_end == second.administration_start + timedelta(hours=16)  # Issue #4905


@pytest.mark.parametrize("country", ["japan", "us"])
def test_ileus_fluid_is_a_capped_maintenance_order(country: str) -> None:
    (order,) = _fluids("ileus", country)
    assert order.fluid_regimen == "maintenance"
    assert order.dose_quantity <= load_crystalloid_course_rules().maintenance_rate_cap_ml_per_hour


@pytest.mark.parametrize("country", ["japan", "us"])
def test_pancreatitis_resuscitation_ends_within_a_day(country: str) -> None:
    (order,) = _fluids("acute_pancreatitis", country)
    assert order.fluid_regimen == "resuscitation"
    assert order.administration_end is not None
    assert order.administration_end - (order.administration_start or order.ordered_datetime) <= timedelta(hours=24)


def test_no_continuous_protocol_fluid_runs_without_an_end_or_a_stop_rule() -> None:
    stop_rule = {"maintenance", "other"}
    for path in sorted(_DIR.glob("*.yaml")):
        for country in ("japan", "us"):
            for order in _fluids(path.stem, country):
                bounded = order.administration_end is not None or order.fluid_regimen in stop_rule
                if order.fluid_regimen == "challenge":
                    continue
                assert bounded, (path.stem, country, order.display_name, order.fluid_regimen)


@pytest.mark.parametrize("country", ["japan", "us"])
def test_the_dka_saline_steps_do_not_overlap(country: str) -> None:
    """Issue #4905: each later step starts exactly when the one before ends and supersedes it, so no two
    steps of the regimen are running at once (the invariant ``medication.ingredient_running_twice``)."""
    steps = sorted(
        _fluids("diabetic_ketoacidosis", country), key=lambda o: o.administration_start or o.ordered_datetime
    )
    assert len(steps) >= 2
    for earlier, later in zip(steps, steps[1:], strict=False):
        assert later.prior_order_id == earlier.order_id
        assert (
            later.ordered_datetime == later.administration_start == earlier.administration_end == earlier.end_datetime
        )
