"""A CKD stage is restated only from an eGFR that has persisted over the
KDIGO chronicity window, and never from a result drawn during an AKI (Issue #4549)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from clinosim.modules.longitudinal.stage_refresh import load_stage_from_labs_rules, refresh_stages_from_labs
from clinosim.types.patient import ChronicCondition

_EGFR_UNIT = "mL/min/1.73m2"


@pytest.fixture
def ckd_patient(patient_factory):
    def make(stage="CKD G3a"):
        p = patient_factory(
            patient_id="P1",
            date_of_birth=date(1950, 1, 1),
            chronic_conditions=[ChronicCondition(code="N18.31", stage=stage)],
        )
        p.height_cm = 168.0
        p.address.country = "US"
        return p

    return make


def _lab(name, value, at, unit):
    return {"lab_name": name, "value": value, "unit": unit, "result_datetime": at}


def _encounter(patient, labs, start, end):
    return SimpleNamespace(
        patient=patient,
        encounters=[{"encounter_id": start, "admission_datetime": start, "discharge_datetime": end}],
        lab_results=labs,
    )


def _egfr_visit(patient, value, day):
    at = f"{day}T09:00:00"
    return _encounter(patient, [_lab("eGFR", value, at, _EGFR_UNIT)], at, at)


def _stage(record):
    return record.patient.chronic_conditions[0].stage


def test_window_is_the_kdigo_three_months():
    assert load_stage_from_labs_rules().ckd.chronicity_days == 90


def test_g3a_patient_with_one_aki_egfr_of_12_stays_g3a(ckd_patient):
    patient = ckd_patient("CKD G3a")
    before = [_egfr_visit(patient, 50.0, "2024-01-10"), _egfr_visit(patient, 48.0, "2024-04-20")]
    # An admission whose creatinine rises from 1.4 to 4.8 mg/dL (KDIGO AKI);
    # the eGFR of 12 is drawn while the injury is active.
    stay = _encounter(
        patient,
        [
            _lab("Creatinine", 1.4, "2024-07-01T06:00:00", "mg/dL"),
            _lab("Creatinine", 4.8, "2024-07-03T06:00:00", "mg/dL"),
            _lab("eGFR", 12.0, "2024-07-03T06:00:00", _EGFR_UNIT),
        ],
        "2024-07-01T00:00:00",
        "2024-07-04T12:00:00",
    )
    records = [*before, stay]
    refresh_stages_from_labs(SimpleNamespace(records=records))
    assert _stage(stay) == "CKD G3a"
    assert all(_stage(r) == "CKD G3a" for r in before)


def test_a_single_low_egfr_without_aki_does_not_restate(ckd_patient):
    patient = ckd_patient("CKD G3a")
    records = [_egfr_visit(patient, 50.0, "2024-01-10"), _egfr_visit(patient, 25.0, "2024-05-01")]
    refresh_stages_from_labs(SimpleNamespace(records=records))
    # 25 is G4, but the G3a value of January is in the window: not sustained.
    assert _stage(records[-1]) == "CKD G3a"


def test_gfr_below_30_sustained_over_the_window_restates_to_g4(ckd_patient):
    patient = ckd_patient("CKD G3a")
    records = [
        _egfr_visit(patient, 50.0, "2023-10-01"),
        _egfr_visit(patient, 28.0, "2024-01-10"),
        _egfr_visit(patient, 26.0, "2024-03-01"),
        _egfr_visit(patient, 27.0, "2024-05-01"),
    ]
    refresh_stages_from_labs(SimpleNamespace(records=records))
    # 2024-05-01 looks back to 2024-01-10 (> 90 days earlier): every value < 30.
    assert _stage(records[-1]) == "CKD G4"
    # 2024-03-01 reaches back to 2023-10-01 (G3a): not yet sustained.
    assert _stage(records[2]) == "CKD G3a"


def test_window_shorter_than_90_days_keeps_the_stored_stage(ckd_patient):
    patient = ckd_patient("CKD G2")
    records = [_egfr_visit(patient, 25.0, "2024-01-10"), _egfr_visit(patient, 24.0, "2024-04-09")]
    refresh_stages_from_labs(SimpleNamespace(records=records))
    assert _stage(records[-1]) == "CKD G2"


def test_better_stage_needs_every_value_better_and_unstaged_takes_the_mildest(ckd_patient):
    patient = ckd_patient("CKD G4")
    mixed = [_egfr_visit(patient, 50.0, "2024-01-10"), _egfr_visit(patient, 25.0, "2024-05-01")]
    refresh_stages_from_labs(SimpleNamespace(records=mixed))
    assert _stage(mixed[-1]) == "CKD G4"
    improved = ckd_patient("CKD G4")
    better = [_egfr_visit(improved, 50.0, "2024-01-10"), _egfr_visit(improved, 47.0, "2024-05-01")]
    refresh_stages_from_labs(SimpleNamespace(records=better))
    assert _stage(better[-1]) == "CKD G3a"
    unstaged = ckd_patient("")
    records = [_egfr_visit(unstaged, 50.0, "2024-01-10"), _egfr_visit(unstaged, 25.0, "2024-05-01")]
    refresh_stages_from_labs(SimpleNamespace(records=records))
    assert _stage(records[-1]) == "CKD G3a"
