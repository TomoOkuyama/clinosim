"""Treatment and stop step of a complication: the stop markers of its stop actions, then the orders of
its treatment actions (therapeutic anticoagulation, IV acid suppression, the oral regimen for
Clostridioides difficile infection), then the withholding of anticoagulation after an intracranial
bleed. Every order passes the drug-safety check. It adds these orders to the generated stay.

The treatment / stop step of a complication (Issues #3864, #3896, #3960, #3972, #4088, #4104;
handler 20 of the registry, Issue #4185).

The stop markers of the complication's stop actions, then the treatment orders of its treatment
actions (therapeutic anticoagulation with a parenteral lead-in to an oral agent, the IV PPI with an
oral step-down, the oral C. difficile regimen), then the withhold of an anticoagulation a principal
intracranial hemorrhage rules out. Every order goes through the stay's drug-safety gate at
placement (``ComplicationActionContext.gate_medication_orders_against``) and is charted by
``ComplicationActionContext.chart``, whose staff draw is made on the stay's stream.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from clinosim.codes.drugs import drug_classes, protocol_drug_name
from clinosim.fired_counters import count
from clinosim.locale.free_text import localize_drug_name
from clinosim.locale.i18n import t
from clinosim.modules._shared import COMPLICATION_TREATMENT_ORDER_ID_MARKER, sanitize_id_token
from clinosim.modules.clinical_course.complication_actions import (
    TreatmentAction,
    classes_held_for_stay,
    complication_discharge_specs,
    complication_note_entry,
    complication_stopped_antibiotic_classes,
    declares_withheld_anticoagulation,
    discharge_held_antithrombotics,
    dose_reduction_rule,
    has_recurrence_risk,
    held_antithrombotics,
    held_home_anticoagulants,
    is_intracranial_hemorrhage,
    is_therapeutic_anticoagulant_order,
    load_complication_action_rules,
    oral_switch_start,
    reduced_dose,
    renal_decision,
    step_down_candidates,
    stop_actions_of,
    stop_parenteral_course_at,
    treatment_actions_of,
    treatment_candidates,
    treatment_severity,
)
from clinosim.modules.clinical_course.complication_handlers.context import (
    TREATMENT_ORDER,
    ComplicationActionContext,
    ComplicationActionEvent,
    ComplicationActionHandler,
)
from clinosim.modules.clinical_course.complication_handlers.stop_orders import (
    complication_stop_orders,
    localize_complication_name,
    log_anticoagulation_withhold,
)
from clinosim.modules.drug_safety import active_medications
from clinosim.modules.order.stop_marker import is_stop_marker, stopped_drug
from clinosim.types.complication_discharge import ComplicationDischargeEffects, StayBleedHold
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile


def _applies(entry: dict[str, Any]) -> bool:
    """The complication declares an executed stop or treatment action (``complication_actions.yaml``
    ``stop_actions`` / ``treatment_actions``) or an anticoagulation the intracranial-hemorrhage
    withhold names; for any other complication the step does nothing."""
    return bool(stop_actions_of(entry) or treatment_actions_of(entry) or declares_withheld_anticoagulation(entry))


def _run(event: ComplicationActionEvent, ctx: ComplicationActionContext) -> None:
    """Execute the anticoagulation, acid-suppression and C. difficile actions a
    complication declares (Issue #3864): the stop actions first (a held
    anticoagulant, the stopped inciting antibiotic), then the treatment orders
    (therapeutic anticoagulation, IV PPI, oral vancomycin)."""
    comp, day, onset_dt = event.entry, event.day, event.onset_datetime
    comp_name = comp.get("name", "unknown")
    for action in stop_actions_of(comp):
        ctx.orders.extend(complication_stop_orders(ctx, day, comp_name, action, onset_dt))
        # Issue #4457: an intracranial bleed's hold is the stay's, also when nothing ran to hold.
        ctx.record_bleed_hold(action, onset_dt.replace(hour=load_complication_action_rules().order_hour))
    for action in treatment_actions_of(comp):
        _start_complication_treatment(ctx, day, comp_name, action, onset_dt)
    # Issue #3972: an anticoagulation the protocol declares but a principal intracranial
    # hemorrhage does not allow is not executed; the notes state that it was withheld.
    if declares_withheld_anticoagulation(comp) and is_intracranial_hemorrhage(ctx.principal_icd_code):
        rule = load_complication_action_rules().intracranial_hemorrhage_withhold
        log_anticoagulation_withhold(
            ctx,
            rule.regimen_action,
            onset_dt,
            rule.reason,
            comp_name,
            "intracranial_hemorrhage",
            (onset_dt.date() - ctx.admission_datetime.date()).days + 1,
        )


def _start_complication_treatment(
    ctx: ComplicationActionContext,
    day: int,
    comp_name: str,
    action: str,
    onset_dt: datetime,
) -> None:
    """Order the treatment of a complication on its onset day (Issue #3864):
    therapeutic anticoagulation of a venous thromboembolism or the IV PPI of a
    gastrointestinal bleed, from the protocol the reference data names
    (``complication_actions.treatment_actions``).

    The first candidate entry the creatinine clearance allows (the entry's
    ``renal_adjustment``: "avoid" moves on to the next entry, a dose text
    replaces the dose) and the drug-safety gate passes is ordered; the orders
    are charted for the rest of the onset day (the staff draw is made on the
    stay's stream). Nothing is ordered while an active bleeding
    complication rules the anticoagulant out, once the stay's intracranial-bleed
    hold rules its class out (Issue #4457), or while a therapeutic
    anticoagulant already runs."""
    from clinosim.modules.order.engine import protocol_medication_orders

    spec = load_complication_action_rules().treatment_actions[action]
    when = onset_dt.replace(hour=load_complication_action_rules().order_hour)
    blocked = set(spec.blocked_by) & ctx.active_complications
    # Issue #4457: the stay's hold for an intracranial bleed (a complication's or the course
    # archetype's stop) rules the class out from its time on.
    held_for_stay = not blocked and spec.drug_class in classes_held_for_stay(ctx.bleed_hold, when)
    count(
        "stop_marker.complication_treatment.running_filter",
        when=any(is_stop_marker(o) for o in ctx.orders),
    )
    anticoagulant_running = _is_therapeutic_anticoagulant_running(ctx, spec)
    if blocked and spec.drug_class == "anticoagulant" and not anticoagulant_running:
        # Issue #3960: the anticoagulant withheld for an active bleed is stated in the notes.
        log_anticoagulation_withhold(
            ctx, action, onset_dt, "anticoagulant_withheld_for_bleeding", sorted(blocked)[0], "bleeding", None
        )
    if held_for_stay and spec.drug_class == "anticoagulant" and not anticoagulant_running:
        # The withhold of the intracranial hemorrhage of the stay, stated as for a principal one.
        rule = load_complication_action_rules().intracranial_hemorrhage_withhold
        log_anticoagulation_withhold(ctx, action, onset_dt, rule.reason, comp_name, "intracranial_hemorrhage", None)
    if blocked or held_for_stay or anticoagulant_running:
        return
    crcl = ctx.creatinine_clearance(when)
    count(
        "stop_marker.complication_treatment.accepted_filter",
        when=any(is_stop_marker(o) for o in ctx.orders),
    )
    accepted = ctx.running_medication_names()
    candidates_of = treatment_candidates(
        action,
        ctx.country,
        treatment_severity(action, ctx.lab_results, when),
        has_recurrence_risk(action, ctx.patient, ctx.admission_datetime, accepted),
    )
    weight_kg = (
        float(ctx.encounter_weight_kg())
        if any(dose_reduction_rule(str(e.get("drug_id"))) for e in candidates_of)
        else None
    )
    complication = {lang: localize_complication_name(comp_name, lang) for lang in ("en", "ja")}
    nsaid_stops, accepted, home_names = _nsaid_stops_and_active(ctx, spec, day, comp_name, onset_dt, accepted)
    active_names = [*home_names, *accepted]
    intent_key = f"order_intent.{spec.intent}"
    gated: list[Order] = []
    chosen = 0
    for idx, entry in enumerate(candidates_of):
        if ctx.is_still_running(protocol_drug_name(entry)):
            return
        decision = renal_decision(entry.get("renal_adjustment"), crcl) or reduced_dose(
            str(entry.get("drug_id")), weight_kg, active_names
        )
        if decision == "avoid":
            continue
        if decision:
            entry = {**entry, "dose": decision}
        candidates: list[Order] = []
        for order in protocol_medication_orders(
            entry,
            order_id=_treatment_order_id(ctx, day, comp_name, idx),
            encounter_id=ctx.encounter_id,
            patient_id=ctx.patient_id,
            country=ctx.country,
            ordered_datetime=when,
            ordered_by=ctx.attending_id,
            urgency="urgent",
            order_set="",
        ):
            order.clinical_intent = t(intent_key, "en", day=day, complication=complication["en"])
            order.clinical_intent_ja = t(intent_key, "ja", day=day, complication=complication["ja"])
            if crcl is not None:
                order.renal_crcl_ml_per_minute = round(crcl, 1)
            if spec.course_days and not order.single_dose:
                order.duration_days = spec.course_days
            candidates.append(order)
        gated = ctx.gate_medication_orders_against(
            candidates,
            when,
            [
                *home_names,
                *accepted,
            ],
        )
        if gated:
            chosen = idx
            break
    if not gated:
        return
    if nsaid_stops:
        _stop_nsaids_for_anticoagulant(ctx, spec, nsaid_stops, complication, gated)
    if spec.lead_in_days and str(candidates_of[chosen].get("route", "")).upper() == "IV":
        _add_oral_after_lead_in(
            ctx,
            spec,
            day,
            comp_name,
            candidates_of,
            chosen,
            gated,
            when=when,
            crcl=crcl,
            weight_kg=weight_kg,
            active_names=active_names,
            home_names=home_names,
            accepted=accepted,
            complication=complication,
            intent_key=intent_key,
        )
    if spec.step_down is not None and spec.course_days:
        _add_oral_step_down(
            ctx,
            spec,
            day,
            comp_name,
            action,
            len(candidates_of),
            gated,
            when=when,
            crcl=crcl,
            home_names=home_names,
            accepted=accepted,
            complication=complication,
            intent_key=intent_key,
        )
    count(f"complication.treatment.{action}")
    ctx.decide_doses_at_placement(gated)  # Issue #4340: a minor's weight-based dose at placement
    ctx.orders.extend(gated)
    ctx.chart(gated)


def _treatment_order_id(ctx: ComplicationActionContext, day: int, comp_name: str, index: int) -> str:
    """The id of the ``index``-th treatment order of a complication on ``day``."""
    return (
        f"ORD-{ctx.encounter_id}{COMPLICATION_TREATMENT_ORDER_ID_MARKER}"
        f"D{day}-{sanitize_id_token(comp_name, 12)}-{index}"
    )


def _is_therapeutic_anticoagulant_running(ctx: ComplicationActionContext, spec: TreatmentAction) -> bool:
    """Whether an anticoagulation action finds a therapeutic anticoagulant already running (placed,
    not a stop marker, and not stopped by a later one)."""
    return spec.drug_class == "anticoagulant" and any(
        is_therapeutic_anticoagulant_order(o)
        and o.status == OrderStatus.PLACED
        and ctx.is_still_running(o.drug_id or o.display_name)
        for o in ctx.orders
        if o.order_type == OrderType.MEDICATION and not is_stop_marker(o)
    )


def _nsaid_stops_and_active(
    ctx: ComplicationActionContext,
    spec: TreatmentAction,
    day: int,
    comp_name: str,
    onset_dt: datetime,
    accepted: list[str],
) -> tuple[list[Order], list[str], list[str]]:
    """The NSAID stop markers kept for the anticoagulant, the running names and the home medication
    names the gate counts as active."""
    # Issue #3960: an NSAID beside the anticoagulant is the drug that leaves (the
    # anticoagulant-plus-nsaid rule keeps the anticoagulant): its stop markers are
    # kept for when the anticoagulant is ordered, and no NSAID counts as active
    # for the gate (a home NSAID without a running order is not active either).
    nsaid_stops: list[Order] = []
    if spec.stops_interacting:
        stop_spec = load_complication_action_rules().stop_actions[spec.stops_interacting]
        nsaid_stops = complication_stop_orders(ctx, day, comp_name, spec.stops_interacting, onset_dt)

        def _leaves(name: str) -> bool:
            classes = set(drug_classes(name))
            return bool(classes & set(stop_spec.classes)) and not classes & set(stop_spec.spared_classes)

        accepted = [n for n in accepted if not _leaves(n)]
        home_names = active_medications(ctx.patient, exclude=_leaves)
    else:
        home_names = active_medications(ctx.patient)
    return nsaid_stops, accepted, home_names


def _stop_nsaids_for_anticoagulant(
    ctx: ComplicationActionContext,
    spec: TreatmentAction,
    nsaid_stops: list[Order],
    complication: dict[str, str],
    gated: list[Order],
) -> None:
    """Append the kept NSAID stop markers and log each switch (Issue #3960)."""
    # Issue #3960: the NSAID is stopped from the anticoagulant's order time, with the reason.
    count("complication.stop.nsaid_for_anticoagulation", len(nsaid_stops))
    ctx.orders.extend(nsaid_stops)
    for marker in nsaid_stops:
        name = stopped_drug(marker)
        count("stop_marker.complication_treatment.nsaid_named")
        ctx.log_safety_skip(
            complication_note_entry(
                event_type="switch",
                rule_id="anticoagulant-plus-nsaid",
                matched_classes=("anticoagulant", "nsaid"),
                encounter_id=ctx.encounter_id,
                drug=name,
                drug_ja=localize_drug_name(name, "ja"),
                reason_key=load_complication_action_rules().stop_actions[spec.stops_interacting or ""].reason or "",
                complication=complication,
                stopped_on_day=(marker.ordered_datetime.date() - ctx.admission_datetime.date()).days + 1,
                timestamp=marker.ordered_datetime,
                matched_active_drug=gated[0].display_name,
            )
        )


def _add_oral_after_lead_in(
    ctx: ComplicationActionContext,
    spec: TreatmentAction,
    day: int,
    comp_name: str,
    candidates_of: list[dict[str, Any]],
    chosen: int,
    gated: list[Order],
    *,
    when: datetime,
    crcl: float | None,
    weight_kg: float | None,
    active_names: list[str],
    home_names: list[str],
    accepted: list[str],
    complication: dict[str, str],
    intent_key: str,
) -> None:
    """Order the oral agent the block lists after the chosen parenteral lead-in entry, gated with
    the parenteral orders active; when the gate accepts it, the parenteral course stops at the
    lead-in's end and the oral agent is added to ``gated`` (Issues #3864, #4088)."""
    from clinosim.modules.order.engine import protocol_medication_orders

    assert spec.lead_in_days
    # The parenteral agent runs for the lead-in; the oral agent the block
    # lists after it is ordered with it and given from the lead-in's end.
    for later in candidates_of[chosen + 1 :]:
        if (
            str(later.get("route", "")).upper() != "PO"
            or renal_decision(later.get("renal_adjustment"), crcl) == "avoid"
        ):
            continue
        decided = renal_decision(later.get("renal_adjustment"), crcl) or reduced_dose(
            str(later.get("drug_id")), weight_kg, active_names
        )
        # Issue #4088: the infusion stops at the end of the lead-in and the
        # oral agent starts the label's interval later, with a first dose.
        lead_in_end = when + timedelta(days=spec.lead_in_days)
        switch = spec.oral_switch.get(str(later.get("drug_id")))
        if switch is None:
            raise ValueError(f"no oral_switch rule for {later.get('drug_id')!r} after a lead-in")
        oral_start = oral_switch_start(gated, lead_in_end, after_stop_hours=switch.after_infusion_stop_hours)
        oral = [
            replace(o, administration_start=oral_start, first_dose_at_start=True)
            for o in protocol_medication_orders(
                {**later, "dose": decided} if decided else later,
                order_id=_treatment_order_id(ctx, day, comp_name, chosen + 1),
                encounter_id=ctx.encounter_id,
                patient_id=ctx.patient_id,
                country=ctx.country,
                ordered_datetime=when,
                ordered_by=ctx.attending_id,
                urgency="urgent",
                order_set="",
            )
        ]
        for order in oral:
            order.clinical_intent = t(intent_key, "en", day=day, complication=complication["en"])
            order.clinical_intent_ja = t(intent_key, "ja", day=day, complication=complication["ja"])
            if crcl is not None:
                order.renal_crcl_ml_per_minute = round(crcl, 1)
        accepted_oral = ctx.gate_medication_orders_against(
            oral,
            when,
            [
                *home_names,
                *accepted,
                *(o.display_name for o in gated),
            ],
        )
        if accepted_oral:
            # The patient moves on to the oral agent: the parenteral one
            # runs for the lead-in only. When the gate rules the oral agent
            # out (aspirin with a DOAC), the heparin goes on.
            for order in gated:
                if not order.single_dose:
                    order.duration_days = spec.lead_in_days
            stop_parenteral_course_at(gated, lead_in_end)
            count("complication.treatment.lead_in_to_oral")
            gated.extend(accepted_oral)
        break


def _add_oral_step_down(
    ctx: ComplicationActionContext,
    spec: TreatmentAction,
    day: int,
    comp_name: str,
    action: str,
    first_index: int,
    gated: list[Order],
    *,
    when: datetime,
    crcl: float | None,
    home_names: list[str],
    accepted: list[str],
    complication: dict[str, str],
    intent_key: str,
) -> None:
    """Order the oral step-down entries of an IV course from its end (order ids from
    ``first_index``), each gated without the IV orders; an accepted one stops the IV course then and
    every gated order is added to ``gated`` (Issues #3896, #4104)."""
    from clinosim.modules.order.engine import protocol_medication_orders

    assert spec.step_down is not None and spec.course_days
    # Issue #3896: the oral step-down is ordered with the IV course and given
    # from its end until ``total_days`` after the onset. Issue #4104: the IV
    # course runs until its stated end, and the oral drug, due when the
    # infusion stops, is first given then.
    course_end = when + timedelta(days=spec.course_days)
    course = list(gated)
    for index, entry in enumerate(step_down_candidates(action, ctx.country)):
        decided = renal_decision(entry.get("renal_adjustment"), crcl)
        if decided == "avoid":
            continue
        oral_start = oral_switch_start(course, course_end)
        oral = [
            replace(
                o,
                administration_start=oral_start,
                duration_days=spec.step_down.total_days - spec.course_days,
                first_dose_at_start=True,
            )
            for o in protocol_medication_orders(
                {**entry, "dose": decided} if decided else entry,
                order_id=_treatment_order_id(ctx, day, comp_name, first_index + index),
                encounter_id=ctx.encounter_id,
                patient_id=ctx.patient_id,
                country=ctx.country,
                ordered_datetime=when,
                ordered_by=ctx.attending_id,
                urgency="urgent",
                order_set="",
            )
        ]
        for order in oral:
            order.clinical_intent = t(f"{intent_key}_step_down", "en", day=day, complication=complication["en"])
            order.clinical_intent_ja = t(f"{intent_key}_step_down", "ja", day=day, complication=complication["ja"])
            if crcl is not None:
                order.renal_crcl_ml_per_minute = round(crcl, 1)
        count("complication.treatment.step_down_built")
        iv_names = {o.display_name for o in gated}
        accepted_oral = ctx.gate_medication_orders_against(
            oral,
            when,
            [
                *home_names,
                *(a for a in accepted if a not in iv_names),
            ],
        )
        if accepted_oral:
            # The IV course stops when the oral drug starts; when the gate
            # rules the oral drug out, the course keeps its days.
            stop_parenteral_course_at(course, course_end)
            count("complication.treatment.step_down_switch")
        gated.extend(accepted_oral)


def _discharge_effects(
    orders: list[Order],
    patient: PatientProfile,
    country: str,
    *,
    discharge_datetime: datetime | None,
    weight_kg: float | None,
    active_drugs: Sequence[str],
    bleed_hold: StayBleedHold | None,
) -> ComplicationDischargeEffects:
    """The discharge consequences of the treatment / stop step (Issue #4201): the systemic
    antibiotic classes a ``stop_offending_antibiotic`` marker rules out (and spares), the
    anticoagulant and the rest of an oral antibiotic or PPI course a complication started
    (``complication_discharge_specs``), the home anticoagulants a bleed held, and every
    antithrombotic a bleed held and nothing restarted (Issue #4294), those whose hold is
    kept at discharge (an intracranial bleed, Issue #4337), and the stay's hold of
    antithrombotics for an intracranial bleed (Issue #4457). Draws nothing."""
    excluded, spared = complication_stopped_antibiotic_classes(orders)
    specs = complication_discharge_specs(
        orders, country, discharge_datetime=discharge_datetime, weight_kg=weight_kg, active_drugs=active_drugs
    )
    return ComplicationDischargeEffects(
        extra_specs=tuple(specs),
        excluded_classes=excluded,
        spared_classes=spared,
        held_anticoagulants=tuple(held_home_anticoagulants(orders, patient)),
        held_antithrombotics=tuple(held_antithrombotics(orders)),
        discharge_held=tuple(discharge_held_antithrombotics(orders)),
        bleed_hold=bleed_hold,
    )


TREATMENT = ComplicationActionHandler(
    kind="treatment", order=TREATMENT_ORDER, applies=_applies, run=_run, discharge_effects=_discharge_effects
)
