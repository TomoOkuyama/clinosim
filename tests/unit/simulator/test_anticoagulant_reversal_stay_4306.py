"""Issue #4306: a hemorrhagic stroke stay on a home anticoagulant orders the
protocol's reversal on the admission day, charts it, and the warfarin INR of
the next day is the post-reversal value.

Before the change no code read ``drugs.anticoagulant_reversal``: the held home
warfarin's INR fell only by its washout (2.6, 2.2, 1.8, ... over five days).
"""

from __future__ import annotations

import pytest

from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.unit

_REVERSAL = {"vitamin_k", "prothrombin_complex_concentrate", "andexanet_alfa", "idarucizumab"}
_EXPECTED = {
    "warfarin": {"vitamin_k", "prothrombin_complex_concentrate"},
    "apixaban": {"andexanet_alfa"},
    "rivaroxaban": {"andexanet_alfa"},
}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_held_home_anticoagulant_is_reversed_on_the_admission_day(country: str) -> None:
    ds = run_forced(
        ForcedScenario(
            disease_id="hemorrhagic_stroke",
            count=2,
            severity="moderate",
            patient_overrides={"age": 72, "sex": "M", "chronic_conditions": ["I48.91", "I25.10"]},
        ),
        SimulatorConfig(random_seed=42, country=country),
    )
    checked = 0
    for rec in ds.patients:
        admitted = rec.encounters[0].admission_datetime
        home = {m.drug_id for m in rec.patient.current_medications} & set(_EXPECTED)
        orders = [o for o in rec.orders if o.drug_id in _REVERSAL]
        assert {o.drug_id for o in orders} == set().union(*(_EXPECTED[d] for d in home)), rec.patient.patient_id
        for o in orders:
            assert o.single_dose and (o.ordered_datetime.date() - admitted.date()).days <= 0
        given = {m.order_id for m in rec.medication_administrations if m.status == "given"}
        assert {o.order_id for o in orders} <= given
        if "warfarin" in home:
            inr = sorted(
                ((r.result_datetime.date() - admitted.date()).days, r.value)
                for r in rec.lab_results
                if r.lab_name == "PT_INR"
            )
            assert [v for d, v in inr if d == 1] and all(v <= 1.3 for d, v in inr if d >= 1), inr
        checked += bool(home)
    assert checked
