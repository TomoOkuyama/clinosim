"""Issue #4466: a ventilated patient with an asthma exacerbation keeps a
systemic corticosteroid. The oral step-down of the IV methylprednisolone
course (Issue #4113) is held while the patient is nil by mouth (Issue #3552);
before the fix no systemic corticosteroid was charted for 60 to 108 hours
(respiratory failure on day 1: switch during the ventilation) or about 72
hours (respiratory failure on day 4: ventilation after the switch). Now the IV
course continues, or is given again, until the oral drug can be swallowed."""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim import fired_counters
from clinosim.simulator import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.integration

_STEROIDS = {"methylprednisolone", "prednisone", "prednisolone"}


@pytest.mark.parametrize("failure_day", [1, 4])
@pytest.mark.parametrize("country", ["US", "JP"])
def test_no_pause_longer_than_a_day_in_the_systemic_steroid(country: str, failure_day: int) -> None:
    dataset = run_forced(
        ForcedScenario(
            disease_id="asthma_exacerbation",
            count=3,
            severity="severe",
            patient_overrides={"age": 45, "sex": "F"},
            force_complications=[{"name": "respiratory_failure", "day": failure_day}],
        ),
        SimulatorConfig(random_seed=42, country=country),
    )
    fired = fired_counters.snapshot()
    # the scenario reaches the ventilation (and, with the fix, its step-down rule)
    assert fired.get("oxygen.ventilation.started", 0) > 0
    for rec in dataset.patients:
        mars = [m for m in rec.medication_administrations if m.drug_id in _STEROIDS]
        # every dose the record gave or the patient refused; a dose held for
        # nil by mouth is an omission the record must not make
        due = sorted(m.scheduled_datetime for m in mars if m.status in ("given", "refused"))
        gaps = [later - earlier for earlier, later in zip(due, due[1:], strict=False)]
        assert max(gaps) <= timedelta(hours=24), f"{rec.patient.patient_id}: longest pause {max(gaps)}"
