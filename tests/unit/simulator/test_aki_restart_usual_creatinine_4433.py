"""A drug held for acute kidney injury restarts against the patient's usual
creatinine, not the stay's lowest one (Issue #4433).

KDIGO 2012 defines AKI against a baseline creatinine and notes that "the lowest
SCr obtained during a hospitalization is usually equal to or greater than the
baseline" (chapter 2.4). The patient's usual creatinine
(``physiology.engine.baseline_creatinine``, the value an outpatient chemistry
of the patient is drawn around) is that baseline where it is known; the stay's
lowest creatinine is the fallback for a patient without a physiological
profile. The hold records which one it carries
(``HeldMedication.baseline_creatinine_source``).
"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim.modules.disease.discharge_holds import is_resumption_due
from clinosim.modules.physiology.engine import baseline_creatinine
from clinosim.simulator.helpers import _note_baseline_creatinine
from clinosim.types.encounter import OrderResult
from clinosim.types.patient import (
    BASELINE_CREATININE_STAY_MINIMUM,
    BASELINE_CREATININE_USUAL,
    ChronicCondition,
    HeldMedication,
    PatientPhysiologicalProfile,
    PatientProfile,
)
from tests.unit.simulator.test_aki_held_restart_4350 import (
    AMLODIPINE,
    DISCHARGE,
    IBUPROFEN,
    METFORMIN,
    STAY,
    _person,
    _write_back,
)

pytestmark = pytest.mark.unit

# The stay's lowest creatinine in ``_write_back`` (results 3.1, 1.9, 1.4 mg/dL).
STAY_MINIMUM = 1.4
HOME = [METFORMIN, IBUPROFEN, AMLODIPINE]


def _ckd_patient() -> PatientProfile:
    """A man of 78 with stage 3 chronic kidney disease and a low renal reserve:
    his usual creatinine is well above the stay's lowest result."""
    return PatientProfile(
        patient_id="T-4350",
        age=78,
        sex="M",
        chronic_conditions=[ChronicCondition(code="N18.3", severity_score=0.6), ChronicCondition(code="E11.9")],
        physiological_profile=PatientPhysiologicalProfile(renal_reserve=0.5),
        current_medications=list(HOME),
    )


def _held(patient: PatientProfile) -> dict[str, HeldMedication]:
    person = _person(HOME)
    _write_back(person, "acute_kidney_injury", HOME, [], patient=patient)
    return {h.medication.drug_name: h for h in person.held_medications}


def test_a_ckd_patients_hold_records_the_usual_creatinine() -> None:
    patient = _ckd_patient()
    usual = baseline_creatinine(patient)
    assert usual is not None and usual > STAY_MINIMUM
    held = _held(patient)
    metformin = held["Metformin"]
    assert metformin.baseline_creatinine == usual
    assert metformin.baseline_creatinine_source == BASELINE_CREATININE_USUAL
    # The NSAID is never restarted and needs no baseline.
    assert (held["Ibuprofen"].baseline_creatinine, held["Ibuprofen"].baseline_creatinine_source) == (None, "")


def test_the_restart_follows_the_usual_creatinine() -> None:
    """A visit creatinine at the usual value restarts the drug (against the
    stay's lowest result it would still meet the AKI definition and never
    restart); one at 1.5 times the usual value or above does not."""
    patient = _ckd_patient()
    usual = baseline_creatinine(patient)
    assert usual is not None and usual >= 1.5 * STAY_MINIMUM
    metformin = _held(patient)["Metformin"]
    day = date(2025, 2, 1)
    assert is_resumption_due(metformin, day, [], creatinine=usual)
    assert is_resumption_due(metformin, day, [], creatinine=1.5 * usual - 0.01)
    assert not is_resumption_due(metformin, day, [], creatinine=1.5 * usual)


def _hold() -> HeldMedication:
    return HeldMedication(
        medication=METFORMIN, hold_date=DISCHARGE.date(), encounter_id=STAY, reason="acute_kidney_injury"
    )


NO_PROFILE = SimpleNamespace(patient_id="T-4350", physiological_profile=None)


def test_without_a_physiological_profile_the_stays_lowest_creatinine_is_the_fallback() -> None:
    hold = _hold()
    results = [
        OrderResult(result_datetime=datetime(2025, 1, 11 + i, 6), lab_name="Creatinine", value=v)
        for i, v in enumerate((3.1, 1.9, STAY_MINIMUM))
    ]
    _note_baseline_creatinine([hold], STAY, results, NO_PROFILE)
    assert (hold.baseline_creatinine, hold.baseline_creatinine_source) == (
        STAY_MINIMUM,
        BASELINE_CREATININE_STAY_MINIMUM,
    )


def test_without_either_value_the_hold_has_no_baseline() -> None:
    hold = _hold()
    _note_baseline_creatinine([hold], STAY, [], NO_PROFILE)
    assert (hold.baseline_creatinine, hold.baseline_creatinine_source) == (None, "")
