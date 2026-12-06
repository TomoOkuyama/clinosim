"""A disease merged into a stay is not dated before the stay began (Issue #4586).

When a new-disease life event meets a patient who is already admitted (or
whose freshly simulated stay overlaps an existing one), the disease is merged
into the surviving stay as an in-hospital diagnosis. The time handed to the
merge can precede that stay's admission: the post-hoc overlap check passes the
discarded stay's own admission time, which may be earlier the same day, and
the readmission gate passes a date days before a later stay. The onset day was
clamped to day 0, but the onset time was kept, so the record stated an
in-hospital diagnosis before the admission. The onset is now the later of the
event time and the admission time, in ``complications_occurred`` and in
``clinical_diagnosis.working_diagnoses`` alike.
"""

from __future__ import annotations

from datetime import datetime

from clinosim.simulator._dispatch import _handle_overlap_via_merge, _merge_disease_into_active_encounter
from tests.unit.simulator.test_engine_inpatient_overlap import _make_inpatient_record

ADMIT = datetime(2024, 2, 17, 18, 12)
DISCHARGE = datetime(2024, 2, 22, 11, 0)


def _onsets(rec) -> list[tuple[str, int, str]]:
    comp = [(c["source"], c["onset_day"], c["onset_datetime"]) for c in rec.complications_occurred]
    wd = [(w["source"], w["onset_day"], w["onset_datetime"]) for w in rec.clinical_diagnosis.working_diagnoses]
    return comp + wd


def test_onset_earlier_on_the_admission_day_is_the_admission_time():
    """Afternoon admission, onset drawn earlier the same day (the cohort case: 06:52 vs 18:12)."""
    rec = _make_inpatient_record("POP-4586", ADMIT, DISCHARGE, primary_disease="bacterial_pneumonia")
    _merge_disease_into_active_encounter(rec, "sepsis", datetime(2024, 2, 17, 6, 52))
    assert _onsets(rec) == [
        ("in_hospital_new_disease", 0, ADMIT.isoformat()),
        ("in_hospital_complication", 0, ADMIT.isoformat()),
    ]


def test_onset_days_before_the_admission_is_the_admission_time():
    """The readmission gate hands over a date days before a later stay."""
    rec = _make_inpatient_record("POP-4586", ADMIT, DISCHARGE)
    _merge_disease_into_active_encounter(rec, "heart_failure_exacerbation", datetime(2024, 2, 11, 12, 0))
    assert {at for _, _, at in _onsets(rec)} == {ADMIT.isoformat()}
    assert {day for _, day, _ in _onsets(rec)} == {0}


def test_onset_inside_the_stay_keeps_its_time():
    rec = _make_inpatient_record("POP-4586", ADMIT, DISCHARGE)
    onset = datetime(2024, 2, 19, 12, 0)
    _merge_disease_into_active_encounter(rec, "acute_myocardial_infarction", onset)
    assert {(day, at) for _, day, at in _onsets(rec)} == {(2, onset.isoformat())}


def test_post_hoc_overlap_merge_dates_the_disease_at_the_surviving_admission():
    """The discarded stay was admitted at 06:52, the surviving one at 18:12 the same day."""
    surviving = _make_inpatient_record("POP-4586", ADMIT, DISCHARGE, primary_disease="bacterial_pneumonia")
    discarded = _make_inpatient_record("POP-4586", datetime(2024, 2, 17, 6, 52), datetime(2024, 2, 24, 10, 0))
    discarded.encounters[0].encounter_id = "ENC-POP-4586-2"
    merged = _handle_overlap_via_merge([surviving], discarded, "sepsis")
    assert merged is surviving
    assert {at for _, _, at in _onsets(surviving)} == {ADMIT.isoformat()}
