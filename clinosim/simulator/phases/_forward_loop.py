"""The forward simulation loop: each simulated month it advances the population at the year boundary, generates the
monthly life events and the emergency-department visits, and dispatches the queued events in date order.

Each simulated month runs these steps in order:

1. **Year boundary** (January, and the first month of the window):
   ``advance_population`` (aging passes, community mortality, longitudinal
   state), then the year's healthcare calendar is generated and queued.
2. **Monthly life events**: ``generate_monthly_events`` for everyone in the
   population; events that need the hospital are queued.
3. **ED visits**: the month's ED slots are drawn from the persons in the
   population and queued.
4. **Dispatch**: queued events dated in this month are dispatched in date
   order (admissions first on a given day). Dispatching produces new events
   that are queued too:
   - an index admission or readmission queues its post-discharge follow-up,
   - an index admission queues its readmission, when one fires,
   - a delivery registers a newborn, who enrolls at birth-stay discharge and
     gets a rest-of-year calendar.

Because a death is recorded the moment its stay is dispatched, and every
later event is gated on ``is_in_population_at`` its own date, nobody has an
encounter after death; and a person who joins mid-window (a newborn) takes
part in everything from enrollment on.

All draws use event-keyed sub-RNGs (``derive_phase_rng``), so an event's own
randomness depends on the event, not on the order of dispatch.

Background: see Issue #2169 for the discussion behind this module.
"""

from __future__ import annotations

import functools
import heapq
import math
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from itertools import islice
from typing import TYPE_CHECKING, Any

from clinosim import log as sim_log
from clinosim.modules.patient.medication_timeline import note_encounter_medications
from clinosim.modules.population.aging import advance_population
from clinosim.modules.population.engine import LifeEvent, generate_elective_bookings, generate_monthly_events
from clinosim.seeding import PHASE_LIFE_EVENT, derive_phase_rng
from clinosim.simulator._dispatch import InpatientStayIndex, _dispatch_hospital_events, _DispatchState
from clinosim.simulator.phases._preoperative import (
    booked_visit_day,
    hold_preoperative_visit,
    resulted_before_admission,
)
from clinosim.types.encounter import EncounterType
from clinosim.types.output import CIFPatientRecord

if TYPE_CHECKING:
    from clinosim.simulator.phases._ed_slot import EDSlotSampler

# Dispatch order of event kinds that share a timestamp: admissions lead,
# so a death in hospital that day gates the rest.
_KIND_ORDER = {
    "life": 0,
    "readmission": 1,
    "preoperative": 2,
    "calendar": 3,
    "post_discharge": 4,
    "ed": 5,
    "wound_care": 6,
}

#: A scheduled admission is booked this many months before its own month: its pre-operative visit is up to six weeks
#: (the longest lead and the move back to a clinic day) before it (Issue #5211).
_BOOKING_MONTHS_AHEAD = 2


@dataclass
class QueuedEvent:
    """An event waiting in the forward loop's queue: when it happens, its kind and its payload."""

    due_datetime: datetime
    kind: str
    payload: Any


class EventQueue:
    """Date-ordered queue of pending events of every kind."""

    def __init__(self) -> None:
        # Entries are ordered by day, then kind (admissions lead their day),
        # then time, then insertion.
        self._heap: list[tuple[date, int, datetime, int, QueuedEvent]] = []
        self._next_seq = 0

    def push(self, when: datetime | date, kind: str, payload: Any) -> None:
        """Queue an event; ties on day, kind and time keep insertion order."""
        if not isinstance(when, datetime):
            when = datetime(when.year, when.month, when.day)
        seq = self._next_seq
        self._next_seq += 1
        heapq.heappush(self._heap, (when.date(), _KIND_ORDER[kind], when, seq, QueuedEvent(when, kind, payload)))

    def snapshot(self) -> tuple[list[tuple[date, int, datetime, int, QueuedEvent]], int]:
        """A copy of the pending heap and the next sequence number, for saving."""
        return list(self._heap), self._next_seq

    @classmethod
    def restore(cls, heap: list[tuple[date, int, datetime, int, QueuedEvent]], next_seq: int) -> EventQueue:
        """Rebuild a queue from a ``snapshot()``; pops and pushes continue its order."""
        queue = cls()
        queue._heap = list(heap)
        heapq.heapify(queue._heap)
        queue._next_seq = next_seq
        return queue

    def pop_through(self, last_day: date) -> Iterator[QueuedEvent]:
        """Yield events dated on or before ``last_day``, including ones pushed meanwhile."""
        while self._heap and self._heap[0][0] <= last_day:
            yield heapq.heappop(self._heap)[-1]


