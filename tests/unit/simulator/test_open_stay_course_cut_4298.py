"""The clinical course of a stay still open at the snapshot ends at it (Issue #4298, AD-32).

The daily loop runs the stay to its planned end. The snapshot cut dropped the
orders, results, administrations, vitals, procedures, rehabilitation sessions
and intake / output records after the snapshot day, but the record kept the
complications, the working diagnoses dated by them and the physiological
states of the whole simulated course.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from clinosim.simulator.snapshot_view import cut_open_stay_course_at_snapshot
from clinosim.types.clinical import ClinicalDiagnosis, PhysiologicalState
from clinosim.types.encounter import Encounter
from clinosim.types.output import CIFPatientRecord
from tests.unit.simulator.test_open_stay_nothing_after_snapshot_4038 import EVENT_DATE, simulate_stay

pytestmark = pytest.mark.unit

ADMITTED = datetime(2026, 6, 26, 7, 2)
SNAPSHOT = datetime(2026, 6, 30, 23, 59, 59)


def complication(name: str, day: int, **kw: object) -> dict:
    onset = (ADMITTED.replace(hour=12, minute=0) + timedelta(days=day)).isoformat()
    return {"name": name, "onset_day": day, "onset_datetime": onset, "source": "daily_loop", **kw}


def open_stay(complications: list, working: list | None = None, **dx: object) -> CIFPatientRecord:
    """A record of a stay admitted at ``ADMITTED`` with these complications and diagnoses."""
    return CIFPatientRecord(
        encounters=[Encounter(encounter_id="ENC-1", admission_datetime=ADMITTED)],
        complications_occurred=complications,
        clinical_diagnosis=ClinicalDiagnosis(working_diagnoses=list(working or []), **dx),  # type: ignore[arg-type]
    )


def test_a_complication_with_an_onset_after_the_snapshot_day_is_dropped() -> None:
    rec = open_stay([complication("disseminated_intravascular_coagulation", 1), complication("c_diff_colitis", 18)])
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert [c["name"] for c in rec.complications_occurred] == ["disseminated_intravascular_coagulation"]


def test_an_onset_on_the_snapshot_day_is_kept() -> None:
    rec = open_stay([complication("deep_vein_thrombosis", 4)])  # 2026-06-30T12:00
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert len(rec.complications_occurred) == 1


def test_an_onset_day_without_a_time_dates_the_complication() -> None:
    rec = open_stay(
        [
            {"name": "pressure_injury", "onset_day": 4, "onset_datetime": None, "source": "daily_loop"},
            {"name": "c_diff_colitis", "onset_day": 5, "onset_datetime": None, "source": "daily_loop"},
            {"name": "legacy_entry", "onset_day": None, "onset_datetime": None, "source": "legacy"},
        ]
    )
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert [c["name"] for c in rec.complications_occurred] == ["pressure_injury", "legacy_entry"]


def test_a_resolution_after_the_snapshot_day_is_not_recorded() -> None:
    dic = complication("disseminated_intravascular_coagulation", 1, resolution_day=12, duration_days=11)
    early = complication("hypotension", 1, resolution_day=4, duration_days=3)  # resolved 2026-06-30
    rec = open_stay([dic, early])
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert "resolution_day" not in rec.complications_occurred[0]
    assert "duration_days" not in rec.complications_occurred[0]
    assert rec.complications_occurred[1]["resolution_day"] == 4


def test_a_working_diagnosis_with_an_onset_after_the_snapshot_day_is_dropped() -> None:
    working = [
        {"disease_id": "D65", "onset_day": 1, "onset_datetime": "2026-06-27T12:00:00"},
        {"disease_id": "G62.81", "onset_day": 14, "onset_datetime": "2026-07-10T12:00:00"},
        {"disease_id": "A04.72", "onset_day": 18},
        {"disease_id": "J18.9", "day": 0},
    ]
    rec = open_stay([], working)
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert [w["disease_id"] for w in rec.clinical_diagnosis.working_diagnoses] == ["D65", "J18.9"]


def test_a_carried_complication_and_a_delirium_code_go_with_their_complication() -> None:
    rec = open_stay(
        [complication("acute_kidney_injury", 2), complication("delirium", 6)],
        secondary_diagnosis_codes=["R65.20", "F05"],
        carried_complications=[
            {"name": "acute_kidney_injury", "carrying_code": "N17.9", "carrier": "stay"},
            {"name": "delirium", "carrying_code": "F05", "carrier": "complication"},
        ],
    )
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert [c["name"] for c in rec.clinical_diagnosis.carried_complications] == ["acute_kidney_injury"]
    assert rec.clinical_diagnosis.secondary_diagnosis_codes == ["R65.20"]


def test_a_delirium_before_the_snapshot_keeps_its_code() -> None:
    rec = open_stay([complication("delirium", 2)], secondary_diagnosis_codes=["F05"])
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert rec.clinical_diagnosis.secondary_diagnosis_codes == ["F05"]


def test_a_physiological_state_after_the_snapshot_is_dropped() -> None:
    rec = open_stay([])
    rec.physiological_states = [PhysiologicalState(state_datetime=ADMITTED + timedelta(days=d)) for d in range(8)]
    cut_open_stay_course_at_snapshot(rec, SNAPSHOT)
    assert [s.state_datetime.date() for s in rec.physiological_states] == [
        date(2026, 6, 26) + timedelta(days=d) for d in range(5)
    ]


# --- end to end: the whole simulated stay -----------------------------------------------------


def test_an_open_stay_keeps_no_state_after_the_snapshot_day() -> None:
    complete = simulate_stay(None)
    snapshot = EVENT_DATE.date() + timedelta(days=2)
    # Teeth: the course runs past the snapshot day when it is not cut.
    assert any(s.state_datetime.date() > snapshot for s in complete.physiological_states)

    cut = simulate_stay(snapshot)
    assert cut.physiological_states, "the states up to the snapshot day stay"
    assert all(s.state_datetime.date() <= snapshot for s in cut.physiological_states)
    assert [s.state_datetime for s in cut.physiological_states] == [
        s.state_datetime for s in complete.physiological_states if s.state_datetime.date() <= snapshot
    ]
