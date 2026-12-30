"""Backward-compat facade for the historical ``simulator/helpers.py`` grab-bag.

(Issue #544) split the 491-line grab-bag into topic-owned modules.
This file remains as a thin re-export layer so existing callers continue to
work; new code should import from the topic-owned modules directly:

    - ``simulator/discharge_gate.py`` — discharge readiness, readmission,
      mortality
    - ``simulator/hospital_ops.py`` — ward + department resolution
    - ``modules/disease/localization.py`` — country → YAML key,
      chief-complaint translation, department extraction

The housekeeping helpers that did not fit a topic module cleanly
(``_deactivate_to_layer1`` — Layer-1 person / patient-cache write-back
after discharge; ``_sample_secondary_disease`` — mixed-condition
selection) are defined here.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from clinosim.fired_counters import count
from clinosim.modules.disease.protocol import (
    DiseaseProtocol,
    load_all_disease_protocols,
    load_disease_protocol,
)
from clinosim.modules.physiology.discharge_carry import carried_offsets, discharge_state
from clinosim.modules.population.engine import HospitalizationSummary, LifeEvent
from clinosim.simulator.held_replacement import end_as_replaced, is_held_for_the_kidneys, replacing_verdict
from clinosim.simulator.prescription_supply import note_supply
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import (
    AKI_HOLD_REASON,
    BASELINE_CREATININE_STAY_MINIMUM,
    BASELINE_CREATININE_USUAL,
    BLEED_HOLD_REASON,
    LACTATE_HOLD_REASON,
    RENAL_HOLD_REASON,
    RESUME_WHEN_RENAL_RECOVERED,
    ChronicCondition,
    HeldMedication,
    HomeMedication,
    PatientProfile,
)

__all__ = [
    "DiseaseProtocol",
    "HospitalizationSummary",
    "LifeEvent",
    "PhysiologicalState",
    "CIFPatientRecord",
    "PatientProfile",
    # Public loader (Issue #557 rename). The pre-rename underscore alias
    # `_load_all_disease_protocols` was removed after its one-release
    # deprecation cycle; import `load_all_disease_protocols` directly.
    "load_all_disease_protocols",
    # Housekeeping helpers that still live here.
    "_deactivate_to_layer1",
    "_sample_secondary_disease",
]


def _sha_weighted_choice(salt: str, choices: tuple[str, ...], weights: tuple[float, ...]) -> str:
    """Deterministic weighted choice from a SHA256-hashed salt.

    Thin wrapper over :func:`clinosim.determinism.sha_weighted_choice`
    — kept here (plus the `_` prefix) as the historical API that
    ``_promote_stroke_sequela_at_discharge`` and its test harness
    import. New callers should use ``clinosim.determinism`` directly.
    """
    from clinosim.determinism import sha_weighted_choice

    return sha_weighted_choice(salt, choices, weights)


# Mapping from acute-stroke disease_id → (sequela_icd, stage weights).
# Kept inline here (not in a yaml) because the lookup lives at the
# dispatch hot path and the mapping is a single-use convention
# tied to the stroke→sequela promotion. Stage labels / weights live
# authoritatively in ``modules.patient.stroke_sequela_stages`` and
# are imported lazily to avoid a top-of-file cycle with the
# patient module.


def prior_stroke_of(person: Any, disease_id: str, admitted: Any) -> dict[str, str]:
    """The earlier stroke of a stroke admission of ``person`` on ``admitted`` (Issue #4764).

    A stroke is a disease whose YAML states a ``sequela_code``. The latest
    earlier stroke stay of the hospitalization history gives ``code``,
    ``admission_date`` and ``discharge_date``; a person who carries a
    stroke sequela without such a stay gives ``code`` alone. Empty for any
    other admission and for a first stroke. Draws nothing.
    """

    def sequela(disease: str) -> str | None:
        try:
            return load_disease_protocol(disease).sequela_code
        except (FileNotFoundError, KeyError, ValueError):
            return None

    if sequela(disease_id) is None:
        return {}
    for stay in reversed(person.hospitalization_history):
        if stay.discharge_date <= admitted and sequela(stay.disease_id) is not None:
            count("stroke.recurrence")
            return {
                "code": (stay.discharge_diagnoses or [""])[0],
                "admission_date": stay.admission_date.isoformat(),
                "discharge_date": stay.discharge_date.isoformat(),
            }
    for code in person.chronic_conditions:
        if str(code).startswith("I69"):
            count("stroke.recurrence")
            return {"code": str(code)}
    return {}


def note_prior_stroke(person: Any, disease_id: str, record: CIFPatientRecord) -> None:
    """Keep on ``record`` the earlier stroke of a recurrent one (``extensions["prior_stroke"]``,
    :func:`prior_stroke_of`); called before the stay joins the hospitalization history."""
    if not record.encounters:
        return
    prior = prior_stroke_of(person, disease_id, record.encounters[0].admission_datetime.date())
    if prior:
        record.extensions["prior_stroke"] = prior


def _promote_stroke_sequela_at_discharge(person: Any, disease_id: str, record: Any, summary: Any) -> None:
    """Append the appropriate I69.3 / I69.1 chronic sequela and
    sample an initial mRS stage immediately on survival-at-discharge
    from a stroke encounter.

    Idempotent — a person who already carries the sequela ICD on
    their chronic_conditions list skips without re-sampling. See
    the call site docstring in ``_deactivate_to_layer1`` for the
    clinical rationale.
    """
    if record.deceased:
        return
    # Issue #2291: the disease YAML's ``sequela_code``.
    try:
        sequela_icd = load_disease_protocol(disease_id).sequela_code
    except (FileNotFoundError, KeyError, ValueError):
        return
    if sequela_icd is None:
        return
    if sequela_icd in person.chronic_conditions:
        return

    # Lazy import to avoid a module-load cycle with
    # clinosim.modules.patient.stroke_sequela_stages (which imports
    # from population types that re-export via this helpers module).
    from clinosim.modules.patient.stroke_sequela_stages import (
        I69_1_STAGE_WEIGHTS,
        I69_3_STAGE_WEIGHTS,
        I69_3_STAGES,
    )

    person.chronic_conditions.append(sequela_icd)
    weights = I69_1_STAGE_WEIGHTS if sequela_icd == "I69.1" else I69_3_STAGE_WEIGHTS
    encounter_id = getattr(summary, "encounter_id", "") or ""
    salt = f"{getattr(person, 'person_id', '')}|stroke_mrs|{encounter_id}|v1"
    stage = _sha_weighted_choice(salt, I69_3_STAGES, weights)
    count("stroke_sequela.stage_sampled")
    # Phase 2 longitudinal (Issue #1696): stroke-sequela stage lives in
    # the YearSnapshot owned by the longitudinal engine. Write into the
    # snapshot matching the discharge year — the engine will advance it
    # yearly thereafter via the stroke_sequela_i69_* Markov yamls.
    stage_date = getattr(summary, "discharge_date", None)
    stage_year = stage_date.year if stage_date is not None else None
    if stage_year is not None and person.longitudinal_history:
        for snap in person.longitudinal_history:
            if snap.year == stage_year:
                snap.chronic_stages["I69"] = stage
                break
        else:
            # No snapshot for discharge_year yet: write into the latest
            # (engine's advance_one_year typically fills ahead of
            # mid-year hospital discharge).
            person.longitudinal_history[-1].chronic_stages["I69"] = stage


class ChronicPropagationRules(BaseModel):
    """Schema of ``reference_data/chronic_propagation.yaml`` (Issue #2956)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # ICD-10 base codes (the part before the dot).
    chronic_propagatable: list[Annotated[str, StringConstraints(pattern=r"^[A-Z]\d{2}$")]] = Field(min_length=1)


@cache
def _load_chronic_propagatable() -> frozenset[str]:
    from clinosim.datafiles import load_validated_yaml

    data = load_validated_yaml(
        Path(__file__).resolve().parent / "reference_data" / "chronic_propagation.yaml", ChronicPropagationRules
    )
    return frozenset(str(c) for c in data.get("chronic_propagatable") or [])


def chronic_code_from_discharge(dx_code: str, sex: str) -> str | None:
    """Chronic condition (ICD-10 base code) that a discharge diagnosis adds, or None.

    Only conditions listed in ``simulator/reference_data/chronic_propagation.yaml`` —
    the chronic conditions the simulator models — propagate (Issue #2284).
    The former chapter-wide prefixes ("I", "E", "M") turned acute episodes
    such as acute MI, PE, stroke and DVT into lifelong chronic conditions.
    Sex-locked codes (BPH, pelvic, pregnancy, sex-specific cancers) never
    propagate for the other sex (Issue #947).
    """
    from clinosim.modules.diagnosis.sex_gating import is_sex_locked_for

    if not dx_code or is_sex_locked_for(dx_code, (sex or "").upper()[:1]):
        return None
    base = dx_code.split(".")[0]
    return base if base in _load_chronic_propagatable() else None


def is_finite_course(item: dict) -> bool:
    """Whether a discharge-prescription item is a finite course (Issue #2757).
    An item that states ``course: acute`` with a duration is a bounded course
    of any length (Issue #4762: the 35-day arthroplasty prophylaxis, the 90-day
    treatment phase of a pulmonary embolism); an item that says nothing is
    finite when it lasts 1 to ``ACUTE_COURSE_MAX_DAYS`` days. ``duration_days``
    0 or absent means indefinite (chronic secondary prevention), which is
    carried forward."""
    from clinosim.types.encounter import ACUTE_COURSE, ACUTE_COURSE_MAX_DAYS

    count("medication.course.finite_checked")
    try:
        days = int(item.get("duration_days"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    finite = days > 0 and (item.get("course") == ACUTE_COURSE or days <= ACUTE_COURSE_MAX_DAYS)
    count("medication.course.finite", when=finite)
    return finite


def _bounded_course_end(item: dict, discharge_date: Any) -> str:
    """The ISO date a bounded discharge course ends (Issue #4762): the item's own ``course_end`` (a
    course continued from an earlier stay), else the discharge date plus its ``duration_days``; ""
    for an item that is not a ``course: acute`` course or has no discharge date."""
    from datetime import timedelta

    from clinosim.types.encounter import ACUTE_COURSE

    if item.get("course") != ACUTE_COURSE:
        return ""
    if item.get("course_end"):
        return str(item["course_end"])
    if discharge_date is None:
        return ""
    return (discharge_date + timedelta(days=int(item.get("course_days") or item["duration_days"]))).isoformat()


def _persist_implied_chronic(person: Any, record: CIFPatientRecord, disease_id: str) -> None:
    """Add the chronic conditions ``disease_id`` implies to the person record.

    Uses the same rule and the same per-patient draw as the encounter profile,
    and the same backdated onset, so the person's later encounters list what
    this stay listed. Draws nothing from the simulation RNG.
    """
    from clinosim.modules.patient.activator import derive_implied_chronic_onset
    from clinosim.simulator.implied_chronic import implied_chronic_codes_to_add

    if not record.encounters:
        return
    admitted = record.encounters[0].admission_datetime.date()
    have = {c.split(".")[0] for c in person.chronic_conditions}
    for code in implied_chronic_codes_to_add(
        disease_id,
        patient_id=person.person_id,
        sex=str(getattr(person, "sex", "") or ""),
        age=int(getattr(person, "age", 0) or 0),
        have_bases=have,
    ):
        person.chronic_conditions.append(code)
        person.chronic_onset.setdefault(
            code, derive_implied_chronic_onset(person.person_id, code, admitted, person.date_of_birth)
        )


def _seed_person_stages(person: Any, record: CIFPatientRecord) -> None:
    """Issue #4669: a chronic code the stay added to the person (the discharge
    diagnosis, an implied comorbidity) gets the first stage of its ladder in the
    year of the stay, so the person's later records of the year state a stage
    before the next year boundary advances the person. Draws no stream (see
    ``longitudinal.seed_missing_stages``)."""
    if not record.encounters or not person.longitudinal_history:
        return
    from clinosim.modules.longitudinal import seed_missing_stages

    seed_missing_stages(
        person.longitudinal_history,
        person_id=person.person_id,
        sex=str(getattr(person, "sex", "") or ""),
        date_of_birth=person.date_of_birth,
        age=int(getattr(person, "age", 0) or 0),
        codes=list(person.chronic_conditions),
        year=record.encounters[0].admission_datetime.year,
        country=record.patient.address.country,
    )


def _note_held_medications(person: Any, record: CIFPatientRecord, disease_id: str) -> None:
    """Issue #4243: keep on the person the home medications the stay's protocol
    held at discharge, after ``person.current_medications`` took the discharge
    prescription. An open hold whose drug, or another drug of the class it
    covers (``held_drug_keys``, Issue #4288), is a current medication again
    ends on the discharge date (outcome ``prescribed``); one that waits for the kidneys while the
    patient now takes a drug that must not be combined with it ends with the outcome ``replaced``
    (Issue #4764); a home medication the
    protocol held off this prescription (``disease.discharge_holds.held_home_medications``) is
    recorded as held, unless an open hold already names the drug. A disease id
    without a protocol file holds nothing. A home medication the discharge
    withheld for renal function is recorded the same way with the reason
    ``RENAL_HOLD_REASON`` and the logged reason text (Issue #4331,
    ``_renal_withheld_home_medications``), one it left off because an
    intracranial bleed of the stay held it with ``BLEED_HOLD_REASON`` (Issue
    #4337, ``_bleed_withheld_home_medications``), and one the discharge held
    because the final creatinine still met the acute kidney injury definition
    with the reason ``AKI_HOLD_REASON`` (Issue #4350,
    ``_aki_held_home_medications``), or because the final lactate was high
    with ``LACTATE_HOLD_REASON`` (Issue #4434, ``_lactate_held_home_medications``).
    A hold of this stay whose restart rule
    reads the renal recovery carries the patient's usual creatinine, or the
    stay's lowest creatinine without a physiological profile
    (``_note_baseline_creatinine``, Issue #4433). Draws nothing."""
    from clinosim.codes.drugs import drug_key
    from clinosim.modules.disease.discharge_holds import held_drug_keys, held_home_medications

    enc = record.encounters[0] if record.encounters else None
    rx = record.discharge_prescription
    if record.deceased or rx is None or enc is None or enc.discharge_datetime is None:
        return
    hold_date = enc.discharge_datetime.date()
    current = {drug_key(m.drug_name) for m in person.current_medications if m.drug_name}
    for hold in person.held_medications:
        if hold.hold_end_date is None and held_drug_keys(hold) & current:
            hold.hold_end_date = hold_date
            hold.outcome = "prescribed"
            count("held_medication.ended.prescribed")
    # Issue #4764: a discharge that starts the other drug of an exclusive pair ends a hold that waits for the
    # kidneys; the discharge prescription started it only once they had recovered (``waiting_hold``).
    for hold in person.held_medications:
        if hold.hold_end_date is not None or not is_held_for_the_kidneys(hold):
            continue
        if (other := replacing_verdict(hold.medication.drug_name, person.current_medications)) is not None:
            end_as_replaced(hold, other, record.patient, enc.encounter_id, enc.discharge_datetime)
    open_keys = {drug_key(h.medication.drug_name) for h in person.held_medications if h.hold_end_date is None}
    prescribed = [str(it.get("drug_name") or "") for it in rx.items if isinstance(it, dict)]
    from clinosim.modules.disease import known_disease_ids

    protocol = load_disease_protocol(disease_id) if disease_id in known_disease_ids() else None
    for med in held_home_medications(protocol, record.home_medications_at_admission or [], prescribed):
        if drug_key(med.drug_name) in open_keys:
            continue
        person.held_medications.append(
            HeldMedication(
                medication=med,
                hold_date=hold_date,
                encounter_id=enc.encounter_id,
                reason=disease_id,
                admission_date=enc.admission_datetime.date() if enc.admission_datetime else None,
            )
        )
        open_keys.add(drug_key(med.drug_name))
        count("held_medication.recorded")
    for reason, counter, withheld in (
        (RENAL_HOLD_REASON, "held_medication.recorded.renal", _renal_withheld_home_medications(record, prescribed)),
        (BLEED_HOLD_REASON, "held_medication.recorded.bleed", _bleed_withheld_home_medications(record, prescribed)),
        (AKI_HOLD_REASON, "held_medication.recorded.aki", _aki_held_home_medications(record, prescribed)),
        (LACTATE_HOLD_REASON, "held_medication.recorded.lactate", _lactate_held_home_medications(record, prescribed)),
    ):
        for med, entry in withheld:
            if drug_key(med.drug_name) in open_keys:
                continue
            person.held_medications.append(
                HeldMedication(
                    medication=med,
                    hold_date=hold_date,
                    encounter_id=enc.encounter_id,
                    reason=reason,
                    admission_date=enc.admission_datetime.date() if enc.admission_datetime else None,
                    reason_text=str(entry.active_conflict or ""),
                    reason_text_ja=str(entry.active_conflict_ja or ""),
                )
            )
            open_keys.add(drug_key(med.drug_name))
            count(counter)
    _note_baseline_creatinine(person.held_medications, enc.encounter_id, record.lab_results, record.patient)


def _note_baseline_creatinine(holds: list[HeldMedication], encounter_id: str, results: list[Any], patient: Any) -> None:
    """Issue #4350: give each hold the stay ``encounter_id`` recorded whose
    restart rule reads the renal recovery (``RESUME_WHEN_RENAL_RECOVERED``)
    the baseline creatinine the AKI definition is read against at a later
    visit. Issue #4433: the baseline is the patient's usual creatinine
    (``physiology.engine.baseline_creatinine``, the value the outpatient
    chemistries of the patient are drawn around); KDIGO 2012 notes that the
    lowest creatinine of a hospitalization "is usually equal to or greater
    than the baseline", so the stay's lowest creatinine
    (``renal.aki_response.stay_baseline_creatinine``) is only the fallback for
    a patient without a physiological profile. The hold records which one it
    carries (``baseline_creatinine_source``). Draws nothing."""
    from clinosim.modules.disease.discharge_holds import resume_rule
    from clinosim.modules.physiology.engine import baseline_creatinine
    from clinosim.modules.renal.aki_response import stay_baseline_creatinine

    due = []
    for hold in holds:
        if hold.encounter_id != encounter_id or hold.hold_end_date is not None or hold.baseline_creatinine is not None:
            continue
        rule = resume_rule(hold)
        if rule is not None and rule.when == RESUME_WHEN_RENAL_RECOVERED:
            due.append(hold)
    if not due:
        return
    value, source = baseline_creatinine(patient), BASELINE_CREATININE_USUAL
    if value is None:
        value, source = stay_baseline_creatinine(results or []), BASELINE_CREATININE_STAY_MINIMUM
    for hold in due:
        hold.baseline_creatinine = value
        hold.baseline_creatinine_source = source if value is not None else ""
        count(f"held_medication.baseline_creatinine.{source if value is not None else 'none'}")


def _logged_home_medication_holds(
    record: CIFPatientRecord, prescribed: list[str], held: Callable[[Any], bool]
) -> list[tuple[Any, Any]]:
    """The home medications at admission that a discharge hold of this stay
    left off the prescription, each with the hold entry the discharge logged on
    the patient's safety-skip log (``event_type`` ``hold``, this stay, ``held``
    true of the entry), and not on the prescription. Each drug once, in
    home-list order. A drug the patient did not take at home is not renewed by
    any visit and is not returned."""
    from clinosim.codes.drugs import drug_key

    enc_id = record.encounters[0].encounter_id
    logged: dict[str, Any] = {}
    for entry in getattr(record.patient, "safety_skip_log", None) or []:
        if entry.event_type != "hold" or entry.encounter_id != enc_id:
            continue
        if held(entry):
            logged.setdefault(drug_key(entry.candidate_drug), entry)
    on_rx = {drug_key(name) for name in prescribed}
    out: list[tuple[Any, Any]] = []
    for med in record.home_medications_at_admission or []:
        key = drug_key(str(getattr(med, "drug_name", "") or ""))
        if key in logged and key not in on_rx:
            out.append((med, logged.pop(key)))
    return out


def _bleed_withheld_home_medications(record: CIFPatientRecord, prescribed: list[str]) -> list[tuple[Any, Any]]:
    """Issue #4337: the home medications at admission that the stay's discharge
    prescription left off because a bleed of the stay held them
    (``_logged_home_medication_holds`` of the rule id
    ``DISCHARGE_BLEED_WITHHOLD_RULE``; ``discharge_rx._hold_bleed_antithrombotics``
    logs a home medication under it only when the hold is kept at discharge, an
    intracranial bleed). The anticoagulants and antiplatelets of the stay that
    were not taken at home are not returned."""
    from clinosim.modules._shared import DISCHARGE_BLEED_WITHHOLD_RULE

    return _logged_home_medication_holds(
        record, prescribed, lambda entry: entry.verdict.rule_id == DISCHARGE_BLEED_WITHHOLD_RULE
    )


def _renal_withheld_home_medications(record: CIFPatientRecord, prescribed: list[str]) -> list[tuple[Any, Any]]:
    """Issue #4331: the home medications at admission that the stay's
    discharge prescription withheld for renal function, each with the hold
    the discharge logged on the patient's safety-skip log (``event_type``
    ``hold``, this stay): the insert's clearance limit (rule id
    ``DISCHARGE_RENAL_WITHHOLD_RULE``, ``discharge_rx._dose_for_renal``) or the
    renal hold list below the renal function threshold (the reason
    ``order_intent.renal_impairment`` that ``discharge_rx`` logs), and not on
    the prescription. Each drug once, in home-list order. A drug the patient
    did not take at home is not renewed by any visit and is not returned."""
    from clinosim.locale.i18n import t
    from clinosim.modules._shared import DISCHARGE_RENAL_WITHHOLD_RULE

    renal_impairment = t("order_intent.renal_impairment", "en")
    return _logged_home_medication_holds(
        record,
        prescribed,
        lambda entry: (
            entry.verdict.rule_id == DISCHARGE_RENAL_WITHHOLD_RULE or entry.active_conflict == renal_impairment
        ),
    )


def _aki_held_home_medications(record: CIFPatientRecord, prescribed: list[str]) -> list[tuple[Any, Any]]:
    """Issue #4350: the home medications at admission that the stay's
    discharge prescription held because the final creatinine still met the
    acute kidney injury definition (``discharge_rx._aki_hold``, logged under
    ``DISCHARGE_AKI_HOLD_RULE``; Issue #4434), and not on the prescription; each with its logged hold, as
    :func:`_renal_withheld_home_medications` returns them."""
    from clinosim.modules._shared import DISCHARGE_AKI_HOLD_RULE

    return _logged_home_medication_holds(
        record, prescribed, lambda entry: entry.verdict.rule_id == DISCHARGE_AKI_HOLD_RULE
    )


def _lactate_held_home_medications(record: CIFPatientRecord, prescribed: list[str]) -> list[tuple[Any, Any]]:
    """Issue #4434: the home medications at admission that the stay's discharge
    prescription held because the final lactate was at or above the hold
    threshold (``discharge_rx._aki_hold``, logged under
    ``DISCHARGE_LACTATE_HOLD_RULE``; metformin), and not on the prescription;
    each with its logged hold, as :func:`_aki_held_home_medications` returns
    them."""
    from clinosim.modules._shared import DISCHARGE_LACTATE_HOLD_RULE

    return _logged_home_medication_holds(
        record, prescribed, lambda entry: entry.verdict.rule_id == DISCHARGE_LACTATE_HOLD_RULE
    )


def _deactivate_to_layer1(
    person: Any,
    record: CIFPatientRecord,
    disease_id: str,
    *,
    patient_cache: dict[tuple[str, int | None], PatientProfile],
) -> None:
    """Feed hospital results back to Layer 1 PersonRecord after discharge.

    Updates chronic conditions, medications, and hospitalization history so
    future encounters can reference the patient's medical history.

    A' Phase 1 (Issue #440): also syncs the Layer 2 ``PatientProfile`` held in
    ``patient_cache[(person.person_id, as_of_year)]``. Without this sync a drug newly
    started during the hospitalization never reaches the cached profile, so
    the next encounter's ``_generate_home_medication_orders`` silently omits
    it. ``patient_cache`` is keyword-only + required so a caller cannot drop
    the sync by omitting the argument.
    """
    person.has_visited_hospital = True
    person.visit_count += 1
    had_conditions = set(person.chronic_conditions)

    if record.encounters:
        enc = record.encounters[0]
        person.last_encounter_id = enc.encounter_id
        person.last_disease_id = disease_id
        if enc.discharge_datetime:
            person.last_discharge_date = enc.discharge_datetime.date()

    dx_code = record.clinical_diagnosis.discharge_diagnosis_code
    if dx_code:
        chronic = chronic_code_from_discharge(dx_code, str(getattr(person, "sex", "") or ""))
        if chronic:
            existing_bases = {c.split(".")[0] for c in person.chronic_conditions}
            if chronic not in existing_bases:
                person.chronic_conditions.append(chronic)

    # Issue #3263: the chronic conditions the stay added to the encounter's
    # problem list (``inpatient._attach_implied_chronic_conditions``) belong
    # to the person too, so later encounters keep them.
    _persist_implied_chronic(person, record, disease_id)
    _seed_person_stages(person, record)

    # Issue #452 PR 1: `PersonRecord.current_medications` is now
    # `list[HomeMedication]` — carry route / dose / frequency through from
    # `discharge_prescription.items` instead of dropping them.
    #
    # Issue #914 Bucket B: acute short-course therapy (antibiotics
    # `discharge_oral` 7-day course, steroid tapers 5-7 days, PPI H. pylori
    # eradication 14 days) must NOT carry forward as a persistent chronic
    # home medication. Pre-fix, every discharge item — including these
    # finite courses — replaced `person.current_medications`, so the next
    # outpatient visit's prescription-renewal loop (`outpatient.py:325`)
    # re-emitted the antibiotic as if it were a chronic drug. That is how
    # 12 hypertension follow-ups at JP p=1000 s500 acquired 3+ antibiotics
    # despite the encounter being for I10 essential hypertension —
    # discharge Rx from a prior admission was being renewed indefinitely.
    #
    # Cutoff: ``0 < duration_days <= 14`` filters out acute courses (UTI
    # oral abx 7, steroid taper 5-7, PPI eradication 14, etc.) while
    # preserving chronic transcription (``discharge_rx.py`` hardcodes
    # ``duration_days=28`` for chronic renewal and ``duration_days=28``
    # for ``continue_at_discharge`` category defaults) and any longer
    # supply schedule.
    #
    # ``duration_days == 0`` is the disease-YAML convention for "long-term
    # / unspecified" (see e.g. older ``atrial_fibrillation_rvr.yaml``
    # entries that set Apixaban / Metoprolol_succinate to ``duration_days: 0``
    # to mark them as indefinite AFib therapy; the protocols now give such a
    # maintenance drug the 28-day renewal supply, Issue #3265). Treating 0 as an acute short course
    # would drop lifelong secondary-prevention drugs from the persistent
    # home-medication list — the exact regression this filter was meant
    # to avoid, in reverse.
    if record.discharge_prescription and record.discharge_prescription.items:
        new_meds: list[HomeMedication] = []
        for item in record.discharge_prescription.items:
            if not isinstance(item, dict):
                continue
            drug_name = item.get("drug_name") or item.get("drug") or item.get("name") or ""
            if not drug_name:
                continue
            # Issue #914 Bucket B: drop finite courses from the persistent
            # home-medication carry-forward. The discharge Rx itself still
            # emits (the patient did receive the 7-day antibiotic), only
            # the chronic-med list is guarded.
            course_end = ""
            if is_finite_course(item):
                # Issue #4762: a bounded course (``course: acute``) is a home medication until its end,
                # so a visit, a stay or an ED arrival inside it sees the drug; a short untagged course
                # is not carried.
                course_end = _bounded_course_end(item, person.last_discharge_date)
                if not course_end:
                    continue
            dq = item.get("dose_quantity")
            try:
                dose_qty = float(dq) if dq is not None and dq != "" else None
            except (TypeError, ValueError):
                dose_qty = None
            new_meds.append(
                HomeMedication(
                    drug_name=str(drug_name),
                    drug_name_ja=str(item.get("drug_name_ja") or ""),
                    route=str(item.get("route") or ""),
                    dose=str(item.get("dose") or ""),
                    dose_quantity=dose_qty,
                    dose_unit=str(item.get("dose_unit") or ""),
                    frequency=str(item.get("frequency") or ""),
                    course_end=course_end,
                    regimen_start=str(item.get("regimen_start") or ""),
                )
            )
        person.current_medications = new_meds
        # Issue #4785: the discharge supply, read by the visits that renew it.
        if person.last_discharge_date is not None:
            note_supply(
                getattr(person, "visit_ledger", None),
                record.discharge_prescription.items,
                person.last_discharge_date,
                replace=True,
            )
        _note_held_medications(person, record, disease_id)

    admission_date = record.encounters[0].admission_datetime.date() if record.encounters else None
    discharge_date = person.last_discharge_date
    if admission_date and discharge_date:
        los = (discharge_date - admission_date).days
    else:
        los = len(record.physiological_states) - 1

    # Issue #4544: the acute offsets the patient leaves with, for the next
    # encounter (physiology.discharge_carry); the offsets carried into this
    # stay at its admission are recomputed from the same discharge states.
    ledger = getattr(person, "visit_ledger", None)
    stay_discharge_state = None
    if ledger is not None and record.physiological_states and not record.deceased and admission_date and discharge_date:
        carried_in = carried_offsets(ledger.discharge_states, admission_date)
        stay_discharge_state = discharge_state(record.physiological_states[-1], carried_in, discharge_date)
        if stay_discharge_state is not None:
            ledger.discharge_states.append(stay_discharge_state)

    summary = HospitalizationSummary(
        encounter_id=person.last_encounter_id or "",
        disease_id=disease_id,
        admission_date=admission_date or discharge_date or record.encounters[0].admission_datetime.date(),
        discharge_date=discharge_date or admission_date or record.encounters[0].admission_datetime.date(),
        los_days=max(1, los),
        outcome="deceased" if record.deceased else "discharged",
        discharge_diagnoses=[dx_code] if dx_code else [disease_id],
        # HospitalizationSummary.discharge_medications remains typed list[str]
        # (historical log). Project HomeMedication → drug_name.
        discharge_medications=[m.drug_name for m in person.current_medications],
        discharge_state=stay_discharge_state,
        was_readmission=record.is_readmission,
        icu_transferred=bool(record.icu_transferred),
    )
    person.hospitalization_history.append(summary)
    if ledger is not None:
        ledger.hospitalizations.append(summary)

    # Issue #1581 extension — immediate (at-discharge) stroke-sequela
    # promotion. If the just-concluded encounter was for an ischemic
    # (cerebral_infarction) or hemorrhagic (hemorrhagic_stroke)
    # stroke AND the patient survived, append the corresponding
    # I69.3 / I69.1 chronic condition and sample an initial mRS
    # stage. Mirrors the aging-pass promotion
    # (``aging._stroke_sequela_promotion``) but fires immediately
    # so subsequent encounters within the same simulated year see
    # the chronic condition rather than waiting for the next
    # year's aging pass to catch up (which was a 1-year
    # classification delay — the analog of the newborn secondary
    # pass issue fixed by META #1596). The initial mRS is sampled
    # via SHA-based deterministic draw keyed by the encounter id
    # (no random stream is drawn).
    _promote_stroke_sequela_at_discharge(person, disease_id, record, summary)

    # A' Phase 1 (Issue #440) sync: keep the cached Layer 2 profile's
    # `current_medications` in step with the Layer 1 update. Missing key
    # here means an unexpected caller path — fail loud rather than silently
    # no-op.
    # Issue #1581 — the patient_cache is now keyed by
    # ``(person_id, as_of_year)`` tuples so the engine can serve
    # year-aware stage lookups. For the medication sync we only need
    # ONE cached profile for this person (medications are not year-
    # keyed), so we patch every cached variant that matches this
    # person_id. The invariant becomes "at least one variant exists"
    # rather than "exact person_id key exists".
    # patient_cache is now exclusively tuple-keyed per the signature
    # (dict[tuple[str, int | None], PatientProfile]); the str-key
    # fallback path is unreachable since PR #1630 narrowed the type.
    matching_keys = [k for k in patient_cache if k[0] == person.person_id]
    assert matching_keys, (
        f"patient_cache missing person_id={person.person_id!r}. "
        f"Every call site must precede _deactivate_to_layer1 with "
        f"_activate_cached(person)."
    )
    for key in matching_keys:
        patient_cache[key].current_medications = list(person.current_medications)
        patient_cache[key].held_medications = list(person.held_medications)
    added = [code for code in person.chronic_conditions if code not in had_conditions]
    if added and not record.deceased and admission_date and discharge_date:
        _list_added_conditions(
            person, added, admitted=admission_date, discharged=discharge_date, patient_cache=patient_cache
        )


def _list_added_conditions(
    person: Any,
    added: list[str],
    *,
    admitted: date,
    discharged: date,
    patient_cache: dict[tuple[str, int | None], PatientProfile],
) -> None:
    """Issue #4764: put the chronic conditions a stay added to the person on the
    problem list of the profile the later records of the same year read.

    The records already made hold the profile object itself, so a cached
    profile that lacks a code is replaced by a copy that lists it, and no
    record from before the discharge changes. A stroke sequela begins at the
    discharge, any other added condition at the admission that diagnosed it;
    the person keeps that onset, so the next year's profile states it too.
    Draws nothing.
    """
    from clinosim.modules.longitudinal.ckd_stage_reserve import profile_for_ckd_stage
    from clinosim.modules.patient.activator import chronic_stage_at_year

    for code in added:
        person.chronic_first_year.setdefault(code, discharged.year)
        person.chronic_onset.setdefault(code, discharged if code in _sequela_codes() else admitted)
    for key in [k for k in patient_cache if k[0] == person.person_id]:
        profile = patient_cache[key]
        listed = {condition.code for condition in profile.chronic_conditions}
        missing = [code for code in added if code not in listed]
        if not missing:
            continue
        conditions = list(profile.chronic_conditions)
        for code in missing:
            stage = chronic_stage_at_year(profile, code.split(".")[0], discharged.year)
            conditions.append(ChronicCondition(code=code, onset_date=person.chronic_onset[code], stage=stage))
            count("stay.condition.listed_after_discharge")
        # Issue #5347: a kidney disease stated from here on has the kidney function of its stage.
        patient_cache[key] = dataclasses.replace(
            profile,
            chronic_conditions=conditions,
            physiological_profile=profile_for_ckd_stage(profile, conditions),
        )


def _sequela_codes() -> frozenset[str]:
    """The sequela codes the disease protocols state (``sequela_code``)."""
    return frozenset(p.sequela_code for p in load_all_disease_protocols().values() if p.sequela_code)


def _sample_secondary_disease(
    patient: PatientProfile,
    primary_disease_id: str,
    protocols: dict[str, DiseaseProtocol],
    rng: np.random.Generator,
) -> DiseaseProtocol | None:
    """Select a secondary disease for a mixed-condition stay.

    Bacterial pneumonia, the common secondary diagnosis of a hospitalised
    patient, is chosen when available; otherwise a uniformly random
    non-surgical disease other than the primary. The patient's chronic
    conditions are not consulted.
    """
    matching = []
    for did, proto in protocols.items():
        if did == primary_disease_id or proto.requires_surgery:
            continue
        matching.append(proto)

    if not matching:
        return None

    # Prefer diseases related to patient's comorbidities.
    # Pneumonia is common secondary for any hospitalized patient.
    preferred = [p for p in matching if p.disease_id == "bacterial_pneumonia"]
    if preferred:
        return preferred[0]

    return rng.choice(matching)