def monthly_ed_slot_count(n_persons: int, rate_per_1000_person_years: float, carry: float) -> tuple[int, float]:
    """ED slots for one month and the fractional remainder to carry forward."""
    expected = carry + n_persons * rate_per_1000_person_years / 1000 / 12
    n = math.floor(expected + 1e-9)  # absorb float error so whole totals are not lost
    return n, expected - n


@dataclass
class ForwardContext:
    """Run-wide state shared by every phase of the forward loop."""

    config: Any
    master_seed: int
    population: Any
    patient_records: list[CIFPatientRecord]
    patient_cache: dict
    prev_admission_cache: dict
    hospital_state: Any
    hospital_ops: dict[str, Any]
    beds_total: int
    inpatient_departments: Any
    protocols: dict[str, Any]
    healthcare: Any
    roster: Any
    demo: dict[str, Any]
    followup_data: dict[str, Any]
    country_key: str
    window: tuple[date, date]
    # The end day: the loop stops here, but events after it stay queued.
    stop_date: date
    dispatch_state: _DispatchState = field(default_factory=_DispatchState)
    # Issues #2690, #4763: the periods of each patient's outpatient and ED
    # visits per day, so a later same-day visit (another calendar event, a
    # post-discharge follow-up, an ED visit) is held clear of them instead of
    # overlapping.
    visit_day_spans: dict = field(default_factory=dict)
    # Issue #2996: inpatient stays by patient, so a calendar clinic visit
    # dated inside a stay is postponed until after discharge.
    inpatient_stays: InpatientStayIndex = field(default_factory=InpatientStayIndex)
    # Persons already enrolled in the calendar; filled by run_forward_loop.
    known_persons: set[str] = field(default_factory=set)
    n_life_events: int = 0
    n_hospital_events: int = 0
    # The forward loop's event queue and ED slot sampler, kept so a later
    # pass can continue from them.
    queue: EventQueue | None = None
    ed_sampler: EDSlotSampler | None = None
    # Of a resumed run that reads patients on demand: called with a person before any event of theirs is dispatched, so
    # that their records, profiles and visit times are in the lists above.
    load_patient: Callable[[str], None] | None = None


def _person_of(item: QueuedEvent) -> str:
    """The person a queued event belongs to. An event works with this person's data and with new patients only."""
    payload = item.payload
    if item.kind == "post_discharge":
        return str(payload[0].patient.patient_id)
    if type(payload) is tuple:  # a calendar event with its visit day; an ED slot is a named tuple, not this
        payload = payload[0]
    return str(payload.person_id)


def _not_yet_enrolled(persons: dict[str, Any], known_persons: set[str]) -> list[str]:
    """The persons added since the last call (newborns), in the order they were added (Issue #5156).

    This is asked after every event, so it must not walk the population: ``persons`` only ever gains entries, at its
    end, and ``known_persons`` holds only ids of ``persons``, so the new ones are the last ``len - len`` keys.
    """
    added = len(persons) - len(known_persons)
    if not added:
        return []
    return list(islice(reversed(persons), added))[::-1]


def _months_ahead(year: int, month: int, n: int) -> tuple[int, int]:
    total = year * 12 + month - 1 + n
    return total // 12, total % 12 + 1


def _month_last_day(year: int, month: int) -> date:
    import calendar

    return date(year, month, calendar.monthrange(year, month)[1])


