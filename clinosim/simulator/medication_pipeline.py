"""Medication order / MAR / chronic-monitoring per-day generators (Issue #552 PR C).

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
* ``_generate_mar`` — MedicationAdministration records for placed
  medication orders (STAT sepsis first-dose grid preserved verbatim,
).

These functions consume the master RNG in specific orders; extraction
preserves the byte-neutral contract by moving them verbatim.
"""

from __future__ import annotations

import functools
from collections.abc import Collection, Iterable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal, NamedTuple

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim import determinism
from clinosim.codes.drugs import all_drug_ids, drug_classes, drug_key, drug_ref, get_drug, same_drug
from clinosim.countries import country_slot, lang_for
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.locale.free_text import localize_drug_name
from clinosim.locale.i18n import t
from clinosim.locale.loader import hold_reason_display, load_medication_hold_reasons, order_test_display
from clinosim.locale.localized import localized_field
from clinosim.modules.drug_safety.hyperkalemia import PotassiumHold, holds_for_hyperkalemia, holds_while_hyperkalemic
from clinosim.modules.observation.order_routing import lab_analytes, lab_order_targets, placed_lab_analytes
from clinosim.modules.order.pediatric_dose import ChildDosing, dose_orders_for_child
from clinosim.modules.order.permissive_hypertension import permissive_hold_reason, permissive_windows
from clinosim.modules.order.route import determine_route
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.modules.physiology.renal_thresholds import (
    METFORMIN_ADMISSION_HOLD_THRESHOLD,
    METFORMIN_RENAL_RESERVE_THRESHOLD,
)
from clinosim.modules.renal.aki_response import (
    AkiCourse,
    LactateCourse,
    aki_response_rules,
    holds_for_aki,
    holds_for_lactate,
)
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, apply_renal_dose, keeps_first_dose
from clinosim.modules.staff.engine import FALLBACK_NURSE_ID, StaffRoster, assign_staff
from clinosim.simulator._mar_thresholds import (
    MAR_FIRST_DOSE_SPACING_FRACTION_OF_INTERVAL,
    MAR_JITTER_MEAN_MIN,
    MAR_JITTER_STD_MIN,
    MAR_PATIENT_REFUSAL_PROBABILITY,
    MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC,
    MAR_STAT_FIRST_DOSE_DELAY_MAX_EXCLUSIVE,
    MAR_STAT_FIRST_DOSE_DELAY_MIN,
)
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import (
    MedicationAdministration,
    Order,
    OrderStatus,
    OrderType,
    VitalSignRecord,
)
from clinosim.types.patient import PatientProfile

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


_VITAL_HOLD_LABELS: dict[str, str] = {"systolic_bp": "SBP", "heart_rate": "HR"}


@functools.cache
def _hold_conditions() -> tuple[dict, ...]:
    from clinosim.locale.loader import load_chronic_medications

    rules: list[dict] = []
    for block in load_chronic_medications().values():
        if isinstance(block, dict):
            rules.extend(r for r in block.get("hold_conditions") or [] if isinstance(r, dict))
    return tuple(rules)


def metformin_admission_hold_threshold() -> float:
    """Renal-function threshold for holding metformin on admission, from the
    Metformin ``hold_conditions`` entry of ``chronic_medications.yaml``
    (Issue #2296); the code constant is the fallback."""
    for rule in _hold_conditions():
        if str(rule.get("drug", "")).lower() == "metformin" and rule.get("field") == "renal_function":
            return float(rule["threshold"])
    return METFORMIN_ADMISSION_HOLD_THRESHOLD


