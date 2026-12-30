"""Ends the IV antibiotic that a course archetype started once the patient has clearly improved, and
keeps the oral step-down from being decided on a day the archetype itself changes the antibiotic.

An antibiotic started by an archetype (``treatment_modifications.<day>.start``, order id
``ORD-<encounter>-START-D<day>-...``) has no stated length. Each hospital day the patient is judged on
the readings of the 24 hours before (the criteria set of ``reference_data/archetype_antibiotic_course.yaml``,
the clinical-response de-escalation of the Surviving Sepsis Campaign 2021); when they meet it after the
minimum days of treatment the IV order (and its renal dose changes) ends at the day's start
(:func:`responding_courses`, :func:`end_course`). :func:`archetype_changes_course` tells the oral
step-down that the archetype stops the course's antibiotic, or starts one that replaces it, on the day
(or the day after, the archetype's day may shift by one) so it does not switch to oral a day before.
Nothing draws a random number.

See Issues #4717 and #4721.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim.codes.drugs import drug_classes, drug_key
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.disease.localization import archetype_start_entries
from clinosim.modules.order.antibiotic_step_down import (
    _is_admission_order_of,
    load_antibiotic_step_down_rules,
    meets_criteria,
)
from clinosim.modules.order.medication_course import medication_courses
from clinosim.modules.order.step_down import is_step_down_order
from clinosim.modules.order.supersede import class_switch_replacement, drug_supersedes
from clinosim.types.encounter import Order, OrderStatus, OrderType, VitalSignRecord

__all__ = [
    "ArchetypeAntibioticCourseRules",
    "load_archetype_antibiotic_course_rules",
    "archetype_changes_course",
    "end_course",
    "escalation_replaces_course",
    "responding_courses",
]


class ArchetypeAntibioticCourseRules(BaseModel):
    """Schema of ``reference_data/archetype_antibiotic_course.yaml`` (Issue #4721)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    criteria: str = Field(min_length=1)
    min_course_days: int = Field(ge=1)
    id_marker: str = Field(min_length=1)


@cache
def load_archetype_antibiotic_course_rules() -> ArchetypeAntibioticCourseRules:
    """The validated rules; the criteria set must exist in ``antibiotic_step_down.yaml``."""
    rules = ArchetypeAntibioticCourseRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "archetype_antibiotic_course.yaml")
    )
    if rules.criteria not in load_antibiotic_step_down_rules().criteria:
        raise ValueError(f"archetype_antibiotic_course names the unknown criteria set {rules.criteria!r}")
    return rules


def _is_antibiotic(drug_id: str) -> bool:
    return "antibiotic" in drug_classes(drug_id)


def responding_courses(
    orders: Iterable[Order],
    vitals: Iterable[VitalSignRecord],
    encounter_id: str,
    day_start: datetime,
) -> list[Order]:
    """The running IV antibiotic orders that a course archetype started and that the patient's response
    ends at ``day_start``: the latest order of each such course (a renal dose change replaces the
    started order and keeps the link), not ended, not a stated course, not replaced by a class switch,
    after ``min_course_days`` full days of the course and with every reading of the day before meeting
    the criteria set. Draws nothing."""
    rules = load_archetype_antibiotic_course_rules()
    orders = list(orders)
    vitals = list(vitals)
    prefix = f"ORD-{encounter_id}{rules.id_marker}"
    by_id = {o.order_id: o for o in orders}
    ended: list[Order] = []
    for course in medication_courses(orders):
        running = course.orders[-1]
        if (
            course.stop_datetime is not None
            or running.order_type != OrderType.MEDICATION
            or running.status != OrderStatus.PLACED
            or (running.route or "").upper() != "IV"
            or running.single_dose
            or running.administration_end is not None
            or running.duration_days
            or is_step_down_order(running)
            or not _is_antibiotic(course.drug_id)
            or day_start - course.start < timedelta(days=rules.min_course_days)
            or class_switch_replacement(running, orders, until=day_start) is not None
            or not _is_admission_order_of(running, by_id, prefix)
        ):
            continue
        if meets_criteria(rules.criteria, vitals, day_start, oral_intake=True):
            ended.append(running)
    return ended


def end_course(running: Order, day_start: datetime) -> None:
    """The IV order ends at the start of the day on which the patient's response is judged."""
    running.administration_end = day_start
    count("order.archetype_antibiotic_course.ended_on_response")


def archetype_changes_course(
    course: Order,
    treatment_modifications: Mapping[str, Any],
    country: str,
    day: int,
) -> bool:
    """Whether the course archetype stops the antibiotic of ``course`` or starts a drug that replaces it
    on hospital day ``day`` or the day after (an archetype day may fire one day early). Draws nothing."""
    course_drug = course.drug_id or course.display_name or ""
    for d in (day, day + 1):
        mod = treatment_modifications.get(f"day_{d}")
        if not isinstance(mod, dict):
            continue
        if any(drug_key(str(name)) == drug_key(course_drug) for name in mod.get("stop") or []):
            return True
        for med in archetype_start_entries(mod, country):
            new_id = str(med.get("drug_id") or "") if isinstance(med, dict) else ""
            if new_id and drug_supersedes(new_id, course_drug):
                return True
    return False


def escalation_replaces_course(course: Order, escalation_entries: Iterable[Any]) -> bool:
    """Whether one of the protocol's ``drugs.escalation`` entries (the day-3 treatment escalation) is a
    drug that replaces the antibiotic of ``course``; the day loop asks it on the escalation day, when the
    state already says the escalation is due, so the oral step-down is not decided hours before it. The
    entry's own ``probability`` is not read (no draw is made; a drawn-out escalation only defers the
    step-down by a day). Draws nothing."""
    course_drug = course.drug_id or course.display_name or ""
    return any(
        isinstance(e, dict) and e.get("drug_id") and drug_supersedes(str(e["drug_id"]), course_drug)
        for e in escalation_entries
    )
