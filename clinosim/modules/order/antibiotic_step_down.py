"""Decides the in-hospital switch of an antibiotic course from intravenous to oral: each hospital day
the patient is judged against the step-down criteria, and when they are met the oral drug is
ordered and, once the drug-safety gate accepts it, the intravenous course ends and the oral drug is
first given at its next dose slot. It sets the antibiotic orders and administrations of generated
stays.

A ``drugs.first_line`` entry of a disease protocol, or a ``drugs.antibiotics_if_infectious`` entry
(a course that a course archetype starts), may carry ``step_down_criteria`` (a criteria
set of ``reference_data/antibiotic_step_down.yaml``) and ``step_down`` (the ``drug_id`` of a
``drugs.discharge_oral`` entry of the same country); a companion IV antibiotic of the same
regimen carries ``stop_with_step_down`` (it ends with the course, without an oral drug of its
own). At the start of each hospital day the patient is judged on the readings of the hours
before (:func:`criteria_met`); when they meet the criteria, the oral drug is ordered
(:func:`step_down_orders`) and, once the drug-safety gate has accepted it, the IV course ends
and the oral drug is first given at its first dose slot of the day (:func:`end_iv_course`),
the switch of #4113 (``-STEPDOWN`` order, ``administration_start``, ``first_dose_at_start``). The
discharge prescription continues the days of the oral course left (``step_down_days_left``).
Nothing draws a random number.

See Issue #4112.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, time, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.order.mar_schedule import admin_hours_from_frequency
from clinosim.modules.order.medication_course import running_order
from clinosim.modules.order.step_down import STEP_DOWN_ORDER_ID_SUFFIX, is_step_down_order, step_down_entry
from clinosim.modules.order.supersede import class_switch_replacement
from clinosim.types.encounter import Order, OrderStatus, OrderType, VitalSignRecord

__all__ = [
    "AntibioticStepDownRules",
    "StepDownCriteria",
    "load_antibiotic_step_down_rules",
    "meets_criteria",
    "end_iv_course",
    "step_down_courses",
    "step_down_orders",
]


_REDUCED_LEVELS = frozenset({"V", "P", "U"})


class StepDownCriteria(BaseModel):
    """One criteria set; a ``None`` limit is not a criterion."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    temperature_max_celsius: float | None = Field(default=None, gt=30)
    max_heart_rate: int | None = Field(default=None, gt=0)
    max_respiratory_rate: int | None = Field(default=None, gt=0)
    min_systolic_bp: int | None = Field(default=None, gt=0)
    min_spo2: float | None = Field(default=None, gt=0, le=100)
    room_air: bool = False
    alert_required: bool = True

    @model_validator(mode="after")
    def _room_air_needs_saturation(self) -> StepDownCriteria:
        if self.room_air and self.min_spo2 is None:
            raise ValueError("room_air qualifies the oxygen saturation criterion: min_spo2 is missing")
        return self


class AntibioticStepDownRules(BaseModel):
    """Schema of ``reference_data/antibiotic_step_down.yaml`` (Issue #4112)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    min_hospital_day: int = Field(ge=1)
    observation_hours: int = Field(ge=1)
    criteria: dict[str, StepDownCriteria] = Field(min_length=1)


@cache
def load_antibiotic_step_down_rules() -> AntibioticStepDownRules:
    """The validated antibiotic step-down rules."""
    return AntibioticStepDownRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "antibiotic_step_down.yaml")
    )


def _reading_meets(v: VitalSignRecord, c: StepDownCriteria) -> bool:
    """Whether one reading meets the criteria; a value not measured does not fail a limit."""
    checks = (
        (c.temperature_max_celsius, v.temperature_celsius, lambda x, lim: x <= lim),
        (c.max_heart_rate, v.heart_rate, lambda x, lim: x <= lim),
        (c.max_respiratory_rate, v.respiratory_rate, lambda x, lim: x <= lim),
        (c.min_systolic_bp, v.systolic_bp, lambda x, lim: x >= lim),
        (c.min_spo2, v.spo2, lambda x, lim: x >= lim),
    )
    if any(limit is not None and value is not None and not ok(value, limit) for limit, value, ok in checks):
        return False
    if c.room_air and v.on_supplemental_oxygen:
        return False
    # An AVPU level of V, P or U is a reduced level; a reading that records none (a monitor-only row) is not.
    return not (c.alert_required and v.consciousness_level in _REDUCED_LEVELS)


def meets_criteria(
    criteria_key: str,
    vitals: Iterable[VitalSignRecord],
    day_start: datetime,
    *,
    oral_intake: bool,
) -> bool:
    """Whether the patient meets the criteria set ``criteria_key`` at ``day_start``: able to
    take oral intake (an oral diet in force, not nil by mouth) and every reading of the
    ``observation_hours`` before ``day_start`` meets the criteria (at least one reading)."""
    rules = load_antibiotic_step_down_rules()
    since = day_start - timedelta(hours=rules.observation_hours)
    recent = [v for v in vitals if since <= v.recorded_datetime < day_start]
    if not oral_intake or not recent:
        return False
    return all(_reading_meets(v, rules.criteria[criteria_key]) for v in recent)


#: The drug blocks whose entries may name a step-down, each with where its IV course comes from:
#: the admission orders (``first_line``) or a course archetype's start (the reference list
#: ``antibiotics_if_infectious``, Issue #4716).
_STEP_DOWN_BLOCKS = ("first_line", "antibiotics_if_infectious")


def _entries(drugs: Mapping[str, Any], country: str, block_name: str) -> list[dict[str, Any]]:
    block = drugs.get(block_name)
    entries = block.get(country.lower(), []) if isinstance(block, dict) else []
    if isinstance(entries, dict):
        entries = [entries]
    return [e for e in entries if isinstance(e, dict)]


def _course_prefix(block_name: str, encounter_id: str) -> str:
    """The order-id prefix of the courses a block's entries stand for."""
    if block_name == "first_line":
        return f"ORD-{encounter_id}-ADM-"
    # Imported here: that module imports the criteria of this one.
    from clinosim.modules.order.archetype_antibiotic_course import load_archetype_antibiotic_course_rules

    return f"ORD-{encounter_id}{load_archetype_antibiotic_course_rules().id_marker}"


