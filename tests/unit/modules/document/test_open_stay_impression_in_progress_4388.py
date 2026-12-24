"""The in-progress ClinicalImpression of a stay open at the end date is the end day's (Issue #4388, AD-32).

The stay is planned whole, so the flag sits on the planned last day, which the output view cuts. The view moves
it to the last impression that exists and gives the impressions the open-stay wording.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from clinosim.modules.document.engine import _clinical_impression_records
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.types.encounter import Encounter, EncounterStatus, EncounterType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

ADMITTED = datetime(2026, 6, 26, 7, 2)


def _kept(los_days: int, *, in_progress: bool, snapshot: date | None, country: str = "US") -> list:
    """The impressions of a stay planned for ``los_days`` days as the view at ``snapshot`` shows them."""
    discharge = ADMITTED + timedelta(days=los_days)
    enc = Encounter(
        encounter_id="ENC-1",
        encounter_type=EncounterType.INPATIENT,
        status=EncounterStatus.COMPLETED,
        admission_datetime=ADMITTED,
        discharge_datetime=discharge,
    )
    enc.disease_id, enc.severity = "sepsis", "severe"  # type: ignore[attr-defined]
    rec = CIFPatientRecord(patient=PatientProfile(patient_id="P1"), encounters=[enc])
    rec.extensions["clinical_impressions"] = _clinical_impression_records(
        enc, "inpatient", "ENC-1", ADMITTED, los_days, in_progress, "DR-1", country
    )
    if snapshot is not None:
        view_records_at([rec], datetime.combine(snapshot, time(23, 59, 59)))
    return rec.extensions["clinical_impressions"]


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_snapshot_days_impression_of_an_open_stay_is_in_progress(country: str) -> None:
    kept = _kept(27, in_progress=True, snapshot=date(2026, 6, 30), country=country)
    assert [c.day_index for c in kept] == [0, 1, 2, 3, 4]
    assert [c.day_index for c in kept if c.is_in_progress] == [4]
    assert kept[-1].date.date() == date(2026, 6, 30)


def test_a_stay_planned_to_end_before_the_end_date_is_completed_in_the_view() -> None:
    kept = _kept(3, in_progress=False, snapshot=date(2026, 6, 30))
    assert [c.day_index for c in kept] == [0, 1, 2]
    assert not any(c.is_in_progress for c in kept)


def test_an_open_stay_states_no_planned_length() -> None:
    kept = _kept(27, in_progress=False, snapshot=date(2026, 6, 30))
    assert "27" not in kept[-1].description and "27" not in kept[-1].description_ja


def test_an_unviewed_open_stay_keeps_the_planned_last_day() -> None:
    kept = _kept(27, in_progress=True, snapshot=None)
    assert [c.day_index for c in kept if c.is_in_progress] == [26]


def test_a_completed_stay_flags_no_impression() -> None:
    kept = _kept(27, in_progress=False, snapshot=None)
    assert not any(c.is_in_progress for c in kept)
