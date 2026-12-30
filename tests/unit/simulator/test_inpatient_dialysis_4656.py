"""Issues #4656 and #4657: a stay of a patient on maintenance dialysis records the hemodialysis
sessions of its days on the patient's schedule as inpatient procedures, and the supplemental dose
some labels state after each session is charted after it."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.order.post_dialysis_dose import post_dialysis_administrations, supplemental_dose_text
from clinosim.modules.order.renal_placement import decide_renal_dose_at_placement
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.modules.renal.renal_replacement import load_renal_replacement_rules
from clinosim.simulator.dialysis_visits import session_days, weekday_pattern
from clinosim.simulator.inpatient_dialysis import maintenance_session, post_dialysis_doses
from clinosim.types.encounter import Order, OrderStatus, OrderType
from tests.unit.modules.renal.test_renal_antibiotic_dose_3638 import (  # noqa: F401
    _ADM,
    _creatinine,
    _order,
    _patient,
)

pytestmark = pytest.mark.unit

_PID = "POP-4656"


def _dialysed(pid: str = _PID) -> SimpleNamespace:
    return SimpleNamespace(patient_id=pid, maintenance_dialysis=True)


def _stay_start(pid: str = _PID) -> datetime:
    """08:00 on a session day of the patient (the admission day is itself a schedule day)."""
    first = next(d for d in session_days(pid, 2024) if d.month == 5)
    return datetime(first.year, first.month, first.day, 8, 0)


def _sessions(patient, admission: datetime, days: int, **kw):
    out = []
    for day in range(days):
        s = maintenance_session(
            patient,
            day=day,
            admission_datetime=admission,
            encounter_id="ENC-4656",
            country="US",
            performer_id="DR-1",
            acute_session=kw.get("acute"),
            master_seed=42,
        )
        if s is not None:
            out.append((day, s))
    return out


def test_a_stay_has_a_session_on_each_schedule_day_it_covers() -> None:
    admission = _stay_start()
    got = _sessions(_dialysed(), admission, 14)
    schedule = set(session_days(_PID, admission.year))
    expected = [d for d in range(14) if (admission.date() + timedelta(days=d)) in schedule]
    assert [day for day, _ in got] == expected
    assert len(expected) >= 5  # two weeks of a three-a-week schedule
    weekdays = set(weekday_pattern(_PID))
    for day, session in got:
        assert session.start_datetime.date() == admission.date() + timedelta(days=day)
        assert session.start_datetime.date().weekday() in weekdays


def test_the_session_is_the_catalogue_hemodialysis_by_the_stays_attending() -> None:
    (_, session) = _sessions(_dialysed(), _stay_start(), 1)[0]
    assert session.procedure_type == load_renal_replacement_rules().procedure_type == "dialysis_acute"
    assert session.primary_surgeon_id == "DR-1"
    assert session.encounter_id == "ENC-4656"
    assert session.end_datetime == session.start_datetime + timedelta(minutes=session.duration_minutes)
    assert session.procedure_id.startswith("PROC-ENC-4656-HD")
    assert session.start_datetime >= _stay_start() + timedelta(hours=1)  # after the admission


def test_a_patient_not_on_dialysis_has_no_session() -> None:
    assert _sessions(SimpleNamespace(patient_id=_PID, maintenance_dialysis=False), _stay_start(), 14) == []
    assert _sessions(SimpleNamespace(patient_id=_PID), _stay_start(), 14) == []


def test_no_second_session_on_a_day_the_stay_places_an_acute_one() -> None:
    acute = SimpleNamespace(procedure_type="dialysis_acute")
    assert _sessions(_dialysed(), _stay_start(), 14, acute=acute) == []


def test_the_admission_day_holds_a_session_only_when_the_stay_replaces_the_outpatient_one() -> None:
    early = _stay_start()  # 08:00: the outpatient session (10:00, up to 5 h) is replaced
    late = early.replace(hour=16)  # the outpatient session was over before admission
    assert [d for d, _ in _sessions(_dialysed(), early, 1)] == [0]
    assert _sessions(_dialysed(), late, 1) == []
    # The following days are wholly inpatient.
    assert [d for d, _ in _sessions(_dialysed(), late, 14)][0] > 0


def test_a_day_off_the_schedule_has_no_session() -> None:
    admission = _stay_start() + timedelta(days=1)  # the day after a session day: off the schedule or the next session
    schedule = set(session_days(_PID, admission.year))
    for day, _ in _sessions(_dialysed(), admission, 7):
        assert admission.date() + timedelta(days=day) in schedule
    off = [d for d in range(7) if admission.date() + timedelta(days=d) not in schedule]
    assert off  # the week has days without a session
    assert not {d for d, _ in _sessions(_dialysed(), admission, 7)} & set(off)


# --- the supplemental dose ----------------------------------------------------------------------


def _dialysis_order(drug: str, dose: str, country: str = "US", creatinine: float = 1.0) -> Order:
    order = _order(drug, dose, country)
    patient = _patient()
    patient.maintenance_dialysis = True
    decide_renal_dose_at_placement(
        order, patient, _ADM, RenalDoseContext([_creatinine(creatinine, _ADM)], country, creatinine)
    )
    return order


@pytest.mark.parametrize(
    ("drug", "dose", "supplement_mg", "text"),
    [
        ("piperacillin_tazobactam", "4.5g IV q6h", 750.0, "0.75g"),  # label: 0.75 g after each session
        (
            "aztreonam",
            "2g IV q8h",
            250.0,
            "250mg",
        ),  # label: one-eighth of the initial 2 g (the order is rewritten in mg)
    ],
)
def test_the_band_records_the_label_supplemental_dose_on_the_order(drug, dose, supplement_mg, text) -> None:
    order = _dialysis_order(drug, dose)
    assert order.hemodialysis_supplemental_dose_mg == supplement_mg
    assert supplemental_dose_text(order, supplement_mg) == text


@pytest.mark.parametrize(
    ("drug", "dose", "country"),
    [("levofloxacin", "750mg IV daily", "US"), ("cefepime", "1g IV q8h", "US"), ("famotidine", "20mg IV q12h", "JP")],
)
def test_a_row_without_a_supplemental_dose_records_none(drug, dose, country) -> None:
    assert _dialysis_order(drug, dose, country).hemodialysis_supplemental_dose_mg is None


def test_a_patient_not_on_dialysis_records_none() -> None:
    order = _order("piperacillin_tazobactam", "4.5g IV q6h", "US")
    decide_renal_dose_at_placement(order, _patient(), _ADM, RenalDoseContext([_creatinine(1.0, _ADM)], "US", 1.0))
    assert order.hemodialysis_supplemental_dose_mg is None


def _charted(order: Order, end: datetime, **kw):
    order.order_type = OrderType.MEDICATION
    order.status = kw.get("status", OrderStatus.PLACED)
    return post_dialysis_administrations([order], end, _ADM, nurse_id="RN-1")


def test_the_dose_is_charted_at_the_end_of_the_session_for_a_running_order() -> None:
    order = _dialysis_order("piperacillin_tazobactam", "4.5g IV q6h")
    end = _ADM + timedelta(days=1, hours=18)
    (dose,) = _charted(order, end)
    assert (dose.order_id, dose.status, dose.dose, dose.administered_by) == (order.order_id, "given", "0.75g", "RN-1")
    assert dose.scheduled_datetime == dose.actual_datetime == end
    assert dose.route == order.route


def test_no_dose_for_an_order_that_is_stopped_not_yet_started_or_past_its_course() -> None:
    order = _dialysis_order("piperacillin_tazobactam", "4.5g IV q6h")
    end = _ADM + timedelta(days=1, hours=18)
    assert _charted(order, end, status=OrderStatus.STOPPED) == []
    assert _charted(order, _ADM - timedelta(days=1)) == []  # before the order
    order.duration_days = 1
    assert _charted(order, _ADM + timedelta(days=2, hours=18)) == []  # day 2 of a 1-day course


def test_an_order_without_a_supplemental_dose_gets_none() -> None:
    order = _dialysis_order("levofloxacin", "750mg IV daily")
    assert _charted(order, _ADM + timedelta(days=1)) == []


def test_the_stay_step_charts_nothing_without_a_session_or_without_a_carrying_order() -> None:
    order = _dialysis_order("piperacillin_tazobactam", "4.5g IV q6h")
    plain = SimpleNamespace(hemodialysis_supplemental_dose_mg=None)
    kw = {
        "admission_datetime": _ADM,
        "department": "internal_medicine",
        "roster": None,
        "rng": np.random.default_rng(4656),
    }
    assert post_dialysis_doses(None, [order], **kw) == []  # type: ignore[arg-type]
    session = SimpleNamespace(end_datetime=_ADM)
    assert post_dialysis_doses(session, [plain], **kw) == []  # type: ignore[arg-type,list-item]
