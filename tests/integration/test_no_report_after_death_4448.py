"""Issue #4448: a forced stay that ends in death has no hospital-acquired infection
culture and no imaging report reported after the death.

Severe sepsis in a man of 90 with CKD stage 5, sudden deterioration, with a
central-line infection forced two days after the line is placed. With seed 42
two US stays and one JP stay die less than two days after the infection's onset
(the culture is reported two days after it), and the 23rd US stay dies at the
time of the death day's archetype CT and ultrasound (read 30-90 minutes later).
"""

from __future__ import annotations

import pytest

from clinosim import fired_counters
from clinosim.simulator import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig
from clinosim.types.encounter import OrderStatus

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(("country", "count", "imaging_cut"), [("US", 23, True), ("JP", 4, False)])
def test_a_forced_death_has_no_report_after_it(country: str, count: int, imaging_cut: bool) -> None:
    scenario = ForcedScenario(
        disease_id="sepsis",
        count=count,
        severity="severe",
        archetype="sudden_deterioration",
        patient_overrides={"age": 90, "sex": "M", "chronic_conditions": ["N18.5"]},
        force_hai_event={"hai_type": "clabsi", "onset_offset_days": 2, "organism_snomed": "3092008"},
    )
    fired_counters.reset()
    dataset = run_forced(scenario, SimulatorConfig(random_seed=42, country=country))
    dead = [r for r in dataset.patients if r.patient.death_datetime is not None]
    assert dead, "the scenario no longer produces a death; pick stays that do"
    for rec in dead:
        death = rec.patient.death_datetime
        late_cultures = [m for m in rec.microbiology if m.hai_event_id and m.reported_datetime > death]
        assert late_cultures == [], rec.patient.patient_id
        late_reports = [
            s.order_id
            for s in (rec.extensions or {}).get("imaging", [])
            if s.report is not None and s.report.issued_datetime is not None and s.report.issued_datetime > death
        ]
        assert late_reports == [], rec.patient.patient_id
    fired = fired_counters.snapshot()
    assert fired.get("hai.culture.after_death.dropped", 0) >= 1
    if imaging_cut:
        assert fired.get("imaging.report.after_death.dropped", 0) >= 1
        cancelled = {
            o.order_id for r in dead for o in r.orders if o.status == OrderStatus.CANCELLED and "-MOD-D" in o.order_id
        }
        assert any("-IMG-" in oid for oid in cancelled)
