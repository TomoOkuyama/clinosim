"""Generates the daily medication administration record (MAR) of the inpatient orders: the scheduled
slots of each order's frequency, the first dose given off the schedule and the drug-safety hold
checks. The renal dose of an antibiotic is decided when the order is placed, so the MAR only charts
it. It writes the MedicationAdministration records of the generated output.

``generate_mar`` gives the MedicationAdministration records of one hospital
day for the placed medication orders: the scheduled slots of each order's
frequency, the first dose given off the schedule and the hold checks of
``drug_safety.mar_holds``; an antibiotic's renal dose is decided when the order
is placed (``renal_placement``, Issue #4179), so it charts the order as placed
and changes no dose. It moved
verbatim from ``clinosim/simulator/medication_pipeline.py`` (the schedule
helpers it uses moved to ``mar_schedule.py`` in Issue #4208). Its only draw
from ``rng`` is the staff assignment. The refusal and the timing jitter are
hashes of the administration, not draws: the renal dose review charts an order
alone to read its dose times (``renal_placement._doses_at``) and those times must
equal the ones the stay's MAR charts (Issue #2815).

See Issue #4206.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np

from clinosim import determinism
from clinosim.codes.drugs import drug_ref, get_drug
from clinosim.fired_counters import count
from clinosim.modules.drug_safety.hyperkalemia import PotassiumHold
from clinosim.modules.drug_safety.mar_holds import MarHolds, mar_hold_flags, mar_hold_reason
from clinosim.modules.drug_safety.sodium_hold import SodiumCourse
from clinosim.modules.drug_safety.vasoactive_hold import vasoactive_hold_reason, vasoactive_infusions
from clinosim.modules.order._mar_thresholds import (
    MAR_JITTER_MEAN_MINUTES,
    MAR_JITTER_STD_MINUTES,
    MAR_PATIENT_REFUSAL_PROBABILITY,
    MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC,
)
from clinosim.modules.order.mar_schedule import (
    admin_hours_from_frequency,
    anchored_dose_times,
    first_dose_delay_min,
    first_dose_spacing_sec,
    given_dose_text,
    is_triggered_prn,
    no_amount_dose_text,
    start_day,
)
from clinosim.modules.order.mar_schedule import (
    first_dose_time as _first_dose_time,
)
from clinosim.modules.order.pediatric_dose import ChildDosing
from clinosim.modules.order.route import determine_route
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.modules.renal.aki_response import AkiCourse, LactateCourse
from clinosim.modules.staff.engine import FALLBACK_NURSE_ID, StaffRoster, assign_staff
from clinosim.types.encounter import MedicationAdministration, Order, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile

__all__ = ["earliest_dose_time", "generate_mar"]


def earliest_dose_time(order: Order, admission_datetime: datetime, dose_floor: datetime | None = None) -> datetime:
    """The earliest time a dose of ``order`` is given (Issue #3311): its order
    time (the admission when it has none), not before ``dose_floor`` (the ED
    arrival of a patient admitted through the ED, Issue #3434; the admission
    when ``None``). The renal dose of an antibiotic is decided for a first
    dose at this time, when the order is placed (Issue #4179)."""
    return max(getattr(order, "ordered_datetime", None) or admission_datetime, dose_floor or admission_datetime)


def generate_mar(
    patient: PatientProfile,
    orders: list[Order],
    day: int,
    admission_datetime: datetime,
    *,
    department: str = "internal_medicine",
    roster: StaffRoster,
    rng: np.random.Generator,
    potassium_hold: PotassiumHold | None = None,
    child: ChildDosing | None = None,
    aki: AkiCourse | None = None,
    dose_floor: datetime | None = None,
    lactate: LactateCourse | None = None,
    sodium: SodiumCourse | None = None,
) -> list[MedicationAdministration]:
    """Generate MAR entries for medication orders on this day.

    An antibiotic order's renal dose (Issue #3638) is decided when the order is
    placed (``renal_placement.decide_renal_dose_at_placement``, Issue #4179);
    the MAR gives the order's dose and interval as placed. Where the label
    fixes the first dose (``Order.renal_first_dose``, Issue #3961), that dose
    is given first, on the order's first day.

    ``lactate`` (Issue #3539): metformin doses are held while the latest lactate
    resulted before the dose is at or above the hold threshold, with their own
    reason (it takes precedence over the AKI reason when both apply).

    ``sodium`` (Issue #5346): thiazide doses are held while the latest sodium
    resulted before the dose is below the low-sodium level.

    ``dose_floor`` (Issue #3434): the earliest time a dose can be given, the
    ED arrival of a patient admitted through the ED, whose work-up drugs are
    ordered in the ED and first given from the order; the admission time when
    ``None``.

    ``child`` (Issue #3004): a minor's ``(age in months, weight at admission)``
    (``child_dosing``); a per-kg dose is given per kg of that weight. The
    orders are dosed by weight when they are placed
    (``dose_placement.decide_dose_at_placement``, Issue #4340); the MAR only
    charts them.

    ``potassium_hold`` (Issue #2981): doses of a drug held for hyperkalemia
    (ACE inhibitors, ARBs, potassium-sparing diuretics) scheduled at or after
    the potassium result are recorded as held; digoxin only while the latest
    potassium before the dose is at or above the threshold. The reason is the
    latest potassium before the dose (Issue #3232).

    ``aki`` (Issue #3281): doses of an NSAID, ACE inhibitor / ARB, thiazide or
    potassium-sparing diuretic or metformin are held while the latest
    creatinine before the dose meets the KDIGO AKI definition.

    Antihypertensives, beta-blockers, diuretics and nitrates are held while a
    vasopressor or inotrope infusion runs (``vasoactive_hold_reason``, Issue
    #3233). The vital-sign hold parameters are not applied here: the caller
    applies them with ``apply_vital_holds`` once the vital signs recorded
    before each dose are known.
    """
    from clinosim.modules.order.engine import dosing_interval_days, enrich_medication_order

    mars: list[MedicationAdministration] = []

    # DISCONTINUE orders describe a treatment
    # STOP event, not an administration. `daily_loop._apply_treatment_modifier`
    # emits them as `Order(order_type=MEDICATION, display_name="DISCONTINUE: X",
    # status=PLACED)` for downstream visibility, but rendering them as
    # MedicationAdministration produces phantom "administrations" with
    # neither dose nor rate (dosage.text = "SC", dose.value absent) — 1,005
    # such MAs on a US p=10000 seed=300 run (Ampicillin/Sulbactam 544,
    # Piperacillin/Tazobactam 324, Ceftriaxone 103; all reported as F4
    # empty-dose AND IV-drug-with-SC-route defects). The FHIR way to represent a stop is
    # `MedicationRequest.status="stopped"` on the parent Rx, NOT a MAR.
    # Filter here so the downstream MAR builder never sees these orders.
    count(
        "stop_marker.generate_mar.marker_skipped",
        when=any(is_stop_marker(o) for o in orders),
    )
    med_orders = [
        o
        for o in orders
        if o.order_type == OrderType.MEDICATION and o.status == OrderStatus.PLACED and not is_stop_marker(o)
    ]
    # Ensure medication orders are enriched (idempotent) so MAR can use structured dose
    for o in med_orders:
        enrich_medication_order(o)
    child_weight = child.weight_kg if child else None
    nurse_id = assign_staff("medication_administration", department, roster, rng).get(
        "administering_nurse", FALLBACK_NURSE_ID
    )

    holds = MarHolds(
        infusions=vasoactive_infusions(med_orders),
        vasoactive_rule=vasoactive_hold_reason,
        potassium=potassium_hold,
        aki=aki,
        lactate=lactate,
        sodium=sodium,
    )

    for order in med_orders:
        drug_name = order.display_name
        if is_triggered_prn(order):
            continue  # given on demand by generate_prn_administrations (Issue #2085)
        # The checks that can hold this order, from the drug as ordered.
        hold_flags = mar_hold_flags(order.drug_id or drug_name, holds)
        # Determine administration times based on drug and route
        route = order.route or determine_route(drug_name, order.clinical_intent, order.drug_id)

        # Issue #913: MAR admin count must match
        # ``MedicationRequest.dosageInstruction.timing.repeat.frequency``
        # (both derived from the same order — before this fix, MAR ran
        # on a hardcoded drug-name heuristic that diverged from what the
        # prescription said → 60 % of pairs over-admin, ~3× on-chart
        # over-dose signature).
        #
        # Ordering:
        # 1. Antibiotic clinical-override (Q6H / Q8H) — the catalog's
        #    ``scheduled_interval_hours`` for β-lactam combos and
        #    carbapenems, whose 1/day default (from the enricher) would be
        #    clinically dangerous (Issue #2389). Ceftriaxone (correctly
        #    1/day) has none.
        # 2. Explicit prescribed frequency (``order.frequency_per_day``) —
        #    honours the parsed prescription frequency, aligning MAR to MR.
        # 3. Drug / route defaults — the enricher's DAILY default fires
        #    for parseable-dose but no-frequency orders, so this branch is
        #    rarely hit today; kept for orders without a resolvable
        #    frequency at all (the catalog's ``default_interval_hours``).
        drug_upper = drug_name.upper()
        # Issue #3311: no dose before the order. A daily-loop order dated
        # "day N + 10 h" after an evening admission falls on the next calendar
        # day, and a continued home medication is ordered an hour after
        # admission; slots before the order time are not given.
        not_before = earliest_dose_time(order, admission_datetime, dose_floor)
        # An order written in the ED the evening before is a day-0 order.
        order_day = max(0, (not_before.date() - admission_datetime.date()).days)
        # Issue #3640: an order with a stated course (``duration_days``, set
        # from the protocol or from the "xN days" of the dose text) is given
        # for that many days from the day it starts and then ends; the order's
        # end follows its last administration (``close_orders_at_discharge``).
        # 0 / None is open-ended.
        # Issue #4088: a lead-in order with a stated end time
        # (``administration_end``) runs until that time instead, on its last day
        # too; no slot at or after it is given.
        until = order.administration_end
        if until is not None:
            if (admission_datetime + timedelta(days=day)).date() > until.date():
                continue
        elif order.duration_days and day - max(order_day, start_day(order, admission_datetime)) >= order.duration_days:
            continue
        # Issue #3961: where the label fixes the first dose (vancomycin,
        # 15 mg/kg), it is given as written (recorded on the order when it was
        # placed, Issue #4179) and the adjusted regimen follows: a once-daily or
        # longer band from the next day, a shorter band at the order day's
        # later slots (Issue #3971).
        first_dose: tuple[str, str] | None = (
            (order.renal_first_dose, order.renal_first_dose_name)
            if order.renal_first_dose and day == order_day
            else None
        )
        _drug = get_drug(order.drug_id or drug_ref(drug_name))
        # A renally adjusted antibiotic keeps its own interval (Issue #3638).
        _scheduled_h = _drug.scheduled_interval_hours if _drug is not None and not order.renal_dose_adjusted else None
        _freq_per_day = getattr(order, "frequency_per_day", None)
        # Issue #2982: a cadence longer than a day (weekly alendronate, a
        # monthly injection) is given on the day it is ordered and every
        # interval after, one dose on each of those days.
        _interval = dosing_interval_days(getattr(order, "frequency", "") or "")
        if _interval:
            _ordered = getattr(order, "ordered_datetime", None) or admission_datetime
            _order_day = max(0, (_ordered.date() - admission_datetime.date()).days)
            # An order with a first dose at its start keeps that dose's cadence
            # instead (Issue #4440, ``anchored_dose_times``).
            if (day < _order_day or (day - _order_day) % _interval) and not (
                order.first_dose_at_start and order.administration_start is not None
            ):
                continue
            admin_hours = [8]
            interval_hours = 24.0 * _interval
        elif _scheduled_h:
            admin_hours = list(range(0, 24, _scheduled_h))  # q6h / q8h clinical override
            interval_hours = float(_scheduled_h)
        elif _freq_per_day and _freq_per_day > 0:
            admin_hours = admin_hours_from_frequency(int(_freq_per_day))
            # The prescribed interval (q2h, a continuous infusion: shorter than
            # the q4h slots it is charted on, so the 90-minute floor holds).
            interval_hours = 24.0 / float(_freq_per_day)
        else:
            # Fallback (unresolvable frequency).
            if (_drug is not None and _drug.default_interval_hours == 24) or route == "SC":
                admin_hours = [8]  # daily
            elif route == "IV":
                admin_hours = [0, 8, 16]  # default IV: q8h
            elif "BID" in drug_upper or "bid" in order.clinical_intent.lower():
                admin_hours = [8, 20]
            else:
                admin_hours = [8, 14, 20]  # TID default for PO
            interval_hours = 24.0 / len(admin_hours)

        # seed=400 verification finding: Sepsis abx-within-3h
        # target (Surviving Sepsis / JSSCG bundle) was 34% because Day-0
        # first dose waited for the next fixed slot (0/8/16). For STAT
        # urgency (sepsis empirical antibiotics, cardiogenic-shock pressor,
        # anaphylaxis epinephrine, etc.) prepend an ad-hoc dose 30-60min
        # after admission on Day-0 so the empirical response window is
        # respected. Subsequent doses continue on the scheduled q6/8h grid.
        # Issue #2611: a one-time dose is given once, shortly after it is
        # ordered (or after admission), on the day it is ordered only.
        if getattr(order, "single_dose", False):
            ordered = getattr(order, "ordered_datetime", None) or admission_datetime
            if max(0, (ordered.date() - admission_datetime.date()).days) != day:
                continue
            earliest = max(ordered, dose_floor or admission_datetime)
            given = earliest + timedelta(minutes=first_dose_delay_min(patient.patient_id, order.order_id, "single"))
            # Issue #4764: a single dose with a stated end (the bolus phase of an infusion) is given when
            # it is ordered if the usual delay would put it after that end.
            if order.administration_end is not None and earliest < order.administration_end <= given:
                count("mar.single_dose.given_before_stated_end")
                given = earliest
            mars.append(
                MedicationAdministration(
                    order_id=order.order_id,
                    drug_name=drug_name,
                    drug_id=order.drug_id,
                    scheduled_datetime=given,
                    actual_datetime=given,
                    status="given",
                    dose=given_dose_text(order, patient, child_weight)
                    if order.dose_quantity
                    else no_amount_dose_text(order),
                    route=route,
                    administered_by=nurse_id,
                )
            )
            continue

        # Issue #3002: the maintenance order written with a loading dose is
        # given from the day after the load.
        _from = getattr(order, "administration_start", None)
        if _from is not None and (admission_datetime + timedelta(days=day)).date() < _from.date():
            continue
        # Issue #4071: ``administration_start`` keeps its clock time (the oral agent
        # after a heparin lead-in, the oral step-down after an IV course, at the
        # onset order time): no slot before it is given, the first dose is the
        # first slot at or after it (the next day's when none is left on its
        # day), and the early side of the jitter stops there. Slots draw no
        # random number (hashes only), so a skipped slot shifts no stream.
        given_from = max(not_before, _from) if _from is not None else not_before

        # The first dose given off the schedule (STAT, the start of an oral
        # switch, an order placed after every slot of its day; Issues #850 /
        # #3311 / #4088): see ``_first_dose_time``. On day 0 an order whose
        # every slot is before the admission (an IV order at [0, 8, 16] for a
        # 16:43 admission) would otherwise get no dose that day.
        def _off_schedule(on_day: int) -> datetime | None:
            return _first_dose_time(
                order,
                on_day,
                admission_datetime,
                given_from=given_from,
                order_day=order_day,
                admin_hours=admin_hours,
                patient_id=patient.patient_id,
            )

        first_dose_time = _off_schedule(day)
        scheduled_times = [first_dose_time] if first_dose_time is not None else []
        # Issue #4106: the window also holds on the next day, where the 00:00
        # slot can follow a late-evening first dose by minutes.
        previous_first_dose = _off_schedule(day - 1) if day > 0 else None
        windows = [t for t in (first_dose_time, previous_first_dose) if t is not None]
        # Issue #4109: a slot within half the dosing interval after the first
        # dose is not given (90 minutes at least, on either side).
        spacing_sec = first_dose_spacing_sec(interval_hours)

        # Issue #4115: the written first dose of a renally adjusted antibiotic
        # (``renal_first_dose``) is followed by the band's dosing interval, as
        # the labels state it (aztreonam "the usual fixed interval", cefazolin
        # "every 12 hours" after the initial dose): the first dose is given at
        # the first slot at or after the order (or off the schedule, as any
        # first dose), and the doses after it one interval apart at its clock
        # time, on the order day and after, not at the regular slots.
        renal_anchor_datetime: datetime | None = None
        if order.renal_first_dose and not order.first_dose_at_start:
            renal_anchor_datetime = _off_schedule(order_day) or min(
                (
                    t
                    for hour in admin_hours
                    if (
                        t := datetime(
                            admission_datetime.year, admission_datetime.month, admission_datetime.day, hour, 0
                        )
                        + timedelta(days=order_day)
                    )
                    >= given_from
                ),
                default=None,
            )
            if renal_anchor_datetime is not None:
                windows = []
                scheduled_times = [renal_anchor_datetime] if day == order_day else []

        # Issue #4440: after a first dose at the start of the order
        # (``first_dose_at_start``) the doses follow one interval of the order's
        # slots apart from it, at its clock time, not at the regular slots (a
        # once-daily slot after a 00:00 first dose came 32 hours later).
        anchored = anchored_dose_times(
            order,
            day,
            admission_datetime,
            24.0 * _interval if _interval else 24.0 / len(admin_hours),
            first_dose_at=renal_anchor_datetime or given_from,
        )
        slots = (
            anchored
            if anchored is not None
            else [
                datetime(admission_datetime.year, admission_datetime.month, admission_datetime.day, hour, 0)
                + timedelta(days=day)
                for hour in admin_hours
            ]
        )
        for scheduled in slots:
            if scheduled < given_from or (until is not None and scheduled >= until):
                continue
            # Skip the scheduled-grid slot within the spacing after the first
            # dose (or within 90 minutes before it) to avoid a double
            # administration back-to-back.
            if any(
                -MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC < (scheduled - t).total_seconds() < spacing_sec
                for t in windows
            ):
                continue
            scheduled_times.append(scheduled)

        scheduled_times = sorted(scheduled_times) if first_dose is not None else scheduled_times

        for slot_index, scheduled in enumerate(scheduled_times):
            written_first = first_dose if slot_index == 0 else None
            # Determine status
            status = "given"
            hold_reason = None

            # The vital-sign hold parameters (Issue #2296) are applied once the
            # day's vital signs are recorded (``apply_vital_holds``, #3233).

            # Patient refusal (~1.5%) and timing jitter: hashes of the
            # administration, so the renal dose review (``_doses_at``) reads
            # the same times as the stay's MAR (Issue #2815).
            _mar_salt = f"mar|{patient.patient_id}|{order.order_id}|{scheduled.isoformat()}"
            if determinism.select_sha_bernoulli(f"{_mar_salt}|refusal", MAR_PATIENT_REFUSAL_PROBABILITY):
                status = "refused"
            # The hold checks (vasoactive infusion #3233, potassium #2981 /
            # #3232, AKI #3281, lactate #3539), the last applying one giving
            # the reason; a held dose overrides a refusal (Issue #4135).
            held_for = mar_hold_reason(order.drug_id or drug_name, scheduled, holds, hold_flags)
            if held_for is not None:
                status, hold_reason = "held", held_for

            # The early side of the jitter does not move a dose before its order
            # (or before ``administration_start``).
            actual = (
                max(
                    given_from,
                    scheduled
                    + timedelta(
                        minutes=determinism.sha_normal(
                            f"{_mar_salt}|jitter", MAR_JITTER_MEAN_MINUTES, MAR_JITTER_STD_MINUTES
                        )
                    ),
                )
                if status == "given"
                else None
            )
            # Issue #4088: nor its late side after the end of a lead-in.
            if actual is not None and until is not None:
                actual = min(actual, until)

            # The dose text from the structured fields; an order without an
            # amount records its authored instruction, never the drug name
            # (Issue #4291).
            if order.dose_quantity is not None and order.dose_unit:
                dose_text = given_dose_text(order, patient, child_weight)
                if order.frequency:
                    dose_text += f" {order.frequency}"
            else:
                dose_text = no_amount_dose_text(order)
            if written_first is not None:
                dose_text = written_first[0]
            mars.append(
                MedicationAdministration(
                    order_id=order.order_id,
                    drug_name=written_first[1] if written_first is not None else drug_name,
                    drug_id=order.drug_id,
                    scheduled_datetime=scheduled,
                    actual_datetime=actual,
                    status=status,
                    dose=dose_text,
                    route=order.route or determine_route(drug_name, order.clinical_intent, order.drug_id),
                    administered_by=nurse_id,
                    hold_reason=hold_reason,
                )
            )

    return mars
