"""Issue #4448: a forced stay that ends in death has no hospital-acquired infection
culture and no imaging report reported after the death.

Severe sepsis in a man of 90 with CKD stage 5, sudden deterioration, with a
central-line infection forced two days after the line is placed. With seed 43
(US) and seed 45 (JP) a stay dies less than two days after the infection's onset
(the culture is reported two days after it). The US stays use seed 43 since the
perfusion readers of Issue #4539 changed the random course: with seed 42 no US stay
died within the two days any more, so the culture drop was not reached. The JP
stays use seed 45 since the toward-zero volume recovery of Issue #4545 changed the
course: with seed 42 the two JP deaths no longer fall within the two days.

The imaging side: before Issue #4385 the 23rd US stay died at the time of the
death day's archetype CT and ultrasound (ordered at the admission time plus N
days and 10 hours, read 30-90 minutes later), which exercised the imaging drop
here. The day loop now orders an archetype study of loop day N >= 1 between
10:00 and noon of its calendar date (``loop_day_order_time``) and a death is
recorded at 00:mm after the last hospital day, so no study of the day loop is
read after the death in this scenario (80 seed-42 US stays, 28 deaths, checked).
The stays' studies are still required to exist and to be read before the death;
the drop of a study read after the death runs through ``imaging_enricher`` in
``tests/unit/modules/clinical_course/test_reports_after_death_4448.py``.
"""

from __future__ import annotations

import pytest

from clinosim import fired_counters
from clinosim.simulator import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.integration


# Issue #4546 (labs and vital signs at their own time) moved the random course again: with US seed 43
# and JP seed 45 no stay dies within the two days, so the culture drop is not reached; US 44 and JP 51 do.
@pytest.mark.parametrize(("country", "count", "seed"), [("US", 23, 44), ("JP", 4, 51)])
def test_a_forced_death_has_no_report_after_it(country: str, count: int, seed: int) -> None:
    scenario = ForcedScenario(
        disease_id="sepsis",
        count=count,
        severity="severe",
        archetype="sudden_deterioration",
        patient_overrides={"age": 90, "sex": "M", "chronic_conditions": ["N18.5"]},
        force_hai_event={"hai_type": "clabsi", "onset_offset_days": 2, "organism_snomed": "3092008"},
    )
    fired_counters.reset()
    dataset = run_forced(scenario, SimulatorConfig(random_seed=seed, country=country))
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
    # The imaging check above is not vacuous: the dead stays have read studies.
    assert any((rec.extensions or {}).get("imaging") for rec in dead)
    fired = fired_counters.snapshot()
    assert fired.get("hai.culture.after_death.dropped", 0) >= 1
