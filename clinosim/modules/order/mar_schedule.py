"""Pure helpers of the medication administration record generator: the administration-hour slots of a
prescribed frequency, the first dose given off the schedule and the spacing after it, the dose text
of an administration, the first hospital day of a scheduled order and the as-needed trigger class.
No random number is drawn. It sets the administration times of generated stays.

Pure helpers of ``clinosim.modules.order.mar.generate_mar``,
moved verbatim: the administration-hour slots of a prescribed frequency, the
first dose given off the schedule and the spacing that follows it (or, after a
first dose at the start of an order, the doses at its clock time, Issue #4440), the dose
text an administration records, the first hospital day of a scheduled order
and the PRN trigger class. None of them draws from a random stream: the first
dose delay is a hash of the patient, the order and the kind of dose.

See Issue #4208.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from clinosim import determinism
from clinosim.codes.drugs import drug_classes
from clinosim.fired_counters import count
from clinosim.modules.order._mar_thresholds import (
    MAR_FIRST_DOSE_SPACING_FRACTION_OF_INTERVAL,
    MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC,
    MAR_STAT_FIRST_DOSE_DELAY_MAX_EXCLUSIVE,
    MAR_STAT_FIRST_DOSE_DELAY_MINUTES,
)
from clinosim.types.encounter import Order
from clinosim.types.patient import PatientProfile

__all__ = [
    "admin_hours_from_frequency",
    "anchored_dose_times",
    "first_dose_delay_min",
    "first_dose_spacing_sec",
    "first_dose_time",
    "given_dose_text",
    "is_triggered_prn",
    "no_amount_dose_text",
    "prn_category",
    "start_day",
]

# ---------------------------------------------------------------------------
# Issue #913: MedicationAdministration must honour parent
# MedicationRequest.dosageInstruction.timing.repeat.frequency.
#
# Pre-fix the MAR generator used a hardcoded drug-name dispatch (q6h_drugs
# / q8h_drugs / daily_drugs / route heuristics) and ignored
# ``order.frequency_per_day``. MedicationRequest emit derived the timing
# from ``parse_dose_string`` (medications.py line 1183-1187), so amlodipine
# 1/day showed up as MR.timing.frequency=1 but got 3/day MedAdmins from the
# TID default — a 3× on-chart over-dose signature (audit v0.5.0: 60.3 %
# of MR ↔ MA pairs over-admin, 60 % of that being 1/day → 3/day).
#
# Fix: use ``order.frequency_per_day`` when populated. Fall back to the
# drug-name dispatch only when the enricher could not determine a
# frequency (e.g. antibiotics like "Meropenem 1g" whose display_name
# doesn't declare a schedule).
#
# Continuous infusions (freq ≥ 12/day) are capped at Q4H (6/day) to
# reflect the way real nursing charts record MAR entries for continuous
# drips (per-shift check + dose-change annotations) rather than emitting
# hourly rows. Cap is a data-volume compromise, not clinical semantics —
# the prescription still carries ``timing.repeat.frequency=24``; the
# discrepancy shrinks from 8× (audit's 24 → 3 under-admin) to 4× (24 →
# 6), and represents "MAR observed q4h during infusion".
_FREQ_TO_HOURS: dict[int, list[int]] = {
    1: [8],
    2: [8, 20],
    3: [8, 14, 20],
    4: [0, 6, 12, 18],
    5: [6, 10, 14, 18, 22],
    6: [0, 4, 8, 12, 16, 20],
    7: [3, 6, 9, 12, 15, 18, 21],
    8: [0, 3, 6, 9, 12, 15, 18, 21],
}
_CONTINUOUS_INFUSION_MAR_HOURS: list[int] = [0, 4, 8, 12, 16, 20]  # q4h cap for freq >= 12


def admin_hours_from_frequency(freq_per_day: int) -> list[int]:
    """Map a prescribed per-day frequency (from ``MR.timing.repeat.frequency``
    equivalent) to the MAR admin-hour slots.

    Issue #913: eliminates the divergence between MedicationRequest
    prescription frequency and MedicationAdministration actual admins.
    """
    if freq_per_day <= 0:
        return [8, 14, 20]
    if freq_per_day >= 12:
        return list(_CONTINUOUS_INFUSION_MAR_HOURS)
    if freq_per_day <= 8:
        return list(_FREQ_TO_HOURS[freq_per_day])
    # 9-11: rare (e.g. q2.5h) — snap to q3h (8/day).
    return list(_FREQ_TO_HOURS[8])


def prn_category(drug_name: str) -> str | None:
    """Trigger class of a PRN drug (Issue #2085): non_opioid / opioid analgesics
    follow the pain score, benzodiazepines follow autonomic symptoms (CIWA), a
    short-acting beta2-agonist follows respiratory distress (Issue #4048)."""
    # Catalog classes (Issue #2372): an opioid combination such as
    # acetaminophen / codeine counts as an opioid.
    classes = set(drug_classes(drug_name or ""))
    if "opioid" in classes or "analgesic.opioid" in classes:
        return "opioid"
    if "analgesic.non_opioid" in classes or ("nsaid" in classes and "antiplatelet" not in classes):
        return "non_opioid"
    if "benzodiazepine" in classes:
        return "benzodiazepine"
    # Issue #4048: a short-acting bronchodilator follows respiratory distress.
    if "bronchodilator.saba" in classes:
        return "bronchodilator"
    return None


def is_triggered_prn(order: Order) -> bool:
    return "PRN" in str(getattr(order, "frequency", "") or "").upper() and prn_category(order.display_name) is not None


def given_dose_text(order: Order, patient: PatientProfile, weight_kg: float | None = None) -> str:
    """The dose an administration records: the order's dose, or for a per-kg /
    per-m² order the absolute amount given (Issue #2750) — per kg of
    ``weight_kg`` (a minor's weight at admission, Issue #3004) when given,
    else of the profile weight."""
    from clinosim.modules.order.absolute_dose import absolute_dose, absolute_rate, is_continuous_infusion

    weight = float(weight_kg or getattr(patient, "weight_kg", 0.0) or 0.0)
    if is_continuous_infusion(order.frequency or "", order.display_name or ""):
        # Issue #3865: a per-kg rate with a written maximum is given as the
        # capped absolute rate; any other infusion stays its stated rate.
        rate = absolute_rate(order.dose_quantity, order.dose_unit, weight, order.dose_max_quantity)
        if rate is not None:
            return f"{rate[0]:g}{rate[1]}"
        return f"{order.dose_quantity}{order.dose_unit}"
    given = absolute_dose(
        order.dose_quantity,
        order.dose_unit,
        float(getattr(patient, "height_cm", 0.0) or 0.0),
        weight,
        text=order.display_name or "",
        cap_quantity=order.dose_max_quantity,
    )
    if given is not None:
        return f"{given[0]:g}{given[1]}"
    return f"{order.dose_quantity}{order.dose_unit}"


def no_amount_dose_text(order: Order) -> str:
    """The dose an administration records when its order states no amount or
    rate (Issue #4291): the order's authored dose instruction
    (``dose_text_en``), else nothing. Never the drug name: the dose field of an
    administration states a dose, and an empty one says that none was written
    (the rule ``build_dosage_instruction`` follows for the request, Issue #467)."""
    count("order.mar.dose_without_amount")
    return order.dose_text_en or ""


def start_day(order: Order, admission_datetime: datetime) -> int:
    """Hospital day a scheduled order is first given: the day after a loading
    dose for a maintenance order (``administration_start``, Issue #3002), else 0."""
    first = getattr(order, "administration_start", None)
    return max(0, (first.date() - admission_datetime.date()).days) if first is not None else 0


def first_dose_delay_min(patient_id: str, order_id: str, kind: str) -> int:
    """Minutes from the order (or admission) to a first dose: a hash of the
    patient, the order and the kind of dose (``single`` / ``stat`` / ``day0``)
    in ``[MAR_STAT_FIRST_DOSE_DELAY_MINUTES, MAR_STAT_FIRST_DOSE_DELAY_MAX_EXCLUSIVE)``.
    Draws nothing from the stay's stream, so an order's frequency shifts no
    other draw (Issue #2817; determinism spec §4)."""
    span = MAR_STAT_FIRST_DOSE_DELAY_MAX_EXCLUSIVE - MAR_STAT_FIRST_DOSE_DELAY_MINUTES
    q = determinism.sha_quantile(f"mar-first-dose|{patient_id}|{order_id}|{kind}")
    return MAR_STAT_FIRST_DOSE_DELAY_MINUTES + min(int(q * span), span - 1)


def first_dose_time(
    order: Order,
    day: int,
    admission_datetime: datetime,
    *,
    given_from: datetime,
    order_day: int,
    admin_hours: list[int],
    patient_id: str,
) -> datetime | None:
    """The first dose ``generate_mar`` gives ``order`` off its schedule on hospital
    ``day``, or ``None``: a STAT order's first dose 30-60 minutes after the order
    on its day; the oral agent of a switch from a lead-in at its start (Issue
    #4088); an order placed after every slot of its day 30-60 minutes after the
    order (Issues #850 / #3311). The scheduled slots within the
    duplicate-avoidance window of it are not given, on its day and on the next
    (Issue #4106: a late-evening first dose falls next to the next day's 00:00
    slot). A hash of the order only; draws nothing."""
    start = getattr(order, "administration_start", None)
    on = (admission_datetime + timedelta(days=day)).date()
    if start is not None and on < start.date():
        return None
    if day == order_day and str(getattr(order, "urgency", "")).lower() == "stat":
        return given_from + timedelta(minutes=first_dose_delay_min(patient_id, order.order_id, "stat"))
    if order.first_dose_at_start and start is not None and on == start.date():
        return given_from
    if day == order_day and admin_hours:
        day_start = datetime(admission_datetime.year, admission_datetime.month, admission_datetime.day) + timedelta(
            days=day
        )
        if all(day_start + timedelta(hours=h) < given_from for h in admin_hours):
            kind = "day0" if order_day == 0 else "first"
            return given_from + timedelta(minutes=first_dose_delay_min(patient_id, order.order_id, kind))
    return None


def anchored_dose_times(
    order: Order,
    day: int,
    admission_datetime: datetime,
    interval_hours: float,
    *,
    first_dose_at: datetime | None = None,
) -> list[datetime] | None:
    """The scheduled times on hospital ``day`` of the doses that follow a first
    dose given at the start of ``order`` (``first_dose_at_start``), or ``None``
    for any other order (Issue #4440): one dosing interval (``interval_hours``,
    the spacing of the order's slots) after the first dose and every interval
    after it, so the following doses keep the first dose's clock time and every
    gap is the interval. ``first_dose_at`` is the time that first dose is given
    (``administration_start`` when ``None``). The first dose itself is
    ``first_dose_time``'s. The same holds for the written first dose of a renally
    adjusted antibiotic (``renal_first_dose``, Issue #4115), whose first dose is
    given at ``first_dose_at`` and followed by the band's interval. Draws
    nothing."""
    start = getattr(order, "administration_start", None)
    renal = bool(order.renal_first_dose) and first_dose_at is not None
    if not (renal or (order.first_dose_at_start and start is not None)) or interval_hours <= 0:
        return None
    anchor = first_dose_at or start
    if anchor is None:
        return None
    step = timedelta(hours=interval_hours)
    day_start = datetime(admission_datetime.year, admission_datetime.month, admission_datetime.day) + timedelta(
        days=day
    )
    # The first multiple of the interval after the anchor that is on this day.
    k = max(1, -((anchor - day_start) // step))
    times: list[datetime] = []
    while (when := anchor + k * step) < day_start + timedelta(days=1):
        times.append(when)
        k += 1
    count(
        "order.mar.renal_dose_anchored_to_first_dose" if renal else "order.mar.dose_anchored_to_first_dose", len(times)
    )
    return times


def first_dose_spacing_sec(interval_hours: float) -> float:
    """Seconds after a first dose given off the schedule (``first_dose_time``)
    within which the next scheduled slot of the same order is not given (Issue
    #4109): ``MAR_FIRST_DOSE_SPACING_FRACTION_OF_INTERVAL`` of the order's dosing
    interval, never less than ``MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC`` (an
    interval shorter than three hours keeps the 90-minute window)."""
    return max(
        float(MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC),
        MAR_FIRST_DOSE_SPACING_FRACTION_OF_INTERVAL * interval_hours * 3600,
    )
