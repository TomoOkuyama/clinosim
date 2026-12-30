"""Issue #4088: no anticoagulation gap at the switch from the heparin lead-in to the oral agent.

A complication treated with an unfractionated heparin infusion lead-in and an
oral anticoagulant (Japan: heparin for 5 days, then edoxaban) counted the
lead-in in whole days, so its last dose was charted the evening before the
oral start, and the once-daily oral drug was first given the next morning
(about 36 hours without anticoagulation). The lead-in now runs until its
stated end (``administration_end``: the order time plus the lead-in days), the
oral agent starts the label's interval after the infusion stops (edoxaban:
4 hours, the Savaysa label 2.4 and the Lixiana package insert 8.5.2), and its
first dose is charted at that time, the following doses one dosing interval
apart at that clock time (Issue #4440).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules, treatment_candidates
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.order.supersede import close_orders_at_discharge
from clinosim.types.encounter import Encounter, EncounterStatus, EncounterType, Order, OrderStatus, OrderType
from clinosim.types.staff import StaffRoster
from tests.unit.simulator.test_complication_treatment_3864 import (
    ONSET_ORDER,
    _fire,
    _meds,
    _run,
    _stay,
    _weight,  # noqa: F401  (autouse fixture: the encounter weight is the profile weight)
)

pytestmark = pytest.mark.unit

_ADM = datetime(2026, 3, 26, 9, 30)
_SWITCH = datetime(2026, 3, 31, 13, 0)  # lead-in end: order time 13:00 + 5 days


def _order(order_id: str, name: str, **fields) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        status=OrderStatus.PLACED,
        **fields,
    )


def _mar(order: Order, days: int) -> list:
    patient = SimpleNamespace(patient_id="P1", current_medications=[], age=70, baseline_vitals=None)
    out: list = []
    for day in range(days):
        out += generate_mar(patient, [order], day, _ADM, roster=StaffRoster(), rng=np.random.default_rng(day))
    return out


def _infusion() -> Order:
    return _order(
        "ORD-E1-CTX-D0-dvt-0",
        "Heparin",
        ordered_datetime=_SWITCH - timedelta(days=5),
        route="IV",
        frequency="CONTINUOUS",
        frequency_per_day=24,
        duration_days=5,
        administration_end=_SWITCH,
    )


def test_the_lead_in_runs_until_its_stated_end_not_a_day_boundary() -> None:
    doses = sorted(m.scheduled_datetime for m in _mar(_infusion(), 8))
    assert doses[-1] == datetime(2026, 3, 31, 12, 0)  # the last q4h slot before 13:00
    assert all(m.actual_datetime is None or m.actual_datetime <= _SWITCH for m in _mar(_infusion(), 8))


def test_the_oral_agent_is_first_given_at_its_start_then_on_its_schedule() -> None:
    start = _SWITCH + timedelta(hours=4)
    oral = _order(
        "ORD-E1-CTX-D0-dvt-1",
        "Edoxaban 60mg",
        ordered_datetime=_SWITCH - timedelta(days=5),
        route="PO",
        frequency="DAILY",
        frequency_per_day=1,
        administration_start=start,
        first_dose_at_start=True,
    )
    doses = sorted(m.scheduled_datetime for m in _mar(oral, 8))
    # Issue #4440: the next dose 24 hours after the first (was the 08:00 slot, 15 hours later).
    assert doses[:2] == [start, start + timedelta(days=1)]


def test_a_twice_daily_oral_agent_skips_the_slot_within_the_first_dose_window() -> None:
    start = datetime(2026, 3, 31, 19, 0)  # 60 minutes before the 20:00 slot
    oral = _order(
        "ORD-E1-CTX-D0-dvt-1",
        "Edoxaban 60mg",
        ordered_datetime=_SWITCH - timedelta(days=5),
        route="PO",
        frequency="BID",
        frequency_per_day=2,
        administration_start=start,
        first_dose_at_start=True,
    )
    doses = sorted(m.scheduled_datetime for m in _mar(oral, 8))
    # The 20:00 slot an hour after the first dose is not given; Issue #4440: the
    # next dose 12 hours after the first (was the 08:00 slot, 13 hours later).
    assert datetime(2026, 3, 31, 20, 0) not in doses
    assert doses[:2] == [start, datetime(2026, 4, 1, 7, 0)]


def test_the_lead_in_order_ends_at_its_stated_end_when_the_stay_runs_past_it() -> None:
    infusion = _infusion()
    mars = _mar(infusion, 8)
    stay = Encounter(
        encounter_id="E1",
        patient_id="P1",
        encounter_type=EncounterType.INPATIENT,
        status=EncounterStatus.COMPLETED,
        admission_datetime=_ADM,
        discharge_datetime=_ADM + timedelta(days=8),
    )
    close_orders_at_discharge([stay], [infusion], mars)
    assert infusion.end_datetime == _SWITCH


def test_the_switch_interval_is_the_labels_for_every_lead_in_pair_of_the_data() -> None:
    spec = load_complication_action_rules().treatment_actions["start_anticoagulation"]
    for country in ("us", "japan"):
        entries = treatment_candidates("start_anticoagulation", country)
        for i, entry in enumerate(entries):
            if str(entry.get("route", "")).upper() != "IV":
                continue
            for later in entries[i + 1 :]:
                if str(later.get("route", "")).upper() == "PO":
                    assert later["drug_id"] in spec.oral_switch, (country, later["drug_id"])
    assert spec.oral_switch["edoxaban"].after_infusion_stop_hours == 4


def test_a_dvt_in_japan_switches_from_heparin_to_edoxaban_four_hours_after_the_infusion(monkeypatch) -> None:
    stay, run = _stay("japan"), _run(creatinine=0.9)
    _fire(monkeypatch, stay, run)
    bolus, infusion, oral = _meds(run, "anticoagulant")
    assert bolus.administration_end is None
    assert infusion.administration_end == ONSET_ORDER + timedelta(days=5)
    assert oral.administration_start == ONSET_ORDER + timedelta(days=5, hours=4)
    assert oral.first_dose_at_start
