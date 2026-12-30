"""Healthcare calendar — generated per year, dispatched on each event's date.

The forward loop (Issue #2169) generates each year's calendar at the year
boundary and queues the events; deliveries dispatched from it register
newborns, who then get their own rest-of-year calendar.

The RNG consumption inside this phase is entirely composed of
``derive_phase_rng(master_seed, PHASE_OUTPATIENT_CAL, …)`` sub-seeds;
no shared global generator is read.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, TypeVar

from clinosim.fired_counters import count
from clinosim.locale.clinic_calendar import clinic_visit_day
from clinosim.locale.i18n import t
from clinosim.modules.immunization.visits import FLU_VISIT_CONDITION
from clinosim.modules.population.condition_follow_up import FOLLOW_UP_CONDITION_TYPE, condition_follow_up_event
from clinosim.modules.population.engine import LifeEvent, generate_healthcare_calendar
from clinosim.seeding import PHASE_OUTPATIENT_CAL, derive_phase_rng
from clinosim.simulator._scheduling_thresholds import (
    MIN_OUTPATIENT_MINUTE_JITTER,
    OUTPATIENT_CALENDAR_VISIT_HOUR,
    OUTPATIENT_LABS_ANNUAL_PROBABILITY,
    OUTPATIENT_LABS_QUARTERLY_PROBABILITY,
    OUTPATIENT_MINUTE_JITTER_MAX_EXCLUSIVE,
    OUTPATIENT_SAME_DAY_GAP_MINUTES,
)
from clinosim.simulator._setup import (
    _HEALTH_SCREENING_VISIT_REASON,
    _HEALTH_SCREENING_VISIT_REASON_FALLBACK,
    _PROTOCOL_VISIT_REASON,
    _activate_cached_person,
    _pediatric_visit_reason,
)
from clinosim.simulator.dialysis_visits import (
    DIALYSIS_PROTOCOL,
    DIALYSIS_VISIT_EVENT,
    dialysis_visit_events,
    session_overlaps_stay,
)
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.outpatient_dept import resolve_outpatient_department
from clinosim.simulator.prescription_supply import note_supply
from clinosim.simulator.record_collect import collect_record
from clinosim.simulator.rehab_courses import REHAB_VISIT_EVENT
from clinosim.simulator.rehab_courses import session_overlaps_stay as rehab_session_overlaps_stay
from clinosim.simulator.screening_visit import screening_visit_spec

if TYPE_CHECKING:
    from clinosim.simulator._dispatch import InpatientStayIndex
    from clinosim.simulator.phases._forward_loop import ForwardContext


_SpecialtyPlan = TypeVar("_SpecialtyPlan", bound=tuple[Any, ...])


def specialty_departments_to_visit(primary_dept: str, specialties: list[_SpecialtyPlan]) -> list[_SpecialtyPlan]:
    """The specialty follow-ups that are separate visits (Issue #2645): one per
    department other than the primary visit's, in order. Each entry is a tuple
    whose second item is its department (``(name, dept)``, or with the routing
    condition code appended, ``(name, dept, code)``, Issue #3659); entries are
    returned unchanged."""
    seen = {primary_dept}
    out: list[_SpecialtyPlan] = []
    for entry in specialties:
        dept = entry[1]
        if dept in seen:
            continue
        seen.add(dept)
        out.append(entry)
    return out


def next_visit_start(previous_end: datetime) -> datetime:
    """Start of the patient's next same-day visit after one ending at ``previous_end``."""
    return previous_end + timedelta(minutes=OUTPATIENT_SAME_DAY_GAP_MINUTES)


def place_outpatient_visit(day_spans: dict, patient_id: str, start: datetime) -> datetime:
    """Start of a visit planned at ``start``: after the patient's previous
    visit that day (outpatient or ED) when they would overlap (Issues #2690,
    #4763). No RNG."""
    spans = day_spans.get((patient_id, start.date()))
    if not spans:
        return start
    return max(start, next_visit_start(max(end for _start, end in spans)))


def visit_clash_end(day_spans: dict, patient_id: str, start: datetime, end: datetime) -> datetime | None:
    """End of the latest visit of the patient's day that the period
    ``start``-``end`` overlaps (periods that only touch do not), else ``None``
    (Issue #4763). No RNG."""
    clashes = [e for s, e in day_spans.get((patient_id, start.date()), ()) if s < end and start < e]
    return max(clashes) if clashes else None


# Calendar events that are clinic visits; an admission (delivery, abortion)
# during a stay is merged into it by the inpatient dispatch instead.
_CLINIC_VISIT_EVENTS = frozenset(
    {"chronic_visit", "pediatric_visit", "chemo_visit", "health_screening", "protocol_visit"}
)


def visit_time_outside_stays(
    stays: InpatientStayIndex, patient_records: list, patient_id: str, visit_time: datetime
) -> datetime | None:
    """``visit_time`` when the patient is not admitted then; otherwise the
    same clock time on the day after discharge (Issue #2996), past any
    further stay; ``None`` while the patient is still admitted at the
    snapshot. No RNG."""
    while (stay := stays.active_at(patient_records, patient_id, visit_time)) is not None:
        discharge = stay.encounters[0].discharge_datetime
        if discharge is None:
            return None
        visit_time = datetime.combine(discharge.date() + timedelta(days=1), visit_time.time())
    return visit_time


def clinic_time_outside_stays(
    stays: InpatientStayIndex, patient_records: list, patient_id: str, visit_time: datetime, country: str
) -> datetime | None:
    """``visit_time`` moved past any stay (Issue #2996) and onto a clinic day
    (Issue #3018), whichever moves are needed; ``None`` while the patient is
    still admitted at the snapshot. No RNG."""
    while True:
        free = visit_time_outside_stays(stays, patient_records, patient_id, visit_time)
        if free is None:
            return None
        held = datetime.combine(clinic_visit_day(free.date(), country, keep_year=False), free.time())
        if held == visit_time:
            return held
        visit_time = held


def clinic_visit_events(events: list[LifeEvent], country: str) -> list[tuple[date, LifeEvent, date | None]]:
    """``(queue day, event, visit day)`` for the year's calendar events: a clinic
    visit planned on a closed day is queued on its clinic day (Issue #3018;
    ``visit day`` is then that day, the event keeps its planned date for its
    RNG key); other events keep their date (``visit day`` ``None``)."""
    out: list[tuple[date, LifeEvent, date | None]] = []
    for ev in events:
        if ev.event_date and ev.event_type in _CLINIC_VISIT_EVENTS:
            held = clinic_visit_day(ev.event_date, country)
            if held != ev.event_date:
                out.append((held, ev, held))
                continue
        out.append((ev.event_date, ev, None))
    return out


def note_visit_span(day_spans: dict, patient_id: str, record: Any) -> None:
    """Remember the period of the visit in ``record`` (outpatient or ED) on
    the day it starts (Issues #2690, #4763). A record without a closed period
    is not remembered."""
    encs = getattr(record, "encounters", None) or []
    start = getattr(encs[0], "admission_datetime", None) if encs else None
    end = getattr(encs[0], "discharge_datetime", None) if encs else None
    if not isinstance(end, datetime):
        return
    if not isinstance(start, datetime):
        start = end
    day_spans.setdefault((patient_id, start.date()), []).append((start, end))


def calendar_events_for_year(population: Any, year: int, ctx: ForwardContext) -> list[LifeEvent]:
    """The year's calendar (chronic follow-up, pediatric, screening, delivery,
    chemo, ...) for everyone in the population at some point of the year.

    Generated at the year boundary by the forward loop (Issue #2169), with the
    same year-keyed sub-RNG as before so streams stay cursor-independent.
    """
    calendar_key = f"{ctx.config.country}|{year:04d}|calendar"
    calendar_rng = derive_phase_rng(ctx.master_seed, PHASE_OUTPATIENT_CAL, calendar_key)
    events = generate_healthcare_calendar(population, year, ctx.config.country, calendar_rng)
    # Issue #4645: the sessions of the persons on maintenance dialysis, drawn
    # from no stream, so no other person's calendar moves.
    events.extend(dialysis_visit_events(population.persons.values(), year, ctx.config.country))
    return events


def newborn_calendar_events(person: Any, year: int, ctx: ForwardContext) -> list[LifeEvent]:
    """Rest-of-year calendar for a person who joined after the year boundary.

    A newborn registered mid-year missed ``calendar_events_for_year``; this
    generates their own year calendar (person-keyed sub-RNG) and keeps the
    events on or after enrollment.
    """
    from clinosim.modules.population.engine import PopulationRegistry

    solo = PopulationRegistry(persons={person.person_id: person})
    key = f"{ctx.config.country}|{year:04d}|calendar|{person.person_id}"
    rng = derive_phase_rng(ctx.master_seed, PHASE_OUTPATIENT_CAL, key)
    events = generate_healthcare_calendar(solo, year, ctx.config.country, rng)
    return [e for e in events if e.event_date and person.is_in_population_at(e.event_date)]


def chemo_visit_spec(protocol_source: str, cycle: int, day: int = 1, recheck: int = 0) -> dict:
    """The follow-up spec of a ``chemo_visit`` of regimen ``protocol_source``
    (``chemo_regimens:<name>``) giving cycle ``cycle`` of its course (Issue #3568):
    the visit follows the regimen's route (oral review, injection, bladder
    instillation, infusion), and a cytotoxic cycle starts with its pre-treatment
    blood count. A regimen that gives drugs on several days of its cycle has a
    visit for each (Issue #4620): the visit of ``day`` gives that day's drugs,
    and starts with the pre-treatment blood count on the days the regimen's
    ``pretreatment_labs_days`` lists (Day 1 only when it states none, Issue #4640). A ``recheck``
    of a delayed Day 1 (Issue #4689) has waited ``recheck`` times the rule's ``recheck_days``
    (``chemo_waited_days``: the marrow has recovered that long, Issue #4687)."""
    from clinosim.locale.loader import chemo_orders_of_day, load_chemo_regimens

    regimen_name = protocol_source.split(":", 1)[1] if ":" in protocol_source else ""
    chemo_data = load_chemo_regimens()
    regimen = (chemo_data.get("regimens") or {}).get(regimen_name) or {}
    route = (chemo_data.get("administration") or {}).get(str(regimen.get("administration") or "iv")) or {}
    regimen = {**regimen, "cycle_orders": chemo_orders_of_day(regimen, day)}
    if day not in (regimen.get("pretreatment_labs_days") or [1]):
        regimen["pretreatment_labs"] = []
    spec: dict = {
        "labs": list(regimen.get("pretreatment_labs") or []),
        "visit_reason": route.get("visit_reason") or {"en": "Chemotherapy infusion"},
        "chemo_regimen_name": regimen_name,
        "chemo_regimen": regimen,
        "chemo_procedure": route.get("procedure") or {},
        "chemo_cycle": cycle,
        "chemo_day": day,
        "chemo_waited_days": recheck * int((regimen.get("count_dose_rule") or {}).get("recheck_days") or 0),
    }
    if spec["labs"]:
        spec["pretreatment"] = dict(chemo_data.get("pretreatment") or {})
    return spec


def _chemo_course_key(event: LifeEvent) -> tuple[str, str, int]:
    return (event.protocol_source, event.disease_id, event.event_date.year)


def chemo_cycle_move(patient: Any, event: LifeEvent) -> date | None:
    """The day a chemotherapy visit of the calendar is due after the cycles of its course moved
    (Issue #4689): its planned day plus the days the course has waited for a delayed Day 1
    (``visit_ledger.chemo_cycle_shift_days``); ``None`` when it has not moved. A re-check is
    already on its day."""
    if event.chemo_recheck:
        return None
    shift = patient.visit_ledger.chemo_cycle_shift_days.get(_chemo_course_key(event), 0)
    return event.event_date + timedelta(days=shift) if shift else None


def chemo_recheck_event(patient: Any, event: LifeEvent, visit_time: datetime) -> LifeEvent | None:
    """The re-check visit of a Day-1 chemotherapy dose the visit just delayed for a low blood count
    (Issue #4689): the same cycle day ``recheck_days`` later, with the course's cycles moved by the
    days waited. ``None`` when the dose was given, or when the re-check falls in the next calendar
    year (that year's calendar starts its own cycles). Draws no randomness."""
    from clinosim.locale.loader import load_chemo_regimens
    from clinosim.modules.order.chemo_count_dose import recheck_days

    if not patient.visit_ledger.chemo_day1_delayed:
        return None
    patient.visit_ledger.chemo_day1_delayed = False
    regimen_name = event.protocol_source.split(":", 1)[-1]
    rule = ((load_chemo_regimens().get("regimens") or {}).get(regimen_name) or {}).get("count_dose_rule") or {}
    days = recheck_days(rule)
    if days <= 0:
        return None
    due = visit_time.date() + timedelta(days=days)
    if due.year != event.event_date.year:
        return None
    shifts = patient.visit_ledger.chemo_cycle_shift_days
    shifts[_chemo_course_key(event)] = shifts.get(_chemo_course_key(event), 0) + days
    count("calendar.chemo_visit.recheck_queued")
    return replace(event, event_date=due, chemo_recheck=event.chemo_recheck + 1)


def dispatch_calendar_event(
    event: LifeEvent, ctx: ForwardContext, visit_day: date | None = None
) -> datetime | LifeEvent | None:
    """Simulate one calendar event on its date (``visit_day`` when it was
    postponed), appending its record(s).

    Issue #2996: a clinic visit dated while the patient is admitted is not
    held; the return value is the time after discharge to dispatch it at
    instead (``None`` otherwise). A visit the stay pushes into the next
    calendar year is dropped: that year's calendar has its own visits.

    Issue #4689: a chemotherapy visit whose cycle has moved (a delayed Day 1)
    is returned as the time it is due; a visit that delayed its Day-1 dose
    returns the re-check event for the forward loop to queue. Issue #4692: a held calendar visit of a
    protocol with a return visit (smoking cessation) returns that visit's event the same way."""
    from clinosim.simulator.engine import _handle_overlap_via_merge

    day = visit_day or event.event_date
    person = ctx.population.get_person(event.person_id)
    if not person or not person.is_in_population_at(day):
        return None

    ev_key = f"{event.person_id}|{event.event_date.isoformat()}|{event.event_type}|{event.disease_id}"
    if event.chemo_recheck:
        # a re-check shares its day with the calendar's next visit of the course
        ev_key += f"|recheck{event.chemo_recheck}"
    ev_rng = derive_phase_rng(ctx.master_seed, PHASE_OUTPATIENT_CAL, ev_key)

    visit_time = datetime(
        day.year,
        day.month,
        day.day,
        OUTPATIENT_CALENDAR_VISIT_HOUR,
        int(ev_rng.integers(MIN_OUTPATIENT_MINUTE_JITTER, OUTPATIENT_MINUTE_JITTER_MAX_EXCLUSIVE)),
    )
    # Issue #4645: an inpatient stay replaces the sessions it covers (the
    # patient is dialysed in hospital); they are not moved to another day.
    if event.event_type == DIALYSIS_VISIT_EVENT and session_overlaps_stay(
        ctx.inpatient_stays, ctx.patient_records, event.person_id, visit_time, ctx.config.country
    ):
        return None
    # Issue #4680: a rehabilitation session a stay covers is not held either.
    if event.event_type == REHAB_VISIT_EVENT and rehab_session_overlaps_stay(
        ctx.inpatient_stays, ctx.patient_records, event.person_id, visit_time, event.disease_id, ctx.config.country
    ):
        return None
    if event.event_type in _CLINIC_VISIT_EVENTS:
        free_time = clinic_time_outside_stays(
            ctx.inpatient_stays, ctx.patient_records, event.person_id, visit_time, ctx.config.country
        )
        if free_time != visit_time:
            if free_time is None or free_time.year != event.event_date.year:
                return None
            return free_time

    patient = _activate_cached_person(
        person,
        as_of_year=event.event_date.year,
        patient_cache=ctx.patient_cache,
        master_seed=ctx.master_seed,
        demo=ctx.demo,
    )
    if event.event_type == "chemo_visit":
        moved = chemo_cycle_move(patient, event)
        if moved is not None and day < moved:
            if moved.year != event.event_date.year:
                return None
            count("calendar.chemo_visit.moved_with_cycle")
            return datetime.combine(moved, visit_time.time())
    # Issue #2690: a patient is in one clinic at a time — a visit that would
    # overlap an earlier same-day visit starts after it (the minute draw above
    # is unchanged, so no stream moves).
    visit_time = place_outpatient_visit(ctx.visit_day_spans, event.person_id, visit_time)

    if event.event_type == "chronic_visit":
        spec = ctx.followup_data.get(event.disease_id, {})
        visit_labs = list(spec.get("labs", []))
        for lab in spec.get("labs_quarterly", []):
            if ev_rng.random() < OUTPATIENT_LABS_QUARTERLY_PROBABILITY and lab not in visit_labs:
                visit_labs.append(lab)
        for lab in spec.get("labs_annual", []):
            if ev_rng.random() < OUTPATIENT_LABS_ANNUAL_PROBABILITY and lab not in visit_labs:
                visit_labs.append(lab)
        from clinosim.modules.monitoring import monitoring_labs_for_patient

        _visit_key = f"{patient.patient_id}:{visit_time.isoformat()}"
        for lab in monitoring_labs_for_patient(patient.current_medications, _visit_key):
            if lab not in visit_labs:
                visit_labs.append(lab)
        merged_spec = dict(spec)
        merged_spec["labs"] = visit_labs
        chronic_dept = resolve_outpatient_department("chronic_followup", event.disease_id, None, ctx.hospital_ops)
        opd_record = _simulate_outpatient_visit(
            patient,
            "chronic_followup",
            visit_time,
            ctx.roster,
            ev_rng,
            chronic_code=event.disease_id,
            followup_spec=merged_spec,
            country=ctx.config.country,
            config=ctx.config,
            department_id=chronic_dept,
        )
    elif event.event_type == "pediatric_visit":
        pedi_dept = resolve_outpatient_department("pediatric_visit", event.disease_id, None, ctx.hospital_ops)
        opd_record = _simulate_outpatient_visit(
            patient,
            "pediatric_visit",
            visit_time,
            ctx.roster,
            ev_rng,
            chronic_code=event.disease_id or "pediatric_visit",
            followup_spec={
                "labs": [],
                "visit_reason": _pediatric_visit_reason(
                    event.disease_id, str(event.protocol_source or "").removeprefix("pediatric:")
                ),
            },
            country=ctx.config.country,
            config=ctx.config,
            department_id=pedi_dept,
        )
    elif event.event_type == "abortion":
        from clinosim.simulator.perinatal import simulate_abortion_encounter

        abortion_records = simulate_abortion_encounter(
            patient=patient,
            visit_date=visit_time,
            discharge_dx=event.disease_id,
            roster=ctx.roster,
            rng=ev_rng,
            country=ctx.config.country,
            config=ctx.config,
            hospital_ops=ctx.hospital_ops,
        )
        for _r in abortion_records:
            _post_hoc_overlap = _handle_overlap_via_merge(
                ctx.inpatient_stays.records_of(ctx.patient_records, _r.patient.patient_id), _r, event.disease_id
            )
            if _post_hoc_overlap is None:
                collect_record(ctx.patient_records, _r)
                note_visit_span(ctx.visit_day_spans, event.person_id, _r)
        return None
    elif event.event_type == "delivery":
        from clinosim.simulator.perinatal import simulate_delivery_encounter

        delivery_records = simulate_delivery_encounter(
            patient=patient,
            visit_date=visit_time,
            roster=ctx.roster,
            rng=ev_rng,
            country=ctx.config.country,
            config=ctx.config,
            hospital_ops=ctx.hospital_ops,
            population_registry=ctx.population,
        )
        if delivery_records:
            mother_rec = delivery_records[0]
            companions = list(delivery_records[1:])
            _post_hoc_overlap = _handle_overlap_via_merge(
                ctx.inpatient_stays.records_of(ctx.patient_records, mother_rec.patient.patient_id),
                mother_rec,
                event.disease_id,
                companions=companions,
            )
            if _post_hoc_overlap is None:
                collect_record(ctx.patient_records, mother_rec)
                # Issue #4764: the supply of the delivery's discharge prescription, read by the visits
                # that renew it, as for any other stay.
                rx = getattr(mother_rec, "discharge_prescription", None)
                stays = getattr(mother_rec, "encounters", None)
                if rx is not None and stays and stays[0].discharge_datetime is not None:
                    ledger = getattr(patient, "visit_ledger", None)
                    note_supply(ledger, rx.items, stays[0].discharge_datetime.date(), replace=True)
            for _r in companions:
                collect_record(ctx.patient_records, _r)
        return None
    elif event.event_type == "chemo_visit":
        chemo_spec = chemo_visit_spec(
            event.protocol_source,
            int(getattr(event, "chemo_cycle", 0) or 0),
            int(getattr(event, "chemo_day", 1) or 1),
            int(getattr(event, "chemo_recheck", 0) or 0),
        )
        chemo_dept = resolve_outpatient_department("chemo_visit", event.disease_id, None, ctx.hospital_ops)
        opd_record = _simulate_outpatient_visit(
            patient,
            "chemo_visit",
            visit_time,
            ctx.roster,
            ev_rng,
            chronic_code=event.disease_id,
            followup_spec=chemo_spec,
            country=ctx.config.country,
            config=ctx.config,
            department_id=chemo_dept,
        )
    elif event.event_type == DIALYSIS_VISIT_EVENT:
        dialysis_dept = resolve_outpatient_department(DIALYSIS_VISIT_EVENT, DIALYSIS_PROTOCOL, None, ctx.hospital_ops)
        # The session runs its protocol (labs, procedure) like a scheduled
        # screening, on a workup stream of its own.
        workup_rng = derive_phase_rng(ctx.master_seed, PHASE_OUTPATIENT_CAL, f"{ev_key}|workup")
        opd_record = _simulate_outpatient_visit(
            patient,
            DIALYSIS_VISIT_EVENT,
            visit_time,
            ctx.roster,
            ev_rng,
            chronic_code=DIALYSIS_PROTOCOL,
            followup_spec=screening_visit_spec(DIALYSIS_PROTOCOL, patient, ctx.config.country, workup_rng),
            country=ctx.config.country,
            config=ctx.config,
            department_id=dialysis_dept,
        )
    elif event.event_type == REHAB_VISIT_EVENT:
        rehab_dept = resolve_outpatient_department(REHAB_VISIT_EVENT, event.disease_id, None, ctx.hospital_ops)
        workup_rng = derive_phase_rng(ctx.master_seed, PHASE_OUTPATIENT_CAL, f"{ev_key}|workup")
        opd_record = _simulate_outpatient_visit(
            patient,
            REHAB_VISIT_EVENT,
            visit_time,
            ctx.roster,
            ev_rng,
            chronic_code=event.disease_id,
            followup_spec=screening_visit_spec(event.disease_id, patient, ctx.config.country, workup_rng),
            country=ctx.config.country,
            config=ctx.config,
            department_id=rehab_dept,
        )
    elif event.event_type == "health_screening":
        screening_id = event.disease_id or "annual_health_screening"
        screening_reason = _HEALTH_SCREENING_VISIT_REASON.get(event.disease_id, _HEALTH_SCREENING_VISIT_REASON_FALLBACK)
        screening_dept = resolve_outpatient_department("health_screening", screening_id, None, ctx.hospital_ops)
        # Issue #2870: the visit runs its own protocol (labs, imaging,
        # procedure, sedation), drawn on a stream of its own so the visit's
        # other draws (staff, vitals) keep theirs.
        workup_rng = derive_phase_rng(ctx.master_seed, PHASE_OUTPATIENT_CAL, f"{ev_key}|workup")
        screening_spec = screening_visit_spec(screening_id, patient, ctx.config.country, workup_rng)
        screening_spec["visit_reason"] = screening_reason
        opd_record = _simulate_outpatient_visit(
            patient,
            "health_screening",
            visit_time,
            ctx.roster,
            ev_rng,
            chronic_code=screening_id,
            followup_spec=screening_spec,
            country=ctx.config.country,
            config=ctx.config,
            department_id=screening_dept,
        )
    elif event.event_type == "protocol_visit":
        # Issue #4679: a visit of a person's attribute (a current smoker, knee
        # OA) runs its own protocol like a screening: its tests, drugs and
        # procedures on a workup stream of its own.
        protocol_id = event.disease_id
        protocol_reason = _PROTOCOL_VISIT_REASON.get(protocol_id, _HEALTH_SCREENING_VISIT_REASON_FALLBACK)
        protocol_dept = resolve_outpatient_department("protocol_visit", protocol_id, None, ctx.hospital_ops)
        workup_rng = derive_phase_rng(ctx.master_seed, PHASE_OUTPATIENT_CAL, f"{ev_key}|workup")
        protocol_spec = screening_visit_spec(protocol_id, patient, ctx.config.country, workup_rng)
        protocol_spec["visit_reason"] = protocol_reason
        # Issue #4692: the return visit of a calendar visit writes no new prescription.
        protocol_spec["return_visit"] = event.condition_type == FOLLOW_UP_CONDITION_TYPE
        opd_record = _simulate_outpatient_visit(
            patient,
            "protocol_visit",
            visit_time,
            ctx.roster,
            ev_rng,
            chronic_code=protocol_id,
            followup_spec=protocol_spec,
            country=ctx.config.country,
            config=ctx.config,
            department_id=protocol_dept,
        )
    else:
        return None

    collect_record(ctx.patient_records, opd_record)
    note_visit_span(ctx.visit_day_spans, event.person_id, opd_record)
    if event.event_type == "chemo_visit":
        return chemo_recheck_event(patient, event, visit_time)
    if event.event_type == "protocol_visit":
        # Issue #4692: the return visit of a calendar visit just held.
        return condition_follow_up_event(event, visit_time.date(), ctx.config.country)

    # Issue #2868: a flu vaccination visit is not a chronic follow-up, so it
    # starts no specialty follow-up (those carried its Z23 reason).
    if event.event_type == "chronic_visit" and event.disease_id != FLU_VISIT_CONDITION:
        from clinosim.locale.loader import department_display, load_specialty_routing
        from clinosim.simulator.hospital_ops import resolve_department
        from clinosim.simulator.outpatient import _specialty_fanout_tick

        # Issue #2270: the visit reason lives on the specialty route
        # (specialty_routing.yaml); an unrouted specialty gets the generic
        # department follow-up wording.
        _specialty_visit_reason = {
            str(r.get("specialty")): r["visit_reason"] for r in load_specialty_routing() if r.get("visit_reason")
        }
        # Issue #2645: a specialty follow-up whose department is the one the
        # patient is already seen in that day is the same visit; one in another
        # department starts after the previous visit ends.
        # Issue #3659: each follow-up carries the condition that routed the
        # patient to it, which codes the visit.
        specialties = [
            (tick.specialty, resolve_department(tick.specialty, ctx.hospital_ops), tick.chronic_code)
            for tick in _specialty_fanout_tick(patient, visit_time)
        ]
        slot_end = opd_record.encounters[0].discharge_datetime if opd_record.encounters else None
        for specialty_name, specialty_dept, specialty_code in specialty_departments_to_visit(chronic_dept, specialties):
            specialty_time = next_visit_start(slot_end) if slot_end else visit_time
            specialty_record = _simulate_outpatient_visit(
                patient,
                "chronic_followup",
                specialty_time,
                ctx.roster,
                ev_rng,
                chronic_code=specialty_code,
                followup_spec={
                    "labs": [],
                    # Issue #3868: a specialty follow-up takes the procedures of
                    # its own condition's block, no other condition's.
                    "fanout": True,
                    "visit_reason": _specialty_visit_reason.get(
                        specialty_name,
                        {
                            "en": t(
                                "module_text.specialty_followup", "en", dept=department_display(specialty_name, "en")
                            ),
                            "ja": t(
                                "module_text.specialty_followup", "ja", dept=department_display(specialty_name, "ja")
                            ),
                        },
                    ),
                },
                country=ctx.config.country,
                config=ctx.config,
                department_id=specialty_dept,
            )
            collect_record(ctx.patient_records, specialty_record)
            note_visit_span(ctx.visit_day_spans, event.person_id, specialty_record)
            if specialty_record.encounters:
                slot_end = specialty_record.encounters[0].discharge_datetime
    return None
