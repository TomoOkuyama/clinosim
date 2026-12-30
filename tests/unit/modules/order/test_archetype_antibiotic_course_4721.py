"""Issues #4717 and #4721: the IV antibiotic a course archetype started ends when the patient has improved,
and the oral step-down is not decided on a day the archetype itself changes the antibiotic."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.order.antibiotic_step_down import load_antibiotic_step_down_rules
from clinosim.modules.order.archetype_antibiotic_course import (
    archetype_changes_course,
    end_course,
    escalation_replaces_course,
    load_archetype_antibiotic_course_rules,
    responding_courses,
)
from clinosim.types.encounter import Order, OrderStatus, OrderType, VitalSignRecord

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 3, 2, 9, 30)


def _order(order_id: str, drug_id: str, at: datetime, **kw) -> Order:
    base = {
        "order_id": order_id,
        "patient_id": "P1",
        "encounter_id": "E1",
        "order_type": OrderType.MEDICATION,
        "display_name": drug_id,
        "ordered_datetime": at,
        "status": OrderStatus.PLACED,
        "route": "IV",
        "drug_id": drug_id,
        "frequency_per_day": 3,
    }
    return Order(**{**base, **kw})


def _stable(day_start: datetime, **kw) -> list[VitalSignRecord]:
    base = {
        "temperature_celsius": 37.0,
        "heart_rate": 80,
        "respiratory_rate": 18,
        "systolic_bp": 120,
        "spo2": 96.0,
        "on_supplemental_oxygen": False,
        "consciousness_level": "A",
    }
    return [VitalSignRecord(recorded_datetime=day_start - timedelta(hours=6), **{**base, **kw})]


def _day(n: int) -> datetime:
    return datetime(2026, 3, 2) + timedelta(days=n)


def test_the_rules_name_an_existing_criteria_set_and_the_minimum_days() -> None:
    rules = load_archetype_antibiotic_course_rules()
    assert rules.criteria in load_antibiotic_step_down_rules().criteria
    assert rules.min_course_days == 4


def test_an_improved_patient_ends_the_archetype_antibiotic_after_the_minimum_days() -> None:
    meropenem = _order("ORD-E1-START-D1-meropene", "meropenem", _day(1))
    assert responding_courses([meropenem], _stable(_day(4)), "E1", _day(4)) == []  # 3 days: too early
    assert responding_courses([meropenem], _stable(_day(5)), "E1", _day(5)) == [meropenem]
    end_course(meropenem, _day(5))
    assert meropenem.administration_end == _day(5)
    assert responding_courses([meropenem], _stable(_day(6)), "E1", _day(6)) == []  # already ended


def test_a_patient_who_has_not_improved_keeps_the_antibiotic() -> None:
    meropenem = _order("ORD-E1-START-D1-meropene", "meropenem", _day(1))
    for kw in ({"temperature_celsius": 38.6}, {"on_supplemental_oxygen": True}, {"consciousness_level": "V"}):
        assert responding_courses([meropenem], _stable(_day(6), **kw), "E1", _day(6)) == []
    assert responding_courses([meropenem], [], "E1", _day(6)) == []  # no reading, no judgement


def test_a_renal_dose_change_keeps_the_link_to_the_started_order() -> None:
    started = _order("ORD-E1-START-D1-meropene", "meropenem", _day(1))
    redose = _order("ORD-E1-RENAL-D2-meropene", "meropenem", _day(2), prior_order_id=started.order_id)
    assert responding_courses([started, redose], _stable(_day(6)), "E1", _day(6)) == [redose]


@pytest.mark.parametrize(
    "kw",
    [
        {"order_id": "ORD-E1-ADM-1-cefazolin"},  # an admission order is the step-down's, not this rule's
        {"route": "PO"},
        {"duration_days": 5},  # a stated course already has its end
        {"single_dose": True},
        {"drug_id": "heparin"},  # not an antibiotic
    ],
)
def test_other_orders_are_not_ended(kw: dict) -> None:
    order = _order(**{"order_id": "ORD-E1-START-D1-meropene", "drug_id": "meropenem", "at": _day(1), **kw})
    assert responding_courses([order], _stable(_day(6)), "E1", _day(6)) == []


def test_a_course_the_archetype_changes_defers_the_step_down() -> None:
    cefazolin = _order("ORD-E1-ADM-1-cefazolin", "cefazolin", _ADMIT)
    mods = {
        "day_3": {
            "stop": ["Cefazolin"],
            "start": {"us": [{"drug_id": "piperacillin_tazobactam", "dose": "4.5g IV q6h"}]},
        }
    }
    assert archetype_changes_course(cefazolin, mods, "US", 3)
    assert archetype_changes_course(cefazolin, mods, "US", 2)  # the archetype day may fire one day early
    assert not archetype_changes_course(cefazolin, mods, "US", 1)
    assert not archetype_changes_course(cefazolin, mods, "US", 4)
    # A start of a drug that does not replace the course, with no stop of it, changes nothing.
    other = {"day_3": {"start": {"us": [{"drug_id": "heparin", "dose": "5000 units SC"}]}}}
    assert not archetype_changes_course(cefazolin, other, "US", 3)
    assert not archetype_changes_course(cefazolin, {}, "US", 3)


def test_a_protocol_escalation_that_replaces_the_course_is_recognised() -> None:
    cefazolin = _order("ORD-E1-ADM-1-cefazolin", "cefazolin", _ADMIT)
    assert escalation_replaces_course(cefazolin, [{"drug_id": "piperacillin_tazobactam", "dose": "4.5g IV q6h"}])
    assert not escalation_replaces_course(cefazolin, [{"drug_id": "heparin"}, {"procedure": "Drainage"}])
    assert not escalation_replaces_course(cefazolin, [])