class RenalMedicationRules(BaseModel):
    """Schema of ``reference_data/renal_medication_rules.yaml`` (Issue #2956)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Drug (catalog id or name) -> admission action for renal impairment.
    renal_drugs: dict[str, Literal["hold", "reduce"]] = Field(min_length=1)
    # The reason recorded when a ``hold`` drug is not ordered at admission
    # (display table: ``locale/shared/medication_hold_reasons.yaml``).
    admission_hold_reason: str = Field(min_length=1)


@functools.cache
def renal_medication_rules() -> dict[str, str]:
    """Drug key (catalog drug_id, ``codes.drugs.drug_key``) -> admission action
    ("hold" / "reduce") for renal impairment, from
    ``renal_medication_rules.yaml`` (Issue #2296; keyed by identity, #2377)."""
    from clinosim.codes.drugs import drug_key
    from clinosim.datafiles import load_validated_yaml

    data = load_validated_yaml(
        Path(__file__).resolve().parent / "reference_data" / "renal_medication_rules.yaml", RenalMedicationRules
    )
    return {drug_key(str(k)): str(v) for k, v in (data.get("renal_drugs") or {}).items()}


@functools.cache
def renal_admission_hold_reason() -> str:
    """The reason logged when a renal ``hold`` drug is not ordered at admission
    (``renal_medication_rules.yaml``, Issue #3641)."""
    from clinosim.datafiles import load_validated_yaml

    data = load_validated_yaml(
        Path(__file__).resolve().parent / "reference_data" / "renal_medication_rules.yaml", RenalMedicationRules
    )
    return str(data["admission_hold_reason"])


def mar_vital_hold_reason(drug_name: str, vitals: Any) -> str | None:
    """Hold reason ("SBP < 90") when a vital-sign hold parameter in
    ``chronic_medications.yaml`` applies to ``drug_name``, else None."""
    if vitals is None or not drug_name:
        return None
    for rule in _hold_conditions():
        field = rule.get("field")
        if field not in _VITAL_HOLD_LABELS or rule.get("direction") != "below":
            continue
        if not same_drug(str(rule.get("drug", "")), drug_name):
            continue
        value = getattr(vitals, field, None)
        threshold = rule.get("threshold")
        if value is not None and threshold is not None and value < threshold:
            return f"{_VITAL_HOLD_LABELS[field]} < {threshold}"
    return None


class _LatestVitals(NamedTuple):
    """The vital signs a dose is judged on (one field per hold parameter)."""

    systolic_bp: float | None
    heart_rate: float | None


def latest_vitals_at(vitals: Iterable[VitalSignRecord], at: datetime, baseline: Any) -> _LatestVitals:
    """Per hold-parameter field, the latest value recorded at or before ``at``
    in ``vitals``; the patient's baseline value when none is recorded yet
    (Issue #3233)."""
    latest: dict[str, tuple[datetime, float]] = {}
    for vs in vitals:
        if vs.timestamp > at:
            continue
        for field in _VITAL_HOLD_LABELS:
            value = getattr(vs, field, None)
            if value is not None and (field not in latest or vs.timestamp >= latest[field][0]):
                latest[field] = (vs.timestamp, value)
    return _LatestVitals(**{f: latest[f][1] if f in latest else getattr(baseline, f, None) for f in _VITAL_HOLD_LABELS})


def apply_vital_holds(
    mars: Iterable[MedicationAdministration],
    vitals: Iterable[VitalSignRecord],
    baseline: Any,
    orders: Iterable[Order] = (),
) -> None:
    """Hold the given doses in ``mars`` that a vital-sign hold parameter
    (``mar_vital_hold_reason``) stops, judged on the latest vital signs
    recorded before each dose (``latest_vitals_at``; Issue #3233 — formerly
    the pre-admission baseline, which never changes during the stay). A
    refused dose, or one already held for another reason, is left as it is.
    ``orders``: a dose of an antihypertensive is also held while a
    permissive-hypertension order of ``orders`` is in its window and the
    latest systolic pressure is below its limit (Issue #3557). Draws nothing."""
    records = list(vitals)
    windows = permissive_windows(orders)
    for mar in mars:
        if mar.status != "given":
            continue
        latest = latest_vitals_at(records, mar.scheduled_datetime, baseline)
        reason = mar_vital_hold_reason(mar.drug_name, latest) or permissive_hold_reason(
            mar.drug_name, mar.scheduled_datetime, latest.systolic_bp, windows
        )
        if reason:
            mar.status, mar.hold_reason, mar.actual_datetime = "held", reason, None


class VasoactiveHoldRules(BaseModel):
    """Schema of ``reference_data/vasoactive_hold.yaml`` (Issue #3233)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    trigger_classes: tuple[str, ...] = Field(min_length=1)
    held_classes: tuple[str, ...] = Field(min_length=1)
    reason: str = Field(min_length=1)

    @field_validator("trigger_classes", "held_classes")
    @classmethod
    def _catalog_classes(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        known = {c for d in all_drug_ids() for c in drug_classes(d)}
        unknown = sorted(set(v) - known)
        if unknown:
            raise ValueError(f"drug classes {unknown} are not classes of any catalog drug")
        return v

    @field_validator("reason")
    @classmethod
    def _localized_reason(cls, v: str) -> str:
        from clinosim.locale.loader import load_medication_hold_reasons

        if v not in load_medication_hold_reasons():
            raise ValueError(f"reason {v!r} is not in medication_hold_reasons.yaml")
        return v


@functools.cache
def vasoactive_hold_rules() -> VasoactiveHoldRules:
    """The validated vasopressor / inotrope hold rules."""
    return VasoactiveHoldRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "vasoactive_hold.yaml")
    )


def is_vasoactive_infusion(order: Order) -> bool:
    """A vasopressor / inotrope order (``trigger_classes``) given as a
    continuous infusion — not an oral vasopressor, a one-time dose or a
    ``DISCONTINUE:`` marker."""
    from clinosim.modules.order.absolute_dose import is_continuous_infusion

    if order.order_type != OrderType.MEDICATION or order.single_dose:
        return False
    if is_stop_marker(order):
        count("stop_marker.is_vasoactive_infusion.marker")
        return False
    if not set(vasoactive_hold_rules().trigger_classes) & set(drug_classes(order.drug_id or order.display_name)):
        return False
    return is_continuous_infusion(order.frequency or "", order.display_name or "")


def vasoactive_infusions(orders: Iterable[Order]) -> tuple[tuple[datetime, datetime | None], ...]:
    """``(start, end)`` of every placed vasopressor / inotrope order that runs
    as a continuous infusion (``trigger_classes``): from its order time, or
    ``administer_from`` when later, to its end time (``None`` = still
    running)."""
    out: list[tuple[datetime, datetime | None]] = []
    for o in orders:
        if o.status != OrderStatus.PLACED or not is_vasoactive_infusion(o):
            continue
        start = max(o.ordered_datetime, o.administer_from) if o.administer_from else o.ordered_datetime
        out.append((start, o.end_datetime))
    return tuple(out)


def vasoactive_hold_reason(
    drug: str, at: datetime, infusions: Iterable[tuple[datetime, datetime | None]]
) -> str | None:
    """The hold reason of a dose of ``drug`` scheduled at ``at`` when it is in
    ``held_classes`` and a vasopressor / inotrope infusion runs then, else
    None (Issue #3233)."""
    rules = vasoactive_hold_rules()
    if not set(rules.held_classes) & set(drug_classes(drug)):
        return None
    if any(start <= at and (end is None or at < end) for start, end in infusions):
        return rules.reason
    return None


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


def _admin_hours_from_frequency(freq_per_day: int) -> list[int]:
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


def _generate_home_medication_orders(
    patient: PatientProfile,
    encounter_id: str,
    admission_time: datetime,
    attending_id: str,
    rng: np.random.Generator,
    state: Any = None,
    disease_id: str = "",
    protocol: Any = None,
) -> tuple[list[Order], list[dict]]:
    """Generate medication orders for home meds (chronic condition continuation).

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

    # Collect monitoring specs from every matching ICD block (unchanged).
    for condition in patient.chronic_conditions:
        code = condition.code
        spec = chronic_meds.get(code) or chronic_meds.get(code.split(".")[0])
        if not spec:
            continue
        for mon in spec.get("monitoring", []):
            monitoring.append(mon)

    # Renal state (used by hold + dose-adjustment logic on current_meds below).
    has_ckd = any(c.code.startswith("N18") for c in patient.chronic_conditions)
    renal_reserve = patient.physiological_profile.renal_reserve if hasattr(patient, "physiological_profile") else 1.0
    initial_renal = state.renal_function if state else renal_reserve
    has_renal_impairment = has_ckd or initial_renal < metformin_admission_hold_threshold()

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
    from clinosim.locale.loaders.medical_display import home_medication_max_order_interval_days
    from clinosim.modules.order.engine import dosing_interval_days, enrich_medication_order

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
                timestamp=admission_time,
            )
            continue  # silently skip — not ordered (but now logged)

        # 2. Metformin: renal-function-based hold.
        if med_key == "metformin" and (initial_renal < metformin_admission_hold_threshold() or has_renal_impairment):
            continue

        # 3. Renal dose adjustment for CKD patients.
        # Issue #2296: one renal drug list shared with discharge.
        # Issue #3641: a ``hold`` drug (NSAID, alendronate) is held whenever the
        # kidneys are already impaired at admission (CKD diagnosis or low
        # current renal function); the static reserve gates only the ``reduce``
        # annotation. The hold is logged for the reconciliation.
        action = renal_medication_rules().get(med_key) if has_renal_impairment else None
        if action == "hold":
            _log_disease_medication_hold(
                patient,
                encounter_id=encounter_id,
                held_drug_name=drug_name,
                held_drug_name_ja=getattr(med, "drug_name_ja", "") or drug_name,
                hold_reason=renal_admission_hold_reason(),
                disease_id="renal_impairment",
                timestamp=admission_time,
            )
            continue  # held
        if action == "reduce" and renal_reserve < METFORMIN_RENAL_RESERVE_THRESHOLD:
            intent += t("order_intent.dose_reduced_renal", "en")
            # Issue #871: mirror the annotation on the JA display.
            intent_ja += t("order_intent.dose_reduced_renal", "ja")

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
            ordered_datetime=admission_time + timedelta(minutes=60),
            ordered_by=attending_id,
            status=OrderStatus.PLACED,
            route=med.route,
            frequency=med.frequency.upper() if med.frequency else "",
        )
        if med.dose:
            enrich_medication_order(order, med.dose)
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

    return orders, monitoring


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


def reconcile_home_and_admission_orders(
    orders: list[Order], home_order_ids: Collection[str], country: str
) -> list[Order]:
    """Place one order per drug and route class when a continued home medication
    meets an admission order of the same drug (Issue #4041; spec principle 2,
    one active order per drug).

    A home order (``home_order_ids``) and an admission medication order of the
    same drug and route class (``route_class``: an inhaler and a nebulizer are
    both inhalation) are not both placed: the one :func:`_runs_instead` names
    runs and carries a note stating the order it stands for, the other is not
    placed. The home medication stays on the home-medication list and the
    discharge prescription either way. A one-time dose, a stop marker and an
    order of another route replace nothing. Runs after the admission
    drug-safety gate, so both orders are ones the gate let through; draws
    nothing.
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
                and same_drug(a.drug_id or a.display_name, home.drug_id or home.display_name)
                and route_class(a.route or "") == route_class(home.route or "")
            ),
            None,
        )
        if match is None:
            continue
        kept = _runs_instead(home, match)
        dose = f" {home.dose_quantity:g}{home.dose_unit}" if home.dose_quantity is not None else ""
        drug_text = localize_drug_name(f"{home.display_name}{dose}", lang)
        key = "home_medication_covers_as_needed" if kept is home else "replaces_home_medication"
        kept.notes.append({"text": t(f"order_intent.{key}", lang, drug=drug_text)})
        dropped.add(match.order_id if kept is home else home.order_id)
        count("medication.home_reconciliation.home_kept", when=kept is home)
        count("medication.home_reconciliation.admission_kept", when=kept is not home)
    return [o for o in orders if o.order_id not in dropped]


