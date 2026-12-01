"""The ICU course of a stay still open at the snapshot ends at it (Issue #4343, AD-32).

The daily loop runs the stay to its planned end, so its ICU discharge day (the
step-down to the ward) and its ICU transfer day can lie after the snapshot.
The record then stated an ICU-to-ward move after the window, which FHIR
``Encounter.classHistory`` carried as a ward period starting after it.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.modules.output.fhir_r4.encounters.encounter import _set_inpatient_histories
from clinosim.simulator.encounter_setup import cut_open_stay_course_at_snapshot
from clinosim.types.clinical import ClinicalDiagnosis
from clinosim.types.encounter import Encounter
from clinosim.types.output import CIFPatientRecord

pytestmark = pytest.mark.unit

ADMITTED = datetime(2026, 6, 26, 7, 2)
SNAPSHOT = datetime(2026, 6, 30, 23, 59, 59)  # hospital day index 4


def icu_stay(transferred_day: int, discharge_day: int | None) -> CIFPatientRecord:
    return CIFPatientRecord(
        encounters=[Encounter(encounter_id="ENC-1", admission_datetime=ADMITTED)],
        clinical_diagnosis=ClinicalDiagnosis(),
        icu_transferred=True,
        icu_transferred_day=transferred_day,
        icu_discharge_day=discharge_day,
    )


def test_an_icu_discharge_after_the_snapshot_day_is_dropped() -> None:
    rec = icu_stay(1, 9)
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert rec.icu_discharge_day is None
    assert (rec.icu_transferred, rec.icu_transferred_day) == (True, 1)


def test_an_icu_discharge_on_the_snapshot_day_is_kept() -> None:
    rec = icu_stay(1, 4)  # 2026-06-30T07:02
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert rec.icu_discharge_day == 4


def test_an_icu_transfer_after_the_snapshot_day_is_dropped() -> None:
    rec = icu_stay(6, 11)
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert (rec.icu_transferred, rec.icu_transferred_day, rec.icu_discharge_day) == (False, -1, None)


def test_a_stay_without_icu_is_untouched() -> None:
    rec = icu_stay(-1, None)
    rec.icu_transferred = False
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert (rec.icu_transferred, rec.icu_transferred_day, rec.icu_discharge_day) == (False, -1, None)


def test_class_history_of_the_cut_stay_ends_with_an_open_icu_period() -> None:
    rec = icu_stay(1, 9)
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    resource: dict = {}
    enc = {"admission_datetime": ADMITTED.isoformat(), "discharge_datetime": None}
    _set_inpatient_histories(resource, enc, rec.icu_transferred_day, "US", rec.icu_discharge_day)
    periods = [(h["class"]["code"], h["period"]) for h in resource["classHistory"]]
    assert [code for code, _ in periods] == ["IMP", "ACUTE"]
    assert "end" not in periods[-1][1]
    assert all(datetime.fromisoformat(p["start"]) <= SNAPSHOT for _, p in periods)
