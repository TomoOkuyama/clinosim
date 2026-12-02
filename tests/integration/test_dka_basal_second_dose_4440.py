"""Issue #4440: the basal insulin of a resolved diabetic ketoacidosis, first
given at the switch (Issue #4402, 00:00 of the switch day), is given again 24
hours later and every 24 hours after, at the time of the first dose. Before the
fix the once-daily schedule skipped the switch day's 08:00 slot and gave the
second dose at 08:00 of the next day, 32 hours after the first."""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.simulator import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_basal_dose_follows_the_previous_by_24_hours(country: str) -> None:
    dataset = run_forced(
        ForcedScenario(
            disease_id="diabetic_ketoacidosis", count=8, severity="moderate", patient_overrides={"age": 34, "sex": "F"}
        ),
        SimulatorConfig(random_seed=42, country=country),
    )
    repeated = 0
    for rec in dataset.patients:
        for enc in rec.encounters:
            basal_ids = {
                o.order_id for o in rec.orders if o.encounter_id == enc.encounter_id and "-DKA-SC-" in o.order_id
            }
            doses = sorted(m.scheduled_datetime for m in rec.medication_administrations if m.order_id in basal_ids)
            if len(doses) < 2:
                continue
            repeated += 1
            gaps = [later - earlier for earlier, later in zip(doses, doses[1:], strict=False)]
            assert set(gaps) == {timedelta(hours=24)}, f"{enc.encounter_id}: basal gaps {gaps}"
    if country == "JP":
        # The seed's JP stays switch on a day of the loop and go on for days.
        assert repeated > 0
