"""The empirical antibiotic of an infectious complication at its onset (Issue #3543; a handler, Issue #4182)."""

from __future__ import annotations

from typing import Any

from clinosim.codes.drugs import protocol_drug_name
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.modules._shared import sanitize_id_token
from clinosim.modules.clinical_course.complication_actions import (
    antibiotic_actions_of,
    complication_action_rules,
    first_line_antibiotics,
    regimen_protocol_id,
)
from clinosim.modules.clinical_course.complication_handlers.context import (
    ComplicationActionContext,
    ComplicationActionEvent,
    ComplicationActionHandler,
)
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.seeding import complication_antibiotic_seed
from clinosim.types.encounter import Order


def _applies(entry: dict[str, Any]) -> bool:
    """The complication declares an executed antibiotic action (``complication_actions.yaml``
    ``antibiotic_actions``)."""
    return bool(antibiotic_actions_of(entry))


def _run(event: ComplicationActionEvent, ctx: ComplicationActionContext) -> None:
    comp_name = event.entry.get("name", "unknown")
    for action in antibiotic_actions_of(event.entry):
        _start_complication_antibiotic(ctx, event, comp_name, action)


def _start_complication_antibiotic(
    ctx: ComplicationActionContext, event: ComplicationActionEvent, comp_name: str, action: str
) -> None:
    """Order the empirical antibiotic of an infectious complication on its
    onset day (Issue #3543) and chart its doses of the rest of the day.

    The regimen is the first-line antibiotic of the protocol the reference data
    names for the complication (``complication_actions``); it goes through the
    drug-safety gate (allergy, interaction, disease rules) like every daily-loop
    order. When the gate rules the whole first line out (a penicillin
    allergy), the protocol's own ``alternative_penicillin_allergy`` agent is
    ordered instead. Nothing is ordered when no regimen is named or the drug
    already runs. The order is placed with its renal dose decided (Issue
    #4179). The staff draw of the doses uses an own sub-RNG, so no draw of the
    stay's stream is added."""
    from clinosim.modules.clinical_course.complication_labels import complication_label
    from clinosim.modules.disease.protocol import load_disease_protocol
    from clinosim.modules.order.engine import protocol_medication_orders

    day = event.day
    protocol_id = regimen_protocol_id(action, comp_name)
    if protocol_id is None:
        return
    drugs = load_disease_protocol(protocol_id).drugs
    when = event.onset.replace(hour=complication_action_rules().order_hour)
    count(
        "stop_marker.complication_antibiotic.accepted_filter",
        when=any(is_stop_marker(o) for o in ctx.orders),
    )
    accepted = ctx.running_medication_names()
    gated: list[Order] = []
    for block in ("first_line", "alternative_penicillin_allergy"):
        entries = first_line_antibiotics(drugs.get(block), ctx.country)
        if any(ctx.running(protocol_drug_name(e)) for e in entries):
            return
        candidates: list[Order] = []
        for idx, entry in enumerate(entries):
            for order in protocol_medication_orders(
                entry,
                order_id=f"ORD-{ctx.encounter_id}-COMPABX-D{day}-{sanitize_id_token(comp_name, 12)}-{idx}",
                encounter_id=ctx.encounter_id,
                patient_id=ctx.patient_id,
                country=ctx.country,
                ordered_datetime=when,
                ordered_by=ctx.attending_id,
                urgency="urgent",
                order_set="",
            ):
                count("complication.label.treatment_order")
                complication = {lang: complication_label(comp_name, lang) or comp_name for lang in ("en", "ja")}
                order.clinical_intent = t(
                    "order_intent.complication_antibiotic", "en", day=day, complication=complication["en"]
                )
                order.clinical_intent_ja = t(
                    "order_intent.complication_antibiotic", "ja", day=day, complication=complication["ja"]
                )
                candidates.append(order)
        if not candidates:
            continue
        gated = ctx.gate_medication_orders(candidates, when, accepted)
        if gated:
            break
    if not gated:
        return
    count("complication.antibiotic.ordered")
    # Issues #4179, #4340: placed with its dose decided; the MAR only charts it.
    ctx.decide_doses_at_placement(gated)
    ctx.orders.extend(gated)
    ctx.chart(gated, complication_antibiotic_seed(ctx.encounter_id, day, comp_name))


ANTIBIOTIC = ComplicationActionHandler(kind="antibiotic", order=10, applies=_applies, run=_run)
