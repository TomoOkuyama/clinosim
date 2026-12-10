"""Issue #4758: in a forced diabetic ketoacidosis stay no potassium chloride
dose is given while the latest potassium before it is at or above the hold
level, and none before the first potassium has resulted."""

from __future__ import annotations

import pytest

from clinosim.modules.drug_safety.hyperkalemia import hyperkalemia_rules
from clinosim.simulator import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("country", ["US", "JP"])
def test_no_given_potassium_chloride_dose_follows_a_high_potassium(country: str) -> None:
    level = hyperkalemia_rules().potassium_supplement_hold.hold_at_or_above_mmol_l
    dataset = run_forced(
        ForcedScenario(
            disease_id="diabetic_ketoacidosis", count=12, severity="severe", patient_overrides={"age": 60, "sex": "M"}
        ),
        SimulatorConfig(random_seed=42, country=country),
    )
    given = held = 0
    for rec in dataset.patients:
        ks = sorted((r.result_datetime, float(r.value)) for r in rec.lab_results if r.lab_name == "K")
        for m in rec.medication_administrations:
            if m.drug_id != "potassium_chloride":
                continue
            prior = [v for t, v in ks if t <= m.scheduled_datetime]
            if m.status == "held":
                held += 1
                continue
            given += 1
            assert prior, f"{m.order_id} given at {m.scheduled_datetime} before any potassium"
            assert prior[-1] < level, f"{m.order_id} given at {m.scheduled_datetime} after K {prior[-1]}"
    assert given > 0