def _place_chronic_monitoring_orders(
    monitoring: list[dict],
    patient_id: str,
    day: int,
    admission_time: datetime,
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
                    admission_time.year,
                    admission_time.month,
                    admission_time.day,
                    hour,
                    0,
                ) + timedelta(days=day)
                if order_time < admission_time or not _claim_draw(drawn, placed_orders, order_time, mon["test"]):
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
                    admission_time.year,
                    admission_time.month,
                    admission_time.day,
                    hour,
                    0,
                ) + timedelta(days=day)
                if order_time < admission_time or not _claim_draw(drawn, placed_orders, order_time, mon["test"]):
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
            admission_time.year,
            admission_time.month,
            admission_time.day,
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


PRN_PAIN_NON_OPIOID_MIN: int = 4
PRN_PAIN_OPIOID_MIN: int = 7
PRN_SYMPATHETIC_MIN: float = 0.25
PRN_ADMIN_DELAY_MIN: int = 10


def prn_category(drug_name: str) -> str | None:
    """Trigger class of a PRN drug (Issue #2085): non_opioid / opioid analgesics
    follow the pain score, benzodiazepines follow autonomic symptoms (CIWA)."""
    # Catalog classes (Issue #2372): an opioid combination such as
    # acetaminophen / codeine counts as an opioid.
    classes = set(drug_classes(drug_name or ""))
    if "opioid" in classes or "analgesic.opioid" in classes:
        return "opioid"
    if "analgesic.non_opioid" in classes or ("nsaid" in classes and "antiplatelet" not in classes):
        return "non_opioid"
    if "benzodiazepine" in classes:
        return "benzodiazepine"
    return None