def _is_admission_order_of(order: Order, by_id: Mapping[str, Order], prefix: str) -> bool:
    """Whether ``order`` is an order with the id ``prefix`` (an admission order) or follows one through
    ``prior_order_id`` (a renal dose change replaces a running order and keeps the link)."""
    seen: set[str] = set()
    while order.order_id not in seen:
        if order.order_id.startswith(prefix):
            return True
        seen.add(order.order_id)
        nxt = by_id.get(order.prior_order_id)
        if nxt is None:
            return False
        order = nxt
    return False


def _running_iv_of(orders: list[Order], drug_id: str, prefix: str, at: datetime) -> Order | None:
    """The IV order that still gives ``drug_id`` (the latest of its course, no stop marker after
    it) when it is a course with the id ``prefix``: not ended (``administration_end``), not single-dose, and not
    replaced by a class switch before ``at`` (an escalation: the supersede pass ends it after the stay)."""
    running = running_order(orders, drug_id)
    if (
        running is None
        or running.order_type != OrderType.MEDICATION
        or running.status != OrderStatus.PLACED
        or (running.route or "").upper() != "IV"
        or running.single_dose
        or running.administration_end is not None
        or is_step_down_order(running)
        or class_switch_replacement(running, orders, until=at) is not None
    ):
        return None
    return running if _is_admission_order_of(running, {o.order_id: o for o in orders}, prefix) else None


def step_down_courses(
    orders: Iterable[Order], drugs: Mapping[str, Any], country: str, encounter_id: str, at: datetime
) -> tuple[list[tuple[Order, dict[str, Any]]], list[Order]]:
    """The running IV courses of the stay that await a criteria-driven step-down (the admission
    orders of ``first_line`` entries and the courses a course archetype started of
    ``antibiotics_if_infectious`` entries):
    ``(order, its protocol entry)`` for each entry with ``step_down_criteria`` and ``step_down``,
    and the running orders of an entry with ``stop_with_step_down`` (the same regimen's other
    IV antibiotic). A course is the latest order of its drug that no stop marker ended (a
    stopped or escalated antibiotic is not stepped down) at ``at``; none once the oral drug was ordered."""
    orders = list(orders)
    courses: list[tuple[Order, dict[str, Any]]] = []
    companions: list[Order] = []
    for block_name, entry in ((b, e) for b in _STEP_DOWN_BLOCKS for e in _entries(drugs, country, b)):
        wants_oral = bool(entry.get("step_down_criteria") and entry.get("step_down"))
        if not (wants_oral or entry.get("stop_with_step_down")):
            continue
        if wants_oral and any(is_step_down_order(o) and o.drug_id == entry["step_down"] for o in orders):
            continue
        running = _running_iv_of(orders, str(entry.get("drug_id")), _course_prefix(block_name, encounter_id), at)
        if running is None:
            continue
        if wants_oral:
            courses.append((running, entry))
        else:
            companions.append(running)
    return courses, companions


def step_down_orders(
    course: Order,
    entry: dict[str, Any],
    drugs: Mapping[str, Any],
    country: str,
    day_start: datetime,
    *,
    encounter_id: str,
    patient_id: str,
    ordered_by: str,
) -> list[Order]:
    """The oral step-down order(s) of ``course`` for the decision at ``day_start``, not yet placed:
    the oral drug's first dose is its first slot of that day (``administration_start``,
    ``first_dose_at_start``); it replaces the course (``prior_order_id``) and takes its id plus
    ``-STEPDOWN``. Draws nothing."""
    from clinosim.modules.order.engine import protocol_medication_orders

    oral_spec = step_down_entry(drugs, country, str(entry["step_down"]))
    if oral_spec is None:
        raise ValueError(f"no discharge_oral entry for step_down {entry['step_down']!r}")
    oral = protocol_medication_orders(
        oral_spec,
        order_id=f"{course.order_id}{STEP_DOWN_ORDER_ID_SUFFIX}",
        encounter_id=encounter_id,
        patient_id=patient_id,
        country=country,
        ordered_datetime=day_start,
        ordered_by=ordered_by,
        urgency="routine",
        order_set=course.order_set,
    )
    for o in oral:
        hours = admin_hours_from_frequency(int(o.frequency_per_day or 1))
        o.administration_start = datetime.combine(day_start.date(), time()) + timedelta(hours=hours[0])
        o.first_dose_at_start = True
        o.prior_order_id = course.order_id
        count("order.antibiotic_step_down.oral_ordered")
    return oral


def end_iv_course(course: Order, oral: Order) -> None:
    """The IV course runs until the oral drug's first dose (``administration_end``)."""
    assert oral.administration_start is not None
    course.administration_end = oral.administration_start
    count("order.antibiotic_step_down.switched")


def end_companion_course(companion: Order, switch: datetime) -> None:
    """A companion IV antibiotic ends with the course, without an oral drug of its own."""
    companion.administration_end = switch
    count("order.antibiotic_step_down.companion_ended")
