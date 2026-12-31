"""Writes the discontinue markers of a complication's stop actions and records the withholding of a
therapeutic anticoagulant that is unsafe to give. It stops or skips orders in the generated stay
and draws no random number.

The stop markers and the anticoagulation withhold of a complication (Issues #3864, #3960, #3972;
moved here from the day loop, Issue #4184).

The half of the treatment / stop step (``TREATMENT_ORDER``) that orders nothing: the ``DISCONTINUE``
markers of a stop action and the safety-skip record of a withheld therapeutic anticoagulant. Both
act on the stay through the ``ComplicationActionContext``; neither draws a random number.
"""

from __future__ import annotations

from datetime import datetime

from clinosim import decision_log
from clinosim.codes.drugs import drug_classes, is_same_drug, protocol_drug_name
from clinosim.countries import country_code
from clinosim.fired_counters import count
from clinosim.locale.free_text import localize_drug_name
from clinosim.locale.i18n import t
from clinosim.modules._shared import COMPLICATION_ANTICOAGULATION_WITHHELD_RULE
from clinosim.modules.clinical_course.complication_actions import (
    complication_note_entry,
    load_complication_action_rules,
    treatment_candidates,
)
from clinosim.modules.clinical_course.complication_handlers.context import ComplicationActionContext
from clinosim.modules.order.medication_course import running_order
from clinosim.modules.order.stop_marker import is_stop_marker, stop_marker_order
from clinosim.types.encounter import Order, OrderType


def log_anticoagulation_withhold(
    ctx: ComplicationActionContext,
    regimen_action: str,
    onset: datetime,
    reason_key: str,
    complication_name: str,
    blocker: str,
    stopped_on_day: int | None,
) -> None:
    """Record, in the stay's safety-skip log, that the therapeutic anticoagulant the
    ``regimen_action`` would order is withheld, with the ``safety_text`` reason
    ``reason_key`` (``{complication}`` is ``complication_name``); the existing withhold
    note renders it (Issues #3960, #3972). Orders nothing, draws nothing."""
    first = next(iter(treatment_candidates(regimen_action, ctx.country)), None)
    if first is None:
        return
    held_name = protocol_drug_name(first)
    count(f"complication.treatment.withheld_for_{blocker}")
    ctx.log_safety_skip(
        complication_note_entry(
            event_type="hold",
            rule_id=COMPLICATION_ANTICOAGULATION_WITHHELD_RULE,
            matched_classes=("anticoagulant", blocker),
            encounter_id=ctx.encounter_id,
            drug=held_name,
            drug_ja=localize_drug_name(held_name, "ja"),
            reason_key=reason_key,
            complication={lang: localize_complication_name(complication_name, lang) for lang in ("en", "ja")},
            stopped_on_day=stopped_on_day,
            timestamp=onset,
        )
    )


def complication_stop_orders(
    ctx: ComplicationActionContext, day: int, complication_name: str, action: str, onset: datetime
) -> list[Order]:
    """The stop markers of a complication's stop action (Issue #3864):
    a ``DISCONTINUE`` marker (``MED_STOP_ORDER_ID_MARKER`` +
    ``COMPLICATION_HOLD_ORDER_ID_MARKER``) at the onset order time for every
    running drug of the action's ``classes`` (not its ``spared_classes``) and,
    with ``planned_prophylaxis``, for the planned VTE prophylaxis drug. The
    marker stops the running order for the later actions at once; the post-stay
    steps flip its status and cut the doses charted from the marker on
    (``supersede.drop_doses_after_stop``), so the stay's MAR draws do not
    move. The markers are returned, not added to the stay. Draws nothing."""
    from clinosim.codes.drugs import get_drug
    from clinosim.modules.prophylaxis import is_prophylaxis_ended_by_anticoagulation
    from clinosim.modules.prophylaxis.engine import dvt_regimen

    rules = load_complication_action_rules()
    spec = rules.stop_actions[action]
    when = onset.replace(hour=rules.order_hour)
    held: dict[str, str] = {}
    count(
        "stop_marker.complication_stop_orders.marker_skipped",
        when=any(is_stop_marker(o) for o in ctx.orders),
    )
    for order in ctx.orders:
        if order.order_type != OrderType.MEDICATION or is_stop_marker(order):
            continue
        ref = order.drug_id or order.display_name
        classes = set(drug_classes(ref))
        started = max(order.ordered_datetime, order.administration_start or order.ordered_datetime)
        if order.duration_days and (when - started).days >= order.duration_days:
            continue  # its stated course is over: nothing to stop
        if not set(spec.classes) & classes or set(spec.spared_classes) & classes or not ctx.is_still_running(ref):
            continue
        record = get_drug(order.drug_id) if order.drug_id else None
        held.setdefault(order.drug_id or ref, record.names.get("en", "") if record is not None else order.display_name)
    # Issue #4384: a prophylaxis a complication's anticoagulant already ended is not held.
    if (
        spec.planned_prophylaxis
        and ctx.is_dvt_prophylaxis_planned
        and not is_prophylaxis_ended_by_anticoagulation(ctx.orders, when)
    ):
        prophylaxis = str(dvt_regimen(country_code(ctx.country))["drug_name"])
        if not any(is_same_drug(prophylaxis, key) for key in held):
            held.setdefault(prophylaxis, prophylaxis)
    complication = {lang: localize_complication_name(complication_name, lang) for lang in ("en", "ja")}
    # Issue #3896: no protocol authors a replacement for the stopped drug (the
    # block is absent), so none is ordered and the marker says so.
    intent = spec.intent
    if spec.replacement_block and not ctx.protocol_drugs.get(spec.replacement_block):
        intent = f"{spec.intent}_no_replacement"
    markers: list[Order] = []
    for idx, (key, name) in enumerate(held.items()):
        count("stop_marker.complication_stop_orders.written")
        # Issue #4180: the running order the marker stops; none yet for the
        # planned prophylaxis, which is ordered after the stay's loop: the
        # prophylaxis enricher names its order on the marker (Issue #4299).
        stopped = running_order(ctx.orders, key)
        markers.append(
            stop_marker_order(
                name or key,
                stops_order_id=stopped.order_id if stopped is not None else "",
                stop_reason=spec.stop_reason,
                encounter_id=ctx.encounter_id,
                day=day,
                label=str(idx),
                id_drug=key,
                patient_id=ctx.patient_id,
                urgency="urgent",
                clinical_intent=t(f"order_intent.{intent}", "en", day=day, complication=complication["en"]),
                clinical_intent_ja=t(f"order_intent.{intent}", "ja", day=day, complication=complication["ja"]),
                ordered_datetime=when,
                stop_action=action,
            )
        )
    count(f"complication.stop_markers.{action}", len(markers))
    decision_log.decision(
        f"complication.hold.{action}",
        patient_id=ctx.patient_id,
        encounter_id=ctx.encounter_id,
        fired=bool(markers),
        reason=None if markers else "no_running_order_of_the_action_classes",
        day=day,
        complication=complication_name,
        markers=len(markers),
    )
    return markers


def localize_complication_name(complication_name: str, lang: str) -> str:
    """The complication's display name in ``lang`` for an order intent or a note (the slug when
    no label exists); counts ``complication.label.treatment_order``."""
    from clinosim.modules.clinical_course.complication_labels import complication_label

    count("complication.label.treatment_order")
    return complication_label(complication_name, lang) or complication_name
