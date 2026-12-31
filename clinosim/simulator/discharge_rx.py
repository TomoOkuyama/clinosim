"""Discharge-prescription builder — extracted from `simulator/inpatient.py`.

Renal-hold filtering, exclusive-class categorical selection, chronic-medication
transcription, and disease-YAML `continue_at_discharge` continuation live here.
Called from `simulator/inpatient.py::_simulate_patient` at the discharge site.

Related design references (kept in one place for the discharge chain):
- Issue #432 : `exclusive_classes` categorical selection for `discharge_oral`
- Issue #437 : `continue_at_discharge` category flag reader
- Issue #439 : the discharge items are drawn from the stay's RNG
- Issue #440 : `_deactivate_to_layer1` sync + short-term drug_name_ja threading
- Issue #442 : structured dose / route / drug_name_ja end-to-end threading
- Issue #452 : `HomeMedication` migration
- Issue #476 : `dose_ja` / `dose_en` authored instruction propagation
- Issue #433 : `baseline_chronic_medications` immutable snapshot for
              renal-hold restart
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import partial
from typing import Any

import numpy as np

from clinosim import decision_log
from clinosim.codes.drugs import drug_classes, drug_display, drug_key
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.locale.localized import language_slot
from clinosim.modules.disease.discharge_holds import discharge_hold_drug_keys
from clinosim.modules.disease.protocol import DiseaseProtocol
from clinosim.modules.drug_safety import limit_triple_antithrombotic
from clinosim.modules.drug_safety.hyperkalemia import note_discharge_potassium
from clinosim.modules.order.culture_guided_discharge import (
    DISCHARGE_CULTURE_RULE,
    StayCultures,
    is_judged,
    is_supported,
    load_culture_guided_rules,
    parenteral_days_left,
    renal_dosed_text,
)
from clinosim.modules.order.dose_text import phased_dose_on, remaining_phase_text, split_phases
from clinosim.modules.order.entry_dose import resolve_entry_dose
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, creatinine_resulted_by
from clinosim.simulator._parameters import load_outpatient_visit
from clinosim.simulator.held_replacement import log_pair_skip, waiting_hold
from clinosim.types.complication_discharge import ComplicationDischargeEffects
from clinosim.types.encounter import ACUTE_COURSE, OrderStatus, OrderType, PrescriptionRecord
from clinosim.types.patient import PatientProfile


def _age_years_at(patient: PatientProfile, when: datetime) -> int | None:
    """The patient's completed years at ``when`` (None without a date of
    birth): the age a discharge_oral entry's ``min_age`` / ``max_age`` gate
    reads (Issue #3264)."""
    from clinosim.modules.observation.pediatric_ranges import age_in_completed_months

    months = age_in_completed_months(getattr(patient, "date_of_birth", None), when)
    return None if months is None else months // 12


def renal_hold_drugs() -> frozenset[str]:
    """The drugs of the shared renal drug list
    (``modules/drug_safety/reference_data/renal_medication_rules.yaml``; Issue
    #2296), each held at discharge by ``drug_safety.renal_list_hold`` (Issue
    #4394: the label's clearance limit, else the renal state rule of a label
    without a clearance, else not held)."""
    from clinosim.modules.drug_safety.admission_holds import load_renal_medication_rules

    return frozenset(load_renal_medication_rules())  # drug keys (Issue #2377)


def _dedup_key(name: str) -> str:
    """Cross-source drug dedup key: the catalog drug_id, else the normalised
    name (Issue #2377: "Amlodipine" and "アムロジピン" are one drug)."""
    return drug_key(name)


def _discharge_protocol_hold_reason_en(disease_id: str | None) -> str:
    """EN hold_reason for a disease-protocol-driven discharge medication hold.

    Phase 1c-5 (2026-09-23): the human-readable EN form replaces the
    machine-slug ``<disease_id> protocol hold`` that used to appear
    verbatim in narratives. When ``disease_id`` is a known complication
    slug (``heart_failure_exacerbation`` / ``acute_kidney_injury`` /
    …) the humanised ``_COMPLICATION_EN`` display is used; otherwise
    the slug is passed through so a novel disease surfaces something
    rather than being dropped.
    """
    from clinosim.modules.clinical_course.complication_labels import complication_label

    if not disease_id:
        return t("order_intent.discharge_protocol", "en")
    count("complication.label.discharge_hold_reason")
    label = complication_label(disease_id, "en") or disease_id
    # Phase 1d-73: return a bare noun phrase (no "held per…" prefix)
    # so the narrative template `- {considered} was held … because of
    # {conflict}.` doesn't compose into "…because of held per…" (a
    # broken second "held"). Sibling ``_discharge_protocol_hold_reason_ja``
    # applies the same reformulation for JA.
    return t("order_intent.disease_discharge_protocol", "en", disease=label)


def _discharge_protocol_hold_reason_ja(disease_id: str | None) -> str:
    """JA hold_reason for a disease-protocol-driven discharge medication hold.

    Phase 1c-5 (2026-09-23): pre-fix the JP p=10000 audit found the raw
    slug (``heart_failure_exacerbation protocol による保留``) leaking into
    JA narratives (~2,900 occurrences). Route the disease_id through
    ``complication_label`` so JA reads 「心不全増悪のプロトコルに
    よる保留」.
    """
    from clinosim.modules.clinical_course.complication_labels import complication_label

    if not disease_id:
        return t("order_intent.discharge_protocol", "ja")
    count("complication.label.discharge_hold_reason")
    label = complication_label(disease_id, "ja") or disease_id
    # Phase 1d-73: bare noun phrase (no 「保留」 suffix) so the JA
    # narrative template 「・{considered}：{conflict}のため今回入院中
    # は保留。」 doesn't collapse into "…保留のため…保留" (二重「保留」).
    return t("order_intent.disease_discharge_protocol", "ja", disease=label)


def _log_discharge_hold(
    patient: PatientProfile,
    encounter_id: str,
    held_drug_name: str,
    held_drug_name_ja: str,
    hold_reason: str,
    hold_reason_ja: str,
    timestamp: datetime,
    taken: frozenset[str] | None = None,
    rule_id: str = "discharge-medication-hold",
) -> None:
    """Issue #1403: record a discharge-Rx hold (renal-threshold or
    disease-protocol medication_holds) on ``patient.safety_skip_log``.
    Sister of ``medication_pipeline._log_disease_medication_hold`` for
    the discharge side. See that helper for the rationale.

    Issue #2992: "held" describes a drug the patient was taking. With
    ``taken`` (drug keys of the home medications and the stay's medication
    orders), a drug outside it is not logged: a protocol discharge drug the
    patient never started is simply not prescribed.

    Issue #4266: the renal withhold of ``_dose_for_renal`` passes no ``taken``
    and its own ``rule_id`` (``DISCHARGE_RENAL_WITHHOLD_RULE``): leaving a
    planned drug off for the clearance is a decision the discharge documents
    state, whether or not the patient took the drug.
    """
    if taken is not None and drug_key(held_drug_name) not in taken:
        return
    from clinosim.modules.drug_safety.verdict import (
        SafetySkipEntry,
        SafetyVerdict,
    )

    verdict = SafetyVerdict(
        severity="major",
        rule_id=rule_id,
        matched_classes=None,
        matched_active_drug=hold_reason,
        rationale_en=t("order_intent.discharge_hold", "en", reason=hold_reason),
        rationale_ja=t("order_intent.discharge_hold", "ja", reason=hold_reason_ja),
        substitution_hint=None,
    )
    patient.safety_skip_log.append(
        SafetySkipEntry(
            encounter_id=encounter_id,
            candidate_drug=held_drug_name,
            candidate_drug_ja=held_drug_name_ja,
            active_conflict=hold_reason,
            active_conflict_ja=hold_reason_ja,
            verdict=verdict,
            substituted_with=None,
            substituted_with_ja=None,
            context_hint=hold_reason,
            timestamp=timestamp.isoformat(),
            event_type="hold",
        )
    )


@dataclass
class _DischargeDraft:
    """The state one ``build_discharge_rx`` call builds its prescription in
    (Issue #4189): the call's arguments the per-item checks and the source
    steps read (``severity`` for the antithrombotic plan, Issue #4190), the
    drug keys a hold may name (``taken``), the protocol's discharge holds
    (``protocol_held``), the home medications a ``home_dose: resume`` entry
    continues, and the draft itself: the items so far, their dedup keys and the
    holds queued until the item list is final. ``complication_effects`` are the
    discharge consequences of the stay's complications (Issue #4201). The check
    functions and the source steps below take it as their first argument; it
    draws nothing."""

    patient: PatientProfile
    disease_id: str
    protocol: DiseaseProtocol
    admission_datetime: datetime
    encounter_id: str
    country_key: str
    ordered_drugs: Iterable[str]
    aki_active: bool
    lactate_high: bool
    complication_effects: ComplicationDischargeEffects
    renal: RenalDoseContext | None
    severity: str
    taken: frozenset[str]
    protocol_held: set[str]
    home_meds: list[Any]
    # Issue #4394: the time of the renal hold's value (the discharge), and
    # Issue #4548: the patient's eGFR and clearance at discharge by measure,
    # once a renal-list drug needed one.
    discharge_datetime: datetime | None = None
    discharge_renal_values: dict[str, float | None] = field(default_factory=dict)
    # Issue #4873: the stay's last potassium at discharge (mmol/L), ``None`` when none resulted.
    potassium: float | None = None
    # Issue #4113: the days left at discharge of the oral courses begun in
    # hospital, by drug id (``order.step_down.step_down_days_left``).
    course_days_left: Mapping[str, int] = field(default_factory=dict)
    # Issue #4764: the two phases left of a drug whose next phase was still to start (``pending_phase_doses``).
    pending_phases: Mapping[str, str] = field(default_factory=dict)
    # Issue #5260: the organisms reported by the discharge and the stay's intravenous doses in force.
    culture: StayCultures = field(default_factory=StayCultures)
    items: list[dict] = field(default_factory=list)
    seen_dedup_keys: set[str] = field(default_factory=set)
    pending_holds: list[dict] = field(default_factory=list)


def _record_hold(state: _DischargeDraft, **kwargs: Any) -> None:
    """Issue #3441: queue a discharge hold; ``pending_holds`` is logged
    after the item list is final, for the drugs it does not contain. A drug
    held twice (a protocol entry and its home-medication twin) is one hold."""
    if any(drug_key(h["held_drug_name"]) == drug_key(kwargs["held_drug_name"]) for h in state.pending_holds):
        return
    state.pending_holds.append(kwargs)


# A' Phase 1 (Issue #440) dedup: with `patient.current_medications` now
# tracking newly started drugs across encounters, both the protocol
# ``discharge_oral`` path AND the chronic-transcribe path below can
# append the same drug name. Without dedup, the same drug accumulates on
# every subsequent admission (2 admissions → 2 copies, 3 admissions → 3,
# etc.). Match key is lowercase whitespace-normalized ``drug_name``. This
# is an EXACT-name dedup: it does NOT collapse representational variants
# ("Insulin glargine" vs "Insulin glargine 4 units/kg/day") because
# dose/formulation differences are clinically meaningful and belong in
# separate line items.


def _has_aki_hold(state: _DischargeDraft, drug_name: str, drug_name_ja: str) -> bool:
    """Issue #3281: True (and logged) when the final creatinine still
    meets the AKI definition and ``drug_name`` is nephrotoxic or renally
    cleared (``aki_response.yaml``); it continues once AKI has resolved.
    Issue #4434: the hold is logged under its own rule id
    (``DISCHARGE_AKI_HOLD_RULE`` or, for metformin held for a high lactate,
    ``DISCHARGE_LACTATE_HOLD_RULE``), which the write-back reads to keep the drug
    as a held medication, not the display text of the reason."""
    from clinosim.locale.loader import hold_reason_display
    from clinosim.modules._shared import DISCHARGE_AKI_HOLD_RULE, DISCHARGE_LACTATE_HOLD_RULE
    from clinosim.modules.renal.aki_response import holds_for_aki, holds_for_lactate, load_aki_response_rules

    if state.lactate_high and holds_for_lactate(drug_name):
        reason, rule_id = load_aki_response_rules().lactate_hold.reason, DISCHARGE_LACTATE_HOLD_RULE
    elif state.aki_active and holds_for_aki(drug_name):
        reason, rule_id = load_aki_response_rules().reason, DISCHARGE_AKI_HOLD_RULE
    else:
        decision_log.decision(
            "discharge.hold.aki",
            patient_id=state.patient.patient_id,
            encounter_id=state.encounter_id,
            fired=False,
            reason="no_aki_or_lactate_hold_for_the_drug",
            drug=drug_name,
        )
        return False
    count("discharge.hold.aki")
    decision_log.decision(
        "discharge.hold.aki",
        patient_id=state.patient.patient_id,
        encounter_id=state.encounter_id,
        fired=True,
        reason=reason,
        drug=drug_name,
    )
    _record_hold(
        state,
        encounter_id=state.encounter_id,
        held_drug_name=drug_name,
        held_drug_name_ja=drug_name_ja or drug_name,
        hold_reason=hold_reason_display(reason, "en"),
        hold_reason_ja=hold_reason_display(reason, "ja"),
        taken=state.taken,
        rule_id=rule_id,
    )
    return True


def _has_potassium_hold(state: _DischargeDraft, drug_name: str, drug_name_ja: str) -> bool:
    """Issue #4873: True (and logged) when the stay's last potassium (the latest
    non-hemolyzed result at or before the discharge) is at or above the
    hyperkalemia treatment threshold and ``drug_name`` is one of its
    ``hold_classes`` (ACE inhibitors, ARBs, potassium-sparing diuretics), or the
    last potassium is at or above the lower ``potassium_raising_hold`` level and
    ``drug_name`` is one of its classes (co-trimoxazole, Issue #5262): the
    drug stays a home medication but is left off the prescription, and the
    first outpatient visit rechecks the potassium (the same rule as the visit
    renewal, ``holds_outpatient_renewal``)."""
    from clinosim.modules.drug_safety.hyperkalemia import holds_outpatient_renewal

    if not holds_outpatient_renewal(drug_name, state.potassium):
        return False
    count("discharge.hold.potassium")
    reason = f"K {state.potassium:.1f} mmol/L"
    decision_log.decision(
        "discharge.hold.potassium",
        patient_id=state.patient.patient_id,
        encounter_id=state.encounter_id,
        fired=True,
        reason=reason,
        drug=drug_name,
    )
    _record_hold(
        state,
        encounter_id=state.encounter_id,
        held_drug_name=drug_name,
        held_drug_name_ja=drug_name_ja or drug_name,
        hold_reason=reason,
        hold_reason_ja=reason,
        taken=state.taken,
    )
    return True


def _has_protocol_hold(state: _DischargeDraft, drug_name: str, drug_name_ja: str) -> bool:
    """True (and logged) when the protocol holds ``drug_name`` at discharge: a
    ``medication_holds`` entry with ``applies_at_discharge`` names it, matched by
    drug identity (Issues #1335, #2377). Every source of a discharge item calls
    it, the home medications included (Issue #4221); the reason names the
    protocol (Issue #3992)."""
    if not (state.protocol_held and drug_key(drug_name) in state.protocol_held):
        decision_log.decision(
            "discharge.hold.protocol",
            patient_id=state.patient.patient_id,
            encounter_id=state.encounter_id,
            fired=False,
            reason="not_a_protocol_discharge_hold",
            drug=drug_name,
        )
        return False
    count("discharge.hold.protocol")
    decision_log.decision(
        "discharge.hold.protocol",
        patient_id=state.patient.patient_id,
        encounter_id=state.encounter_id,
        fired=True,
        reason=state.disease_id,
        drug=drug_name,
    )
    _record_hold(
        state,
        encounter_id=state.encounter_id,
        held_drug_name=drug_name,
        held_drug_name_ja=drug_name_ja or drug_name,
        hold_reason=_discharge_protocol_hold_reason_en(state.disease_id),
        hold_reason_ja=_discharge_protocol_hold_reason_ja(state.disease_id),
        taken=state.taken,
    )
    return True


def _keep_taken_agent(state: _DischargeDraft, verdict: Any, drug_name: str, drug_name_ja: str) -> str | None:
    """Issue #4284: the reconciliation of a rule that keeps the agent the patient
    takes (``drug_safety.reconciliation_keeps_taken``: two DOACs). When exactly
    one of ``drug_name`` and the item it conflicts with is a current home
    medication, that one stays and the other is left off, its hold queued under
    ``DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE`` whether or not the patient took it
    (the planned agent a protocol would have switched to). Returns
    ``"candidate"`` when ``drug_name`` stays (the conflicting item is removed),
    ``"on_rx"`` when it is dropped, and ``None`` when the rule is not one of
    those or neither (or both) is taken: the caller's reconciliation decides.
    Draws nothing."""
    from clinosim.modules import drug_safety
    from clinosim.modules._shared import DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE

    if not drug_safety.reconciliation_keeps_taken(verdict):
        return None
    current = {m.drug_id or drug_key(m.drug_name) for m in state.patient.current_medications if m.drug_name}
    other = drug_key(str(verdict.matched_active_drug or ""))
    candidate_taken = drug_key(drug_name) in current
    if candidate_taken == (other in current):
        return None
    if candidate_taken:
        left_off = [it for it in state.items if drug_key(str(it.get("drug_name", ""))) == other]
    else:
        left_off = [{"drug_name": drug_name, "drug_name_ja": drug_name_ja}]
    for it in left_off:
        if candidate_taken:
            state.items.remove(it)
        count("discharge.reconcile.taken_agent_kept")
        _record_hold(
            state,
            encounter_id=state.encounter_id,
            held_drug_name=it["drug_name"],
            held_drug_name_ja=it.get("drug_name_ja") or it["drug_name"],
            hold_reason=verdict.rationale_en or str(verdict.rule_id),
            hold_reason_ja=verdict.rationale_ja or str(verdict.rule_id),
            taken=None,
            rule_id=DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE,
        )
    return "candidate" if candidate_taken else "on_rx"


def _has_reconcile_conflict(state: _DischargeDraft, drug_name: str, drug_name_ja: str) -> bool:
    """Issue #2713: True (and logged) when ``drug_name`` duplicates the
    class of an item already on this prescription (ACE inhibitor + ARB,
    two P2Y12 inhibitors, DOAC + warfarin); the earlier item is kept.

    Issue #3923: a rule whose sides differ (anticoagulant + NSAID) keeps
    its named class whichever came first: an NSAID candidate is dropped, and
    an anticoagulant candidate removes the NSAID item already listed.

    Issue #4284: a rule that keeps the agent the patient takes (two DOACs)
    keeps the home medication whichever came first (``_keep_taken_agent``)."""
    from clinosim.modules import drug_safety

    on_rx = [it["drug_name"] for it in state.items if it.get("drug_name")]
    for verdict in drug_safety.check_candidate_against_active(drug_name, on_rx):
        taken_side = _keep_taken_agent(state, verdict, drug_name, drug_name_ja)
        if taken_side is not None:
            if taken_side == "candidate":
                continue
            return True
        if drug_safety.reconciliation_keeps_candidate(verdict, drug_name):
            evicted = drug_key(str(verdict.matched_active_drug or ""))
            for it in [it for it in state.items if drug_key(str(it.get("drug_name", ""))) == evicted]:
                state.items.remove(it)
                count("discharge.reconcile.evicted")
                _record_hold(
                    state,
                    encounter_id=state.encounter_id,
                    held_drug_name=it["drug_name"],
                    held_drug_name_ja=it.get("drug_name_ja") or it["drug_name"],
                    hold_reason=verdict.rationale_en or str(verdict.rule_id),
                    hold_reason_ja=verdict.rationale_ja or str(verdict.rule_id),
                    taken=state.taken,
                )
        elif drug_safety.reconciliation_drops_candidate(verdict, drug_name):
            count("discharge.reconcile.dropped")
            _record_hold(
                state,
                encounter_id=state.encounter_id,
                held_drug_name=drug_name,
                held_drug_name_ja=drug_name_ja,
                hold_reason=verdict.rationale_en or str(verdict.rule_id),
                hold_reason_ja=verdict.rationale_ja or str(verdict.rule_id),
                taken=state.taken,
            )
            return True
    return False


def _has_allergy_conflict(state: _DischargeDraft, drug_name: str, chronic_continuation: bool) -> bool:
    """Issue #2924: True when the patient's active allergies (Issue #5083: or
    pregnancy at discharge) rule out ``drug_name``; the skip is logged and the alternative
    ``suggest_alternative`` finds for the rule's indication, if any, is
    prescribed in its place."""
    from clinosim.modules import drug_safety

    verdict = drug_safety.allergy_skip_verdict(drug_name, getattr(state.patient, "allergies", None) or [])
    if verdict is None:
        # Issue #5083: and the patient's pregnancy at discharge.
        verdict = drug_safety.pregnancy_skip_verdict(
            drug_name, state.patient, state.discharge_datetime or state.admission_datetime
        )
    if verdict is None:
        return False
    count(
        "discharge.hold.pregnancy"
        if drug_safety.rule_kind(verdict.rule_id) == "pregnancy"
        else "discharge.hold.allergy"
    )
    alt = drug_safety.suggest_alternative(
        drug_name,
        verdict.substitution_hint,
        active_meds=[it["drug_name"] for it in state.items if it.get("drug_name")],
        disease_ctx=state.protocol,
        country=state.country_key,
        allergen_codes=drug_safety.allergy_entries(getattr(state.patient, "allergies", None) or []),
    )
    from clinosim.simulator.medication_pipeline import log_allergy_skip

    log_allergy_skip(
        state.patient,
        drug_name,
        verdict,
        encounter_id=state.encounter_id,
        timestamp=state.admission_datetime,
        substituted_with=alt.drug if alt else None,
    )
    if alt is not None and (alt.default_route or "PO").upper() == "PO":
        _append_item(
            state,
            {"drug_name": alt.drug, "dose": alt.default_dose, "frequency": alt.default_frequency, "route": "PO"},
            chronic_continuation=chronic_continuation,
        )
    return True


def _admission_weight_kg(state: _DischargeDraft) -> float:
    from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg

    return float(encounter_weight_kg(state.patient, state.encounter_id, state.admission_datetime, state.country_key))


def _has_renal_list_hold(state: _DischargeDraft, drug_name: str) -> bool:
    """Whether the discharge holds ``drug_name`` for renal function (Issues
    #4394, #4548): a drug of the renal list, decided by
    ``drug_safety.renal_list_hold`` with the patient's value at discharge in
    the measure its label states (``renal.estimated_gfr_at`` or
    ``renal.creatinine_clearance`` of the latest creatinine resulted by the
    discharge, the creatinine the oral discharge bands read). Without the
    stay's results or a creatinine the drug is not held for renal function.
    Draws nothing."""
    from clinosim.modules.drug_safety.admission_holds import RenalMeasure, has_renal_list_hold

    key = drug_key(drug_name)
    if key not in renal_hold_drugs():
        return False

    def _value(measure: RenalMeasure) -> float | None:
        from clinosim.modules.renal.renal_antibiotic_dose import creatinine_clearance, estimated_gfr_at

        if measure not in state.discharge_renal_values:
            at = state.discharge_datetime or state.admission_datetime
            renal = state.renal
            if renal is None:
                value = None
            elif measure == "egfr":
                value = estimated_gfr_at(state.patient, at, renal)
            else:
                value = creatinine_clearance(state.patient, state.encounter_id, state.admission_datetime, at, renal)
            state.discharge_renal_values[measure] = value
        return state.discharge_renal_values[measure]

    return has_renal_list_hold(key, state.country_key, _value)


def _waits_for_recovery(state: _DischargeDraft, drug_name: str, drug_name_ja: str) -> bool:
    """Issue #4764: True when ``drug_name`` waits for a renal recovery the stay's last creatinine does not show: it
    is a held drug, or the other drug of an exclusive pair with one (``held_replacement.waiting_hold``). The second
    is logged as a skip; the first is already stated by its hold."""
    holds = state.patient.held_medications
    if not holds:
        return False
    at = state.discharge_datetime or state.admission_datetime
    creatinine = creatinine_resulted_by(state.renal.results, at) if state.renal else None
    waiting = waiting_hold(drug_name, holds, state.patient.current_medications, creatinine)
    if waiting is None:
        return False
    if waiting[1] is not None:
        log_pair_skip(state.patient, drug_name, drug_name_ja, waiting[1], state.encounter_id, at)
    count("discharge.held.waits_for_recovery")
    return True


def _append_item(state: _DischargeDraft, drug_spec: dict, chronic_continuation: bool = False) -> None:
    """Renal-check + dedup + narrow drug_safety triple-antithrombotic
    gate + append. Shared by exclusive & independent paths.

    ``chronic_continuation`` = True for items sourced from a
    ``continue_at_discharge`` category block (anticoagulation, statin,
    antihypertensive, antiplatelet — lifelong secondary-prevention meds).
    For those, the default ``duration_days`` is the chronic-renewal
    length (28) rather than the acute-course default (7) — the
    ``_deactivate_to_layer1`` carry-forward filter (``clinosim.types.encounter``
    ``ACUTE_COURSE_MAX_DAYS = 14``) would otherwise drop them from
    the next admission's home-medication orders. Explicit
    ``duration_days`` in the YAML always wins over the default.
    """
    # META #1804 Phase 2.d: prefer catalog resolve_drug when the
    # drug_spec carries drug_id; fall back to legacy drug / drug_ja
    # fields for entries not yet migrated. The catalog is the
    # display SoT once drug_id is set.
    _drug_id = str(drug_spec.get("drug_id") or "")
    if _drug_id:
        from clinosim.codes.drugs import resolve_drug

        _rec = resolve_drug(_drug_id)
        drug_name = _rec.names.get("en", "") or ""
        drug_name_ja = _rec.names.get("ja", "") or drug_name
    else:
        drug_name = drug_spec.get("drug_name", "")
        drug_name_ja = drug_display(drug_name, "ja") or drug_name
    if not drug_name:
        return
    if _has_allergy_conflict(state, drug_name, chronic_continuation):
        return
    _classes = set(drug_classes(drug_name))
    if (
        _classes & state.complication_effects.excluded_classes
        and not _classes & state.complication_effects.spared_classes
        and not drug_spec.get("from_complication")
    ):
        _record_hold(
            state,
            encounter_id=state.encounter_id,
            held_drug_name=drug_name,
            held_drug_name_ja=drug_name_ja or drug_name,
            hold_reason=t("order_intent.antibiotic_stopped_for_complication", "en"),
            hold_reason_ja=t("order_intent.antibiotic_stopped_for_complication", "ja"),
            taken=state.taken,
        )
        return
    if _has_renal_list_hold(state, drug_name):
        # Issue #1403: log renal-driven hold for narrative surface
        # (matches inpatient medication_pipeline._log_disease_medication_hold
        # semantic — discharge Rx side).
        count("discharge.hold.renal")
        decision_log.decision(
            "discharge.hold.renal",
            patient_id=state.patient.patient_id,
            encounter_id=state.encounter_id,
            fired=True,
            reason="renal_list",
            drug=drug_name,
        )
        _record_hold(
            state,
            encounter_id=state.encounter_id,
            held_drug_name=drug_name,
            held_drug_name_ja=drug_name_ja or drug_name,
            hold_reason=t("order_intent.renal_impairment", "en"),
            hold_reason_ja=t("order_intent.renal_impairment", "ja"),
            taken=state.taken,
        )
        return
    if _has_aki_hold(state, drug_name, drug_name_ja or drug_name):
        return
    if _has_potassium_hold(state, drug_name, drug_name_ja or drug_name):
        return
    if _has_protocol_hold(state, drug_name, drug_name_ja or drug_name):
        return
    if _waits_for_recovery(state, drug_name, drug_name_ja or drug_name):
        return
    key = _dedup_key(drug_name)
    if key in state.seen_dedup_keys:
        return
    # Issue #1334 part 2 (META #1392 Cluster A): narrow, direction-
    # aware drug_safety gate for the triple-antithrombotic pattern
    # (DOAC + Aspirin + P2Y12 concurrently post-CVA). The gate:
    # - fires only for the ``doac-plus-p2y12`` rule (not the older
    #   ``anticoagulant-plus-nsaid`` rule, whose DOAC+Aspirin
    #   combination remains permitted here — the cerebral_infarction
    #   YAML's `antiplatelet` + `anticoagulation` continue_at_discharge
    #   blocks intentionally emit both for post-CVA dual-secondary-
    #   prevention);
    # - is direction-aware — the CANDIDATE must be the P2Y12 side.
    #   When the candidate is the anticoagulant (DOAC) and a P2Y12 is
    #   already emitted, the DOAC is KEPT (anticoagulation is the
    #   higher-priority antithrombotic for cardioembolic stroke), and
    #   the residual P2Y12 stays. Clean triple → dual conversion when
    #   the YAML order places anticoagulation BEFORE antiplatelet;
    #   partial conversion (DOAC + P2Y12 dual, no ordering fix)
    #   otherwise. A follow-up under META #1392 may reorder the
    #   discharge iteration and gate both directions once a
    #   cardioembolic-vs-atherothrombotic stroke discriminator is
    #   surfaced on the encounter.
    from clinosim.modules import drug_safety

    _candidate_classes = set(drug_safety.resolve_classes(drug_name) or ())
    if "antiplatelet.p2y12" in _candidate_classes:
        already_emitted = [it["drug_name"] for it in state.items if it.get("drug_name")]
        for active in already_emitted:
            v = drug_safety.check_pair(drug_name, active)
            if v.rule_id == "doac-plus-p2y12" and not v.is_allowed:
                return  # drop the P2Y12 candidate that would form the triple
    if _has_reconcile_conflict(state, drug_name, drug_name_ja or drug_name):
        return
    state.seen_dedup_keys.add(key)
    default_duration = 28 if chronic_continuation else 7
    # Issue #476: propagate authored localized dose instructions
    # (`dose_ja` / `dose_en`) into the item dict so the discharge-Rx FHIR
    # builder can emit them as country-scoped `dosageInstruction.text`.
    # Empty for the ~all entries that carry a real numeric dose; only the
    # 5 disease-YAML entries flagged by #476 populate these.
    resolved = resolve_entry_dose(drug_spec, state.home_meds, partial(_admission_weight_kg, state))
    # Issue #3896: the weight / interaction dose of the label (edoxaban).
    from clinosim.modules.clinical_course.complication_actions import dose_reduction_rule, reduced_dose

    dose_rule = dose_reduction_rule(_drug_id or drug_key(drug_name))
    dose_en = language_slot(drug_spec.get("dose_text"), "en")
    dose_ja = language_slot(drug_spec.get("dose_text"), "ja")
    if dose_rule is not None:
        reduced = reduced_dose(
            _drug_id or drug_key(drug_name),
            _admission_weight_kg(state),
            [*(m.drug_name for m in state.home_meds if m.drug_name), *state.ordered_drugs],
            # Issue #4251: a rule of the protocol's indication, counted from the
            # age at admission, the weight and the latest creatinine of the stay.
            protocol=state.disease_id,
            patient=state.patient,
            admission_datetime=state.admission_datetime,
            results=state.renal.results if state.renal is not None else (),
        )
        if reduced:
            resolved = {**resolved, "dose": reduced}
            dose_en, dose_ja = dose_rule.dose_text.get("en", ""), dose_rule.dose_text.get("ja", "")
    # Issue #4764: a phase that was still to start at discharge is on the prescription, after what is left
    # of the running one.
    pending = state.pending_phases.get(_dedup_key(drug_name))
    if pending and split_phases(resolved["dose"]) is None:
        resolved = {**resolved, "dose": pending, "frequency": ""}
        drug_spec = {
            **drug_spec,
            "regimen_start": (state.discharge_datetime or state.admission_datetime).date().isoformat(),
        }
        dose_en = dose_ja = ""
    # Issue #4899: a phased regimen is prescribed from the phase in force on the discharge day: the days of
    # its first phase already taken in hospital are not given again.
    phased = split_phases(resolved["dose"]) is not None
    if phased:
        began = date.fromisoformat(drug_spec.get("regimen_start") or state.admission_datetime.date().isoformat())
        taken_days = ((state.discharge_datetime or state.admission_datetime).date() - began).days
        resolved = {**resolved, "dose": remaining_phase_text(resolved["dose"], taken_days) or resolved["dose"]}
    count("discharge.item.phased_regimen", when=phased)
    item_days = drug_spec.get("duration_days", default_duration)
    supply = _supply_days(drug_spec.get("course"), item_days)
    state.items.append(
        {
            "drug_name": drug_name,
            "drug_name_ja": drug_name_ja,
            "dose": resolved["dose"],
            # Issue #2613: an entry whose dose text carries no cadence
            # (warfarin "Titrate to INR ...") states it in `frequency`.
            "frequency": resolved["frequency"],
            "duration_days": supply,
            # Issue #4762: a bounded course states it (``course: acute``); an item that does not has no key.
            # A course longer than one normal supply is dispensed one supply at a time (``course_days``
            # is the whole course; later visits inside it renew it).
            **({"course": ACUTE_COURSE} if drug_spec.get("course") == ACUTE_COURSE else {}),
            **({"course_days": item_days} if supply != item_days else {}),
            "route": resolved["route"],
            **(
                {"regimen_start": drug_spec.get("regimen_start") or state.admission_datetime.date().isoformat()}
                if phased
                else {}
            ),
            "dose_ja": dose_ja,
            "dose_en": dose_en,
            **_instruction_fields(drug_spec),
        }
    )


def _instruction_fields(drug_spec: dict) -> dict[str, str]:
    """Issue #4293: the entry's ``instruction`` (a language map, the INR target
    of warfarin), the one the inpatient order states as its note
    (``protocol_medication_orders``), as the item's ``instruction`` (English,
    the base field) and ``instruction_ja`` (code-mapping spec 5.2). Nothing for
    an entry with none."""
    instruction = drug_spec.get("instruction")
    count("discharge.item.instruction", when=bool(instruction))
    if not instruction:
        return {}
    return {
        "instruction": language_slot(instruction, "en"),
        "instruction_ja": language_slot(instruction, "ja"),
    }


def _substitute_for_minor(state: _DischargeDraft, entry: Any) -> Any | None:
    """A discharge_oral entry with its drug replaced for a child the drug is withheld from, the
    entry itself for everyone else, or None when there is nothing to put in its place (Issue
    #5259). A fluoroquinolone is licensed in a child only for anthrax and plague, so the protocol's
    adult drug would otherwise be written, at the adult dose, for a six-year-old."""
    from clinosim.modules.observation.pediatric_ranges import age_in_completed_months
    from clinosim.modules.order.pediatric_dose import is_withheld_from_child, substitute_for_child

    if not isinstance(entry, dict):
        return entry
    drug = str(entry.get("drug_id") or entry.get("drug_name") or "")
    months = age_in_completed_months(getattr(state.patient, "date_of_birth", None), state.admission_datetime)
    if not drug or months is None or not is_withheld_from_child(drug, months):
        return entry
    replacement = substitute_for_child(drug)
    count("discharge.pediatric_substitute", when=replacement is not None)
    count("discharge.pediatric_withheld_dropped", when=replacement is None)
    if replacement is None:
        return None
    substituted = {k: v for k, v in entry.items() if k != "drug_name"}
    substituted["drug_id"] = replacement.drug_id
    substituted["dose"] = replacement.dose
    substituted["note"] = replacement.note
    return substituted


def _add_protocol_discharge_oral(state: _DischargeDraft, rng: np.random.Generator) -> None:
    """The protocol's ``discharge_oral`` entries of the country (Issue #4190
    step 1): at most one entry per exclusive class, drawn from ``rng``,
    and every other entry. Each pick passes the per-item checks of
    ``_append_item``."""
    # Issue #432: `discharge_oral` blocks may declare `exclusive_classes` +
    # per-entry `drug_class` (same schema as chronic_medications.yaml). The
    # partition + categorical draw is shared with the activator via
    # `sample_with_exclusive_classes` — single edit point for the "at most one
    # per exclusive class" semantic. `independent_mode="always"` preserves the
    # pre-#432 behavior where every non-exclusive discharge_oral entry was
    # appended unconditionally (byte-compat with disease protocols that predate
    # exclusive_classes).
    from clinosim.modules._shared import sample_with_exclusive_classes

    discharge_oral_block = state.protocol.drugs.get("discharge_oral", {})
    if isinstance(discharge_oral_block, dict):
        exclusive_classes = set(discharge_oral_block.get("exclusive_classes") or ())
        discharge_drugs = discharge_oral_block.get(state.country_key, [])
    else:
        exclusive_classes = set()
        discharge_drugs = discharge_oral_block  # legacy shape (unlikely)
    if isinstance(discharge_drugs, dict):
        discharge_drugs = [discharge_drugs]
    # Issue #4718: an entry with ``only_if_severity`` is prescribed for those severities only (the
    # oral antibiotic of the complicated stay).
    discharge_drugs = [
        e
        for e in discharge_drugs
        if not isinstance(e, dict) or not e.get("only_if_severity") or state.severity in e["only_if_severity"]
    ]

    # Issue #5259: a drug withheld from a child is replaced before the draw, so the replacement
    # passes the same allergy, renal and dedup checks and is re-dosed by weight below.
    discharge_drugs = [e for e in (_substitute_for_minor(state, e) for e in discharge_drugs) if e is not None]

    picks = sample_with_exclusive_classes(
        discharge_drugs,
        exclusive_classes,
        rng,
        independent_mode="always",
        context=f"disease {state.disease_id!r} discharge_oral",
        patient_age=_age_years_at(state.patient, state.admission_datetime),
    )
    # Issue #4112: an oral drug begun in hospital stays the one of its exclusive class (the draw
    # does not put a second agent of the class beside it).
    begun = {
        str(e.get("drug_class")): e
        for e in discharge_drugs
        if isinstance(e, dict)
        and e.get("drug_class") in exclusive_classes
        and e.get("drug_id") in state.course_days_left
    }
    if begun:
        count("discharge.step_down.exclusive_class_kept", when=any(p.get("drug_class") in begun for p in picks))
        picks = [p for p in picks if p.get("drug_class") not in begun] + list(begun.values())
    picks = [p for p in picks if not _is_home_drug_of_class_taken(state, p)]
    for picked in picks:
        # Issue #4113: an oral course begun in hospital (the step-down of a
        # parenteral course) continues for the days it has left; it is not
        # prescribed again once it ended in hospital.
        left = state.course_days_left.get(str(picked.get("drug_id") or ""))
        if left is not None:
            count("discharge.step_down.course_ended_in_hospital", when=left <= 0)
            if left <= 0:
                continue
            picked = {**picked, "duration_days": left}
        name = str(picked.get("drug_id") or picked.get("drug_name") or "")
        if state.culture.isolates and is_judged(name) and not is_supported(name, state.culture.isolates, oral=True):
            _append_culture_supported(state, picked, discharge_drugs)
            continue
        _append_item(state, picked)


def _append_culture_supported(state: _DischargeDraft, refused: dict, protocol_entries: list) -> None:
    """Issue #5260: in place of a discharge antibiotic the cultures do not support, the first supported
    drug that passes the checks of ``_append_item``: the protocol's other oral drugs, then
    ``oral_alternatives``, then an intravenous one (``parenteral``, then the stay's own). An organism
    of ``blood_parenteral_only`` sets the days left; with none left no antibiotic is prescribed."""
    name = str(refused.get("drug_id") or refused.get("drug_name"))
    count("discharge.culture.drug_refused")
    decision_log.decision(
        "discharge.culture.drug_refused",
        patient_id=state.patient.patient_id,
        encounter_id=state.encounter_id,
        fired=True,
        reason="susceptibility",
        drug=name,
    )
    state.seen_dedup_keys.add(_dedup_key(name))  # not transcribed from the home list either
    _record_hold(
        state,
        encounter_id=state.encounter_id,
        held_drug_name=drug_display(name, "en") or name,
        held_drug_name_ja=drug_display(name, "ja") or name,
        hold_reason=t("order_intent.culture_not_supported", "en"),
        hold_reason_ja=t("order_intent.culture_not_supported", "ja"),
        taken=state.taken,
        rule_id=DISCHARGE_CULTURE_RULE,
    )
    days = parenteral_days_left(state.culture.isolates, state.discharge_datetime or state.admission_datetime)
    if days is not None and days <= 0:
        return
    rules = load_culture_guided_rules()
    course = refused.get("duration_days", 7)
    oral = [e for e in protocol_entries if isinstance(e, dict)]
    oral += [e.model_dump() for e in rules.oral_alternatives.get(state.country_key, [])]
    for entry in oral:
        candidate = str(entry.get("drug_id") or entry.get("drug_name") or "")
        if is_judged(candidate) and is_supported(candidate, state.culture.isolates, oral=True):
            if _is_appended(state, {**entry, "duration_days": entry.get("duration_days", course)}):
                return
    parenteral = {e.drug_id: e.dose for e in rules.parenteral.get(state.country_key, [])}
    for candidate in [*parenteral, *(k for k in state.culture.intravenous_doses if k not in parenteral)]:
        if not (is_judged(candidate) and is_supported(candidate, state.culture.isolates, oral=False)):
            continue
        dose = state.culture.intravenous_doses.get(candidate) or renal_dosed_text(
            candidate,
            parenteral[candidate],
            state.patient,
            state.encounter_id,
            state.admission_datetime,
            state.discharge_datetime or state.admission_datetime,
            state.renal,
        )
        entry = {"drug_id": candidate, "dose": dose, "route": "IV", "duration_days": days or course}
        if _is_appended(state, entry):
            return
    count("discharge.culture.no_supported_drug")


def _is_appended(state: _DischargeDraft, entry: dict) -> bool:
    """Whether ``_append_item`` put ``entry`` on the prescription."""
    before = len(state.items)
    _append_item(state, entry)
    return len(state.items) > before


# Issue #4764: the class pairs where a protocol's discharge drug yields to the home drug of the same role.
_KEEP_HOME_AGENT_RULES = frozenset({"acei-plus-arb", "beta-blocker-plus-beta-blocker"})


def _is_home_drug_of_class_taken(state: _DischargeDraft, entry: dict) -> bool:
    """Whether the stay gave a home drug in the role of this protocol discharge drug (an ACE inhibitor or
    ARB, a beta blocker): the patient stays on their own drug, so a second one is not started beside the
    supply they hold at home (Issue #4764). A drug the stay itself gave, and a home drug the protocol holds
    at discharge, are not replaced."""
    from clinosim.modules import drug_safety

    name = str(entry.get("drug_id") or entry.get("drug_name") or "")
    given = {_dedup_key(n) for n in state.ordered_drugs if n}
    if not name or _dedup_key(name) in given:
        return False
    for med in state.home_meds:
        key = _dedup_key(med.drug_name) if med.drug_name else ""
        if not key or key == _dedup_key(name) or key not in given or key in state.protocol_held:
            continue
        if drug_safety.check_pair(name, med.drug_name).rule_id in _KEEP_HOME_AGENT_RULES:
            count("discharge.reconcile.home_agent_kept")
            return True
    return False


def _supply_days(course: Any, days: int) -> int:
    """Issue #4762: the days one prescription of an item supplies: a bounded course (``course: acute``)
    longer than the outpatient renewal supply (``prescription_duration_days`` of ``outpatient_visit.yaml``, the days a
    visit's renewal gives) is dispensed one such supply at a time, and a visit inside the course renews
    it; any other item keeps its stated days."""
    renewal_days = load_outpatient_visit().prescription_duration_days
    if course == ACUTE_COURSE and isinstance(days, int) and days > renewal_days:
        return renewal_days
    return days


def _course_days_left(state: _DischargeDraft, med: Any) -> int | None:
    """Issue #4762: the days a bounded home course (``HomeMedication.course_end``) has left at
    discharge; None for a medication with no end."""
    from clinosim.timeutil import parse_iso_date

    end = parse_iso_date(getattr(med, "course_end", ""))
    if end is None:
        return None
    return (end - (state.discharge_datetime or state.admission_datetime).date()).days


def _add_chronic_continuation(state: _DischargeDraft) -> None:
    """The patient's home medications continued at discharge (Issue #4190
    step 2): the baseline chronic list and the current list, each drug once,
    28 days, with the regimen recorded at home (Issue #4303: at the dose of
    the label's patient criteria where ``dose_reductions`` gives one, as the
    in-hospital order), less the drugs a discharge rule holds (renal
    threshold, AKI, the protocol's discharge holds, allergy, reconciliation).
    Draws nothing."""
    # Continue chronic medications (with renal check + dedup vs protocol path).
    # The dedup keeps the FIRST occurrence, so a drug added by the protocol
    # discharge_oral wins over the chronic transcription (protocol carries the
    # authoritative dose/duration for this admission's discharge, whereas
    # chronic entries default to dose="" / 28-day supply).
    # Issue #452 PR 3: read `med.drug_name` directly.
    # Issue #433 C1: prefer baseline_chronic_medications (immutable snapshot
    # captured at activator time) UNION current_medications (dynamic — may
    # carry hospital-started drugs propagated forward by PR A Phase 1 sync).
    # This is the fix for "chronic drug permanently lost after renal-hold":
    # a metformin held during an AKI admission stays in baseline; when the
    # next admission's renal value is above the label limit (renal recovered), the
    # renal-hold filter no longer applies and the drug is re-emitted from
    # baseline even though it was absent from that intermediate admission's
    # discharge_prescription.items. Older PatientProfile fixtures without a
    # populated baseline fall back to current_medications only.
    baseline = list(state.patient.baseline_chronic_medications) if state.patient.baseline_chronic_medications else []
    baseline_keys = {_dedup_key(m.drug_name) for m in baseline if m.drug_name}
    combined = list(baseline) + [
        m for m in state.patient.current_medications if _dedup_key(m.drug_name) not in baseline_keys
    ]
    # Issue #2713: a baseline-only drug that an escalation replaced (e.g.
    # Atorvastatin after the Rosuvastatin switch) yields to the current agent.
    from clinosim.modules import drug_safety as _ds

    _current_names = [m.drug_name for m in state.patient.current_medications if m.drug_name]
    _current_keys = {_dedup_key(n) for n in _current_names}
    from clinosim.modules.clinical_course.complication_actions import reduced_home_dose
    from clinosim.modules.physiology.engine import baseline_creatinine
    from clinosim.simulator.antithrombotic_plan import started_in_stay_keys

    plan_agents = started_in_stay_keys(state.protocol, state.country_key)
    for med in combined:
        drug_name = med.drug_name
        if not drug_name:
            continue
        if _dedup_key(drug_name) in plan_agents and _dedup_key(drug_name) not in baseline_keys:
            continue  # Issue #3277: an antithrombotic of the stay follows the plan below
        course_left = _course_days_left(state, med)
        if course_left is not None and course_left <= 0:
            continue  # Issue #4762: a bounded course that ends by discharge is not continued
        if _waits_for_recovery(state, drug_name, med.drug_name_ja or drug_name):
            continue  # Issue #4764: held for the kidneys and not recovered yet
        if _dedup_key(drug_name) not in _current_keys and any(
            _ds.reconciliation_drops_candidate(v, drug_name)
            for v in _ds.check_candidate_against_active(drug_name, _current_names)
        ):
            continue
        if _has_renal_list_hold(state, drug_name):
            # Issue #4241: the drop is a hold like every other reason, logged
            # with the renal reason (as ``_append_item`` words it).
            count("discharge.hold.renal")
            _record_hold(
                state,
                encounter_id=state.encounter_id,
                held_drug_name=drug_name,
                held_drug_name_ja=med.drug_name_ja or drug_name,
                hold_reason=t("order_intent.renal_impairment", "en"),
                hold_reason_ja=t("order_intent.renal_impairment", "ja"),
                taken=state.taken,
            )
            continue  # do not restart nephrotoxic drug at discharge
        if _dedup_key(drug_name) not in state.seen_dedup_keys and _has_aki_hold(
            state, drug_name, med.drug_name_ja or drug_name
        ):
            continue  # Issue #3281: held while AKI persists
        if _dedup_key(drug_name) not in state.seen_dedup_keys and _has_potassium_hold(
            state, drug_name, med.drug_name_ja or drug_name
        ):
            continue  # Issue #4873: held while the last potassium is high
        if _dedup_key(drug_name) not in state.seen_dedup_keys and _has_protocol_hold(
            state, drug_name, med.drug_name_ja or drug_name
        ):
            continue  # Issue #4221: the protocol holds it at discharge
        if _dedup_key(drug_name) not in state.seen_dedup_keys and _has_allergy_conflict(state, drug_name, True):
            continue  # Issue #2924: not continued against a recorded allergy
        key = _dedup_key(drug_name)
        if key in state.seen_dedup_keys:
            continue
        if _has_reconcile_conflict(state, drug_name, med.drug_name_ja or drug_name):
            continue
        state.seen_dedup_keys.add(key)
        # Issue #4303: the dose of the label's patient criteria
        # (`dose_reductions`), from the stay's latest creatinine, else the
        # patient's usual one; the reduced dose text states its own cadence.
        label_dose = reduced_home_dose(
            med,
            partial(_admission_weight_kg, state),
            [*(m.drug_name for m in state.home_meds if m.drug_name), *state.ordered_drugs],
            protocol=state.disease_id,
            patient=state.patient,
            admission_datetime=state.admission_datetime,
            home_creatinine=partial(baseline_creatinine, state.patient),
            results=state.renal.results if state.renal is not None else (),
        )
        count("discharge.chronic_continuation.dose_reduction.applied", when=label_dose is not None)
        state.items.append(
            {
                "drug_name": drug_name,
                "drug_name_ja": med.drug_name_ja,
                "dose": label_dose
                if label_dose is not None
                else phased_dose_on(med.dose, med.regimen_start, state.discharge_datetime.date())
                if state.discharge_datetime
                else med.dose,
                "route": med.route,
                **({"regimen_start": med.regimen_start} if med.regimen_start else {}),
                "frequency": "" if label_dose is not None else med.frequency,
                # Issue #4762: a bounded home course continues for the days it has left, not as a 28-day
                # renewal supply.
                "duration_days": 28 if course_left is None else _supply_days(ACUTE_COURSE, course_left),
                **(
                    {"course": ACUTE_COURSE, "course_end": med.course_end}
                    | ({"course_days": course_left} if course_left > _supply_days(ACUTE_COURSE, course_left) else {})
                    if course_left is not None
                    else {}
                ),
            }
        )


def _hold_bleed_antithrombotics(state: _DischargeDraft) -> None:
    """Queue a discharge hold for each anticoagulant and antiplatelet a bleed held
    in hospital and nothing restarted (Issue #4294,
    ``complication_effects.held_antithrombotics``), under
    ``DISCHARGE_BLEED_WITHHOLD_RULE``: the stroke plan prescribes none of them and
    a held complication anticoagulant is not continued, and the discharge
    documents state that the drug was stopped for the bleed and is not
    prescribed. A home medication is left to its own decision (the held home
    anticoagulant, Issue #3896), except one whose hold is kept at discharge
    (Issue #4337, ``complication_effects.discharge_held``: an intracranial
    bleed's hold): the continued home item is taken off the prescription and
    the hold is queued under the same rule with the reason the hold action names,
    so the held home anticoagulant is not resumed. Issue #4457: the stay's
    intracranial-bleed hold (``complication_effects.bleed_hold``,
    ``classes_held_for_stay``) does the same for every home medication of a class it
    holds, also one no order of the stay gave or held, with the hold's reason.
    Logged like every hold: only for a drug the patient took, and only when the
    final prescription lacks it. Draws nothing."""
    from clinosim.modules._shared import DISCHARGE_BLEED_WITHHOLD_RULE
    from clinosim.modules.clinical_course.complication_actions import classes_held_for_stay

    home = {drug_key(m.drug_name) for m in state.home_meds if m.drug_name}
    kept_held = {drug_key(name): reason for name, reason in state.complication_effects.discharge_held}
    stay_hold = state.complication_effects.bleed_hold
    held_classes = classes_held_for_stay(stay_hold)
    held_names = list(state.complication_effects.held_antithrombotics)
    for med in state.home_meds:
        if stay_hold is None or not med.drug_name or not held_classes & set(drug_classes(med.drug_name)):
            continue
        kept_held.setdefault(drug_key(med.drug_name), stay_hold.discharge_reason)
        if drug_key(med.drug_name) not in {drug_key(n) for n in held_names}:
            count("discharge.hold.bleed.stay_hold_home_medication")
            held_names.append(med.drug_name)
    for name in held_names:
        key = drug_key(name)
        if key in home:
            reason = kept_held.get(key)
            if reason is None:
                continue
            # Its dedup key stays seen, so no later source adds the drug again.
            state.items[:] = [it for it in state.items if drug_key(str(it.get("drug_name", ""))) != key]
            state.seen_dedup_keys.add(key)
            count("discharge.hold.bleed.home_medication")
            _record_hold(
                state,
                encounter_id=state.encounter_id,
                held_drug_name=name,
                held_drug_name_ja=drug_display(name, "ja") or name,
                hold_reason=t(f"order_intent.{reason}", "en"),
                hold_reason_ja=t(f"order_intent.{reason}", "ja"),
                taken=state.taken,
                rule_id=DISCHARGE_BLEED_WITHHOLD_RULE,
            )
            continue
        count("discharge.hold.bleed")
        _record_hold(
            state,
            encounter_id=state.encounter_id,
            held_drug_name=name,
            held_drug_name_ja=drug_display(name, "ja") or name,
            hold_reason=t("order_intent.held_antithrombotic_not_restarted", "en"),
            hold_reason_ja=t("order_intent.held_antithrombotic_not_restarted", "ja"),
            taken=state.taken,
            rule_id=DISCHARGE_BLEED_WITHHOLD_RULE,
        )


def _add_continue_at_discharge(state: _DischargeDraft, rng: np.random.Generator) -> None:
    """The protocol's drug categories flagged ``continue_at_discharge``
    (Issue #4190 step 3): a stroke protocol's antithrombotic plan, else the
    category's oral entries, at most one per exclusive class and each other
    entry by its probability, drawn from ``rng`` after the
    ``discharge_oral`` selection. Each item passes ``_append_item``.

    Issue #4294: after a bleed held the stay's antithrombotics
    (``complication_effects.held_antithrombotics``) the plan gives none, and each
    held drug is queued as a discharge hold (``_hold_bleed_antithrombotics``).
    Issue #4457: so does the stay's intracranial-bleed hold
    (``complication_effects.bleed_hold``) when it held no order."""
    _hold_bleed_antithrombotics(state)
    # Issues #417 stage 1 / #437: continue_at_discharge — data-declared chronic
    # continuation categories in disease YAML (e.g. cerebral_infarction's
    # `drugs.anticoagulation` / `drugs.statin` / `drugs.antihypertensive` /
    # `drugs.antiplatelet`). Prior to this loop those categories were dead
    # data (no Python reader anywhere), so a patient admitted for
    # cerebral_infarction without a matching chronic condition received an
    # empty discharge prescription — verification (POP=8, seed=901,
    # JP) confirmed 8/8 empty. Categories opt in via
    # `continue_at_discharge: true`; this is the single reader.
    #
    # Cross-source exclusive-class de-duplication uses approach (a) — derive
    # covered exclusive classes from `patient.chronic_conditions` via
    # `chronic_medications.yaml`. If the chronic ICD already covers the same
    # exclusive class (e.g. I48 → "anticoagulant"), the loop skips the block
    # entirely so `patient.activator.derive_home_medications`' pick (transcribed above via
    # patient.current_medications) remains the sole anticoagulant. Approach
    # (a) is chosen over (a') "reverse-lookup from item strings" because
    # `patient.current_medications` is a plain `list[str]` — reverse-lookup
    # would require drug-name substring matching, which is the fragility
    # documented in Issue #442. Known gap: same YAML declaring BOTH
    # `discharge_oral` and a flagged category with overlapping exclusive
    # classes is not covered by (a); no current disease has this shape (see
    # PR body). Refs #442.
    from clinosim.locale.loader import load_chronic_medications
    from clinosim.modules._shared import sample_with_exclusive_classes
    from clinosim.modules.clinical_course.complication_actions import classes_held_for_stay

    _chronic_data = load_chronic_medications()
    covered_exclusive_classes: set[str] = set()
    for cond in getattr(state.patient, "chronic_conditions", None) or []:
        code = getattr(cond, "code", cond) if not isinstance(cond, str) else cond
        if not code:
            continue
        spec = _chronic_data.get(code) or _chronic_data.get(str(code).split(".")[0])
        if not spec:
            continue
        covered_exclusive_classes.update(spec.get("exclusive_classes") or ())

    for cat_name, block in (state.protocol.drugs or {}).items():
        if cat_name == "discharge_oral":
            continue  # already handled above
        if not isinstance(block, dict):
            continue
        if not block.get("continue_at_discharge"):
            continue
        # Issue #3277: the antithrombotic blocks of a protocol's plan follow
        # the plan (an anticoagulant for an indication, else aspirin) instead
        # of every entry being added on top of each other.
        from clinosim.simulator.antithrombotic_plan import discharge_specs

        plan_specs = discharge_specs(
            state.patient,
            state.protocol,
            cat_name,
            severity=state.severity,
            country_key=state.country_key,
            encounter_id=state.encounter_id,
            prescribed=[str(it.get("drug_name", "")) for it in state.items],
            # Issue #4457: the stay's intracranial-bleed hold, also one that held no order.
            hemorrhage=bool(
                state.complication_effects.held_antithrombotics
                or classes_held_for_stay(state.complication_effects.bleed_hold)
            ),
        )
        if plan_specs is not None:
            for spec in plan_specs:
                _append_item(state, spec, chronic_continuation=True)
            continue
        cat_exclusive = set(block.get("exclusive_classes") or ())
        # Cross-source guard: chronic ICD already emitted a drug of this class.
        if cat_exclusive & covered_exclusive_classes:
            continue
        cat_drug_list = block.get(state.country_key, [])
        if isinstance(cat_drug_list, dict):
            cat_drug_list = [cat_drug_list]
        for picked in sample_with_exclusive_classes(
            cat_drug_list,
            cat_exclusive,
            rng,
            independent_mode="bernoulli",
            context=f"disease {state.disease_id!r} {cat_name} (continue_at_discharge)",
        ):
            # Discharge prescriptions are oral-only. Infusions (IV heparin
            # bridge, IV nicardipine drip) are inpatient-only even when the
            # category is flagged for continuation.
            if str(picked.get("route", "PO")).upper() != "PO":
                continue
            _append_item(state, picked, chronic_continuation=True)


def _add_complication_continuation(state: _DischargeDraft) -> None:
    """The drugs a complication of the stay decides (Issue #4190 step 4): the
    anticoagulant it started, continued in place of an antiplatelet the
    safety rules rule out with it; the triple-antithrombotic limit over the
    whole list; and the decision on each home anticoagulant a bleed held. A
    drug whose hold is kept at discharge (Issue #4337, an intracranial bleed) is
    off the list by now, its hold queued by ``_hold_bleed_antithrombotics``, so
    it is neither resumed nor held a second time. Draws nothing."""
    # Issue #3864: the anticoagulant a complication started in hospital is
    # continued (``complication_actions.complication_discharge_specs``).
    for spec in state.complication_effects.extra_specs:
        before = len(state.items)
        _append_item(state, spec, chronic_continuation=True)
        if len(state.items) > before:
            # The anticoagulant of the complication takes priority over an
            # antiplatelet the safety rules rule out with it (the stroke plan's
            # aspirin: "the anticoagulant alone"); the pair would be refused in
            # hospital.
            from clinosim.modules import drug_safety

            added = str(state.items[-1]["drug_name"])
            state.items[:] = [
                it
                for it in state.items[:-1]
                if not (
                    "antiplatelet" in drug_classes(str(it.get("drug_name", "")))
                    and not drug_safety.check_pair(added, str(it["drug_name"])).is_allowed
                )
            ] + [state.items[-1]]

    from clinosim.modules.drug_safety import active_medications

    count("discharge.triple_antithrombotic.checked")
    limit_triple_antithrombotic(state.items, home_medications=active_medications(state.patient))
    for held_name in state.complication_effects.held_anticoagulants:
        held_key = drug_key(held_name)
        same = [it for it in state.items if drug_key(str(it["drug_name"])) == held_key]
        if same:
            same[0]["reconciliation"] = "resumed"
        elif not any(drug_key(h["held_drug_name"]) == held_key for h in state.pending_holds):
            _record_hold(
                state,
                encounter_id=state.encounter_id,
                held_drug_name=held_name,
                held_drug_name_ja=drug_display(held_name, "ja") or held_name,
                hold_reason=t("order_intent.held_anticoagulant_not_resumed", "en"),
                hold_reason_ja=t("order_intent.held_anticoagulant_not_resumed", "ja"),
                taken=state.taken,
            )


def _drop_aspirin_beside_doac(state: _DischargeDraft) -> None:
    """Issue #4765: aspirin does not leave beside a DOAC (rule ``doac-plus-aspirin``) when it is a bounded
    course (the VTE prophylaxis after an arthroplasty, which a DOAC already covers) or the stay discontinued
    it (the anticoagulant was started in its place); the hold is logged. With a P2Y12 inhibitor on the
    prescription or at home it is part of the antithrombotic plan after ACS or PCI and stays; a long-term
    secondary-prevention aspirin the stay left running stays too (Issue #1334)."""
    from clinosim.modules import drug_safety
    from clinosim.modules.order.stop_marker import is_stop_marker

    names = [str(it.get("drug_name", "")) for it in state.items]
    at_home = [m.drug_name for m in state.home_meds if m.drug_name]
    stopped = {drug_key(n.split(":", 1)[-1].strip()) for n in state.ordered_drugs if is_stop_marker(n)}
    for item in list(state.items):
        name = str(item.get("drug_name", ""))
        verdict = drug_safety.aspirin_beside_doac(name, names, at_home)
        if verdict is None:
            continue
        if item.get("course") != ACUTE_COURSE and drug_key(name) not in stopped:
            continue
        state.items.remove(item)
        count("discharge.reconcile.aspirin_left_off_beside_doac")
        _record_hold(
            state,
            encounter_id=state.encounter_id,
            held_drug_name=item["drug_name"],
            held_drug_name_ja=item.get("drug_name_ja") or item["drug_name"],
            hold_reason=verdict.rationale_en or str(verdict.rule_id),
            hold_reason_ja=verdict.rationale_ja or str(verdict.rule_id),
            taken=state.taken,
        )


def _dose_for_renal(state: _DischargeDraft, discharge_datetime: datetime) -> None:
    """Each item of a drug with an oral discharge band dosed for the
    creatinine clearance at ``discharge_datetime`` (Issue #4176), after every
    source has added its items: the clearance is the inpatient antibiotic
    dose's (``creatinine_clearance``, the stay's results of ``state.renal``),
    recorded on the item (``renal_crcl_ml_per_minute``); a lowered dose replaces the
    item's dose and its authored dose texts (``renal_dose_adjusted``); a drug
    the label rules out at that clearance is left off and queued as a
    discharge hold under ``DISCHARGE_RENAL_WITHHOLD_RULE``, logged even for a
    drug the patient never started (Issue #4266: the planned edoxaban of an
    atrial fibrillation stay that gave only heparin). Every item passes, whatever
    its source (Issue #4285): a continued home medication, the stroke plan's
    anticoagulant and a protocol entry alike, so a Japanese home apixaban or
    warfarin below the inserts' clearance limit is withheld and logged; no
    other drug is substituted. An item that treats venous thromboembolism (the
    stay or a chronic condition, ``treats_venous_thromboembolism``) meets the
    stricter limit of that indication (the Japanese apixaban and rivaroxaban
    inserts, the US rivaroxaban label). Without the stay's results, or for a
    minor, nothing changes. Draws nothing."""
    from clinosim.modules._shared import DISCHARGE_RENAL_WITHHOLD_RULE
    from clinosim.modules.order.engine import parse_dose_string
    from clinosim.modules.renal.renal_antibiotic_dose import (
        creatinine_clearance,
        has_oral_band,
        is_on_maintenance_dialysis,
        oral_band_decision,
        treats_venous_thromboembolism,
    )

    renal = state.renal
    if renal is None:
        return
    banded = [
        it for it in state.items if has_oral_band(str(it.get("drug_id") or _dedup_key(it["drug_name"])), renal.country)
    ]
    if not banded:
        return
    crcl = creatinine_clearance(state.patient, state.encounter_id, state.admission_datetime, discharge_datetime, renal)
    if crcl is None:
        return
    vte = treats_venous_thromboembolism(state.patient, state.disease_id)
    dialysis = is_on_maintenance_dialysis(state.patient)  # Issue #4646
    for item in banded:
        drug_id = str(item.get("drug_id") or _dedup_key(item["drug_name"]))
        dose = str(item.get("dose") or "")
        per_day = parse_dose_string(f"{dose} {item.get('frequency') or ''}".strip()).get("frequency_per_day")
        decision = oral_band_decision(drug_id, renal.country, dose, per_day, crcl, vte=vte, dialysis=dialysis)
        if decision is None:
            continue
        count("renal.discharge_dose.clearance_recorded")
        item["renal_crcl_ml_per_minute"] = round(crcl, 1)
        if decision.withhold:
            # Issue #4266: a planned drug the stay never gave is logged too.
            count("renal.discharge_dose.withheld_not_taken", when=_dedup_key(item["drug_name"]) not in state.taken)
            # Issue #4285: a continued home medication (a home apixaban or
            # warfarin in Japan) passes the same rule as a planned drug.
            count(
                "renal.discharge_dose.withheld_home_medication",
                when=_dedup_key(item["drug_name"]) in {_dedup_key(m.drug_name) for m in state.home_meds if m.drug_name},
            )
            state.items.remove(item)
            _record_hold(
                state,
                encounter_id=state.encounter_id,
                held_drug_name=item["drug_name"],
                held_drug_name_ja=item.get("drug_name_ja") or item["drug_name"],
                hold_reason=t("order_intent.renal_contraindicated_crcl", "en", crcl=f"{crcl:.0f}"),
                hold_reason_ja=t("order_intent.renal_contraindicated_crcl", "ja", crcl=f"{crcl:.0f}"),
                taken=None,
                rule_id=DISCHARGE_RENAL_WITHHOLD_RULE,
            )
        elif decision.adjusted:
            item["dose"] = decision.dose
            item["renal_dose_adjusted"] = True
            # An authored dose text would state the written dose (and the FHIR
            # dosage would carry no structured dose); the dose field speaks.
            for key in [k for k in item if k.startswith("dose_")]:
                item[key] = ""


def _dose_for_child(state: _DischargeDraft) -> None:
    """A minor's weight-based discharge doses (Issue #4190 step 5). Draws
    nothing."""
    # Issue #3004: a minor's discharge doses are weight-based (weight charted
    # at admission), like the inpatient orders.
    if state.encounter_id:
        from clinosim.modules.order.pediatric_dose import child_dosing, pediatric_dose_text

        child = child_dosing(state.patient, state.encounter_id, state.admission_datetime, state.country_key)
        count("order.child_dosing.discharge", when=child is not None)
        if child is not None:
            for item in state.items:
                item["dose"] = pediatric_dose_text(str(item.get("drug_name", "")), str(item.get("dose", "")), *child)


def _log_pending_holds(state: _DischargeDraft, hold_time: datetime) -> None:
    """Log each queued hold whose drug the final item list lacks, at
    ``hold_time`` (Issue #4190 step 6)."""
    prescribed_keys = {drug_key(str(it.get("drug_name", ""))) for it in state.items}
    for hold in state.pending_holds:
        if drug_key(hold["held_drug_name"]) in prescribed_keys:
            continue  # Issue #3441: on the final prescription, so not held
        _log_discharge_hold(state.patient, timestamp=hold_time, **hold)


def _taken_drug_keys(patient: PatientProfile, ordered_drugs: Iterable[str]) -> frozenset[str]:
    """The drug keys of the home medications and the stay's medication
    orders: the drugs a discharge hold may name (Issue #2992)."""
    return frozenset(
        k
        for k in (
            *(m.drug_id or drug_key(m.drug_name) for m in getattr(patient, "current_medications", None) or []),
            *(drug_key(name) for name in ordered_drugs),
        )
        if k
    )


def _protocol_discharge_holds(protocol: DiseaseProtocol) -> set[str]:
    """The drug keys of the protocol's ``medication_holds`` entries that
    apply at discharge: the one rule of
    ``modules.disease.discharge_holds.discharge_hold_drug_keys`` (Issues
    #1335, #3441, #4287), by drug identity as ``medication_pipeline`` does."""
    return set(discharge_hold_drug_keys(protocol))


def pending_phase_doses(orders: Iterable[Any], discharge_datetime: datetime | None) -> dict[str, str]:
    """The dose text of each phased drug whose next phase was still to start at discharge, by dedup key
    (Issue #4764): "15mg PO BID x19 days, then 20mg PO daily". The phase that starts after the discharge
    is not an order of the stay, so the discharge prescription states what is left of both phases. Empty
    without a discharge time."""
    if discharge_datetime is None:
        return {}
    meds = {o.order_id: o for o in orders if o.order_type == OrderType.MEDICATION}

    def _text(o: Any) -> str:
        frequency = "daily" if o.frequency.upper() == "DAILY" else o.frequency
        return f"{o.dose_quantity:g}{o.dose_unit} {o.route} {frequency}"

    pending: dict[str, str] = {}
    for later in meds.values():
        start = later.administration_start
        before = meds.get(later.prior_order_id)
        if "-PHASE" not in later.order_id or before is None or start is None:
            continue
        days = (start.date() - discharge_datetime.date()).days
        running = before.status not in (OrderStatus.STOPPED, OrderStatus.CANCELLED)
        if days <= 0 or not running or before.administration_end != start:
            continue
        if before.dose_quantity is None or later.dose_quantity is None:
            continue
        name = before.drug_id or before.display_name.split(": ", 1)[-1]
        pending[_dedup_key(name)] = f"{_text(before)} x{days} days, then {_text(later)}"
    return pending


def build_discharge_rx(
    patient: PatientProfile,
    disease_id: str,
    protocol: DiseaseProtocol,
    prescriber_id: str,
    admission_datetime: datetime,
    rng: np.random.Generator,
    *,
    encounter_id: str = "",
    country_key: str,
    final_renal_function: float = 1.0,
    ordered_drugs: Iterable[str] = (),
    severity: str = "",
    aki_active: bool = False,
    lactate_high: bool = False,
    discharge_datetime: datetime | None = None,
    complication_effects: ComplicationDischargeEffects = ComplicationDischargeEffects(),
    renal: RenalDoseContext | None = None,
    course_days_left: Mapping[str, int] | None = None,
    pending_phases: Mapping[str, str] | None = None,
    culture: StayCultures = StayCultures(),
) -> PrescriptionRecord:
    """Build discharge prescription from protocol.

    ``ordered_drugs`` are the names of the stay's medication orders; with the
    home medications they are the drugs a discharge hold may name (Issue #2992).
    ``severity`` is the stay's severity category (the antithrombotic plan of a
    stroke protocol, Issue #3277).

    ``aki_active`` (Issue #3281): the final creatinine still meets the KDIGO AKI
    definition — the nephrotoxic and renally cleared drugs of
    ``reference_data/aki_response.yaml`` are held and logged; once it no longer
    does they continue (restart).

    ``lactate_high`` (Issue #3539): the final lactate is at or above the metformin
    hold threshold (``aki_response.yaml`` ``lactate_hold``) — metformin is held
    and logged until a later lactate is below it.

    Issue #4873: the last potassium of the stay's results (``renal.results``: the latest
    non-hemolyzed result at or before ``discharge_datetime``, mmol/L) is noted on the patient's
    outpatient visit ledger (``note_discharge_potassium``), and at or above the hyperkalemia
    treatment threshold the ACE inhibitors, ARBs and potassium-sparing diuretics are left off
    (``_potassium_hold``).

    ``complication_effects`` (Issue #4201): the discharge consequences of the
    stay's complications, one value computed in ``clinical_course``
    (``complication_handlers.complication_discharge_effects``) and read here
    unchanged:

    ``extra_specs`` (Issue #3864): ``discharge_oral``-style entries added to the
    prescription, the anticoagulant a complication started in hospital; they
    pass the same renal, hold, allergy and dedup checks as the protocol's.

    ``excluded_classes`` / ``spared_classes`` (Issue #3864): the drug classes a
    complication's stop action rules out at discharge (every systemic
    antibiotic once the inciting one was stopped for C. difficile colitis, less
    the spared classes); such a drug is held and logged like any other discharge
    hold, except a ``from_complication`` entry (the C. difficile course).

    ``held_anticoagulants`` (Issue #3896): the home anticoagulants a complication
    held in hospital (``complication_actions.held_home_anticoagulants``). Each gets
    an explicit decision, ACC 2020 expert consensus pathway on bleeding on oral
    anticoagulants (point 10): once bleeding is controlled, "all other patients
    should likely restart their anticoagulation as soon as it is medically safe to
    do so". The item of a drug still on the prescription says ``reconciliation:
    "resumed"``; a drug a discharge rule keeps off the prescription is stopped and
    logged like any other discharge hold (renal, AKI, protocol, or, with none of
    those, "not resumed"). A drug whose hold the bleed keeps at discharge
    (``discharge_held``, Issue #4337: the hemorrhagic transformation's
    ``hold_antithrombotics``, an intracranial bleed) is not resumed: it is left
    off and logged under ``DISCHARGE_BLEED_WITHHOLD_RULE`` with its reason, home
    antiplatelets included; the restart is decided at follow-up.
    Not modelled: discontinuation for a low thromboembolic
    risk (the pathway's other branch; the simulator carries no CHA2DS2-VASc score)
    and a changed agent (the anticoagulant a complication starts is refused beside
    a home one by the safety rules, so the home drug stays). Draws nothing.

    ``renal`` (Issue #4176): the stay's results and the country, the input of
    the creatinine clearance at discharge by which the items of a drug with an
    oral discharge band (``renal/reference_data/renal_antibiotic_dosing.yaml``
    ``oral_bands``) are dosed or withheld; ``None`` leaves every item as
    written.

    ``course_days_left`` (Issue #4113): by drug id, the days left of an oral course begun in hospital
    (``order.step_down.step_down_days_left``); its entry continues for them, none once 0.

    ``discharge_datetime`` (Issue #3441): the discharge datetime, the timestamp of the
    discharge holds logged on ``patient.safety_skip_log`` (the admission time when
    not given). A hold is logged only once the final item list is known to lack
    the drug: a drug that ends up on the prescription was not held.

    Applies renal contraindication checks so that nephrotoxic drugs or drugs
    requiring renal clearance are not prescribed at discharge if the patient's
    renal function is impaired: a drug of the renal list is held by its label's
    limit at the patient's eGFR or clearance (as the label states it) of the
    latest creatinine of ``renal`` at ``discharge_datetime``; without one it is not
    held for renal function (Issues #4394, #4548). ``final_renal_function`` is
    no longer read (Issue #4548: no unitless renal state decides a drug).

    ``culture`` (Issue #5260): a ``discharge_oral`` antibiotic its isolates do not support is replaced.
    The probabilistic items of ``drugs.discharge_oral`` / ``continue_at_discharge``
    are drawn from ``rng``, the stay's stream.
    """
    _ = final_renal_function  # Issue #4548: kept for the callers' signature, not read
    taken = _taken_drug_keys(patient, ordered_drugs)
    protocol_held = _protocol_discharge_holds(protocol)
    hold_time = discharge_datetime or admission_datetime

    # Home medications (the immutable baseline plus the current list) a
    # `home_dose: resume` entry continues; the admission weight is looked up
    # only when a weight-based start dose is needed.
    home_meds = list(patient.baseline_chronic_medications or []) + list(patient.current_medications or [])
    state = _DischargeDraft(
        patient=patient,
        disease_id=disease_id,
        protocol=protocol,
        admission_datetime=admission_datetime,
        encounter_id=encounter_id,
        country_key=country_key,
        ordered_drugs=ordered_drugs,
        aki_active=aki_active,
        lactate_high=lactate_high,
        potassium=note_discharge_potassium(patient, renal.results if renal else (), discharge_datetime),
        complication_effects=complication_effects,
        renal=renal,
        severity=severity,
        taken=taken,
        protocol_held=protocol_held,
        home_meds=home_meds,
        discharge_datetime=hold_time,
        course_days_left=dict(course_days_left or {}),
        pending_phases=dict(pending_phases or {}),
        culture=culture,
    )
    _add_protocol_discharge_oral(state, rng)
    _add_chronic_continuation(state)
    _add_continue_at_discharge(state, rng)
    _add_complication_continuation(state)
    _drop_aspirin_beside_doac(state)
    _dose_for_renal(state, hold_time)
    _dose_for_child(state)
    _log_pending_holds(state, hold_time)
    return PrescriptionRecord(
        prescription_id=f"RX-{patient.patient_id}-DC",
        patient_id=patient.patient_id,
        prescriber_id=prescriber_id,
        issue_datetime=admission_datetime,
        items=state.items,
    )