def _is_triggered_prn(order: Order) -> bool:
    return "PRN" in str(getattr(order, "frequency", "") or "").upper() and prn_category(order.display_name) is not None


def generate_prn_administrations(
    orders: list[Order],
    vitals_today: list[VitalSignRecord],
    state: PhysiologicalState,
    last_given: dict[str, datetime],
    aki: AkiCourse | None = None,
) -> list[MedicationAdministration]:
    """On-demand doses of PRN analgesics / benzodiazepines (Issue #2085).

    At each vitals round: non-opioids when pain >= 4, opioids when pain >= 7,
    benzodiazepines while ``sympathetic_activation`` >= 0.25 (CIWA-Ar >= 8-10).
    The order's frequency is the minimum interval; ``last_given`` (order_id ->
    last dose time) carries it across days. Deterministic (no RNG draw).
    ``aki`` (Issue #3281): an NSAID is not given while the latest creatinine
    meets the AKI definition.
    """
    out: list[MedicationAdministration] = []
    prn_orders = [
        o
        for o in orders
        if o.order_type == OrderType.MEDICATION and o.status == OrderStatus.PLACED and _is_triggered_prn(o)
    ]
    if not prn_orders:
        return out
    for vs in sorted(vitals_today, key=lambda v: v.timestamp):
        pain = vs.pain_score
        for order in prn_orders:
            cat = prn_category(order.display_name)
            if cat == "non_opioid":
                due = pain is not None and pain >= PRN_PAIN_NON_OPIOID_MIN
            elif cat == "opioid":
                due = pain is not None and pain >= PRN_PAIN_OPIOID_MIN
            else:
                due = state.sympathetic_activation >= PRN_SYMPATHETIC_MIN
            if not due:
                continue
            if aki is not None and holds_for_aki(order.drug_id or order.display_name):
                if aki.active_at(vs.timestamp):
                    continue
            per_day = int(getattr(order, "frequency_per_day", None) or 4)
            interval = timedelta(hours=24 / max(per_day, 1))
            prev = last_given.get(order.order_id)
            given_at = vs.timestamp + timedelta(minutes=PRN_ADMIN_DELAY_MIN)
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


