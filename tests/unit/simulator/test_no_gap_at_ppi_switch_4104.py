"""Issue #4104: no gap at the switch from the IV proton pump inhibitor course to the oral step-down.

The IV PPI course of a gastrointestinal bleed ("80mg IV bolus, then 8mg/h
continuous infusion x 72h", US pantoprazole and Japan omeprazole) and its oral
step-down are written at the onset order time; the oral order starts at the
end of the course (the order time plus ``course_days``). The infusion was
counted in whole days, so its last dose was charted the evening before the
oral start, and the once-daily oral drug was first given the next morning
(about 36 hours with no PPI). The infusion now runs until the stated end of
its course (``administration_end``), and the oral drug, due when the infusion
stops, is first given at that time (``first_dose_at_start``), the following
doses one dosing interval apart (Issue #4440). The switch is one helper for the two
"parenteral course, then oral" writers of the complication actions (the
anticoagulant lead-in of Issue #4088 and this step-down).
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.clinical_course.complication_actions import (
    load_complication_action_rules,
    oral_switch_start,
    stop_parenteral_course_at,
    treatment_candidates,
)
from clinosim.modules.order.absolute_dose import is_continuous_infusion
from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.modules.order.mar import generate_mar
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.staff import StaffRoster
from tests.unit.simulator.test_complication_treatment_3864 import (
    ADMIT,
    ONSET_ORDER,
    _fire,
    _meds,
    _run,
    _stay,
    _weight,  # noqa: F401  (autouse fixture: the encounter weight is the profile weight)
)

pytestmark = pytest.mark.unit

_GI = ("hold_anticoagulation", "IV_PPI", "GI_consult")
_COURSE_END = ONSET_ORDER + timedelta(days=3)  # "x 72h": the order time plus course_days


def _mar(patient, orders: list[Order], days: int) -> list:
    out: list = []
    for day in range(days):
        out += generate_mar(patient, orders, day, ADMIT, roster=StaffRoster(), rng=np.random.default_rng(day))
    return out


def _times(mars: list, order: Order) -> list[datetime]:
    return sorted(m.scheduled_datetime for m in mars if m.order_id == order.order_id and m.status == "given")


@pytest.mark.parametrize("country", ["us", "japan"])
def test_the_iv_course_runs_until_the_oral_start_and_the_oral_ppi_is_first_given_then(monkeypatch, country) -> None:
    stay, run = _stay(country), _run(creatinine=0.9)
    _fire(monkeypatch, stay, run, "gi_bleeding", _GI)
    bolus, infusion, oral = _meds(run, "ppi")
    assert bolus.single_dose and bolus.administration_end is None
    assert infusion.administration_end == _COURSE_END
    assert oral.administration_start == _COURSE_END and oral.first_dose_at_start
    # the oral course still ends two weeks after the onset
    assert oral.administration_start + timedelta(days=oral.duration_days) == ONSET_ORDER + timedelta(days=14)
    mars = _mar(stay.patient, [infusion, oral], 12)
    iv, po = _times(mars, infusion), _times(mars, oral)
    assert iv[-1] == datetime(2026, 6, 25, 12, 0)  # the last infusion slot before the 13:00 stop
    assert all(m.actual_datetime <= _COURSE_END for m in mars if m.order_id == infusion.order_id and m.actual_datetime)
    # at the stop, then 24 hours later (Issue #4440; was the 08:00 slot, 19 hours later)
    assert po[:2] == [_COURSE_END, _COURSE_END + timedelta(days=1)]
    assert po[0] - iv[-1] == timedelta(hours=1)  # was the next morning: 36 hours without PPI


def test_the_oral_drug_follows_a_continuous_infusion_when_it_stops() -> None:
    infusion = Order(
        order_id="I",
        order_type=OrderType.MEDICATION,
        display_name="Omeprazole",
        frequency="CONTINUOUS",
        status=OrderStatus.PLACED,
    )
    assert oral_switch_start([infusion], _COURSE_END) == _COURSE_END
    # an interval the oral drug's label states wins (edoxaban, Issue #4088)
    assert oral_switch_start([infusion], _COURSE_END, after_stop_hours=4) == _COURSE_END + timedelta(hours=4)


def test_an_intermittent_course_has_no_switch_rule_yet() -> None:
    bolus_q12h = Order(
        order_id="I",
        order_type=OrderType.MEDICATION,
        display_name="Pantoprazole",
        frequency="Q12H",
        frequency_per_day=2,
        status=OrderStatus.PLACED,
    )
    with pytest.raises(ValueError, match="intermittent"):
        oral_switch_start([bolus_q12h], _COURSE_END)


def test_the_course_stops_at_its_end_and_a_one_time_dose_keeps_none() -> None:
    bolus = Order(order_id="B", order_type=OrderType.MEDICATION, display_name="Omeprazole", single_dose=True)
    infusion = Order(order_id="I", order_type=OrderType.MEDICATION, display_name="Omeprazole", frequency="CONTINUOUS")
    stop_parenteral_course_at([bolus, infusion], _COURSE_END)
    assert bolus.administration_end is None and infusion.administration_end == _COURSE_END


def test_every_parenteral_course_with_a_step_down_is_a_continuous_infusion() -> None:
    """The switch rule without a label interval applies to a continuous
    infusion only (the oral drug is due when it stops); an intermittent IV
    course before a step-down would need its own rule (``oral_switch_start``
    raises)."""
    for action, spec in load_complication_action_rules().treatment_actions.items():
        if spec.step_down is None:
            continue
        for country in ("us", "japan"):
            (entry,) = treatment_candidates(action, country)
            orders = protocol_medication_orders(
                entry,
                order_id="ORD-E1-X",
                encounter_id="E1",
                patient_id="P1",
                country=country,
                ordered_datetime=ONSET_ORDER,
                ordered_by="DR1",
                urgency="urgent",
                order_set="",
            )
            course = [o for o in orders if not o.single_dose]
            assert course and all(is_continuous_infusion(o.frequency or "", o.display_name) for o in course), (
                action,
                country,
            )
