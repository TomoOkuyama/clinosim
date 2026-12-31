"""The per-day generators of an inpatient's medications: the drug orders, the medication administration record (MAR)
and the monitoring of chronic drugs.

The output is the stay's medication records in the CIF.

Extracted verbatim from ``clinosim/simulator/inpatient.py`` — no logic
changes. Groups the 3 standalone medication-related producers into one
topic module.

Public per-day API (called from `inpatient.py::_run_daily_loop` and from
`unknown_condition.py::_simulate_unknown_condition`):

* ``_generate_home_medication_orders`` — home meds (chronic condition
  continuation). Uses `patient.current_medications` as the single source
  of truth (Issue #432) with disease-protocol holds + renal dose
  adjustment applied on top.
* ``_place_chronic_monitoring_orders`` — additional labs for chronic
  condition monitoring (daily / q3d / tid / qid schedules).

The daily MAR of the placed medication orders is
``clinosim.modules.order.mar.generate_mar`` (moved there in Issue #4206).

These functions consume the master RNG in specific orders; extraction
preserves the byte-neutral contract by moving them verbatim.

Background: see Issue #552 for the discussion behind this module.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from clinosim import decision_log
from clinosim.codes.drugs import drug_key, is_same_drug
from clinosim.countries import country_slot, lang_for
from clinosim.fired_counters import count
from clinosim.locale.free_text import localize_drug_name
from clinosim.locale.i18n import t
from clinosim.locale.loader import hold_reason_display, load_medication_hold_reasons, order_test_display
from clinosim.locale.localized import localized_field
from clinosim.modules.drug_safety.admission_holds import (
    RenalMeasure,
    has_renal_list_hold,
    load_renal_medication_rules,
    renal_admission_hold_reason,
)
from clinosim.modules.observation.order_routing import lab_analytes, lab_order_targets, placed_lab_analytes
from clinosim.modules.order.mar_schedule import (
    first_dose_delay_min,
    given_dose_text,
    is_triggered_prn,
    no_amount_dose_text,
    prn_category,
)
from clinosim.modules.order.prn_bronchodilator import is_bronchodilator_due
from clinosim.modules.order.route import determine_route
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.modules.renal.aki_response import (
    AkiCourse,
    holds_for_aki,
)
from clinosim.modules.staff.engine import FALLBACK_NURSE_ID, StaffRoster
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import (
    MedicationAdministration,
    Order,
    OrderStatus,
    OrderType,
    VitalSignRecord,
)
from clinosim.types.patient import PatientProfile


def _log_disease_medication_hold(
    patient: PatientProfile,
    encounter_id: str,
    held_drug_name: str,
    held_drug_name_ja: str,
    hold_reason: str,
    disease_id: str,
    timestamp: datetime,
) -> None:
    """Issue #1403: record a disease-protocol ``medication_holds`` silent
    drop on ``patient.safety_skip_log`` so the narrative
    ``considered_but_not_prescribed`` context surface can render the
    clinical reasoning (e.g. "Enalapril was held during this admission
    because of AKI protocol; resume after renal function recovers").

    Pre-fix the hold was invisible: the MAR simply lacked the drug,
    and the LLM had no way to know a home med was intentionally paused
    (risk: LLM fabricates "continued on Enalapril" from PMH inference).
    """
    from clinosim.modules.drug_safety.verdict import (
        SafetySkipEntry,
        SafetyVerdict,
    )

    verdict = SafetyVerdict(
        severity="major",
        rule_id=f"medication-hold:{disease_id or 'protocol'}",
        matched_classes=None,
        matched_active_drug=hold_reason,
        rationale_en=t("order_intent.protocol_hold", "en", reason=hold_reason),
        # Issue #3107: the reason's Japanese display (medication_hold_reasons).
        rationale_ja=t("order_intent.protocol_hold", "ja", reason=_hold_reason_japanese(hold_reason)),
        substitution_hint=None,
    )
    # active_conflict phrasing carries the CLINICAL REASON (English +
    # Japanese) — the narrative Rule 2 hold cadence reads this as the
    # "because of ~" clause. Encoding the reason on the conflict field
    # (instead of a separate `reason_ja` field) reuses the existing
    # narrative context payload shape without a schema change.
    reason_en = _hold_reason_english(hold_reason)
    reason_ja = _hold_reason_japanese(hold_reason)
    patient.safety_skip_log.append(
        SafetySkipEntry(
            encounter_id=encounter_id,
            candidate_drug=held_drug_name,
            candidate_drug_ja=held_drug_name_ja,
            active_conflict=reason_en,
            active_conflict_ja=reason_ja,
            verdict=verdict,
            substituted_with=None,
            substituted_with_ja=None,
            context_hint=hold_reason,
            timestamp=timestamp.isoformat(),
            event_type="hold",
        )
    )


# The free-form YAML `reason` strings of disease-protocol `medication_holds`
# in English and Japanese (``medication_hold_reasons.yaml``, Issue #2405),
# through the locale loader the narrative uses too (Issue #3233).
_hold_reasons = load_medication_hold_reasons


def _hold_reason_english(reason: str) -> str:
    return hold_reason_display(reason, "en")


def _hold_reason_japanese(reason: str) -> str:
    return hold_reason_display(reason, "ja")


def _admission_hold_stop_marker(
    drug_name: str,
    hold_reason: str,
    *,
    encounter_id: str,
    label: str,
    id_drug: str,
    patient_id: str,
    admission_datetime: datetime,
) -> Order | None:
    """The stop marker of a home medication held on admission (Issue #4270):
    by a disease protocol (``medication_holds``) or for the kidneys (the
    renal drug list, the oral renal band of the drug's label). Placed at the
    admission time with the reason
    ``admission_hold`` and no order stopped (the drug is not ordered in the
    stay), so the course the patient took before admission ends on the
    admission day and the in-effect medication list applies the drug's washout
    (``observation.engine.medications_in_effect``). ``None`` for a hold whose
    reason records a change rather than a stop (``hold_reason_change``: the
    oral diuretic of an acute heart-failure admission, replaced by IV
    furosemide). Draws nothing."""
    from clinosim.locale.loaders.medical_display import hold_reason_change
    from clinosim.modules.order.stop_marker import STOP_REASON_ADMISSION_HOLD, stop_marker_order

    if hold_reason_change(hold_reason, "en"):
        count("medication.admission_hold.route_change_no_marker")
        return None
    count("medication.admission_hold.stop_marker")
    return stop_marker_order(
        drug_name,
        stops_order_id="",
        stop_reason=STOP_REASON_ADMISSION_HOLD,
        encounter_id=encounter_id,
        day=0,
        label=label,
        id_drug=id_drug,
        patient_id=patient_id,
        ordered_datetime=admission_datetime,
        urgency="routine",
        clinical_intent=t("order_intent.protocol_hold", "en", reason=_hold_reason_english(hold_reason)),
        clinical_intent_ja=t("order_intent.protocol_hold", "ja", reason=_hold_reason_japanese(hold_reason)),
    )


def _generate_home_medication_orders(
    patient: PatientProfile,
    encounter_id: str,
    admission_datetime: datetime,
    attending_id: str,
    rng: np.random.Generator,
    state: Any = None,
    disease_id: str = "",
    protocol: Any = None,
    *,
    country_key: str,
) -> tuple[list[Order], list[dict]]:
    """Generate medication orders for home meds (chronic condition continuation).

    Issue #4303: a home drug with a ``dose_reductions`` rule whose indication
    the stay or the patient's chronic diagnoses give (apixaban for atrial
    fibrillation, edoxaban) is ordered at the rule's dose for the charted
    weight of the encounter (``country_key``) and the patient's usual
    creatinine (the order is written before any result of the stay), and its
    intent names that dose and the home dose. Issue #4319: a home drug with an
    oral renal band (``oral_bands``, the rule of its discharge item) is
    then ordered at the band's dose for the clearance of the usual creatinine,
    or withheld (logged) where the label rules it out.

    Returns:
        (medication_orders, chronic_monitoring_specs)
    """
    # Issue #432: `patient.current_medications` (set at population time by
    # `_derive_home_medications`) is the SINGLE SOURCE OF TRUTH for what
    # the patient is actually taking at home. Do NOT re-sample the YAML
    # here — that would let activator pick Warfarin and inpatient pick
    # Apixaban, so the "Home medication (continue)" order would not match
    # the patient's home meds (silent data-drift). YAML is still read for
    # per-condition `monitoring` specs (unaffected by the exclusivity
    # question — monitoring is class-independent add-on labs).
    from clinosim.locale.loader import load_chronic_medications

    chronic_meds = load_chronic_medications()

    orders: list[Order] = []
    monitoring: list[dict] = []
    med_idx = 0
    # Issue #4270: the stop markers of the home medications a protocol holds.
    admission_hold_markers: list[Order] = []

    # Collect monitoring specs from every matching ICD block (unchanged).
    for condition in patient.chronic_conditions:
        code = condition.code
        spec = chronic_meds.get(code) or chronic_meds.get(code.split(".")[0])
        if not spec:
            continue
        for mon in spec.get("monitoring", []):
            monitoring.append(mon)

    # Held drug set from disease protocol's medication_holds (YAML-driven,
    # protocol side — unchanged semantics, now applied against current_meds).
    held_drugs: set[str] = set()
    hold_reasons: dict[str, str] = {}
    if protocol and hasattr(protocol, "medication_holds"):
        for hold in protocol.medication_holds or []:
            reason = hold.get("reason", "disease-specific hold")
            for drug in hold.get("drugs", []):
                held_drugs.add(drug_key(drug))
                hold_reasons[drug_key(drug)] = reason

    # Iterate the patient's actual home meds (single source of truth).
    # Issue #452 PR 3: read `med.drug_name` explicitly instead of `str(med)`.
    # Issue #442: `med.drug_name` is now bare (dose lives in `med.dose`).
    # Order.display_name stays bare so it matches the protocol-side discharge
    # path; structured dose is plumbed into Order.dose_quantity/dose_unit via
    # enrich_medication_order. clinical_intent re-appends dose for narrative
    # continuity ("Home medication (continue): Amlodipine 5mg").
    from dataclasses import replace

    from clinosim.locale.loaders.medical_display import home_medication_max_order_interval_days
    from clinosim.modules.clinical_course.complication_actions import reduced_home_dose
    from clinosim.modules.order.engine import dosing_interval_days, enrich_medication_order, parse_dose_string
    from clinosim.modules.order.renal_placement import decide_home_medication_renal_dose
    from clinosim.modules.renal.renal_antibiotic_dose import (
        RenalDoseContext,
        has_oral_band,
        oral_withhold_reason,
        written_renal_regimen,
    )

    def _charted_weight_kg() -> float | None:
        from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg

        return encounter_weight_kg(patient, encounter_id, admission_datetime, country_key)

    def _home_creatinine() -> float | None:
        from clinosim.modules.physiology.engine import baseline_creatinine

        return baseline_creatinine(patient)

    def _usual_creatinine_clearance() -> float | None:
        # Issue #4394: the clearance of the renal hold at admission.
        from clinosim.modules.renal.renal_antibiotic_dose import clearance_of_creatinine

        return clearance_of_creatinine(patient, encounter_id, admission_datetime, _home_creatinine(), country_key)

    def _usual_renal_value(measure: RenalMeasure) -> float | None:
        # Issue #4548: the patient's eGFR or clearance of the usual creatinine
        # at admission, as the label of the renal hold states it.
        from clinosim.modules.renal.renal_antibiotic_dose import estimated_gfr_of_creatinine

        if measure == "egfr":
            return estimated_gfr_of_creatinine(patient, admission_datetime, _home_creatinine(), country_key)
        return _usual_creatinine_clearance()

    for med in getattr(patient, "current_medications", None) or []:
        drug_name = med.drug_name
        if not drug_name:
            continue
        med_key = med.drug_id or drug_key(drug_name)
        intent_drug = f"{drug_name} {med.dose}".strip() if med.dose else drug_name
        intent = t("order_intent.home_med_continue", "en", drug=intent_drug)
        # Issue #871: parallel JA display for JP SR reasonCode.text. `intent_drug`
        # includes the raw drug name + dose (which may be EN or JA depending on
        # the source); the shell is translated.
        # Issue #3107: the drug named in Japanese.
        intent_ja = t("order_intent.home_med_continue", "ja", drug=localize_drug_name(intent_drug, "ja"))

        def _write_admission_hold_marker(hold_reason: str, drug_name: str = drug_name, med_key: str = med_key) -> None:
            # Issue #4270: every logged admission hold of the home drug (protocol,
            # renal list, oral renal band) ends its home course with a stop marker.
            hold_marker = _admission_hold_stop_marker(
                drug_name,
                hold_reason,
                encounter_id=encounter_id,
                label=f"AH{len(admission_hold_markers)}",
                id_drug=med_key,
                patient_id=patient.patient_id,
                admission_datetime=admission_datetime,
            )
            if hold_marker is not None:
                admission_hold_markers.append(hold_marker)

        # 1. Protocol-driven disease-specific holds.
        yaml_held = False
        matched_hold_name = med_key if med_key in held_drugs else ""
        if matched_hold_name:
            yaml_held = True
        if yaml_held:
            # Issue #1403: log the silent hold so the narrative
            # `considered_but_not_prescribed` context surface can
            # render "Enalapril was held during this admission because
            # of AKI protocol" instead of leaving the home med
            # invisible to the LLM's home-medication reconciliation.
            _log_disease_medication_hold(
                patient,
                encounter_id=encounter_id,
                held_drug_name=drug_name,
                held_drug_name_ja=getattr(med, "drug_name_ja", "") or drug_name,
                hold_reason=hold_reasons.get(matched_hold_name, "disease-specific hold"),
                disease_id=disease_id,
                timestamp=admission_datetime,
            )
            # Issue #4270: the hold stops the drug's home course at admission
            # (a typed stop event), unless its reason records a change of route.
            _write_admission_hold_marker(hold_reasons.get(matched_hold_name, "disease-specific hold"))
            continue  # silently skip — not ordered (but now logged)

        # 2. The renal drug list (Issue #2296: one list shared with discharge).
        # Issue #4548: whether a listed drug is held is its label's rule
        # (``drug_safety.renal_list_hold``) read with the patient's value at
        # admission in the measure the label states: the eGFR (metformin) or
        # the Cockcroft-Gault clearance of the usual creatinine (no result of
        # the stay exists yet). A CKD diagnosis code and the unitless renal
        # state are not inputs; metformin has no hold of its own. A held drug
        # is logged and its home course ends (Issue #4270). A listed drug the
        # label does not hold is ordered at the home dose, or at its band's
        # dose (steps 3 and 4).
        if med_key in load_renal_medication_rules() and has_renal_list_hold(med_key, country_key, _usual_renal_value):
            count("drug_safety.admission_hold.renal")
            _log_disease_medication_hold(
                patient,
                encounter_id=encounter_id,
                held_drug_name=drug_name,
                held_drug_name_ja=getattr(med, "drug_name_ja", "") or drug_name,
                hold_reason=renal_admission_hold_reason(),
                disease_id="renal_impairment",
                timestamp=admission_datetime,
            )
            _write_admission_hold_marker(renal_admission_hold_reason())
            continue  # held

        # 3. Issue #4303: the dose of the label's patient criteria
        # (`dose_reductions`, the rule the protocol entries and the discharge
        # prescription apply). The home regimen record is not rewritten.
        label_dose = reduced_home_dose(
            med,
            _charted_weight_kg,
            [m.drug_name for m in patient.current_medications if m.drug_name],
            protocol=disease_id or None,
            patient=patient,
            admission_datetime=admission_datetime,
            home_creatinine=_home_creatinine,
        )
        count("home_medication.dose_reduction.applied", when=label_dose is not None)
        if label_dose is not None:
            parsed = parse_dose_string(label_dose)
            ordered_drug = f"{drug_name} {parsed['dose_quantity']:g}{parsed['dose_unit']}"
            intent = t("order_intent.home_med_continue", "en", drug=ordered_drug) + t(
                "order_intent.home_med_label_dose", "en", home=med.dose
            )
            intent_ja = t("order_intent.home_med_continue", "ja", drug=localize_drug_name(ordered_drug, "ja")) + t(
                "order_intent.home_med_label_dose", "ja", home=med.dose
            )

        # 4. Issue #4319: the oral renal band of the drug, the rule its
        # discharge item reads (`renal_antibiotic_dosing.yaml` `oral_bands`),
        # decided at placement from the usual creatinine. A band below the
        # dose orders the band's dose; a clearance the label rules out
        # withholds the drug, logged like a renal admission hold.
        renal = (
            decide_home_medication_renal_dose(
                med_key,
                label_dose if label_dose is not None else med.dose or "",
                "" if label_dose is not None else med.frequency or "",
                patient,
                encounter_id,
                admission_datetime,
                admission_datetime + timedelta(minutes=60),
                RenalDoseContext([], country_key, _home_creatinine()),
                disease_id,
            )
            if has_oral_band(med_key, country_key)
            else None
        )
        if renal is not None and renal.decision.withhold:
            _log_disease_medication_hold(
                patient,
                encounter_id=encounter_id,
                held_drug_name=drug_name,
                held_drug_name_ja=getattr(med, "drug_name_ja", "") or drug_name,
                hold_reason=oral_withhold_reason(),
                disease_id="renal_impairment",
                timestamp=admission_datetime,
            )
            # Issue #4270: the withheld home course ends at admission (the JP warfarin's washout applies).
            _write_admission_hold_marker(oral_withhold_reason())
            continue  # withheld
        # Issue #4422: the regimen as ordered before the band lowered it, for
        # the stay's renal review (``order.renal_placement.renal_dose_changes``).
        written_dose, written_intent, written_intent_ja = (
            (label_dose if label_dose is not None else med.dose or ""),
            intent,
            intent_ja,
        )
        if renal is not None and renal.decision.adjusted:
            label_dose = renal.decision.dose
            parsed = parse_dose_string(label_dose)
            ordered_drug = f"{drug_name} {parsed['dose_quantity']:g}{parsed['dose_unit']}"
            crcl_text = f"{renal.crcl:.0f}"
            intent = t("order_intent.home_med_continue", "en", drug=ordered_drug) + t(
                "order_intent.home_med_renal_label_dose", "en", crcl=crcl_text, home=med.dose
            )
            intent_ja = t("order_intent.home_med_continue", "ja", drug=localize_drug_name(ordered_drug, "ja")) + t(
                "order_intent.home_med_renal_label_dose", "ja", crcl=crcl_text, home=med.dose
            )

        order = Order(
            order_id=f"ORD-{encounter_id}-HM-{med_idx:02d}",
            encounter_id=encounter_id,
            patient_id=patient.patient_id,
            order_type=OrderType.MEDICATION,
            order_code="",
            display_name=drug_name,
            urgency="routine",
            clinical_intent=intent,
            # Issue #871: JA display for JP SR reasonCode.text.
            clinical_intent_ja=intent_ja,
            ordered_datetime=admission_datetime + timedelta(minutes=60),
            ordered_by=attending_id,
            status=OrderStatus.PLACED,
            route=med.route,
            frequency=med.frequency.upper() if med.frequency else "",
        )
        if label_dose is not None:
            enrich_medication_order(order, label_dose)
        elif med.dose:
            enrich_medication_order(order, med.dose)
        if renal is not None:
            order.renal_crcl_ml_per_minute = round(renal.crcl, 1)
            order.renal_dose_adjusted = renal.decision.adjusted
            if renal.decision.adjusted:
                written = replace(
                    order,
                    dose_quantity=None,
                    dose_unit="",
                    clinical_intent=written_intent,
                    clinical_intent_ja=written_intent_ja,
                )
                order.renal_written_regimen = written_renal_regimen(enrich_medication_order(written, written_dose))
        # Issue #3912: a home medication due less often than any stay (a 6-monthly
        # denosumab) is not ordered in the stay; it stays on the home-medication
        # list and is continued on the discharge prescription.
        _interval = dosing_interval_days(order.frequency or "")
        if _interval and _interval > home_medication_max_order_interval_days():
            continue
        orders.append(order)
        med_idx += 1

    # `rng` argument is retained for signature/backward compat; the
    # sampling that consumed it now lives in `_derive_home_medications`.
    _ = rng
    # Issue #4548: `state` is no longer read (the renal holds read the
    # patient's eGFR or clearance, not the unitless renal state); kept for the
    # callers' signature.
    _ = state

    return [*orders, *admission_hold_markers], monitoring


def _claim_draw(
    drawn: dict[datetime, set[str]],
    placed_orders: Iterable[Order],
    at: datetime,
    test: str,
    carried: set[str] | None = None,
) -> bool:
    """Whether monitoring ``test`` adds an analyte to the draw at ``at`` (Issue #4040).

    A draw holds each analyte once (lab-orders spec): the analytes already
    ordered at ``at`` (``placed_orders``, ``carried``) and by the tests claimed
    before it in ``drawn`` are not ordered again, and a test whose analytes
    are all held is not placed. The analytes of a placed test are claimed."""
    held = drawn.setdefault(at, set(placed_lab_analytes(placed_orders, at)))
    held |= carried or set()
    wanted: set[str] = set()
    for target in lab_order_targets(test):
        wanted |= lab_analytes(target.name)
    if wanted <= held:
        return False
    held |= wanted
    return True


def _runs_instead(home: Order, admission: Order) -> Order:
    """Which of a home order and an admission order of one drug and route class
    runs (Issue #4041): a scheduled order outranks an as-needed one (its doses
    already cover the as-needed use, a second order would only raise the daily
    dose); between two scheduled or two as-needed orders the admission order,
    the current treatment plan, runs."""
    from clinosim.modules.order.supersede import is_as_needed

    if is_as_needed(admission) and not is_as_needed(home):
        return home
    return admission


# Issue #4567: the hold reason of a home medication an admission order of the
# same drug in another route class replaces (a key of
# ``locale/shared/medication_hold_reasons.yaml``, which words it as a change).
HOME_DUPLICATE_HOLD_REASON = "Therapeutic duplication: home drug replaced by the inpatient order of the same drug"


def _hold_home_for_admission_order(
    home: Order, admission: Order, lang: str, *, patient: PatientProfile, admission_datetime: datetime
) -> None:
    """Hold the continued home order ``home`` on admission because the admission
    order ``admission`` gives the same drug by another route (Issue #4567,
    therapeutic duplication): the admission order runs unchanged and states the
    home medication it replaces, and the hold is logged like the other admission
    holds (``_log_disease_medication_hold``, reason
    :data:`HOME_DUPLICATE_HOLD_REASON`). The reason records a change, not a
    stop, so no admission stop marker is written: a stop marker of the drug
    would read as stopping the admission order too. Draws nothing."""
    dose = f" {home.dose_quantity:g}{home.dose_unit}" if home.dose_quantity is not None else ""
    drug_text = localize_drug_name(f"{home.display_name}{dose}", lang)
    admission.notes.append({"text": t("order_intent.replaces_home_medication", lang, drug=drug_text)})
    _log_disease_medication_hold(
        patient,
        encounter_id=home.encounter_id,
        held_drug_name=home.display_name,
        held_drug_name_ja=localize_drug_name(home.display_name, "ja"),
        hold_reason=HOME_DUPLICATE_HOLD_REASON,
        disease_id="therapeutic_duplication",
        timestamp=admission_datetime,
    )
    count("medication.home_reconciliation.other_route_home_held")


def reconcile_home_and_admission_orders(
    orders: list[Order],
    home_order_ids: Collection[str],
    country: str,
    *,
    patient: PatientProfile,
    admission_datetime: datetime,
) -> list[Order]:
    """Place one order per drug and route class when a continued home medication
    meets an admission order of the same drug (Issue #4041; spec principle 2,
    one active order per drug).

    A home order (``home_order_ids``) and an admission medication order of the
    same drug and route class (``route_class``: an inhaler and a nebulizer are
    both inhalation) are not both placed: the one :func:`_runs_instead` names
    runs and carries a note stating the order it stands for, the other is not
    placed. The home medication stays on the home-medication list and the
    discharge prescription either way. A one-time dose and a stop marker replace
    nothing. Issue #4567: a home order with no admission order of its route
    class but one of the same drug in another route class (the home
    acetaminophen PO beside the sepsis protocol's IV acetaminophen) is held for
    that order (:func:`_hold_home_for_admission_order`), so one order of the
    drug runs. Runs after the admission drug-safety gate, so both orders are
    ones the gate let through; draws nothing.
    """
    from clinosim.codes.drugs import route_class

    lang = lang_for(country_slot(country))
    admission = [
        o
        for o in orders
        if o.order_type == OrderType.MEDICATION
        and o.order_id not in home_order_ids
        and not o.single_dose
        and o.status == OrderStatus.PLACED
        and not is_stop_marker(o)
    ]
    count(
        "stop_marker.reconcile_home_and_admission.filter",
        when=any(is_stop_marker(o) for o in orders),
    )
    dropped: set[str] = set()
    for home in [o for o in orders if o.order_id in home_order_ids]:
        match = next(
            (
                a
                for a in admission
                if a.order_id not in dropped
                and is_same_drug(a.drug_id or a.display_name, home.drug_id or home.display_name)
                and route_class(a.route or "") == route_class(home.route or "")
            ),
            None,
        )
        if match is None:
            # Issue #4567: the same drug by another route replaces the home order.
            other_route = next(
                (
                    a
                    for a in admission
                    if a.order_id not in dropped
                    and is_same_drug(a.drug_id or a.display_name, home.drug_id or home.display_name)
                ),
                None,
            )
            if other_route is not None:
                _hold_home_for_admission_order(
                    home, other_route, lang, patient=patient, admission_datetime=admission_datetime
                )
                dropped.add(home.order_id)
            continue
        kept = _runs_instead(home, match)
        if kept is home:
            # A home order that stays beside an admission order of the same route class must not also run
            # beside an admission order of the same drug in another route class (the home acetaminophen PO
            # that covers the protocol's as-needed PO order, and the protocol's IV order): that admission
            # order replaces it, as above.
            other_route = next(
                (
                    a
                    for a in admission
                    if a.order_id not in dropped
                    and a is not match
                    and is_same_drug(a.drug_id or a.display_name, home.drug_id or home.display_name)
                ),
                None,
            )
            if other_route is not None:
                _hold_home_for_admission_order(
                    home, other_route, lang, patient=patient, admission_datetime=admission_datetime
                )
                dropped.update({home.order_id, match.order_id})
                continue
        dose = f" {home.dose_quantity:g}{home.dose_unit}" if home.dose_quantity is not None else ""
        drug_text = localize_drug_name(f"{home.display_name}{dose}", lang)
        key = "home_medication_covers_as_needed" if kept is home else "replaces_home_medication"
        kept.notes.append({"text": t(f"order_intent.{key}", lang, drug=drug_text)})
        dropped.add(match.order_id if kept is home else home.order_id)
        count("medication.home_reconciliation.home_kept", when=kept is home)
        count("medication.home_reconciliation.admission_kept", when=kept is not home)
    return [o for o in orders if o.order_id not in dropped]


def scheduled_order_covering(order: Order, orders: list[Order], country: str) -> Order | None:
    """The running scheduled order of ``orders`` that already gives the drug of
    the as-needed medication ``order``, or ``None`` (Issue #4569; spec principle
    2, one running order per drug).

    When ``order`` is an as-needed (PRN) order and the running order of its drug
    (``running_order``: the last order of the drug's course that no stop marker
    ended, of any route) is a scheduled order, ``order`` is not placed: the
    scheduled doses already cover the as-needed use (the ordering
    :func:`_runs_instead` applies at admission, Issue #4041). The running order
    then states it in a note, once. A one-time dose, a stop marker, an order
    that is not as-needed, and an as-needed order beside another as-needed
    order of the drug (the supersede step replaces one with the other) are not
    covered. Draws nothing."""
    from clinosim.modules.order.medication_course import running_order
    from clinosim.modules.order.supersede import is_as_needed

    if order.order_type != OrderType.MEDICATION or order.single_dose or is_stop_marker(order):
        return None
    if not is_as_needed(order):
        return None
    running = running_order(orders, order.drug_id or order.display_name)
    if running is None or running.single_dose or is_as_needed(running):
        return None
    lang = lang_for(country_slot(country))
    dose = f" {running.dose_quantity:g}{running.dose_unit}" if running.dose_quantity is not None else ""
    drug_text = localize_drug_name(f"{running.display_name}{dose}", lang)
    note = {"text": t("order_intent.scheduled_order_covers_as_needed", lang, drug=drug_text)}
    if note not in running.notes:
        running.notes.append(note)
    count("medication.one_running_order.as_needed_covered_by_scheduled")
    return running


def _place_chronic_monitoring_orders(
    monitoring: list[dict],
    patient_id: str,
    day: int,
    admission_datetime: datetime,
    rng: np.random.Generator,
    encounter_id: str = "",
    ordered_by: str = "",
    already_drawn: set[str] | None = None,
    placed_orders: Iterable[Order] = (),
) -> list[Order]:
    """Place additional lab orders for chronic condition monitoring.

    ``already_drawn`` is the set of canonical analytes ordered for the day's
    morning draw (``placed_lab_analytes``): a once-daily monitoring test already
    in it is not ordered a second time, since a second order is resulted with
    independent noise (Issue #3869). The qid/tid schedules are deliberate
    repeats and are kept, except that a slot at the time of a draw that already
    holds the analyte (``placed_orders``) is not ordered, and no test is ordered
    twice at one time (Issue #4040).
    """
    orders: list[Order] = []
    drawn: dict[datetime, set[str]] = {}

    for i, mon in enumerate(monitoring):
        # A vital sign (SpO2) is recorded with the vitals, not ordered (Issue #2583).
        if not lab_order_targets(mon["test"]):
            continue
        freq = mon.get("frequency", "daily")

        # Frequency-based scheduling
        if freq == "every_3_days" and day % 3 != 0:
            continue
        if freq == "qid":
            # Multiple times per day — handled differently (monitoring, not standard lab)
            # Generate separate orders at each time
            times = mon.get("times", [6, 11, 17, 21])
            for t_idx, hour in enumerate(times):
                order_time = datetime(
                    admission_datetime.year,
                    admission_datetime.month,
                    admission_datetime.day,
                    hour,
                    0,
                ) + timedelta(days=day)
                if order_time < admission_datetime or not _claim_draw(drawn, placed_orders, order_time, mon["test"]):
                    continue
                orders.append(
                    Order(
                        order_id=f"ORD-{encounter_id}-CM-D{day:02d}-{i:02d}-{t_idx}",
                        encounter_id=encounter_id,
                        patient_id=patient_id,
                        order_type=OrderType.LAB,
                        order_code="",
                        display_name=mon["test"],
                        urgency="routine",
                        clinical_intent=mon.get("intent")
                        or t("order_intent.chronic_monitoring", "en", test=mon["test"]),
                        # Issue #871: JA display for JP SR reasonCode.text.
                        # Reads `intent_ja` from the YAML spec; falls back to
                        # a shell-translated default when the YAML has not
                        # yet been extended.
                        clinical_intent_ja=mon.get("intent_ja")
                        or t("order_intent.chronic_monitoring", "ja", test=order_test_display(mon["test"], "ja")),
                        ordered_datetime=order_time,
                        ordered_by=ordered_by,
                        status=OrderStatus.PLACED,
                    )
                )
            continue

        if freq == "tid":
            times = [8, 14, 20]
            for t_idx, hour in enumerate(times):
                order_time = datetime(
                    admission_datetime.year,
                    admission_datetime.month,
                    admission_datetime.day,
                    hour,
                    0,
                ) + timedelta(days=day)
                if order_time < admission_datetime or not _claim_draw(drawn, placed_orders, order_time, mon["test"]):
                    continue
                orders.append(
                    Order(
                        order_id=f"ORD-{encounter_id}-CM-D{day:02d}-{i:02d}-{t_idx}",
                        encounter_id=encounter_id,
                        patient_id=patient_id,
                        order_type=OrderType.LAB,
                        order_code="",
                        display_name=mon["test"],
                        urgency="routine",
                        clinical_intent=mon.get("intent")
                        or t("order_intent.chronic_monitoring", "en", test=mon["test"]),
                        # Issue #871: JA display for JP SR reasonCode.text.
                        # Reads `intent_ja` from the YAML spec; falls back to
                        # a shell-translated default when the YAML has not
                        # yet been extended.
                        clinical_intent_ja=mon.get("intent_ja")
                        or t("order_intent.chronic_monitoring", "ja", test=order_test_display(mon["test"], "ja")),
                        ordered_datetime=order_time,
                        ordered_by=ordered_by,
                        status=OrderStatus.PLACED,
                    )
                )
            continue

        # Default: daily at 06:00. An analyte the morning draw already holds
        # (protocol daily labs, complication monitoring) is measured once.
        order_time = datetime(
            admission_datetime.year,
            admission_datetime.month,
            admission_datetime.day,
            6,
            0,
        ) + timedelta(days=day)
        if not _claim_draw(drawn, placed_orders, order_time, mon["test"], already_drawn):
            continue
        orders.append(
            Order(
                order_id=f"ORD-{encounter_id}-CM-D{day:02d}-{i:02d}",
                encounter_id=encounter_id,
                patient_id=patient_id,
                order_type=OrderType.LAB,
                order_code="",
                display_name=mon["test"],
                urgency="routine",
                clinical_intent=mon.get("intent") or t("order_intent.chronic_monitoring", "en", test=mon["test"]),
                # Issue #871: JA display for JP SR reasonCode.text.
                clinical_intent_ja=mon.get("intent_ja")
                or t("order_intent.chronic_monitoring", "ja", test=order_test_display(mon["test"], "ja")),
                ordered_datetime=order_time,
                ordered_by=ordered_by,
                status=OrderStatus.PLACED,
            )
        )

    return orders


MIN_PRN_PAIN_NON_OPIOID: int = 4
MIN_PRN_PAIN_OPIOID: int = 7
MIN_PRN_SYMPATHETIC: float = 0.25
PRN_ADMIN_DELAY_MINUTES: int = 10


def generate_prn_administrations(
    orders: list[Order],
    vitals_today: list[VitalSignRecord],
    state: PhysiologicalState,
    last_given: dict[str, datetime],
    aki: AkiCourse | None = None,
) -> list[MedicationAdministration]:
    """On-demand doses of PRN analgesics / benzodiazepines (Issue #2085).

    At each vitals round: non-opioids when pain >= 4, opioids when pain >= 7,
    benzodiazepines while ``sympathetic_activation`` >= 0.25 (CIWA-Ar >= 8-10),
    a short-acting bronchodilator when the round shows respiratory distress
    (Issue #4048, ``order.prn_bronchodilator``).
    The order's frequency is the minimum interval; ``last_given`` (order_id ->
    last dose time) carries it across days. Deterministic (no RNG draw).
    ``aki`` (Issue #3281): an NSAID is not given while the latest creatinine
    meets the AKI definition.
    """
    out: list[MedicationAdministration] = []
    prn_orders = [
        o
        for o in orders
        if o.order_type == OrderType.MEDICATION and o.status == OrderStatus.PLACED and is_triggered_prn(o)
    ]
    if not prn_orders:
        return out
    for vs in sorted(vitals_today, key=lambda v: v.recorded_datetime):
        pain = vs.pain_score
        for order in prn_orders:
            cat = prn_category(order.display_name)
            if cat == "non_opioid":
                due = pain is not None and pain >= MIN_PRN_PAIN_NON_OPIOID
            elif cat == "opioid":
                due = pain is not None and pain >= MIN_PRN_PAIN_OPIOID
            elif cat == "bronchodilator":
                due = is_bronchodilator_due(vs)
            else:
                due = state.sympathetic_activation >= MIN_PRN_SYMPATHETIC
            if not due:
                continue
            # Issue #4048: an order of a stated window is given within it only.
            if order.administration_start is not None and vs.recorded_datetime < order.administration_start:
                continue
            if order.administration_end is not None and vs.recorded_datetime >= order.administration_end:
                continue
            if aki is not None and holds_for_aki(order.drug_id or order.display_name):
                if aki.is_active_at(vs.recorded_datetime):
                    continue
            per_day = int(getattr(order, "frequency_per_day", None) or 4)
            interval = timedelta(hours=24 / max(per_day, 1))
            prev = last_given.get(order.order_id)
            given_at = vs.recorded_datetime + timedelta(minutes=PRN_ADMIN_DELAY_MINUTES)
            if prev is not None and given_at - prev < interval:
                continue
            last_given[order.order_id] = given_at
            dose = f"{order.dose_quantity}{order.dose_unit}" if order.dose_quantity is not None else ""
            out.append(
                MedicationAdministration(
                    order_id=order.order_id,
                    drug_name=order.display_name,
                    scheduled_datetime=given_at,
                    actual_datetime=given_at,
                    status="given",
                    dose=f"{dose} PRN".strip(),
                    route=order.route or "",
                    administered_by=vs.measured_by or "",
                )
            )
    return out


def doses_before_discharge(
    administrations: list[MedicationAdministration], discharge: datetime
) -> list[MedicationAdministration]:
    """The administrations of the discharge day's MAR (``daily_loop._discharge_day_doses``,
    which charts the whole calendar day) given or held at or before ``discharge``
    (Issue #4430): the dose time is the time given, else the scheduled time, so a
    dose whose timing jitter falls after the discharge is not kept. Draws nothing."""
    kept = [m for m in administrations if (m.actual_datetime or m.scheduled_datetime) <= discharge]
    count("discharge_day.mar.kept_before_discharge", len(kept))
    return kept


def missed_single_doses(
    patient: PatientProfile,
    orders: list[Order],
    administrations: list[MedicationAdministration],
    admission_datetime: datetime,
    stay_end: datetime,
    *,
    roster: StaffRoster | None,
    ward: str = "",
    department: str = "",
) -> list[MedicationAdministration]:
    """The dose of each one-time order the daily MAR never reached (Issue #3043).

    ``order.mar.generate_mar`` gives a one-time order on the stay day matching its
    calendar date. An order placed on the last stay day but dated the next
    calendar day (a late-evening admission's escalation order at "day N
    10:00") falls after the last day and was never given. Each such order
    ordered before ``stay_end`` (the discharge) gets its single dose. No
    draws: the time and the nurse come from hashes. Since Issue #4430 the
    discharge day's MAR charts a one-time order dated on the discharge day
    before this runs; what remains is a one-time order placed on an earlier day
    after that day's MAR call."""
    from clinosim.modules.order.placed_order_mar import stable_nurse

    given_ids = {m.order_id for m in administrations}
    out: list[MedicationAdministration] = []
    for order in orders:
        if (
            order.order_type != OrderType.MEDICATION
            or order.status != OrderStatus.PLACED
            or not getattr(order, "single_dose", False)
            or order.order_id in given_ids
        ):
            continue
        ordered = order.ordered_datetime or admission_datetime
        given = max(ordered, admission_datetime) + timedelta(
            minutes=first_dose_delay_min(patient.patient_id, order.order_id, "single")
        )
        if given >= stay_end:
            continue
        count("medication.missed_single_dose.charted")
        out.append(
            MedicationAdministration(
                order_id=order.order_id,
                drug_name=order.display_name,
                scheduled_datetime=given,
                actual_datetime=given,
                status="given",
                dose=given_dose_text(order, patient) if order.dose_quantity else no_amount_dose_text(order),
                route=order.route or determine_route(order.display_name, order.clinical_intent, order.drug_id),
                administered_by=stable_nurse(roster, order.order_id, ward=ward, department=department)
                or FALLBACK_NURSE_ID,
            )
        )
    return out


def time_pre_incision_doses(
    patient: PatientProfile,
    orders: list[Order],
    administrations: list[MedicationAdministration],
    leads: dict[str, int],
    incision: datetime,
    *,
    roster: StaffRoster | None,
    ward: str = "",
    department: str = "",
) -> list[MedicationAdministration]:
    """The administrations with each pre-incision dose (``leads``: order id to minutes, from
    ``order.engine.pre_incision_leads``, Issue #5261) given that many minutes before ``incision``, never
    before its order. Called once the operation has its time in the stay (``fit_procedures_in_stay``): a
    dose the MAR charted at its ordinary time is moved, and one it could not chart (the operation is on
    the discharge day) is added. No draws: the nurse comes from hashes."""
    from clinosim.modules.order.placed_order_mar import stable_nurse

    due = {
        order.order_id: (order, max(order.ordered_datetime, incision - timedelta(minutes=leads[order.order_id])))
        for order in orders
        if order.order_id in leads and order.status == OrderStatus.PLACED
    }
    out: list[MedicationAdministration] = []
    charted: set[str] = set()
    for mar in administrations:
        if mar.order_id in due:
            charted.add(mar.order_id)
            mar.scheduled_datetime = mar.actual_datetime = due[mar.order_id][1]
        out.append(mar)
    for order_id, (order, given) in due.items():
        count("medication.pre_incision_dose.timed")
        if order_id in charted:
            continue
        out.append(
            MedicationAdministration(
                order_id=order_id,
                drug_name=order.display_name,
                drug_id=order.drug_id,
                scheduled_datetime=given,
                actual_datetime=given,
                status="given",
                dose=given_dose_text(order, patient) if order.dose_quantity else no_amount_dose_text(order),
                route=order.route or determine_route(order.display_name, order.clinical_intent, order.drug_id),
                administered_by=stable_nurse(roster, order_id, ward=ward, department=department) or FALLBACK_NURSE_ID,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Issue #1066 (drug_safety): admission-order contraindication gate.
# ---------------------------------------------------------------------------


def _log_admission_yield_hold(
    patient: PatientProfile,
    held: str,
    keeper: Order,
    verdict: Any,
    *,
    encounter_id: str,
    at: datetime,
) -> None:
    """Log the admission hold of the home medication ``held`` that leaves beside the
    accepted ``keeper`` order under ``verdict``'s rule (Issue #4258): the rule's
    ``yield_stop`` reason (``drug_safety.yield_stop_entry``) as a ``hold`` at the
    admission, like the other admission holds; no hospital day, as the drug was never
    ordered in the stay. Draws nothing."""
    from dataclasses import replace

    from clinosim.modules import drug_safety

    entry = drug_safety.yield_stop_entry(
        verdict, encounter_id=encounter_id, stopped=held, kept=keeper.display_name, at=at, hospital_day=1
    )
    patient.safety_skip_log.append(replace(entry, event_type="hold", stopped_on_day=None))
    count(f"drug_safety_gate.admission_yield.held.{str(verdict.rule_id).replace('-', '_')}")


def apply_drug_safety_gate_to_orders(
    candidate_orders: list[Order],
    *,
    patient: PatientProfile,
    encounter_id: str,
    ordered_datetime: datetime,
    attending_id: str = "",
    protocol: Any = None,
    country: str,
    already_accepted_meds: list[str] | None = None,
    already_accepted_ids: Collection[str] = (),
    same_drug_reorder: bool = False,
    alternative_groups: Iterable[Iterable[str]] = (),
) -> list[Order]:
    """Filter a stream of candidate medication Orders through
    ``drug_safety.check_pair``, the drug-vs-disease rules and the
    drug-vs-allergy rules (``patient.allergies``, Issue #2924).

    C7b / Issue #1100 generalization: this is the shared per-order gate
    used by every issuance path (admission, daily_loop step-up,
    outpatient, ED, POST_ENCOUNTER enrichers). Real EHR CPOE prevents
    contraindicated orders at entry time; this function reproduces that
    by walking the candidate MedicationOrder list in order, checking
    each candidate against every previously-accepted med, and:

      - severity == major / contraindicated: drop the candidate, try
        ``suggest_alternative`` (disease_ctx-first, generic pool second),
        emit the substitute in place if one is available.
      - severity == moderate: keep the order but append a MR.note-shaped
        caution dict to ``order.notes`` (order-level list; downstream
        FHIR MR builder consumes it).
      - severity == minor / allowed: keep unchanged.

    ``already_accepted_meds`` seeds the accepted-med set. When ``None``
    (default) it is initialized from ``patient.current_medications`` —
    matching the admission-orders behavior. Callers coming from
    post-admission paths (daily_loop, POST_ENCOUNTER enrichers) should
    pass in the union of home meds + admission-accepted meds + any
    already-processed candidates for the current pass.

    ``already_accepted_ids`` are the ids of orders accepted before this pass
    (the admission orders, for the daily loop): a candidate that replaces
    one of them (``prior_order_id``, a rate change of the running heparin)
    follows its verdict, like a replacement of an order of this pass
    (Issue #3283). With ``same_drug_reorder`` (the daily loop's step-up
    orders), a candidate of a drug already accepted is a re-order of that
    drug (a dose or rate change), not checked against it
    (``drug_safety.check_candidate_against_active``).

    ``alternative_groups`` (Issue #3274) are groups of order ids that are
    alternatives in order of preference (a ``drugs.first_line`` block with
    ``select: one_of``, ``order.engine.first_line_alternative_groups``): the
    first member that passes is given and the later ones are dropped. A
    member that is ruled out is logged with the member given in its place
    as the substitute; only when every member is ruled out does the
    substitute of the first member that has one take the group's place.

    Every skip (with or without substitute) is appended to
    ``patient.safety_skip_log`` with ``encounter_id`` set and
    ``context_hint`` derived from the verdict's ``substitution_hint``.

    Issue #4258: a pair rule's kept side wins over the active medications the
    pass starts from (the seed: the home medications at admission), as in the
    day loop (Issue #4249). A new order of the kept class
    (``drug_safety.drugs_yielding_to``; a prophylactic dose a protocol orders
    on admission included) is not checked against a seed drug of the
    rule's other side (the home NSAID beside an admission anticoagulant). Once
    that order is accepted, the seed drug leaves: its continuation order of
    this pass (a home-medication order, one :func:`_generate_home_medication_orders`
    made) is not placed and the hold is logged with the rule's reason
    (:func:`_log_admission_yield_hold`). When the order is rejected for another
    rule, the seed drug stays. The day loop removes the yielding drugs from
    ``already_accepted_meds`` itself, so nothing yields there.

    Non-medication orders (labs, imaging, supportive/care-plan) pass
    through unchanged.

    Never raises. Determinism: no RNG consumed — verdicts are pure yaml
    lookups; substitution picks the first conflict-free alternative in
    yaml order.
    """
    from clinosim.modules import drug_safety
    from clinosim.modules.drug_safety.verdict import SafetySkipEntry

    # Existing active meds visible to the gate. When ``already_accepted_meds``
    # is None, seed from patient home meds (matches admission-orders
    # historical behavior). Otherwise use the caller-supplied set — it
    # already reflects home + admission + prior-day acceptance for
    # post-admission passes.
    home_med_names: list[str] = drug_safety.active_medications(patient)
    if already_accepted_meds is None:
        seed = list(home_med_names)
    else:
        seed = list(already_accepted_meds)
    # Canonicalise once so the bypass check below matches regardless of
    # dose-suffixed input. Bypass covers home meds specifically so a
    # continue-home-med order doesn't get flagged against its own
    # chronic-list sibling.
    _canonical_home = {drug_safety.canonical_name(name) or name.strip().lower() for name in home_med_names}

    out: list[Order] = []
    accepted_med_names: list[str] = seed
    # Issue #4258: the seed drugs that leave beside an accepted order of a rule's
    # kept side, {seed name: (kept order, verdict)}, and the continuation orders
    # of the seed drugs accepted in this pass.
    seed_names = set(seed)
    leaving: dict[str, tuple[Order, Any]] = {}
    continuation_orders: list[Order] = []
    substitute_seq = 0
    # Issue #3002: a maintenance order that replaces an order of this pass
    # (``prior_order_id``, e.g. the loading dose of the same drug) follows
    # that order's verdict instead of being checked against it.
    # Issue #3283: and so does one that replaces an order accepted before it.
    accepted_ids: set[str] = set(already_accepted_ids)
    rejected_ids: set[str] = set()
    # Issue #2924: the patient's active allergies rule out drugs too.
    allergen_codes = drug_safety.allergy_entries(getattr(patient, "allergies", None) or [])
    # Issue #5083: a patient pregnant at the order time is gated by the pregnancy rules too.
    pregnancy_weeks = drug_safety.gestational_weeks(getattr(patient, "state_periods", None) or (), ordered_datetime)
    condition_codes = drug_safety.condition_entries(patient.chronic_conditions or [])

    # Issue #3274: alternative groups, by the members present in this pass.
    _present = {o.order_id for o in candidate_orders}
    _groups = [[oid for oid in ids if oid in _present] for ids in alternative_groups]
    group_of = {oid: gi for gi, ids in enumerate(_groups) for oid in ids}
    group_chosen: set[int] = set()
    group_ruled_out: dict[int, list[tuple[SafetySkipEntry, Order, str | None]]] = {}

    def _mark_chosen(order: Order) -> None:
        """A group member is given: the members ruled out before it name it
        as their substitute."""
        gi = group_of.get(order.order_id)
        if gi is None:
            return
        group_chosen.add(gi)
        for entry, _order, _hint in group_ruled_out.pop(gi, []):
            entry.substituted_with = order.display_name
            entry.substituted_with_ja = drug_safety.japanese_display(order.display_name) or localize_drug_name(
                order.display_name, "ja"
            )

    def _substitute_order(order: Order, candidate: str, alt: drug_safety.AlternativeDrug) -> Order:
        nonlocal substitute_seq
        substitute_seq += 1
        sub_order = Order(
            order_id=f"ORD-{encounter_id}-SUB-{substitute_seq:02d}",
            encounter_id=encounter_id,
            patient_id=patient.patient_id,
            order_type=OrderType.MEDICATION,
            order_code="",
            display_name=alt.drug,
            urgency=order.urgency or "routine",
            clinical_intent=t("order_intent.contraindication_alternative", "en", candidate=candidate, drug=alt.drug),
            clinical_intent_ja=t(
                "order_intent.contraindication_alternative",
                "ja",
                # Issue #3107: the avoided drug's Japanese name.
                candidate=localize_drug_name(candidate, "ja"),
                drug=alt.drug_ja,
            ),
            ordered_datetime=order.ordered_datetime,
            ordered_by=order.ordered_by or attending_id,
            status=OrderStatus.PLACED,
            route=alt.default_route,
            frequency=alt.default_frequency.upper() if alt.default_frequency else "",
            # Issue #3242: the substitute takes the replaced order's place
            # in its order set.
            order_set=order.order_set,
        )
        if alt.default_dose:
            from clinosim.modules.order.engine import enrich_medication_order

            enrich_medication_order(sub_order, alt.default_dose)
        return sub_order

    for order in candidate_orders:
        if order.order_type != OrderType.MEDICATION:
            out.append(order)
            continue

        candidate = order.display_name or ""
        if not candidate:
            out.append(order)
            continue
        _prior = getattr(order, "prior_order_id", "") or ""
        if _prior in accepted_ids:
            out.append(order)
            accepted_ids.add(order.order_id)
            continue
        if _prior in rejected_ids:
            rejected_ids.add(order.order_id)
            continue
        _group = group_of.get(order.order_id)
        if _group is not None and _group in group_chosen:
            # Issue #3274: an alternative to the member already given.
            rejected_ids.add(order.order_id)
            continue

        # Issue #1066: home-medication continuation orders re-emit drugs already
        # in ``patient.current_medications``. The activator has already made
        # the chronic-pair decision; re-gating a home-med continuation
        # against its own siblings would spuriously skip legitimate chronic
        # co-therapy (e.g. Apixaban continuation getting flagged against a
        # sibling Aspirin that itself sits in current_medications from a
        # separate chronic condition — see the anticoag-carryforward
        # integration test). Only gate NEW additions on top of the chronic
        # baseline.
        _canonical_candidate = drug_safety.canonical_name(candidate) or candidate.strip().lower()
        if _canonical_candidate in _canonical_home and not drug_safety.check_candidate_against_pregnancy(
            candidate, pregnancy_weeks
        ):
            # Issue #4258: the continuation of a home drug that left is not placed
            # (its hold is logged after the pass).
            continuation_orders.append(order)
            if _leaving_entry(leaving, candidate) is not None:
                continue
            out.append(order)
            accepted_med_names.append(candidate)
            accepted_ids.add(order.order_id)
            _mark_chosen(order)
            continue

        # Issue #4258: the seed drugs this order makes leave are not checked against.
        yielding = drug_safety.drugs_yielding_to(candidate, [n for n in accepted_med_names if n in seed_names])
        _yield_names = {name for name, _ in yielding}
        verdicts = drug_safety.check_candidate_against_active(
            candidate,
            [n for n in accepted_med_names if n not in _yield_names] if yielding else accepted_med_names,
            same_drug_reorder=same_drug_reorder,
        )
        # Issue #2855: drug-vs-disease rules (e.g. oxidant drugs in G6PD
        # deficiency) apply to every new order, not only to chronic sampling.
        # Issue #2924: and the patient's allergies, except on a "DISCONTINUE: X"
        # marker, which stops a drug rather than giving it.
        count("stop_marker.drug_safety_gate.marker_candidate", when=is_stop_marker(candidate))
        verdicts = (
            list(verdicts)
            + drug_safety.check_candidate_against_disease_state(candidate, condition_codes)
            + drug_safety.check_candidate_against_pregnancy(candidate, pregnancy_weeks)
            + (
                []
                if is_stop_marker(candidate)
                else drug_safety.check_candidate_against_allergies(candidate, allergen_codes)
            )
        )
        worst = max(
            (v for v in verdicts if not v.is_allowed),
            key=lambda v: drug_safety.SEVERITY_RANK[v.severity],
            default=None,
        )
        decision_log.decision(
            "drug_safety.gate",
            patient_id=patient.patient_id,
            encounter_id=encounter_id,
            fired=worst is not None,
            reason=worst.rule_id if worst is not None else None,
            candidate=candidate,
            action=worst.default_action if worst is not None else None,
        )
        # Issue #3234: in an acute coronary syndrome a patient on an oral
        # anticoagulant gets the antiplatelets of the ACS plan (the regimen
        # the discharge prescription applies): aspirin / clopidogrel are given
        # with the plan's caution, another P2Y12 inhibitor becomes clopidogrel.
        plan_action = (
            drug_safety.acs_plan_action(candidate, verdicts)
            if worst is not None and getattr(protocol, "acs_antithrombotic_plan", False) is True
            else None
        )
        if plan_action == "keep" and worst is not None:
            worst = drug_safety.acs_plan_verdict(worst, keep=True)

        if worst is not None and worst.default_action == "skip":
            indication = worst.substitution_hint
            alt: drug_safety.AlternativeDrug | None
            if _group is not None:
                # Issue #3274: a later member may be given instead; the
                # substitute is chosen once every member is ruled out.
                alt = None
            elif plan_action == "switch":
                worst = drug_safety.acs_plan_verdict(worst, keep=False)
                alt = drug_safety.acs_plan_p2y12_alternative()
            else:
                alt = drug_safety.suggest_alternative(
                    candidate,
                    indication,
                    active_meds=accepted_med_names,
                    disease_ctx=protocol,
                    country=country,
                    allergen_codes=allergen_codes,
                )
            conflict_en, conflict_ja = drug_safety.conflict_display(worst)
            patient.safety_skip_log.append(
                SafetySkipEntry(
                    encounter_id=encounter_id,
                    candidate_drug=candidate,
                    candidate_drug_ja=(drug_safety.japanese_display(candidate) or candidate),
                    active_conflict=conflict_en,
                    active_conflict_ja=conflict_ja,
                    verdict=worst,
                    substituted_with=alt.drug if alt else None,
                    substituted_with_ja=(alt.drug_ja if alt else None),
                    context_hint=indication,
                    timestamp=ordered_datetime.isoformat(),
                )
            )
            rejected_ids.add(order.order_id)
            if _group is not None:
                ruled_out = group_ruled_out.setdefault(_group, [])
                ruled_out.append((patient.safety_skip_log[-1], order, indication))
                if order.order_id != _groups[_group][-1]:
                    continue
                # Every member is ruled out: the substitute of the first
                # member that has one.
                for entry, member, hint in ruled_out:
                    member_drug = member.display_name or ""
                    alt = drug_safety.suggest_alternative(
                        member_drug,
                        hint,
                        active_meds=accepted_med_names,
                        disease_ctx=protocol,
                        country=country,
                        allergen_codes=allergen_codes,
                    )
                    if alt is not None:
                        entry.substituted_with = alt.drug
                        entry.substituted_with_ja = alt.drug_ja
                        out.append(_substitute_order(member, member_drug, alt))
                        accepted_med_names.append(alt.drug)
                        break
                continue
            if alt is None:
                # Fully skip — order dropped
                continue
            # Emit substitute in place
            out.append(_substitute_order(order, candidate, alt))
            accepted_med_names.append(alt.drug)
            continue

        if worst is not None and worst.default_action == "emit_with_note":
            # Issue #3929: ``country`` may be the disease-YAML slot (``japan``);
            # the language map is keyed by country code.
            lang = lang_for(country_slot(country))
            note_text = localized_field(worst, "rationale", lang)
            note_entry = {
                "text": t("order_intent.interaction_caution", lang, note=note_text),
                "authorReference": {"display": t("order_intent.interaction_check_author", lang)},
            }
            order.notes.append(note_entry)

        out.append(order)
        accepted_med_names.append(candidate)
        accepted_ids.add(order.order_id)
        _mark_chosen(order)
        if yielding:
            # Issue #4258: the order is accepted, so the seed drugs it yields to leave.
            accepted_med_names[:] = [n for n in accepted_med_names if n not in _yield_names]
            for name, verdict in yielding:
                leaving.setdefault(name, (order, verdict))

    if leaving:
        out = _hold_leaving_continuations(
            out, continuation_orders, leaving, patient, encounter_id=encounter_id, at=ordered_datetime
        )
    return out


def _leaving_entry(leaving: dict[str, tuple[Order, Any]], name: str) -> tuple[str, Order, Any] | None:
    """``(seed name, kept order, verdict)`` of the drug ``name`` names among ``leaving``
    (catalog identity, ``same_drug``), or None."""
    for seed_name, (keeper, verdict) in leaving.items():
        if seed_name == name or is_same_drug(seed_name, name):
            return seed_name, keeper, verdict
    return None


def _hold_leaving_continuations(
    out: list[Order],
    continuations: list[Order],
    leaving: dict[str, tuple[Order, Any]],
    patient: PatientProfile,
    *,
    encounter_id: str,
    at: datetime,
) -> list[Order]:
    """``out`` without the continuation orders of the seed drugs that left (Issue #4258),
    whichever came first in the pass; each drug's hold is logged once
    (:func:`_log_admission_yield_hold`). A drug that left with no continuation order in
    the pass (one an earlier admission hold already kept out) gets no second entry.
    Draws nothing."""
    dropped: set[str] = set()
    held: set[str] = set()
    for order in continuations:
        found = _leaving_entry(leaving, order.display_name or "")
        if found is None:
            continue
        seed_name, keeper, verdict = found
        dropped.add(order.order_id)
        if seed_name not in held:
            held.add(seed_name)
            _log_admission_yield_hold(patient, seed_name, keeper, verdict, encounter_id=encounter_id, at=at)
    return [o for o in out if o.order_id not in dropped]


def log_allergy_skip(
    patient: PatientProfile,
    drug_name: str,
    verdict: Any,
    *,
    encounter_id: str,
    timestamp: datetime,
    substituted_with: str | None = None,
) -> None:
    """Issue #2924: record a prescription item dropped for a recorded allergy
    (``verdict``, from ``drug_safety.allergy_skip_verdict``) on
    ``patient.safety_skip_log``, with the substitute drug when there is one."""
    from clinosim.modules import drug_safety
    from clinosim.modules.drug_safety.verdict import SafetySkipEntry

    conflict_en, conflict_ja = drug_safety.conflict_display(verdict)
    patient.safety_skip_log.append(
        SafetySkipEntry(
            encounter_id=encounter_id,
            candidate_drug=drug_name,
            candidate_drug_ja=drug_safety.japanese_display(drug_name) or drug_name,
            active_conflict=conflict_en,
            active_conflict_ja=conflict_ja,
            verdict=verdict,
            substituted_with=substituted_with,
            substituted_with_ja=(
                (drug_safety.japanese_display(substituted_with) or substituted_with) if substituted_with else None
            ),
            context_hint=verdict.substitution_hint,
            timestamp=timestamp.isoformat(),
        )
    )


def is_allergy_blocked(
    patient: PatientProfile,
    drug_name: str,
    *,
    encounter_id: str,
    timestamp: datetime,
    substituted_with: str | None = None,
) -> bool:
    """Issue #2924: True when the patient's active allergies rule out
    ``drug_name`` for a prescription that has no alternative to offer (a
    renewal, a fixed bundle item); the skip is logged."""
    from clinosim.modules import drug_safety

    verdict = drug_safety.allergy_skip_verdict(drug_name, getattr(patient, "allergies", None) or [])
    if verdict is None:
        return False
    log_allergy_skip(
        patient, drug_name, verdict, encounter_id=encounter_id, timestamp=timestamp, substituted_with=substituted_with
    )
    return True


def apply_drug_safety_gate_to_admission_orders(
    admission_orders: list[Order],
    patient: PatientProfile,
    encounter_id: str,
    admission_datetime: datetime,
    attending_id: str,
    protocol: Any = None,
    *,
    country: str,
    alternative_groups: Iterable[Iterable[str]] = (),
) -> list[Order]:
    """Backward-compat wrapper preserved from before C7b (#1100).

    Delegates to :func:`apply_drug_safety_gate_to_orders` with
    ``already_accepted_meds=None`` so the general helper seeds from
    ``patient.current_medications`` (home meds) — matching the
    admission-orders historical behavior.

    New call sites should use :func:`apply_drug_safety_gate_to_orders`
    directly and pass an explicit ``already_accepted_meds`` list that
    reflects home + admission + prior-day accepted meds.
    """
    return apply_drug_safety_gate_to_orders(
        admission_orders,
        patient=patient,
        encounter_id=encounter_id,
        ordered_datetime=admission_datetime,
        attending_id=attending_id,
        protocol=protocol,
        country=country,
        already_accepted_meds=None,
        alternative_groups=alternative_groups,
    )