def _given_dose_text(order: Order, patient: PatientProfile, weight_kg: float | None = None) -> str:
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


def missed_single_doses(
    patient: PatientProfile,
    orders: list[Order],
    administrations: list[MedicationAdministration],
    admission_time: datetime,
    stay_end: datetime,
    *,
    roster: StaffRoster | None,
    ward: str = "",
    department: str = "",
) -> list[MedicationAdministration]:
    """The dose of each one-time order the daily MAR never reached (Issue #3043).

    ``_generate_mar`` gives a one-time order on the stay day matching its
    calendar date. An order placed on the last stay day but dated the next
    calendar day (a late-evening admission's escalation order at "day N
    10:00") falls after the last day and was never given. Each such order
    ordered before ``stay_end`` (the discharge) gets its single dose. No
    draws: the time and the nurse come from hashes."""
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
        ordered = order.ordered_datetime or admission_time
        given = max(ordered, admission_time) + timedelta(
            minutes=_first_dose_delay_min(patient.patient_id, order.order_id, "single")
        )
        if given >= stay_end:
            continue
        out.append(
            MedicationAdministration(
                order_id=order.order_id,
                drug_name=order.display_name,
                scheduled_datetime=given,
                actual_datetime=given,
                status="given",
                dose=_given_dose_text(order, patient) if order.dose_quantity else order.display_name,
                route=order.route or determine_route(order.display_name, order.clinical_intent, order.drug_id),
                administered_by=stable_nurse(roster, order.order_id, ward=ward, department=department)
                or FALLBACK_NURSE_ID,
            )
        )
    return out


def _start_day(order: Order, admission_time: datetime) -> int:
    """Hospital day a scheduled order is first given: the day after a loading
    dose for a maintenance order (``administer_from``, Issue #3002), else 0."""
    first = getattr(order, "administer_from", None)
    return max(0, (first.date() - admission_time.date()).days) if first is not None else 0


def _first_dose_delay_min(patient_id: str, order_id: str, kind: str) -> int:
    """Minutes from the order (or admission) to a first dose: a hash of the
    patient, the order and the kind of dose (``single`` / ``stat`` / ``day0``)
    in ``[MAR_STAT_FIRST_DOSE_DELAY_MIN, MAR_STAT_FIRST_DOSE_DELAY_MAX_EXCLUSIVE)``.
    Draws nothing from the stay's stream, so an order's frequency shifts no
    other draw (Issue #2817; determinism spec §4)."""
    span = MAR_STAT_FIRST_DOSE_DELAY_MAX_EXCLUSIVE - MAR_STAT_FIRST_DOSE_DELAY_MIN
    q = determinism.sha_quantile(f"mar-first-dose|{patient_id}|{order_id}|{kind}")
    return MAR_STAT_FIRST_DOSE_DELAY_MIN + min(int(q * span), span - 1)


def _first_dose_time(
    order: Order,
    day: int,
    admission_time: datetime,
    *,
    given_from: datetime,
    order_day: int,
    admin_hours: list[int],
    patient_id: str,
) -> datetime | None:
    """The first dose ``_generate_mar`` gives ``order`` off its schedule on hospital
    ``day``, or ``None``: a STAT order's first dose 30-60 minutes after the order
    on its day; the oral agent of a switch from a lead-in at its start (Issue
    #4088); an order placed after every slot of its day 30-60 minutes after the
    order (Issues #850 / #3311). The scheduled slots within the
    duplicate-avoidance window of it are not given, on its day and on the next
    (Issue #4106: a late-evening first dose falls next to the next day's 00:00
    slot). A hash of the order only; draws nothing."""
    start = getattr(order, "administer_from", None)
    on = (admission_time + timedelta(days=day)).date()
    if start is not None and on < start.date():
        return None
    if day == order_day and str(getattr(order, "urgency", "")).lower() == "stat":
        return given_from + timedelta(minutes=_first_dose_delay_min(patient_id, order.order_id, "stat"))
    if order.first_dose_at_start and start is not None and on == start.date():
        return given_from
    if day == order_day and admin_hours:
        day_start = datetime(admission_time.year, admission_time.month, admission_time.day) + timedelta(days=day)
        if all(day_start + timedelta(hours=h) < given_from for h in admin_hours):
            kind = "day0" if order_day == 0 else "first"
            return given_from + timedelta(minutes=_first_dose_delay_min(patient_id, order.order_id, kind))
    return None


