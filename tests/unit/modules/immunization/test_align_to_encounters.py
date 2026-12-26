"""CIF-layer immunization → encounter alignment — Issue #1197 verify.

Verifies the `_align_to_encounters` post-generation pass that snaps
each immunization's `occurrence_date` to a nearby pediatric_visit
encounter and stamps `encounter_id`. This bridges the calendar
mismatch that made the FHIR emit-time keyword match find only
~4/1969 same-day pairs in the p=500 verify.
"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

from clinosim.modules.immunization.enricher import _align_to_encounters
from clinosim.types.encounter import ImmunizationRecord


def _enc(enc_id: str, adm: datetime, enc_type: str = "outpatient") -> SimpleNamespace:
    return SimpleNamespace(encounter_id=enc_id, admission_datetime=adm, encounter_type=enc_type)


def test_no_encounters_leaves_immunizations_unchanged() -> None:
    imm = ImmunizationRecord(vaccine_cvx="140", occurrence_date=date(2026, 8, 1))
    result = _align_to_encounters([imm], [])
    assert result[0].occurrence_date == date(2026, 8, 1)
    assert result[0].encounter_id == ""


def test_same_day_encounter_binds_id() -> None:
    imm = ImmunizationRecord(vaccine_cvx="140", occurrence_date=date(2026, 8, 1))
    enc = _enc("enc-a", datetime(2026, 8, 1, 10, 0))
    result = _align_to_encounters([imm], [enc])
    assert result[0].occurrence_date == date(2026, 8, 1)
    assert result[0].encounter_id == "enc-a"


def test_a_visit_in_the_weeks_before_the_date_takes_the_dose() -> None:
    imm = ImmunizationRecord(vaccine_cvx="140", occurrence_date=date(2026, 8, 6))
    enc = _enc("enc-b", datetime(2026, 8, 1, 10, 0))
    result = _align_to_encounters([imm], [enc])
    assert result[0].occurrence_date == date(2026, 8, 1)
    assert result[0].encounter_id == "enc-b"


def test_a_visit_after_the_date_never_takes_the_dose() -> None:
    """A later visit is not known to a run that ends before it (Issue #5163)."""
    imm = ImmunizationRecord(vaccine_cvx="140", occurrence_date=date(2026, 8, 1))
    enc = _enc("enc-b", datetime(2026, 8, 6, 10, 0))
    result = _align_to_encounters([imm], [enc])
    assert result[0].occurrence_date == date(2026, 8, 1)
    assert result[0].encounter_id == ""


def test_within_the_lookback_snaps_annual_flu() -> None:
    # Annual flu shots picked in Oct-Dec may sit 30-60 days from any given
    # chronic follow-up visit — must still bind.
    imm = ImmunizationRecord(vaccine_cvx="140", occurrence_date=date(2026, 11, 15))
    enc = _enc("enc-flu", datetime(2026, 10, 1, 10, 0))  # −45 days
    result = _align_to_encounters([imm], [enc])
    assert result[0].occurrence_date == date(2026, 10, 1)
    assert result[0].encounter_id == "enc-flu"


def test_beyond_the_lookback_leaves_unchanged() -> None:
    imm = ImmunizationRecord(vaccine_cvx="140", occurrence_date=date(2026, 8, 1))
    enc = _enc("enc-far", datetime(2026, 3, 1, 10, 0))  # 153 days before
    result = _align_to_encounters([imm], [enc])
    assert result[0].occurrence_date == date(2026, 8, 1)
    assert result[0].encounter_id == ""


def test_the_earliest_visit_of_the_window_wins() -> None:
    imm = ImmunizationRecord(vaccine_cvx="140", occurrence_date=date(2026, 8, 10))
    encs = [
        _enc("enc-latest", datetime(2026, 8, 9, 10, 0)),  # -1 day
        _enc("enc-first", datetime(2026, 8, 1, 10, 0)),  # -9 days
        _enc("enc-after", datetime(2026, 8, 12, 10, 0)),  # +2 days
    ]
    result = _align_to_encounters([imm], encs)
    assert result[0].encounter_id == "enc-first"
    assert result[0].occurrence_date == date(2026, 8, 1)


def test_inpatient_encounters_are_not_visits_a_dose_moves_to() -> None:
    imm = ImmunizationRecord(vaccine_cvx="140", occurrence_date=date(2026, 8, 10))
    enc = _enc("enc-inp", datetime(2026, 8, 1, 10, 0), enc_type="inpatient")
    enc.discharge_datetime = datetime(2026, 8, 3, 10, 0)
    result = _align_to_encounters([imm], [enc])
    assert result[0].occurrence_date == date(2026, 8, 10)
    assert result[0].encounter_id == ""


def test_multiple_immunizations_all_get_aligned() -> None:
    imms = [
        ImmunizationRecord(vaccine_cvx="140", occurrence_date=date(2026, 8, 3)),
        ImmunizationRecord(vaccine_cvx="141", occurrence_date=date(2026, 12, 16)),
    ]
    encs = [
        _enc("enc-a", datetime(2026, 8, 1, 10, 0)),
        _enc("enc-b", datetime(2026, 12, 14, 10, 0)),
    ]
    result = _align_to_encounters(imms, encs)
    assert [(i.encounter_id, i.occurrence_date) for i in result] == [
        ("enc-a", date(2026, 8, 1)),
        ("enc-b", date(2026, 12, 14)),
    ]
