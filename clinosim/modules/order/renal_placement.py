"""Decides the kidney-function (renal) dose of an antibiotic when the order is placed, from what is
known then, and records the written first dose when the label fixes it (for example US vancomycin).
It also decides the admission order of a continued home drug. It sets the doses of antibiotic
orders in generated stays.

``decide_renal_dose_at_placement`` is the one call every placement site makes
(the daily loop's admission orders and starts, a complication's antibiotic, the
unknown-condition stay): the order's renal dose (``renal_antibiotic_dose``) is
decided for its first dose from what is known then, and for a drug whose label
fixes the first dose (``first_dose_unchanged``, e.g. US vancomycin, Issue
#3961) the written first dose is recorded on the order (``renal_first_dose``,
``renal_first_dose_name``). The MAR generator only charts the order.
``decide_home_medication_renal_dose`` (Issue #4319) decides the admission
order of a continued home drug by the oral band its discharge item reads.
Draws nothing.

``renal_dose_changes`` (Issue #4316) reviews the running antibiotics once a
creatinine of the stay is resulted: when the result gives another regimen
(``renal_antibiotic_dose.review_renal_dose``), the running order is stopped by
a stop marker naming it (reason ``renal_dose_change``) and a replacement order
carries the new regimen from the next dose. The same review reads the oral
band of a running oral drug (Issue #4422, a continued home drug): a clearance
its label rules out stops it (reason ``renal_withhold``), with no
replacement. A drug a class switch has replaced
(``supersede.class_switch_replacement``) is not reviewed (Issue #4651). Draws nothing.

See Issue #4179.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from clinosim.codes.drugs import drug_display
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.modules._shared import sanitize_id_token
from clinosim.modules.order.supersede import class_switch_replacement
from clinosim.modules.renal.renal_antibiotic_dose import (
    OralRenalDose,
    RenalDoseContext,
    apply_renal_dose_at_placement,
    has_renal_dose_rule,
    has_renal_review_rule,
    keeps_first_dose,
    oral_renal_dose_at_placement,
    review_renal_dose,
)
from clinosim.types.encounter import Order, OrderStatus, OrderType

__all__ = ["decide_home_medication_renal_dose", "decide_renal_dose_at_placement", "renal_dose_changes"]

# Issue #4422: the stop of an order whose review reads a result from before
# it was placed comes this long after the order (an ordering tie-break: a
# marker at the order's own time ends no course of it).
_AFTER_PLACEMENT = timedelta(minutes=1)


def decide_renal_dose_at_placement(
    order: Order,
    patient: Any,
    admission_datetime: datetime,
    context: RenalDoseContext,
    *,
    dose_floor: datetime | None = None,
) -> None:
    """Decide the renal dose of a medication ``order`` as it is placed: for
    its first dose (``mar.earliest_dose_time``: the order time, not before
    ``dose_floor``), from the latest creatinine resulted by then, else the
    patient's home creatinine (``context.home_creatinine``). A drug whose
    label fixes the first dose keeps the written dose as its first dose: the
    dose given and the written name are recorded on the order, which states
    the adjusted regimen. A no-op for an order the MAR does not give as
    scheduled (not placed, a stop marker, a PRN order given on demand), an
    order without a renal dose rule and an order already decided. The caller
    leaves out a minor, dosed by weight instead (``pediatric_dose``)."""
    from clinosim.modules.order.engine import enrich_medication_order
    from clinosim.modules.order.mar import earliest_dose_time
    from clinosim.modules.order.mar_schedule import given_dose_text, is_triggered_prn
    from clinosim.modules.order.stop_marker import is_stop_marker

    if order.order_type != OrderType.MEDICATION or order.status != OrderStatus.PLACED or is_stop_marker(order):
        return
    if not has_renal_dose_rule(order, context.country):
        return
    enrich_medication_order(order)
    if is_triggered_prn(order):
        return
    written = replace(order)
    first_dose_at = earliest_dose_time(order, admission_datetime, dose_floor)
    if not apply_renal_dose_at_placement(order, patient, admission_datetime, first_dose_at, context):
        return
    if order.renal_dose_adjusted and keeps_first_dose(order, context.country):
        order.renal_first_dose = given_dose_text(written, patient)
        order.renal_first_dose_name = written.display_name


def decide_home_medication_renal_dose(
    drug_id: str,
    dose: str,
    frequency: str,
    patient: Any,
    encounter_id: str,
    admission_datetime: datetime,
    ordered_at: datetime,
    context: RenalDoseContext,
    disease_id: str = "",
) -> OralRenalDose | None:
    """The renal decision on the admission order of a continued home drug
    ``drug_id`` written as ``dose`` (its text, the frequency in it or in
    ``frequency``) and placed at ``ordered_at`` (Issue #4319): the oral band of
    the drug (``renal_antibiotic_dosing.yaml`` ``oral_bands``, the rule its
    discharge item reads) for the clearance at its first dose, from the
    creatinine resulted by then, else the patient's home creatinine
    (``renal.renal_antibiotic_dose.oral_renal_dose_at_placement``). The
    decision withholds the drug, or gives the dose text to order and whether
    it was lowered. ``None`` for a drug without a band in the country or a
    patient without a clearance (a minor, no creatinine): the order keeps its
    dose. ``disease_id`` is the stay's: a venous thromboembolism stay applies
    that indication's limit (Issue #4285). Draws nothing."""
    from clinosim.modules.order.engine import parse_dose_string

    per_day = parse_dose_string(f"{dose} {frequency}".strip()).get("frequency_per_day")
    return oral_renal_dose_at_placement(
        drug_id, dose, per_day, patient, encounter_id, admission_datetime, ordered_at, context, disease_id
    )


def _doses_at(
    order: Order, patient: Any, admission_datetime: datetime, days: range, dose_floor: datetime | None
) -> list[tuple[datetime, datetime]]:
    """``(charted, scheduled)`` times of ``order``'s doses on hospital ``days``
    as the MAR charts them, in time order: the charted time is the given time,
    else the scheduled one (the time a stop marker cuts doses by,
    ``supersede.drop_doses_after_stop``). The order is charted alone, with a
    generator of its own: the dose times are hashes of the order, so the
    stay's stream is not touched."""
    from clinosim import determinism
    from clinosim.modules.order.mar import generate_mar
    from clinosim.types.staff import StaffRoster

    times: list[tuple[datetime, datetime]] = []
    for day in days:
        charted = generate_mar(
            patient,
            [replace(order, notes=list(order.notes))],
            day,
            admission_datetime,
            roster=StaffRoster(),
            rng=determinism.default_rng(0),
            dose_floor=dose_floor,
        )
        times += [(m.actual_datetime or m.scheduled_datetime, m.scheduled_datetime) for m in charted]
    return sorted(times)


def _remaining_days(
    order: Order, admission_datetime: datetime, change_at: datetime, dose_floor: datetime | None
) -> int:
    """The days of ``order``'s stated course left from ``change_at``'s day
    (the MAR's count: from the day it is first given); 0 when it is over, -1
    for an open-ended order."""
    from clinosim.modules.order.mar import earliest_dose_time
    from clinosim.modules.order.mar_schedule import start_day

    if order.administration_end is not None and order.administration_end <= change_at:
        return 0
    if not order.duration_days:
        return -1  # open-ended
    order_day = max(
        0, (earliest_dose_time(order, admission_datetime, dose_floor).date() - admission_datetime.date()).days
    )
    first_day = max(order_day, start_day(order, admission_datetime))
    change_day = (change_at.date() - admission_datetime.date()).days
    return max(0, order.duration_days - max(0, change_day - first_day))


def renal_dose_changes(
    orders: list[Order],
    patient: Any,
    admission_datetime: datetime,
    context: RenalDoseContext,
    *,
    day: int,
    not_before: datetime,
    encounter_id: str,
    patient_id: str,
    ordered_by: str,
    dose_floor: datetime | None = None,
    renal_replacement: bool = False,
    disease_id: str = "",
) -> list[Order]:
    """The orders that change the renal dose of the running drugs of
    ``orders`` (Issue #4316): for each running order with a renal dose rule
    whose regimen a creatinine resulted after its first dose changes
    (``review_renal_dose``: the latest such result, a band change in either
    direction), a stop marker naming it (``stops_order_id``, reason
    ``renal_dose_change``) and a replacement order (``prior_order_id``) with
    the regimen for that clearance, both at the result time (not before
    ``not_before``, the start of the loop day), written by ``ordered_by`` with
    ids of ``encounter_id`` (the marker's patient is ``patient_id``; the
    replacement keeps the running order's encounter and patient, so its
    clearance reads the same charted weight). The change applies from the
    next dose: the replacement's first dose is given when the running order's
    next dose was due (``administration_start``, ``first_dose_at_start``) and its
    own schedule follows. It repeats a label-fixed first dose only when no
    dose of the running order was due before the change (the result came
    before the first dose). A stated course keeps its remaining days, and an
    order with no dose left is not changed. A stay that has had a
    hemodialysis session (``renal_replacement``) is not reviewed: a modelling
    choice (Issue #4316), because its creatinine follows the sessions, not
    the kidneys, and the repository has no dosing rule for a dialysed patient;
    the placement decision stands. Counts each written change
    (``renal.antibiotic_dose.review.written``). A running oral drug with an
    oral band (Issue #4422) is reviewed by that band from every result of the
    stay (``disease_id``: the stay's, for the venous thromboembolism limit):
    a clearance its label rules out stops it by a marker with the reason
    ``renal_withhold`` at the result time and nothing replaces it; a band
    change is written as above. Returns the new orders in the order to
    append them (marker, replacement); the caller leaves out a minor. Draws
    nothing."""
    from clinosim.modules.order.mar import earliest_dose_time
    from clinosim.modules.order.mar_schedule import given_dose_text, is_triggered_prn
    from clinosim.modules.order.medication_course import medication_courses
    from clinosim.modules.order.stop_marker import (
        STOP_REASON_RENAL_DOSE_CHANGE,
        STOP_REASON_RENAL_WITHHOLD,
        stop_marker_order,
    )

    if renal_replacement:
        count("renal.antibiotic_dose.review.skipped_renal_replacement")
        return []
    changes: list[Order] = []
    done = sum(1 for o in orders if o.stop_reason in (STOP_REASON_RENAL_DOSE_CHANGE, STOP_REASON_RENAL_WITHHOLD))
    replaced_by_review = {o.stops_order_id for o in orders if o.stop_reason == STOP_REASON_RENAL_DOSE_CHANGE}
    for course in medication_courses(orders):
        running = course.orders[-1]
        if (
            course.stop_datetime is not None
            or not has_renal_review_rule(running, context.country)
            or is_triggered_prn(running)
        ):
            continue
        decided_at = earliest_dose_time(running, admission_datetime, dose_floor)
        review = review_renal_dose(
            running,
            patient,
            admission_datetime,
            context,
            decided_at=decided_at,
            disease_id=disease_id,
            # Issue #4421: a replacement a review wrote starts a dwell.
            last_change_at=(
                running.ordered_datetime
                if running.prior_order_id and running.prior_order_id in replaced_by_review
                else None
            ),
        )
        if review is None:
            continue
        change_at = max(review.result_datetime, not_before)
        # Issue #4651: a drug a class switch has replaced is not written again; the
        # supersede pass runs after the stay and cannot end an order written for it.
        replacer = class_switch_replacement(running, orders, until=change_at)
        count("renal.antibiotic_dose.review.replaced_by_class_switch", when=replacer is not None)
        if replacer is not None:
            continue
        if change_at <= running.ordered_datetime:
            # Issue #4422: a result known before an oral band order (decided
            # from the usual creatinine) stops it just after it is placed; a
            # marker at the order's own time would start a new course.
            change_at = running.ordered_datetime + _AFTER_PLACEMENT
        change_day = (change_at.date() - admission_datetime.date()).days
        first_day = max(0, (decided_at.date() - admission_datetime.date()).days)
        # The running order's doses up to the next one after the change (a
        # cadence of up to two days: q48h).
        doses = _doses_at(running, patient, admission_datetime, range(first_day, change_day + 3), dose_floor)
        # The next dose is the first the marker cuts (charted at or after the change).
        next_dose = next((max(scheduled, change_at) for when, scheduled in doses if when >= change_at), None)
        remaining = _remaining_days(running, admission_datetime, next_dose, dose_floor) if next_dose else 0
        if remaining == 0 or next_dose is None:
            count("renal.antibiotic_dose.review.course_over")
            continue
        before_first_dose = doses[0][0] >= change_at
        count("renal.antibiotic_dose.review.before_first_dose", when=before_first_dose)
        label = f"RENAL{done}"
        done += 1
        name_en = drug_display(running.drug_id, "en") or running.display_name
        name_ja = drug_display(running.drug_id, "ja") or name_en
        crcl = f"{review.crcl:.0f}"
        if review.regimen is None:
            changes.append(
                _renal_withhold_marker(
                    running, name_en, name_ja, crcl, change_at, day, label, encounter_id, patient_id, ordered_by
                )
            )
            continue
        marker = stop_marker_order(
            name_en,
            stops_order_id=running.order_id,
            stop_reason=STOP_REASON_RENAL_DOSE_CHANGE,
            encounter_id=encounter_id,
            day=day,
            label=label,
            patient_id=patient_id,
            ordered_datetime=change_at,
            urgency="routine",
            clinical_intent=t("order_intent.renal_dose_change_stop", "en", day=day, drug=name_en, crcl=crcl),
            clinical_intent_ja=t("order_intent.renal_dose_change_stop", "ja", day=day, drug=name_ja, crcl=crcl),
            id_drug=running.drug_id or name_en,
        )
        marker.ordered_by = ordered_by
        new = review.regimen
        new.order_id = f"ORD-{encounter_id}-{label}-D{day}-{sanitize_id_token(running.drug_id or name_en, 8)}"
        new.prior_order_id = running.order_id
        new.ordered_datetime = change_at
        new.ordered_by = ordered_by
        new.order_set = ""
        new.status = OrderStatus.PLACED
        new.end_datetime = None
        # The new regimen's first dose is the running order's next dose, its
        # own schedule after it.
        new.administration_start = next_dose
        new.first_dose_at_start = True
        new.duration_days = remaining if remaining > 0 else running.duration_days
        new.urgency = "routine"
        if before_first_dose and new.renal_dose_adjusted and keeps_first_dose(new, context.country):
            written = replace(new, **new.renal_written_regimen)
            new.renal_first_dose = given_dose_text(written, patient)
            new.renal_first_dose_name = written.display_name
        count("renal.antibiotic_dose.review.written")
        count("renal.antibiotic_dose.review.written_regimen_restored", when=not new.renal_dose_adjusted)
        changes += [marker, new]
    return changes


def _renal_withhold_marker(
    running: Order,
    name_en: str,
    name_ja: str,
    crcl: str,
    change_at: datetime,
    day: int,
    label: str,
    encounter_id: str,
    patient_id: str,
    ordered_by: str,
) -> Order:
    """The stop marker of a running oral drug whose label rules it out at the
    clearance ``crcl`` of a creatinine resulted at ``change_at`` (Issue
    #4422): reason ``renal_withhold``, the doses from then on cut. Counts it."""
    from clinosim.modules.order.stop_marker import STOP_REASON_RENAL_WITHHOLD, stop_marker_order

    marker = stop_marker_order(
        name_en,
        stops_order_id=running.order_id,
        stop_reason=STOP_REASON_RENAL_WITHHOLD,
        encounter_id=encounter_id,
        day=day,
        label=label,
        patient_id=patient_id,
        ordered_datetime=change_at,
        urgency="routine",
        clinical_intent=t("order_intent.renal_withhold_stop", "en", day=day, drug=name_en, crcl=crcl),
        clinical_intent_ja=t("order_intent.renal_withhold_stop", "ja", day=day, drug=name_ja, crcl=crcl),
        id_drug=running.drug_id or name_en,
    )
    marker.ordered_by = ordered_by
    count("renal.home_medication_dose.review.stopped")
    return marker
