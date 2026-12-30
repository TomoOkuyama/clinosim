"""Issue #4402: every forced diabetic-ketoacidosis stay that switches to
subcutaneous insulin gets its first basal dose before the insulin infusion
ends, the overlap of the consensus report (``overlap_hours``), including a stay
discharged on the day of the switch. Before the fix the first dose waited for
the 08:00 daily slot, six hours after the infusion stopped, and a stay
discharged that day left with no dose at all."""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.modules.metabolic.ketoacidosis_resolution import load_ketoacidosis_resolution_rules
from clinosim.simulator import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("country", ["US", "JP"])
def test_first_basal_dose_precedes_the_infusion_stop(country: str) -> None:
    dataset = run_forced(
        ForcedScenario(
            disease_id="diabetic_ketoacidosis", count=24, severity="moderate", patient_overrides={"age": 34, "sex": "F"}
        ),
        SimulatorConfig(random_seed=42, country=country),
    )
    overlap = timedelta(hours=load_ketoacidosis_resolution_rules().overlap_hours)
    switched = 0
    for rec in dataset.patients:
        for enc in rec.encounters:
            orders = [o for o in rec.orders if o.encounter_id == enc.encounter_id]
            basal_ids = {o.order_id for o in orders if "-DKA-SC-" in o.order_id}
            if not basal_ids:
                continue
            switched += 1
            # the infusion the switch ends; a hyperkalaemia insulin dose given later is another order of the same drug
            (stop,) = [
                o.end_datetime
                for o in orders
                if o.drug_id == "insulin_regular_human" and o.stop_reason == "subcutaneous_insulin_transition"
            ]
            doses = sorted(
                m.scheduled_datetime
                for m in rec.medication_administrations
                if m.order_id in basal_ids and m.status in {"given", "refused"}
            )
            assert doses, f"{enc.encounter_id}: no basal insulin dose charted"
            assert doses[0] == stop - overlap, f"{enc.encounter_id}: first basal {doses[0]} vs stop {stop}"
            assert enc.discharge_datetime is None or doses[0] < enc.discharge_datetime
    assert switched > 0
    # Issue #4913: the switch is dated at the resolving lab, a day earlier than the next day-start check, so
    # a stay discharged on the day of its switch is rare; the discharge-day path is covered by
    # ``test_ketoacidosis_basal_first_dose_4402`` (unit), which forces the transition on the discharge day.
