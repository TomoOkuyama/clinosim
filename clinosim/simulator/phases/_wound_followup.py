"""Generates the wound-check and suture-removal visit after a sutured laceration.

A ``minor_laceration`` ED visit that ordered "Suture closure" or "Skin
staples" tells the patient to return for the removal
(``follow_up_by_closure`` of the protocol, with the advised ``return_days``:
5 days for the face, else 7-10). The visit schedules that return: with the
``attendance`` of the ``wound_care_followup`` protocol's ``scheduled_after``
block the patient attends one ``wound_care_followup`` outpatient visit on the
advised day (a day drawn from the range), held on the next clinic day. Tissue
adhesive needs no removal and schedules nothing.

Attendance, the day in the range and the minute are drawn from the ED slot's
own stream, after the visit; the wound-care visit itself draws on streams keyed
by the ED encounter id, as the post-discharge visit does. The visit is not held
for a person who has left the population or died by then, nor while the person is admitted (the same rules as the
post-discharge visit); a visit after the snapshot is not queued.

Background: see Issue #4682 for the discussion behind this module.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, NamedTuple

import numpy as np

from clinosim.locale.clinic_calendar import clinic_visit_day
from clinosim.modules.encounter.protocol import (
    closure_follow_up_entry,
    ordered_treatment_names,
    scheduled_after,
)
from clinosim.seeding import PHASE_OUTPATIENT_CAL, derive_phase_rng
from clinosim.simulator._scheduling_thresholds import (
    OUTPATIENT_CALENDAR_VISIT_HOUR,
    OUTPATIENT_MINUTE_JITTER_MAX_EXCLUSIVE,
    OUTPATIENT_MINUTE_JITTER_MIN,
)
from clinosim.simulator._setup import _activate_cached_person
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.outpatient_dept import resolve_outpatient_department
from clinosim.simulator.screening_visit import screening_visit_spec
from clinosim.types.output import CIFPatientRecord

if TYPE_CHECKING:
    from clinosim.simulator.phases._forward_loop import ForwardContext

WOUND_CARE_PROTOCOL = "wound_care_followup"
WOUND_CARE_VISIT_TYPE = "wound_care_followup"


class WoundFollowup(NamedTuple):
    """One queued wound-care visit: who, after which ED visit, for which
    closures (protocol treatment names), planned for when."""

    person_id: str
    ed_encounter_id: str
    closures: tuple[str, ...]
    when: datetime


def schedule_wound_followup(
    record: CIFPatientRecord, condition: dict[str, Any], ctx: ForwardContext, rng: np.random.Generator
) -> WoundFollowup | None:
    """The wound-care visit to queue after the ED visit in ``record`` (a visit
    of the protocol ``condition``), or ``None``: another protocol, no removable
    closure ordered, the patient does not attend. Attendance, the day in the
    advised range and the minute are drawn from ``rng``, the ED slot's own stream."""
    rule = scheduled_after(WOUND_CARE_PROTOCOL)
    if condition.get("condition_id") != rule.source_protocol or not record.encounters:
        return None
    from clinosim.simulator.emergency import ed_diagnosis_variant

    encounter = record.encounters[0]
    ordered = ordered_treatment_names(condition, record.orders, str(encounter.encounter_id))
    closures = tuple(c for c in rule.removal_by_closure if c.casefold() in ordered)
    if not closures:
        return None
    variant = ed_diagnosis_variant(condition, str(encounter.encounter_id))
    site = str(variant.get("site") or "") if variant else ""
    entry = closure_follow_up_entry(condition, ordered, site or None)
    days = list(getattr(entry, "return_days", None) or (entry or {}).get("return_days") or [])
    if not days:
        return None
    if rng.random() >= rule.attendance:
        return None
    first, last = int(days[0]), int(days[1])
    gap = int(rng.integers(first, last + 1))
    minute = int(rng.integers(OUTPATIENT_MINUTE_JITTER_MIN, OUTPATIENT_MINUTE_JITTER_MAX_EXCLUSIVE))
    advised: date = encounter.admission_datetime.date() + timedelta(days=gap)
    held = clinic_visit_day(advised, ctx.config.country, keep_year=False)
    when = datetime(held.year, held.month, held.day, OUTPATIENT_CALENDAR_VISIT_HOUR, minute)
    return WoundFollowup(str(record.patient.patient_id), str(encounter.encounter_id), closures, when)


def _visit_reason(closures: tuple[str, ...]) -> dict[str, str]:
    rule = scheduled_after(WOUND_CARE_PROTOCOL)
    reason: dict[str, str] = {}
    for lang in ("en", "ja"):
        removal = rule.removal_joiner[lang].join(rule.removal_by_closure[c][lang] for c in closures)
        reason[lang] = rule.visit_reason[lang].replace("{removal}", removal)
    return reason


def dispatch_wound_followup(item: WoundFollowup, ctx: ForwardContext) -> None:
    """Simulate the wound-care visit on its date (skipped if the person left the
    population or is admitted then)."""
    from clinosim.simulator.phases._healthcare_calendar import note_visit_span, place_outpatient_visit

    person = ctx.population.get_person(item.person_id)
    if not person or not person.in_population_at(item.when.date()):
        return
    if ctx.inpatient_stays.active_at(ctx.patient_records, item.person_id, item.when) is not None:
        return
    patient = _activate_cached_person(
        person,
        as_of_year=item.when.year,
        patient_cache=ctx.patient_cache,
        master_seed=ctx.master_seed,
        demo=ctx.demo,
    )
    key = f"{item.person_id}|{WOUND_CARE_PROTOCOL}|{item.ed_encounter_id}"
    spec = screening_visit_spec(
        WOUND_CARE_PROTOCOL,
        patient,
        ctx.config.country,
        derive_phase_rng(ctx.master_seed, PHASE_OUTPATIENT_CAL, f"{key}|workup"),
    )
    spec["visit_reason"] = _visit_reason(item.closures)
    visit_time = place_outpatient_visit(ctx.visit_day_spans, item.person_id, item.when)
    ctx.patient_records.append(
        _simulate_outpatient_visit(
            patient,
            WOUND_CARE_VISIT_TYPE,
            visit_time,
            ctx.roster,
            derive_phase_rng(ctx.master_seed, PHASE_OUTPATIENT_CAL, key),
            chronic_code=WOUND_CARE_PROTOCOL,
            followup_spec=spec,
            country=ctx.config.country,
            config=ctx.config,
            department_id=resolve_outpatient_department(
                WOUND_CARE_VISIT_TYPE, WOUND_CARE_PROTOCOL, None, ctx.hospital_ops
            ),
        )
    )
    note_visit_span(ctx.visit_day_spans, item.person_id, ctx.patient_records[-1])