def run_forward_loop(ctx: ForwardContext, months: list[tuple[int, int]], *, resume_from: date | None = None) -> None:
    """Advance the whole simulation through ``months`` (in order).

    With ``resume_from`` the loop continues a restored run from that day: ``ctx.queue`` and ``ctx.ed_sampler``
    are used as restored (both must be set), the population is not enrolled again, and when ``resume_from`` is
    not the first of its month the first month is not drawn again (the saved queue already holds its events),
    only dispatched through its end. Year-start work then runs only for a January month that is drawn.
    """
    from clinosim.simulator.phases._ed_slot import EDSlotSampler, dispatch_ed_slot
    from clinosim.simulator.phases._healthcare_calendar import (
        calendar_events_for_year,
        clinic_visit_events,
        dispatch_calendar_event,
        newborn_calendar_events,
    )
    from clinosim.simulator.phases._post_discharge import dispatch_post_discharge, schedule_post_discharge
    from clinosim.simulator.phases._readmission import dispatch_readmission, schedule_readmission
    from clinosim.simulator.phases._wound_followup import dispatch_wound_followup
    from clinosim.simulator.rehab_courses import rehab_visit_events

    t0 = time.perf_counter()
    if resume_from is None:
        ctx.queue = EventQueue()
        ctx.ed_sampler = EDSlotSampler(ctx)
        ctx.known_persons.update(ctx.population.persons)
    elif ctx.queue is None or ctx.ed_sampler is None:
        raise ValueError("resume_from needs a context with its restored queue and ED sampler")
    queue = ctx.queue
    ed_sampler = ctx.ed_sampler
    known_persons = ctx.known_persons

    def is_after_start(when: date) -> bool:
        return ctx.window[0] <= when

    def queue_inpatient_followups(record: CIFPatientRecord, *, index_stay: bool) -> None:
        if not record.encounters or record.encounters[0].encounter_type != EncounterType.INPATIENT:
            return
        followup = schedule_post_discharge(record, ctx)
        if followup is not None and is_after_start(followup.date()):
            queue.push(followup, "post_discharge", (record, followup))
        if index_stay:
            # Issue #4680: a home discharge after a qualifying stay may start a
            # course of outpatient rehabilitation sessions.
            for session in rehab_visit_events(record, ctx.config.country, ctx.master_seed):
                if is_after_start(session.event_date):
                    queue.push(session.event_date, "calendar", session)
            re_event = schedule_readmission(record, ctx)
            if re_event is not None and is_after_start(re_event.event_date):
                queue.push(re_event.event_date, "readmission", re_event)

    def enroll_new_persons(year: int) -> None:
        for pid in _not_yet_enrolled(ctx.population.persons, known_persons):
            known_persons.add(pid)
            newborn_events = newborn_calendar_events(ctx.population.persons[pid], year, ctx)
            for day, ev, visit_day in clinic_visit_events(newborn_events, ctx.config.country):
                if is_after_start(day):
                    queue.push(day, "calendar", (ev, visit_day) if visit_day else ev)

    def queue_bookings(year: int, month: int) -> None:
        booked = generate_elective_bookings(
            ctx.population,
            year,
            month,
            ctx.master_seed,
            country=ctx.config.country,
            inpatient_departments=ctx.inpatient_departments,
        )
        for ev in booked:
            if not is_after_start(ev.event_date):
                continue
            ctx.n_life_events += 1
            queue.push(ev.event_date, "life", ev)
            day = booked_visit_day(ev.person_id, ev.event_date, master_seed=ctx.master_seed, country=ctx.config.country)
            if day is not None and is_after_start(day):
                queue.push(day, "preoperative", ev)

    for i, (year, month) in enumerate(months):
        # A resumed first month that starts inside the month was drawn by the earlier run.
        drawn = not (resume_from is not None and i == 0 and resume_from.day != 1)
        month_rng = derive_phase_rng(ctx.master_seed, PHASE_LIFE_EVENT, f"{year:04d}-{month:02d}")
        if drawn and (month == 1 or (i == 0 and resume_from is None)):
            advance_population(ctx.population, year, ctx.config.country, window_start=ctx.window[0], rng=month_rng)
            year_events = calendar_events_for_year(ctx.population, year, ctx)
            for day, ev, visit_day in clinic_visit_events(year_events, ctx.config.country):
                if day and is_after_start(day):
                    queue.push(day, "calendar", (ev, visit_day) if visit_day else ev)
            ed_sampler.refresh_population_shares()

        if drawn:
            monthly = generate_monthly_events(
                ctx.population,
                year,
                month,
                month_rng,
                country=ctx.config.country,
                inpatient_departments=ctx.inpatient_departments,
            )
            monthly = [e for e in monthly if not e.event_date or is_after_start(e.event_date)]
            ctx.n_life_events += len(monthly)
            for ev in monthly:
                if ev.requires_hospital:
                    queue.push(ev.event_date, "life", ev)

            # A fresh run books its first months at once; every later month books one more, so a resumed run,
            # whose saved queue already holds the earlier bookings, books the same months as one long run.
            first = resume_from is None and i == 0
            for ahead in range(0 if first else _BOOKING_MONTHS_AHEAD, _BOOKING_MONTHS_AHEAD + 1):
                queue_bookings(*_months_ahead(year, month, ahead))

            for slot in ed_sampler.slots_for_month(year, month):
                if is_after_start(slot.slot_datetime.date()):
                    queue.push(slot.slot_datetime, "ed", slot)

        for item in queue.pop_through(min(_month_last_day(year, month), ctx.stop_date)):
            if ctx.load_patient is not None:
                ctx.load_patient(_person_of(item))
            n_before = len(ctx.patient_records)
            if item.kind == "life":
                ctx.n_hospital_events += 1
                _dispatch_one_life_event(item.payload, ctx)
                for record in ctx.patient_records[n_before:]:
                    queue_inpatient_followups(record, index_stay=not record.is_readmission)
            elif item.kind == "preoperative":
                hold_preoperative_visit(item.payload, ctx)
            elif item.kind == "readmission":
                readmitted = dispatch_readmission(item.payload, ctx)
                if readmitted is not None:
                    queue_inpatient_followups(readmitted, index_stay=False)
            elif item.kind == "post_discharge":
                index_record, followup_time = item.payload
                dispatch_post_discharge(index_record, followup_time, ctx)
            elif item.kind == "calendar":
                event, visit_day = item.payload if isinstance(item.payload, tuple) else (item.payload, None)
                outcome = dispatch_calendar_event(event, ctx, visit_day=visit_day)
                if isinstance(outcome, LifeEvent):
                    # Issue #4689: the re-check of a delayed chemotherapy dose.
                    if is_after_start(outcome.event_date):
                        queue.push(outcome.event_date, "calendar", outcome)
                elif outcome is not None and is_after_start(outcome.date()):
                    queue.push(outcome, "calendar", (event, outcome.date()))
            elif item.kind == "ed":
                wound_visit = dispatch_ed_slot(item.payload, ed_sampler)
                if wound_visit is not None and is_after_start(wound_visit.visit_datetime.date()):
                    queue.push(wound_visit.visit_datetime, "wound_care", wound_visit)
            elif item.kind == "wound_care":
                dispatch_wound_followup(item.payload, ctx)
            # Issue #3199: the medications each new record's patient takes
            # from its end on, for readers that need them as of a day.
            for record in ctx.patient_records[n_before:]:
                note_encounter_medications(record)
            enroll_new_persons(year)

        print(
            f"  {year:04d}-{month:02d}: {len(ctx.patient_records)} records, "
            f"{ctx.n_hospital_events} hospital events (concurrent={ctx.dispatch_state.concurrent_patients}, "
            f"bed_occ={ctx.hospital_state.bed_occupancy:.0%})",
            flush=True,
        )
        sim_log.info(
            "engine",
            "forward_progress",
            month=f"{year:04d}-{month:02d}",
            records=len(ctx.patient_records),
            hospital_events=ctx.n_hospital_events,
            concurrent=ctx.dispatch_state.concurrent_patients,
            bed_occupancy=round(ctx.hospital_state.bed_occupancy, 3),
        )

    sim_log.info(
        "engine",
        "forward_loop_done",
        elapsed_s=round(time.perf_counter() - t0, 3),
        records=len(ctx.patient_records),
        life_events=ctx.n_life_events,
        hospital_events=ctx.n_hospital_events,
        ed_slots=ed_sampler.n_slots,
        peak_concurrent=ctx.dispatch_state.concurrent_patients,
    )


def _dispatch_one_life_event(event: LifeEvent, ctx: ForwardContext) -> None:
    _dispatch_hospital_events(
        events=[event],
        state=ctx.dispatch_state,
        patient_records=ctx.patient_records,
        patient_cache=ctx.patient_cache,
        prev_admission_cache=ctx.prev_admission_cache,
        population=ctx.population,
        hospital_state=ctx.hospital_state,
        hospital_ops=ctx.hospital_ops,
        beds_total=ctx.beds_total,
        protocols=ctx.protocols,
        healthcare=ctx.healthcare,
        roster=ctx.roster,
        config=ctx.config,
        master_seed=ctx.master_seed,
        demo=ctx.demo,
        inpatient_stays=ctx.inpatient_stays,
        # Issue #4681: an elective admission has a visit before it, held first so
        # the stay can reuse its results (Issue #4701).
        before_stay=functools.partial(resulted_before_admission, ctx=ctx),
    )
