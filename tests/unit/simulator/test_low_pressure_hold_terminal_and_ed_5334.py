"""Doses of the final hours and of an emergency department visit are judged on the vital signs (Issue #5334).

Left over from Issue #5323: the terminal course rewrites the last hours of the
vital signs after the day's doses were judged, and an emergency department visit
that is not admitted never judged its doses. A nicardipine dose was charted as
given at 65 mmHg before a death and sublingual nitroglycerin at 82 mmHg in the
emergency department.
"""

from __future__ import annotations

import inspect
from datetime import datetime

import pytest

from clinosim import determinism
from clinosim.locale.loader import load_demographics
from clinosim.modules.drug_safety.vital_holds import apply_vital_holds
from clinosim.modules.patient.activator import activate_patient
from clinosim.modules.population.engine import PersonRecord
from clinosim.modules.staff.engine import generate_roster
from clinosim.simulator import daily_loop, emergency
from clinosim.types.encounter import MedicationAdministration, VitalSignRecord
from clinosim.types.patient import BaselineVitals

pytestmark = pytest.mark.unit

_VISIT = datetime(2026, 3, 2, 10, 0)


def _dose(at: datetime) -> MedicationAdministration:
    return MedicationAdministration(
        order_id="ORD-1", drug_name="Nicardipine", drug_id="nicardipine", scheduled_datetime=at, status="given"
    )


def test_a_dose_is_held_once_the_reading_before_it_is_rewritten_low() -> None:
    baseline = BaselineVitals(systolic_bp=130, diastolic_bp=80, heart_rate=70)
    reading = VitalSignRecord(
        recorded_datetime=datetime(2026, 3, 2, 19, 53), systolic_bp=118, diastolic_bp=70, heart_rate=80
    )
    dose = _dose(datetime(2026, 3, 2, 20, 0))
    apply_vital_holds([dose], [reading], baseline)
    assert dose.status == "given"
    reading.systolic_bp, reading.diastolic_bp = 65, 57  # the terminal course rewrites the final hours
    apply_vital_holds([dose], [reading], baseline)
    assert dose.status == "held" and dose.hold_reason


def test_the_daily_loop_judges_the_doses_again_after_the_terminal_course() -> None:
    source = inspect.getsource(daily_loop)
    death = source.index("run.death_occurred = True")
    terminal = source.index("_record_terminal_course(stay, run, day)", death)
    judged = source.index("apply_vital_holds(", terminal)
    dropped = source.index("_drop_doses_after_death(stay, run, day)", terminal)
    assert terminal < judged < dropped


def _chest_pain_visits(systolic: int) -> list[str]:
    """The status of the nitroglycerin dose of each seed's visit that gives one."""
    roster = generate_roster("medium", "US", determinism.default_rng(7))
    statuses = []
    for seed in range(40):
        person = PersonRecord(
            person_id=f"T-5334-{seed}", household_id="H", age=30, sex="F", date_of_birth=datetime(1996, 1, 1).date()
        )
        patient = activate_patient(person, determinism.default_rng(3), load_demographics("US"))
        patient.baseline_vitals.systolic_bp, patient.baseline_vitals.diastolic_bp = systolic, 55
        record = emergency._simulate_ed_visit(
            patient,
            {"name": "chest_pain_noncardiac"},
            _VISIT,
            roster,
            determinism.default_rng(seed),
            country="US",
            force_severity="moderate",
        )
        before = {
            m.order_id: [v.systolic_bp for v in record.vital_signs if v.recorded_datetime <= m.scheduled_datetime]
            for m in record.medication_administrations
        }
        statuses += [
            (m.status, before[m.order_id][-1])
            for m in record.medication_administrations
            if m.drug_id == "nitroglycerin" and before[m.order_id]
        ]
    return statuses


def test_nitroglycerin_in_the_emergency_department_is_held_at_a_low_pressure() -> None:
    doses = _chest_pain_visits(systolic=80)
    low = [status for status, sbp in doses if sbp is not None and sbp < 90]
    assert low, "no visit of the seeds gave nitroglycerin at a low pressure"
    assert set(low) == {"held"}


def test_nitroglycerin_in_the_emergency_department_is_given_at_a_usual_pressure() -> None:
    doses = _chest_pain_visits(systolic=125)
    usual = [status for status, sbp in doses if sbp is not None and sbp >= 100]
    assert usual and set(usual) == {"given"}
