"""Enricher that adds the monitoring labs required by a patient's chronic medications to the first
outpatient encounter of each record (else the first encounter), skipping a lab drawn within its
minimum interval. It adds lab orders and results to the generated output.

For each patient record, look up every drug the patient took when the
record's encounter began (``medication_timeline.medications_of_record``,
Issue #4577) against ``medication_monitoring.yaml`` and inject the standard-of-care
monitoring labs the drug requires into the record's target encounter (the
first outpatient encounter, else the first encounter).

Scheduling (Issue #2143): records are walked per patient in time order and
the last draw of each analyte is remembered; a lab is skipped when it was
drawn (ordered or resulted) within its yaml ``interval_months``.

Determinism:

- Uses a per-patient sub-RNG derived from
  ``ENRICHER_SEED_OFFSETS["medication_monitoring"]``, so the enricher's draws are
  its own (the ``care_level`` / ``family_history`` pattern).
- Per-order noise draws come from the same per-patient enricher RNG.
- The synthetic order_id is content-derived
  (``ORD-<encounter_id>-MED-MON-<NN>``), so it stays stable across repeated
  runs on the same seed.

Dedup:

- Skips a monitoring lab if the record already carries an Order or
  OrderResult for that analyte. Disease-YAML flows that legitimately
  order INR (sepsis, PE, GI bleed) are respected; only the medication-
  driven gap is filled.

See Issue #757.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import numpy as np

from clinosim import determinism
from clinosim.codes.drugs import drug_display
from clinosim.locale.i18n import t
from clinosim.locale.localized import language_slot, localized_field
from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.modules.immunization.visits import VAX_ENCOUNTER_PREFIX
from clinosim.modules.monitoring.mapping import load_monitoring_timing
from clinosim.modules.observation.engine import (
    canonical_lab_name,
    generate_lab_result,
    get_lab_unit,
    is_qualitative_test,
    record_anticoagulation_indication,
)
from clinosim.modules.observation.engine import determine_flag as _determine_flag
from clinosim.modules.patient.medication_timeline import medications_of_record, with_medications
from clinosim.seeding import ENRICHER_SEED_OFFSETS, derive_sub_seed
from clinosim.types.encounter import EncounterType, Order, OrderResult, OrderStatus


def enrich_medication_monitoring(ctx: Any) -> None:
    """Inject chronic-medication-driven monitoring labs into each record.

    See module docstring for design + dedup rules. Silent no-op when the
    mapping YAML has no drug entries or when no record's patient is on any
    mapped drug.
    """
    from clinosim.modules.monitoring.mapping import load_medication_monitoring, match_drugs

    try:
        mapping = load_medication_monitoring()
    except FileNotFoundError:
        return
    if not mapping:
        return

    country = "US"
    cfg = _get(ctx, "config")
    if cfg is not None:
        country = _get(cfg, "country", "US") or "US"

    # Issue #2143: walk each patient's records in time order and remember when
    # every analyte was last drawn, so labs follow their guideline interval
    # instead of repeating at every encounter.
    last_drawn: dict[tuple[str, str], datetime] = {}
    for record in sorted(_get(ctx, "records", []) or [], key=_record_sort_key):
        _inject_for_record(record, mapping, ctx.master_seed, country, match_drugs, last_drawn)


def _record_sort_key(record: Any) -> tuple[str, datetime]:
    patient = _get(record, "patient")
    encounter = _select_target_encounter(record)
    when = getattr(encounter, "admission_datetime", None) if encounter is not None else None
    return (str(getattr(patient, "patient_id", "") or ""), when or datetime.min)


def months_between(earlier: datetime, later: datetime) -> int:
    """Whole calendar months from ``earlier`` to ``later`` (day-of-month aware)."""
    months = (later.year - earlier.year) * 12 + later.month - earlier.month
    return months - 1 if later.day < earlier.day else months


def _inject_for_record(
    record: Any,
    mapping: dict,
    master_seed: int,
    country: str,
    match_drugs,
    last_drawn: dict[tuple[str, str], datetime] | None = None,
) -> None:
    """Handle one CIFPatientRecord: match drugs, inject each missing monitoring lab."""
    patient = _get(record, "patient")
    if patient is None:
        return
    # Issue #4577: the medications the record's encounter began with; the
    # shared profile holds the list at the end of the run.
    patient = with_medications(patient, medications_of_record(record))
    meds = getattr(patient, "current_medications", None) or []
    if not meds:
        return

    matched_drugs = match_drugs(meds, mapping)
    if not matched_drugs:
        return

    encounter = _select_target_encounter(record)
    if encounter is None:
        return

    # Deduplicate against existing lab orders / results on this record so the
    # enricher never double-orders a lab the disease YAML already fires. Match
    # on canonical analyte name (e.g. "PT-INR" ↔ "PT_INR" collapse via
    # `canonical_lab_name`).
    existing = _existing_analytes(record)
    pid_key = str(getattr(patient, "patient_id", "") or "")
    enc_dt = getattr(encounter, "admission_datetime", None)
    if last_drawn is None:
        last_drawn = {}
    if enc_dt is not None:
        for analyte in existing:
            last_drawn[(pid_key, analyte)] = enc_dt

    from clinosim.modules.monitoring.mapping import matched_medication_names, monitoring_lab_code

    patient_drug_names = matched_medication_names(meds, mapping)

    # Made for the first lab that is injected: most records have every lab within its interval (Issue #5273).
    enricher_rng: np.random.Generator | None = None
    true_labs: dict[str, float] = {}
    injected_count = 0
    for drug in matched_drugs:
        drug_entry = mapping[drug]
        # Issue #2294: order text names the drug the patient takes; the rule
        # key (e.g. "Atorvastatin") also matches other drugs of its class.
        drug_name, drug_ja = patient_drug_names.get(drug, (drug, drug_display(drug, "ja") or drug))
        for lab_spec in drug_entry.get("monitoring") or []:
            analyte = canonical_lab_name(str(lab_spec.get("lab") or ""))
            if not analyte or analyte in existing:
                continue
            interval = int(lab_spec.get("interval_months") or 0)
            previous = last_drawn.get((pid_key, analyte))
            if interval and enc_dt is not None and previous is not None and months_between(previous, enc_dt) < interval:
                continue  # drawn within the guideline interval
            if enricher_rng is None:
                # Per-patient sub-RNG for enricher-scoped draws (scheduling jitter and lab noise).
                enricher_rng = determinism.default_rng(
                    derive_sub_seed(
                        master_seed,
                        ENRICHER_SEED_OFFSETS["medication_monitoring"],
                        getattr(patient, "patient_id", "") or "x",
                    )
                )
                true_labs = _derive_true_labs_for_patient(patient, enc_dt)
            _inject_one_lab(
                record=record,
                encounter=encounter,
                patient=patient,
                analyte=analyte,
                display_name=str(lab_spec.get("lab") or analyte),
                loinc=monitoring_lab_code(str(lab_spec.get("lab") or "")),
                rationale=localized_field(lab_spec, "rationale", "en", fallback=f"{drug_name} monitoring"),
                # Issue #871: JA rationale for the JP `reasonCode.text` emit
                # path. Empty when the YAML has no `rationale_ja` slot yet;
                # `_inject_one_lab` then leaves `clinical_intent_ja` empty
                # and the SR emitter falls back to the EN string.
                rationale_ja=language_slot(lab_spec.get("rationale"), "ja"),
                drug=drug_name,
                drug_ja=drug_ja,
                true_value=true_labs.get(analyte),
                enricher_rng=enricher_rng,
                country=country,
                injected_index=injected_count,
            )
            existing.add(analyte)
            if enc_dt is not None:
                last_drawn[(pid_key, analyte)] = enc_dt
            injected_count += 1

    if injected_count and enc_dt is not None:
        _relate_egfr_on_the_day(record, patient, country, enc_dt)


def _relate_egfr_on_the_day(record: Any, patient: Any, country: str, day_of: datetime) -> None:
    """Issue #3019: an eGFR drawn on the encounter day (injected here or by
    the visit) is the equation on that day's creatinine, wherever the
    creatinine came from (``observation.true_labs.relate_egfr_to_creatinine``)."""
    from clinosim.modules.observation.true_labs import relate_egfr_to_creatinine

    day = day_of.date()
    same_day = [
        o
        for o in (_get(record, "orders", []) or [])
        if getattr(o, "result", None) is not None
        and isinstance(getattr(o.result, "result_datetime", None), datetime)
        and o.result.result_datetime.date() == day
    ]
    dropped = {id(r) for r in relate_egfr_to_creatinine(same_day, patient, country)}
    if dropped:
        results = _get(record, "lab_results", None)
        if isinstance(results, list):
            results[:] = [r for r in results if id(r) not in dropped]


def _select_target_encounter(record: Any) -> Any | None:
    """Return the first outpatient encounter, else the first encounter, else None.

    A synthesised vaccination visit draws no monitoring lab (Issue #5177): it is
    the act of vaccinating, and which of them exist can depend on the end date."""
    encounters = [
        e
        for e in _get(record, "encounters", []) or []
        if not str(_get(e, "encounter_id", "") or "").startswith(VAX_ENCOUNTER_PREFIX)
    ]
    if not encounters:
        return None
    for e in encounters:
        if _get(e, "encounter_type", None) == EncounterType.OUTPATIENT:
            return e
    return encounters[0]


def _existing_analytes(record: Any) -> set[str]:
    """Set of canonical analyte names the record already has orders / results for."""
    seen: set[str] = set()
    for o in _get(record, "orders", []) or []:
        name = getattr(o, "display_name", None) or ""
        if name:
            seen.add(canonical_lab_name(name))
        r = getattr(o, "result", None)
        if r is not None:
            lab = getattr(r, "lab_name", None) or ""
            if lab:
                seen.add(canonical_lab_name(lab))
    for r in _get(record, "lab_results", []) or []:
        lab = getattr(r, "lab_name", None) or ""
        if lab:
            seen.add(canonical_lab_name(lab))
    return seen


def _derive_true_labs_for_patient(patient: Any, at: Any) -> dict[str, float]:
    """Baseline monitoring lab true values: the shared true-lab function
    (``observation.true_labs.patient_true_labs``, Issue #2735) on the
    patient's own chronic state (``initialize_state`` from the physiological
    profile and chronic conditions, as an outpatient visit derives its labs;
    Issue #2997 — a CKD patient's creatinine stays on the renal baseline) with
    the patient's medication flags, at the encounter time. A patient without a
    physiological profile gets the healthy default state.

    The medication flags put a warfarin patient's PT_INR in the therapeutic
    band, and the patient's longitudinal HbA1c of that year is used.
    Analytes that physiology does not model (TSH, ...) fall through to
    ``BASELINE_LAB_NORMALS``, as on outpatient visits.
    """
    from datetime import datetime

    from clinosim.modules.observation.engine import BASELINE_LAB_NORMALS
    from clinosim.modules.observation.true_labs import patient_true_labs
    from clinosim.modules.physiology.discharge_carry import carry_discharge_state
    from clinosim.modules.physiology.engine import (
        initialize_state,
        medication_flags_from_context,
        scenario_flags_from_protocol,
    )
    from clinosim.types.clinical import PhysiologicalState

    flags = {
        **scenario_flags_from_protocol(None),
        **medication_flags_from_context(patient),
    }
    when = at if isinstance(at, datetime) else datetime(1970, 1, 1)
    profile = getattr(patient, "physiological_profile", None)
    state = (
        initialize_state(profile, list(getattr(patient, "chronic_conditions", None) or []), patient.patient_id)
        if profile is not None
        else PhysiologicalState()
    )
    # The acute offsets left from the patient's last discharge, decayed, as an
    # outpatient visit carries them (Issue #4544).
    carry_discharge_state(state, patient, when)
    labs = dict(patient_true_labs(state, patient, when, flags))
    # Physiology values win when both exist so a medication-flag-driven value
    # (warfarin PT_INR) is never overwritten by a reference normal.
    for lab_name, ref_val in BASELINE_LAB_NORMALS.items():
        labs.setdefault(lab_name, ref_val)
    return labs


def _inject_one_lab(
    *,
    record: Any,
    encounter: Any,
    patient: Any,
    analyte: str,
    display_name: str,
    loinc: str,
    rationale: str,
    rationale_ja: str,
    drug: str,
    drug_ja: str,
    true_value: float | None,
    enricher_rng: np.random.Generator,
    country: str,
    injected_index: int,
) -> None:
    """Append one synthetic monitoring Order + OrderResult to the record."""
    enc_id = getattr(encounter, "encounter_id", "") or "ENC"
    order_id = f"ORD-{enc_id}-MED-MON-{injected_index:02d}"

    admit_dt = getattr(encounter, "admission_datetime", None)
    if admit_dt is None:
        return

    # One enricher-scoped draw per lab; where it lands is the encounter's
    # business (Issue #3867).
    timing = load_monitoring_timing()
    draw = timing["draw_minutes"]
    jitter_minutes = int(enricher_rng.integers(int(draw["low"]), int(draw["high"])))
    ordered_dt, result_dt = _blood_draw_times(encounter, admit_dt, jitter_minutes, timing)

    # Compute observed value via the shared 3-layer noise + physiologic-limit
    # clamp used everywhere else (`clinosim/modules/observation/engine.py`).
    observed: float | str
    if is_qualitative_test(analyte):
        # Categorical result (e.g. urine drug screen, Issue #2146): no numeric
        # true value; the analyte's result distribution decides.
        observed = generate_lab_result(analyte, 0.0, enricher_rng)
    else:
        if true_value is None or true_value <= 0:
            return
        observed = generate_lab_result(analyte, float(true_value), enricher_rng)
    flag = _determine_flag(
        analyte,
        observed,
        sex=getattr(patient, "sex", "M"),
        country=country,
        medications=getattr(patient, "current_medications", None),
        age=getattr(patient, "age", None),
        # Issue #4372: the record's indication, as the FHIR export reads it.
        indication=record_anticoagulation_indication(record),
    )

    # Issue #871: bilingual `clinical_intent` — EN stays as the CIF canonical
    # (behavior-parseable form used by `_sr_intent_from_clinical_intent`,
    # `order.route.determine_route`, etc.); JA is display-only and
    # consumed by the JP SR emit path via `_select_reason_text`. When
    # `rationale_ja` is empty (YAML not yet migrated), leave the JA slot
    # empty so the emit path falls back to the EN string.
    clinical_intent_ja = (
        t("module_text.chronic_drug_monitoring", "ja", drug=drug_ja, rationale=rationale_ja) if rationale_ja else ""
    )
    order = Order(
        order_id=order_id,
        encounter_id=enc_id,
        patient_id=getattr(patient, "patient_id", "") or "",
        order_type=_lab_order_type(),
        order_code=loinc,
        order_code_system="loinc" if loinc else "",
        display_name=display_name,
        urgency="routine",
        clinical_intent=f"Chronic-medication monitoring ({drug}): {rationale}",
        clinical_intent_ja=clinical_intent_ja,
        ordered_datetime=ordered_dt,
        ordered_by=getattr(encounter, "attending_physician_id", "") or "",
        status=OrderStatus.RESULTED,
    )
    result = OrderResult(
        result_datetime=result_dt,
        performed_by="",  # enricher-time synthesis; no per-tech staffing lookup
        lab_name=analyte,
        value=observed,
        unit=get_lab_unit(analyte),
        flag=flag,
    )
    order.result = result

    _append(record, "orders", order)
    _append(record, "lab_results", result)


def _blood_draw_times(
    encounter: Any, admit_dt: datetime, jitter_minutes: int, timing: dict[str, Any]
) -> tuple[datetime, datetime]:
    """Order and result time of a monitoring lab.

    An admission draws ``jitter_minutes`` minutes after admission (the outpatient
    lab-draw pattern: a follow-up visit's PT-INR is drawn during the visit, not
    at hour 0) and results after the delay. An outpatient or ED visit with a
    known end maps the same draw onto a fraction of the visit and results
    between the order and the end, so nothing falls after the Encounter's end
    (Issue #3867).
    """
    end = getattr(encounter, "discharge_datetime", None)
    ambulatory = getattr(encounter, "encounter_type", None) in (EncounterType.OUTPATIENT, EncounterType.EMERGENCY)
    if ambulatory and isinstance(end, datetime) and end > admit_dt:
        draw = timing["draw_minutes"]
        u = (jitter_minutes - draw["low"]) / (draw["high"] - draw["low"])
        frac = timing["ambulatory"]["order_at_fraction_of_visit"]
        ordered = admit_dt + (end - admit_dt) * (frac["low"] + (frac["high"] - frac["low"]) * u)
        ordered = ordered.replace(microsecond=0)
        resulted = ordered + (end - ordered) * timing["ambulatory"]["result_at_fraction_of_remaining"]
        return ordered, resulted.replace(microsecond=0)
    ordered = admit_dt + timedelta(minutes=jitter_minutes)
    return ordered, ordered + timedelta(hours=timing["admission_result_delay_hours"])


def _lab_order_type():
    """Local import guard so this module does not pull the whole Enum at import time."""
    from clinosim.types.encounter import OrderType

    return OrderType.LAB


def _append(record: Any, field_name: str, item: Any) -> None:
    """Defensive list-append for records that could be dataclass or dict."""
    lst = getattr(record, field_name, None)
    if isinstance(lst, list):
        lst.append(item)
        return
    if isinstance(record, dict):
        record.setdefault(field_name, []).append(item)