def first_dose_spacing_sec(interval_hours: float) -> float:
    """Seconds after a first dose given off the schedule (``_first_dose_time``)
    within which the next scheduled slot of the same order is not given (Issue
    #4109): ``MAR_FIRST_DOSE_SPACING_FRACTION_OF_INTERVAL`` of the order's dosing
    interval, never less than ``MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC`` (an
    interval shorter than three hours keeps the 90-minute window)."""
    return max(
        float(MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC),
        MAR_FIRST_DOSE_SPACING_FRACTION_OF_INTERVAL * interval_hours * 3600,
    )


def _generate_mar(
    patient: PatientProfile,
    orders: list[Order],
    day: int,
    admission_time: datetime,
    *,
    department: str = "internal_medicine",
    roster: StaffRoster,
    rng: np.random.Generator,
    potassium_hold: PotassiumHold | None = None,
    child: ChildDosing | None = None,
    aki: AkiCourse | None = None,
    dose_floor: datetime | None = None,
    lactate: LactateCourse | None = None,
    renal: RenalDoseContext | None = None,
) -> list[MedicationAdministration]:
    """Generate MAR entries for medication orders on this day.

    ``renal`` (Issue #3638): the stay's results and the country; an antibiotic
    order with a renal dosing rule (``renal_antibiotic_dose``) is dosed for the
    creatinine clearance on the day it starts, before its first dose, and then
    keeps that dose and interval.

    ``lactate`` (Issue #3539): metformin doses are held while the latest lactate
    resulted before the dose is at or above the hold threshold, with their own
    reason (it takes precedence over the AKI reason when both apply).

    ``dose_floor`` (Issue #3434): the earliest time a dose can be given, the
    ED arrival of a patient admitted through the ED, whose work-up drugs are
    ordered in the ED and first given from the order; the admission time when
    ``None``.

    ``child`` (Issue #3004): a minor's ``(age in months, weight at admission)``
    (``child_dosing``); the orders are re-dosed by weight before they are
    given, and a per-kg dose is given per kg of that weight.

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

    # Session-98 F4/F5 fix: DISCONTINUE orders describe a treatment
    # STOP event, not an administration. `daily_loop._apply_treatment_modifier`
    # emits them as `Order(order_type=MEDICATION, display_name="DISCONTINUE: X",
    # status=PLACED)` for downstream visibility, but rendering them as
    # MedicationAdministration produces phantom "administrations" with
    # neither dose nor rate (dosage.text = "SC", dose.value absent) — 1,005
    # such MAs on a US p=10000 seed=300 run (Ampicillin/Sulbactam 544,
    # Piperacillin/Tazobactam 324, Ceftriaxone 103; all reported as F4
    # empty-dose AND F5 IV-drug-with-SC-route defects in the session-98
    # extended verify). The FHIR way to represent a stop is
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
    dose_orders_for_child(med_orders, child)
    child_weight = child.weight_kg if child else None
    nurse_id = assign_staff("medication_administration", department, roster, rng).get(
        "administering_nurse", FALLBACK_NURSE_ID
    )

    infusions = vasoactive_infusions(med_orders)

    for order in med_orders:
        drug_name = order.display_name
        if _is_triggered_prn(order):
            continue  # given on demand by generate_prn_administrations (Issue #2085)
        k_held = potassium_hold is not None and holds_for_hyperkalemia(order.drug_id or drug_name)
        k_held_while_high = potassium_hold is not None and holds_while_hyperkalemic(order.drug_id or drug_name)
        aki_held = aki is not None and holds_for_aki(order.drug_id or drug_name)
        lactate_held = lactate is not None and holds_for_lactate(order.drug_id or drug_name)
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
        not_before = max(getattr(order, "ordered_datetime", None) or admission_time, dose_floor or admission_time)
        # An order written in the ED the evening before is a day-0 order.
        order_day = max(0, (not_before.date() - admission_time.date()).days)
        # Issue #3640: an order with a stated course (``duration_days``, set
        # from the protocol or from the "xN days" of the dose text) is given
        # for that many days from the day it starts and then ends; the order's
        # end follows its last administration (``close_orders_at_discharge``).
        # 0 / None is open-ended.
        # Issue #4088: a lead-in order with a stated end time
        # (``administer_until``) runs until that time instead, on its last day
        # too; no slot at or after it is given.
        until = order.administer_until
        if until is not None:
            if (admission_time + timedelta(days=day)).date() > until.date():
                continue
        elif order.duration_days and day - max(order_day, _start_day(order, admission_time)) >= order.duration_days:
            continue
        first_dose: tuple[str, str] | None = None
        if renal is not None and day == order_day and child is None:
            written = replace(order) if order.renal_crcl_ml_min is None else None
            apply_renal_dose(order, patient, admission_time, not_before, renal)
            # Issue #3961: where the label fixes the first dose (vancomycin,
            # 15 mg/kg), it is given as written and the adjusted regimen
            # follows: a once-daily or longer band from the next day, a
            # shorter band at the order day's later slots (Issue #3971).
            if written is not None and order.renal_dose_adjusted and keeps_first_dose(order, renal.country):
                first_dose = (_given_dose_text(written, patient, child_weight), written.display_name)
            # Issue #3871: the administrations of the day the order is
            # adjusted carry its adjusted name, not the one it had on entry.
            drug_name = order.display_name
            drug_upper = drug_name.upper()
        _drug = get_drug(order.drug_id or drug_ref(drug_name))
        # A renally adjusted antibiotic keeps its own interval (Issue #3638).
        _scheduled_h = _drug.scheduled_interval_hours if _drug is not None and not order.renal_dose_adjusted else None
        _freq_per_day = getattr(order, "frequency_per_day", None)
        # Issue #2982: a cadence longer than a day (weekly alendronate, a
        # monthly injection) is given on the day it is ordered and every
        # interval after, one dose on each of those days.
        _interval = dosing_interval_days(getattr(order, "frequency", "") or "")
        if _interval:
            _ordered = getattr(order, "ordered_datetime", None) or admission_time
            _order_day = max(0, (_ordered.date() - admission_time.date()).days)
            if day < _order_day or (day - _order_day) % _interval:
                continue
            admin_hours = [8]
            interval_hours = 24.0 * _interval
        elif _scheduled_h:
            admin_hours = list(range(0, 24, _scheduled_h))  # q6h / q8h clinical override
            interval_hours = float(_scheduled_h)
        elif _freq_per_day and _freq_per_day > 0:
            admin_hours = _admin_hours_from_frequency(int(_freq_per_day))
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
            ordered = getattr(order, "ordered_datetime", None) or admission_time
            if max(0, (ordered.date() - admission_time.date()).days) != day:
                continue
            given = max(ordered, dose_floor or admission_time) + timedelta(
                minutes=_first_dose_delay_min(patient.patient_id, order.order_id, "single")
            )
            mars.append(
                MedicationAdministration(
                    order_id=order.order_id,
                    drug_name=drug_name,
                    scheduled_datetime=given,
                    actual_datetime=given,
                    status="given",
                    dose=_given_dose_text(order, patient, child_weight) if order.dose_quantity else order.display_name,
                    route=route,
                    administered_by=nurse_id,
                )
            )
            continue

        # Issue #3002: the maintenance order written with a loading dose is
        # given from the day after the load.
        _from = getattr(order, "administer_from", None)
        if _from is not None and (admission_time + timedelta(days=day)).date() < _from.date():
            continue
        # Issue #4071: ``administer_from`` keeps its clock time (the oral agent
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
                admission_time,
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
        # dose is not given (90 minutes at least, on either side). The written
        # first dose of a renally adjusted antibiotic keeps its documented rule
        # (Issue #3971: a band given more than once a day keeps the order day's
        # later slots), with the 90-minute window only.
        spacing_sec = (
            float(MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC)
            if first_dose is not None
            else first_dose_spacing_sec(interval_hours)
        )

        for hour in admin_hours:
            scheduled = datetime(admission_time.year, admission_time.month, admission_time.day, hour, 0) + timedelta(
                days=day
            )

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

        if first_dose is not None:
            # Issue #3971: after the written first dose, a band given more than
            # once a day (aztreonam 1 g q8h after 2 g) keeps the order day's
            # later slots at the band dose; a daily or longer band (vancomycin,
            # levofloxacin q48h) gives the first dose only on that day.
            scheduled_times = sorted(scheduled_times)
            if not (order.frequency_per_day and order.frequency_per_day > 1):
                scheduled_times = scheduled_times[:1]

        for slot_index, scheduled in enumerate(scheduled_times):
            written_first = first_dose if slot_index == 0 else None
            # Determine status
            status = "given"
            hold_reason = None

            # The vital-sign hold parameters (Issue #2296) are applied once the
            # day's vital signs are recorded (``apply_vital_holds``, #3233).

            # Patient refusal (~1.5%) and timing jitter: hashes of the
            # administration, not draws from the stay's stream, so the number
            # of administrations shifts no other draw (Issue #2815).
            _mar_salt = f"mar|{patient.patient_id}|{order.order_id}|{scheduled.isoformat()}"
            if determinism.sha_bernoulli(f"{_mar_salt}|refusal", MAR_PATIENT_REFUSAL_PROBABILITY):
                status = "refused"
            # Issue #3233: held while a vasopressor / inotrope infusion runs.
            vasoactive_hold = vasoactive_hold_reason(order.drug_id or drug_name, scheduled, infusions)
            if vasoactive_hold:
                count("mar_hold.vasoactive")
                status, hold_reason = "held", vasoactive_hold
            # Issue #2981: held for hyperkalemia from the potassium result on;
            # Issue #3232: digoxin only while the latest potassium is high, and
            # the reason is the latest potassium before the dose.
            if potassium_hold is not None and (
                (k_held and scheduled >= potassium_hold.since)
                or (k_held_while_high and potassium_hold.high_at(scheduled))
            ):
                count("mar_hold.potassium")
                status, hold_reason = "held", potassium_hold.reason_at(scheduled)
            # Issue #3281: held while the creatinine meets the AKI definition.
            if aki_held and aki is not None and aki.active_at(scheduled):
                count("mar_hold.aki")
                status, hold_reason = "held", aki_response_rules().reason
            # Issue #3539: metformin held while the latest lactate is high.
            if lactate_held and lactate is not None and lactate.active_at(scheduled):
                count("mar_hold.lactate")
                status, hold_reason = "held", aki_response_rules().lactate_hold.reason

            # The early side of the jitter does not move a dose before its order
            # (or before ``administer_from``).
            actual = (
                max(
                    given_from,
                    scheduled
                    + timedelta(
                        minutes=determinism.sha_normal(f"{_mar_salt}|jitter", MAR_JITTER_MEAN_MIN, MAR_JITTER_STD_MIN)
                    ),
                )
                if status == "given"
                else None
            )
            # Issue #4088: nor its late side after the end of a lead-in.
            if actual is not None and until is not None:
                actual = min(actual, until)

            # Build dose text from structured fields if available, else fall back to display_name
            if order.dose_quantity is not None and order.dose_unit:
                dose_text = _given_dose_text(order, patient, child_weight)
                if order.frequency:
                    dose_text += f" {order.frequency}"
            else:
                dose_text = order.display_name
            if written_first is not None:
                dose_text = written_first[0]
            mars.append(
                MedicationAdministration(
                    order_id=order.order_id,
                    drug_name=written_first[1] if written_first is not None else drug_name,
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


# ---------------------------------------------------------------------------
# Issue #1066 (drug_safety): admission-order contraindication gate.
# ---------------------------------------------------------------------------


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
    home_med_names: list[str] = [m.drug_name for m in (patient.current_medications or []) if m.drug_name]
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
    substitute_seq = 0
    # Issue #3002: a maintenance order that replaces an order of this pass
    # (``prior_order_id``, e.g. the loading dose of the same drug) follows
    # that order's verdict instead of being checked against it.
    # Issue #3283: and so does one that replaces an order accepted before it.
    accepted_ids: set[str] = set(already_accepted_ids)
    rejected_ids: set[str] = set()
    # Issue #2924: the patient's active allergies rule out drugs too.
    allergen_codes = drug_safety.allergy_entries(getattr(patient, "allergies", None) or [])
    condition_codes = drug_safety.condition_entries(patient.chronic_conditions or [])

    # Issue #3274: alternative groups, by the members present in this pass.
    _present = {o.order_id for o in candidate_orders}
    _groups = [[oid for oid in ids if oid in _present] for ids in alternative_groups]
    group_of = {oid: gi for gi, ids in enumerate(_groups) for oid in ids}
    group_chosen: set[int] = set()
    group_ruled_out: dict[int, list[tuple[SafetySkipEntry, Order, str | None]]] = {}

    def _choose(order: Order) -> None:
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
        # the chronic-pair decision (Task 8); re-gating a home-med continuation
        # against its own siblings would spuriously skip legitimate chronic
        # co-therapy (e.g. Apixaban continuation getting flagged against a
        # sibling Aspirin that itself sits in current_medications from a
        # separate chronic condition — see the anticoag-carryforward
        # integration test). Only gate NEW additions on top of the chronic
        # baseline.
        _canonical_candidate = drug_safety.canonical_name(candidate) or candidate.strip().lower()
        if _canonical_candidate in _canonical_home:
            out.append(order)
            accepted_med_names.append(candidate)
            accepted_ids.add(order.order_id)
            _choose(order)
            continue

        verdicts = drug_safety.check_candidate_against_active(
            candidate, accepted_med_names, same_drug_reorder=same_drug_reorder
        )
        # Issue #2855: drug-vs-disease rules (e.g. oxidant drugs in G6PD
        # deficiency) apply to every new order, not only to chronic sampling.
        # Issue #2924: and the patient's allergies, except on a "DISCONTINUE: X"
        # marker, which stops a drug rather than giving it.
        count("stop_marker.drug_safety_gate.marker_candidate", when=is_stop_marker(candidate))
        verdicts = (
            list(verdicts)
            + drug_safety.check_candidate_against_disease_state(candidate, condition_codes)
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
        _choose(order)

    return out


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


def allergy_blocked(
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
    admission_time: datetime,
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
        ordered_datetime=admission_time,
        attending_id=attending_id,
        protocol=protocol,
        country=country,
        already_accepted_meds=None,
        alternative_groups=alternative_groups,
    )
