"""Emergency department visit simulation."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime, timedelta

import numpy as np

from clinosim import determinism
from clinosim.codes.hl7_encounter import ActPriority, DischargeDisposition
from clinosim.codes.valuesets import code_by_chronic_prefix
from clinosim.countries import country_slot, lang_for
from clinosim.fired_counters import count
from clinosim.locale.free_text import localize_drug_name, localize_free_text
from clinosim.locale.i18n import t
from clinosim.locale.loader import order_test_display, treatment_intent_display
from clinosim.modules._shared import normalize_probabilities
from clinosim.modules.disease.severity import sample_severity_category
from clinosim.modules.drug_safety.vital_holds import apply_vital_holds
from clinosim.modules.encounter.engine import create_inpatient_encounter
from clinosim.modules.encounter.protocol import (
    DOSE_IN_NAME,
    has_imaging_red_flag,
    is_study_in_country,
    is_study_in_site,
    prescription_dose,
)
from clinosim.modules.encounter.timing import EncounterWindow, place_in_window
from clinosim.modules.imaging.engine import load_impression_templates
from clinosim.modules.observation.avpu import avpu_from_state
from clinosim.modules.observation.engine import get_lab_unit
from clinosim.modules.observation.order_routing import lab_order_targets
from clinosim.modules.observation.true_labs import patient_true_labs, relate_egfr_to_creatinine
from clinosim.modules.order.label_dose import within_label
from clinosim.modules.order.pediatric_dose import pediatric_order_name
from clinosim.modules.order.treatment_classifier import classify_encounter_treatment
from clinosim.modules.patient.medication_timeline import medications_at_encounter
from clinosim.modules.physiology._vital_signs_thresholds import PAIN_SCORE_SCALE
from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg
from clinosim.modules.staff.engine import (
    FALLBACK_PHYSICIAN_ID,
    StaffRoster,
    assign_staff,
)
from clinosim.modules.triage._triage_thresholds import ED_VITALS_OFFSET_MINUTES, MAX_ED_PAIN, MIN_ED_PAIN
from clinosim.modules.triage.arrival_vitals import ed_arrival_vitals
from clinosim.simulator._ed_thresholds import (
    ED_TREATMENT_RESPONSE_FACTOR,
)
from clinosim.simulator._parameters import load_ed_workflow
from clinosim.simulator.encounter_setup import attach_orders, encounter_diagnosis, finalize_encounter
from clinosim.simulator.injury_coding import external_cause_code
from clinosim.types.clinical import ConditionEvent, PhysiologicalState
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import (
    ED_DEPARTMENT_ID,
    ED_WARD_ID,
    Encounter,
    EncounterStatus,
    EncounterType,
    Order,
    OrderResult,
    OrderStatus,
    OrderType,
    PrescriptionRecord,
    VitalSignRecord,
)
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

_ED_SYMPTOM_AXES = (
    "pain_level",
    "oxygenation_impairment",
    "sympathetic_activation",
    "consciousness_impairment",
    "respiratory_depression",  # naloxone reversal (Issue #2154)
)


# Treatment ``route`` values that describe no drug administration route.
_NON_ADMINISTRATION_ROUTES = frozenset({"NON-PHARMACOLOGIC", "N/A", "OTHER", "PROCEDURE", "EXTRACORPOREAL"})


def _ed_order_route(tx: dict) -> str:
    """Administration route of an ED treatment entry, as declared in the
    encounter YAML; ``""`` when the entry declares none (Issue #2352)."""
    route = str(tx.get("route") or "").strip()
    return "" if route.upper() in _NON_ADMINISTRATION_ROUTES else route


def ed_treatment_response(state: PhysiologicalState) -> PhysiologicalState:
    """State after one round of ED treatment (Issue #2090): symptom axes and a
    volume deficit fall by ``ED_TREATMENT_RESPONSE_FACTOR``; perfusion recovers
    by the same fraction of its deficit. Returns a copy."""
    from copy import deepcopy

    after = deepcopy(state)
    for axis in _ED_SYMPTOM_AXES:
        setattr(after, axis, getattr(after, axis) * ED_TREATMENT_RESPONSE_FACTOR)
    if after.volume_status < 0:
        after.volume_status *= ED_TREATMENT_RESPONSE_FACTOR
    after.perfusion_status = 1.0 - (1.0 - after.perfusion_status) * ED_TREATMENT_RESPONSE_FACTOR
    after.perfusion_acute_offset *= ED_TREATMENT_RESPONSE_FACTOR
    return after


def is_ed_release_safe(*, spo2: float, sbp: int, avpu: str, pain: int, copd: bool) -> bool:
    """Treat-and-release criteria on the reassessment vitals (Issue #2090)."""
    ed_values = load_ed_workflow()
    min_spo2 = ed_values.release.spo2_min_copd if copd else ed_values.release.min_spo2
    return (
        spo2 >= min_spo2
        and sbp >= ed_values.release.min_sbp
        and avpu in ("A", "")
        and pain <= ed_values.release.max_pain
    )


_ED_DISPOSITIONS = {
    "discharge_home": DischargeDisposition.HOME,
    "transfer_psychiatric": DischargeDisposition.PSY,
    "transfer_pediatric": DischargeDisposition.OTHER_HCF,
}


def ed_disposition(protocol: dict | None, severity: str) -> DischargeDisposition:
    """Discharge disposition of an ED visit (Issue #2124): the YAML's
    ``disposition_by_severity`` entry for the sampled severity, else its
    ``disposition``; home when neither maps to a known code."""
    spec = protocol or {}
    key = (spec.get("disposition_by_severity") or {}).get(severity) or spec.get("disposition") or ""
    return _ED_DISPOSITIONS.get(key, DischargeDisposition.HOME)


def ed_diagnosis_variant(spec: dict, encounter_id: str) -> dict | None:
    """The weighted ``diagnosis_variants`` entry of an ED visit (Issue #3279:
    the site and side of a minor burn; Issue #3680: the site of a laceration),
    ``None`` for a protocol without variants. Drawn from a SHA of the encounter
    id, so it takes nothing from the visit's RNG stream and the same visit
    picks the same variant in every country."""
    variants = spec.get("diagnosis_variants") or []
    if not variants:
        return None
    index = determinism.sha_weighted_choice(
        f"{encounter_id}|ed_diagnosis_variant",
        tuple(str(i) for i in range(len(variants))),
        tuple(float(v["weight"]) for v in variants),
    )
    return dict(variants[int(index)])


def ed_diagnosis_code(spec: dict, patient: PatientProfile, *, country: str, encounter_id: str) -> str:
    """ICD-10 code of an ED visit: the first ``by_chronic_prefix`` entry whose
    prefix the patient carries (e.g. recurrent vs single-episode depression,
    Issue #2124), else the code in ``country`` of the protocol's drawn
    ``diagnosis_variants`` entry (:func:`ed_diagnosis_variant`), else
    ``icd_code``. Same key and helper as the disease protocols'
    ``icd_codes.by_chronic_prefix`` (Issue #2290)."""
    refined = code_by_chronic_prefix(spec.get("by_chronic_prefix"), patient)
    if refined:
        return refined
    variant = ed_diagnosis_variant(spec, encounter_id)
    if variant is not None:
        return str(variant["codes"][country_slot(country)])
    return str(spec.get("icd_code") or "R69")  # R69 = Illness, unspecified


def ed_lab_result_time(visit_time: datetime, ordered_datetime: datetime, result_offset_minutes: int) -> datetime:
    """When an ED lab is resulted: the drawn offset, never before order + turnaround.

    Issue #2635: both offsets are drawn from ``visit_time`` independently, so
    the result is held to at least ``lab.minimum_turnaround_minutes`` of ``ed_workflow.yaml`` after the order.
    """
    drawn = visit_time + timedelta(minutes=result_offset_minutes)
    return max(drawn, ordered_datetime + timedelta(minutes=load_ed_workflow().lab.minimum_turnaround_minutes))


def _serial_repeat(
    first: Order,
    lab_spec: dict,
    canon: str,
    true_val: float,
    patient: PatientProfile,
    country: str,
    encounter: Encounter,
    lab_tech_id: str,
    rng: np.random.Generator,
    *,
    flag: str | None,
) -> Order | None:
    """The second draw of a serial ED lab (Issue #2854), or None.

    A lab is repeated ``interval_hours`` (default ``lab.serial_interval_hours``)
    after the first order when its protocol spec sets ``serial: true``, or when an
    analyte in ``lab.repeat_on_raised`` comes back flagged high. The repeat
    draws from the visit ``rng`` and the visit is
    kept open until the repeat is resulted and reviewed.
    """
    ed_values = load_ed_workflow()
    raised = canon in ed_values.lab.repeat_on_raised and str(flag or "").upper() in ("H", "HH")
    if not (lab_spec.get("serial") or raised):
        return None
    from clinosim.modules.observation.engine import anticoagulation_indication, determine_flag, generate_lab_result

    repeat_id = f"{first.order_id}-R"
    interval = timedelta(hours=float(lab_spec.get("interval_hours") or ed_values.lab.serial_interval_hours))
    ordered = first.ordered_datetime + interval
    observed = generate_lab_result(canon, true_val, rng)
    resulted = ed_lab_result_time(
        ordered,
        ordered,
        int(rng.normal(ed_values.lab.result_offset_minutes.mean, ed_values.lab.result_offset_minutes.sd)),
    )
    repeat = replace(
        first,
        order_id=repeat_id,
        ordered_datetime=ordered,
        result=OrderResult(
            result_datetime=resulted,
            performed_by=lab_tech_id,
            lab_name=canon,
            value=observed,
            unit=get_lab_unit(canon),
            flag=determine_flag(
                canon,
                observed,
                sex=patient.sex,
                country=country,
                medications=patient.current_medications,
                age=patient.age,
                indication=anticoagulation_indication(chronic_conditions=patient.chronic_conditions),
            ),
        ),
    )
    review_by = resulted + timedelta(minutes=ed_values.reassessment.minutes_before_departure)
    if encounter.discharge_datetime is not None and encounter.discharge_datetime < review_by:
        encounter.discharge_datetime = review_by
    return repeat


def _age_months(patient: PatientProfile, when: datetime) -> int:
    """Completed months of age at ``when`` (from the date of birth, else ``age``)."""
    dob = getattr(patient, "date_of_birth", None)
    if dob is None:
        return int(patient.age or 0) * 12
    months = (when.year - dob.year) * 12 + (when.month - dob.month)
    return months - (1 if when.day < dob.day else 0)


def ed_pediatric_dose_name(
    name: str, patient: PatientProfile, encounter: Encounter, when: datetime, country: str
) -> str | None:
    """``name`` re-dosed for a child (Issue #2857), or None below the drug's
    minimum age. The dose is per kg of the weight charted at ``encounter``
    (its body-weight Observation), not the registration-time profile weight
    (Issue #2990)."""
    from clinosim.modules.order.pediatric_dose import child_dosing

    # The same age and charted weight a minor's inpatient doses use (Issue
    # #3004), with the postnatal age for the neonatal bands (Issue #3063).
    child = child_dosing(patient, encounter.encounter_id, when, country)
    count("order.child_dosing.ed", when=child is not None)
    if child is None:
        weight = encounter_weight_kg(patient, encounter.encounter_id, encounter.admission_datetime, country)
        return pediatric_order_name(name, _age_months(patient, when), weight, country)
    return pediatric_order_name(name, child.age_months, child.weight_kg, country, age_days=child.age_days)


def presenting_temperature(band: list[float] | tuple[float, float], rng: np.random.Generator) -> float:
    """Triage temperature (°C) within ``band`` [low, high], uniform on the visit
    ``rng`` (Issue #3063: a febrile neonate's defining fever)."""
    low, high = float(band[0]), float(band[1])
    return float(rng.uniform(low, high))


def ed_lab_true_value(lab_spec: dict, severity: str, derived: float) -> float:
    """True value of one ED workup analyte: the spec's ``value_by_severity``
    entry for the sampled severity (screening scores such as C-SSRS / PHQ-9
    that the physiology does not model, Issue #2129), else ``derived``."""
    by_severity = lab_spec.get("value_by_severity") or {}
    if severity in by_severity:
        return float(by_severity[severity])
    return derived


def _is_ed_medication_skipped(
    drug_name: str,
    patient: PatientProfile,
    indication_codes: list[str],
    active_drugs: list[str],
    encounter_id: str,
    visit_time: datetime,
    cond_name: str,
    hint: str,
    same_drug_reorder: bool = False,
) -> bool:
    """Demographic, drug-drug, drug-disease and drug-allergy gates for an ED
    medication (ED treatment orders and, Issue #2155, discharge
    prescriptions). Logs the skip on ``patient.safety_skip_log`` and returns
    True when the drug is dropped.

    ``same_drug_reorder`` (Issue #3310): an ED dose of a drug the patient
    already takes is a re-dose of that drug, not an interaction with it (the
    aspirin load of suspected ACS beside daily aspirin); the interaction
    rules between different drugs still apply. Take-home scripts keep it off:
    a duplicate of a home drug is a reconciliation matter there."""
    from clinosim.modules import drug_safety
    from clinosim.modules.drug_safety import check_demographic_gate
    from clinosim.modules.drug_safety.verdict import SEVERITY_RANK, SafetySkipEntry, SafetyVerdict

    _gate = check_demographic_gate(
        drug_name,
        patient_age=patient.age,
        patient_sex=patient.sex,
        indication_codes=indication_codes,
    )
    if _gate.should_skip:
        # Log the skip so downstream verification / audit can prove the
        # gate fired instead of the drug silently disappearing. Reuse
        # the existing SafetySkipEntry container to share provenance
        # tooling with the DDI gate (drug_safety.check_pair).
        _wrapped = SafetyVerdict(
            severity=_gate.severity,
            rule_id=_gate.rule_id,
            matched_classes=None,
            matched_active_drug=None,
            rationale_en=_gate.rationale_en,
            rationale_ja=_gate.rationale_ja,
            substitution_hint=None,
        )
        _matched = _gate.matched_drug_name or drug_name
        patient.safety_skip_log.append(
            SafetySkipEntry(
                encounter_id=encounter_id,
                candidate_drug=drug_name,
                # Issue #3107: the drug's Japanese name.
                candidate_drug_ja=localize_drug_name(drug_name, "ja"),
                active_conflict=t("safety_text.demographic_conflict", "en", age=patient.age, sex=patient.sex),
                active_conflict_ja=t("safety_text.demographic_conflict", "ja", age=patient.age, sex=patient.sex),
                verdict=_wrapped,
                substituted_with=None,
                substituted_with_ja=None,
                context_hint=f"{hint}_dispatch:{cond_name}:matched={_matched}",
                timestamp=visit_time.isoformat(),
            )
        )
        return True
    # Issue #1347 (META #1392 Cluster A part 4): drug-drug pair
    # gate for ED order emit. Prior to this pass the ED order
    # dispatcher only checked the demographic gate (age/sex
    # rules); it did NOT call ``check_candidate_against_active``
    # so a patient on chronic Rivaroxaban + Celecoxib could
    # receive Ketorolac IV + Ibuprofen PO in the same ED visit
    # (3-NSAID stacking on top of anticoag — massive GI-bleed
    # risk). ``active_drugs`` is the caller's active med set (chronic
    # medications plus the drugs already ordered or prescribed).
    # Drops on "skip" severity (major / contraindicated); logs
    # a SafetySkipEntry so downstream verification can prove the
    # gate fired instead of the drug silently disappearing.
    _ddi_verdicts = drug_safety.check_candidate_against_active(
        drug_name, active_drugs, same_drug_reorder=same_drug_reorder
    )
    # Issue #2855: drug-vs-disease rules (oxidant drugs in G6PD deficiency,
    # NSAIDs in heart failure, ...) apply to ED orders and take-home scripts.
    _ddi_verdicts = list(_ddi_verdicts) + drug_safety.check_candidate_against_disease_state(
        drug_name, drug_safety.condition_entries(patient.chronic_conditions or [])
    )
    # Issue #2924: a drug the patient is allergic to (or cross-reactive with)
    # is not ordered or prescribed.
    _ddi_verdicts += drug_safety.check_candidate_against_allergies(
        drug_name, drug_safety.allergy_entries(getattr(patient, "allergies", None) or [])
    )
    # Issue #5083: a drug the patient's pregnancy rules out at the visit time.
    _ddi_verdicts += drug_safety.check_candidate_against_pregnancy(
        drug_name, drug_safety.gestational_weeks(getattr(patient, "state_periods", None) or (), visit_time)
    )
    _ddi_worst = max(
        (v for v in _ddi_verdicts if not v.is_allowed),
        key=lambda v: SEVERITY_RANK[v.severity],
        default=None,
    )
    if _ddi_worst is not None and _ddi_worst.default_action == "skip":
        _conflict_en, _conflict_ja = drug_safety.conflict_display(_ddi_worst)
        patient.safety_skip_log.append(
            SafetySkipEntry(
                encounter_id=encounter_id,
                candidate_drug=drug_name,
                candidate_drug_ja=(drug_safety.japanese_display(drug_name) or drug_name),
                active_conflict=_conflict_en,
                active_conflict_ja=_conflict_ja,
                verdict=_ddi_worst,
                substituted_with=None,
                substituted_with_ja=None,
                context_hint=f"{hint}_ddi:{cond_name}",
                timestamp=visit_time.isoformat(),
            )
        )
        return True
    return False


def _ed_discharge_prescription(
    protocol: dict | None,
    patient: PatientProfile,
    encounter: Encounter,
    indication_codes: list[str],
    country: str,
    cond_name: str,
    rng: np.random.Generator,
    ed_medications: Sequence[str] = (),
) -> PrescriptionRecord | None:
    """Take-home prescriptions of a treat-and-release or clinic visit (Issue #2155).

    Each ``discharge_prescriptions[]`` entry is drawn with its
    ``probability`` from the visit ``rng``. ``locale_exclude`` / ``locale_name`` work as on
    ``treatment[]``; ``locale_unavailable`` leaves a drug out for the dates a country
    cannot supply it. The demographic and drug-drug gates of ED treatment
    orders apply against the chronic medications, the drugs given during the
    visit (``ed_medications``, Issue #3925: a second NSAID is not sent home
    after ketorolac) and the drugs already prescribed. Visits that do not end at home carry no prescription.
    """
    from clinosim.modules import drug_safety
    from clinosim.modules.drug_safety.verdict import SafetySkipEntry

    specs = (protocol or {}).get("discharge_prescriptions") or []
    if not specs or encounter.discharge_disposition != DischargeDisposition.HOME:
        return None
    # An ED take-home script is written at departure; a clinic visit's
    # prescription is dated at the visit start, like the outpatient renewal.
    issued = (
        encounter.discharge_datetime or encounter.admission_datetime
        if encounter.encounter_type == EncounterType.EMERGENCY
        else encounter.admission_datetime
    )
    country_key = country_slot(country)
    active = drug_safety.active_medications(patient)
    allergen_codes = drug_safety.allergy_entries(getattr(patient, "allergies", None) or [])
    items: list[dict] = []

    def _is_marketed(spec: dict) -> bool:
        # Issue #4692: a drug is not written while the country cannot supply it (``locale_unavailable``).
        pause = (spec.get("locale_unavailable") or {}).get(country_key)
        if pause and pause["from"] <= issued.date() < pause["until"]:
            return False
        return country.upper() not in {str(c).upper() for c in spec.get("locale_exclude") or []}

    def _frequency(spec: dict) -> str:
        return str((spec.get("locale_frequency") or {}).get(country_key) or spec.get("frequency", ""))

    def _name(spec: dict) -> str:
        written = str((spec.get("locale_name") or {}).get(country_key) or spec.get("drug_name", ""))
        # Issue #2857: a child's script is weight-based ("" when below the drug's minimum age).
        # Issue #3594: below the age the product is labelled for, none is written.
        if _age_months(patient, issued) < 12 * int(spec.get("min_age_years") or 0):
            return ""
        name = ed_pediatric_dose_name(written, patient, encounter, issued, country) or ""
        # Issue #3012: within the country's label dose (JP ibuprofen 200 mg).
        return within_label(name, _frequency(spec), country)[0] if name else ""

    def _is_skipped(name: str) -> bool:
        if not name:
            return True
        # Issue #3925: the drugs given in the department count as active, except the
        # same drug (ibuprofen in the department, ibuprofen to take home, is one course).
        own = drug_safety.canonical_name(name)
        given = [m for m in ed_medications if m and drug_safety.canonical_name(m) != own]
        return _is_ed_medication_skipped(
            name,
            patient,
            indication_codes,
            active + given,
            encounter.encounter_id,
            issued,
            cond_name,
            "ed_discharge_rx",
        )

    def _is_pregnancy_substituted(name: str, spec: dict) -> bool:
        """Issue #5083: a drug the patient's pregnancy rules out is not
        prescribed; the rule's substitute (acetaminophen for an NSAID) is
        written in its place unless the patient already has it. The skip is
        logged. True when ``name`` was handled here."""
        verdict = drug_safety.pregnancy_skip_verdict(name, patient, issued) if name else None
        if verdict is None:
            return False
        count("ed.discharge_rx.pregnancy_hold")
        alt = drug_safety.suggest_alternative(
            name, verdict.substitution_hint, active_meds=active, country=country_key, allergen_codes=allergen_codes
        )
        conflict_en, conflict_ja = drug_safety.conflict_display(verdict)
        patient.safety_skip_log.append(
            SafetySkipEntry(
                encounter_id=encounter.encounter_id,
                candidate_drug=name,
                candidate_drug_ja=localize_drug_name(name, "ja"),
                active_conflict=conflict_en,
                active_conflict_ja=conflict_ja,
                verdict=verdict,
                substituted_with=alt.drug if alt else None,
                substituted_with_ja=alt.drug_ja if alt else None,
                context_hint=f"ed_discharge_rx_pregnancy:{cond_name}",
                timestamp=issued.isoformat(),
            )
        )
        if alt is not None:
            active.append(alt.drug)
            items.append(
                {
                    "drug_name": alt.drug,
                    "drug_name_ja": alt.drug_ja,
                    "dose": alt.default_dose,
                    "route": alt.default_route,
                    "frequency": alt.default_frequency,
                    "duration_days": spec.get("duration_days"),
                }
            )
        return True

    done_groups: set[str] = set()
    for spec in specs:
        group = str(spec.get("choose_one") or "")
        if group:
            # Issue #2865: alternatives of one required class (the UTI
            # antibiotics) — exactly one is prescribed, weighted by
            # ``probability``; a drug the gates drop yields to the next one.
            if group in done_groups:
                continue
            done_groups.add(group)
            members = [m for m in specs if m.get("choose_one") == group and _is_marketed(m)]
            weights = [float(m.get("probability", 1.0)) for m in members]
            if not members or sum(weights) <= 0:
                continue
            first = int(rng.choice(len(members), p=normalize_probabilities(weights, fallback="raise")))
            order = sorted(range(len(members)), key=lambda i: (i != first, -weights[i], i))
            chosen = next((members[i] for i in order if not _is_skipped(_name(members[i]))), None)
            if chosen is None:
                continue
            spec = chosen
            name = _name(spec)
        else:
            if not _is_marketed(spec):
                continue  # not marketed in this country
            if rng.random() > spec.get("probability", 1.0):
                continue
            name = _name(spec)
            if _is_pregnancy_substituted(name, spec):
                continue
            if _is_skipped(name):
                continue
        active.append(name)
        # Item shape of the inpatient discharge prescription: the drug name
        # without its strength, which goes in ``dose``.
        drug = " ".join(DOSE_IN_NAME.sub("", name).split()) or name
        # Issue #3012: the dose and doses a day within the country's label
        # (JP ibuprofen 200 mg, 600 mg/day), also for a declared ``dose``.
        labelled, frequency = within_label(
            f"{drug} {prescription_dose(spec, name, country_key)}", _frequency(spec), country
        )
        dose = labelled[len(drug) :].strip()
        items.append(
            {
                "drug_name": drug,
                "drug_name_ja": drug_safety.japanese_display(drug) or "",
                "dose": dose,
                "route": str(spec.get("route", "PO")),
                "frequency": frequency,
                "duration_days": spec.get("duration_days"),
            }
        )
    if not items:
        return None
    return PrescriptionRecord(
        prescription_id=f"RX-{patient.patient_id}-{encounter.encounter_id}",
        patient_id=patient.patient_id,
        prescriber_id=encounter.attending_physician_id,
        issue_datetime=issued,
        items=items,
    )


def _simulate_ed_visit(
    patient: PatientProfile,
    condition: dict,
    visit_time: datetime,
    roster: StaffRoster,
    rng: np.random.Generator,
    country: str,
    config: SimulatorConfig | None = None,
    force_severity: str | None = None,
    allowed_severities: tuple[str, ...] | None = None,
) -> CIFPatientRecord:
    """Simulate an ED visit using YAML protocol if available, else basic.

    Issue #345: `force_severity` bypasses the stochastic
    `sample_severity_category` call so enumeration mode can generate one
    patient per (encounter × severity) combination deterministically. Value
    must be a key already declared in the encounter YAML's
    `severity_distribution` (or a naturally supported category such as
    "moderate" when the YAML omits severity — routine outpatient scheduled
    visits). None preserves the legacy stochastic behavior.
    """
    ed_values = load_ed_workflow()
    from clinosim.modules.observation.microbiology import culture_draws, culture_results
    from clinosim.modules.observation.pediatric_ranges import age_in_completed_months
    from clinosim.modules.physiology.engine import derive_observed_vitals

    # Issue #3262: the home medications at arrival, kept on the record for the
    # ED note (later encounters replace patient.current_medications).
    home_medications_at_arrival = medications_at_encounter(patient, visit_time)

    # Try to load detailed YAML protocol
    cond_name = condition.get("name", condition.get("condition_id", "ed_visit"))
    try:
        from clinosim.modules.encounter.protocol import load_encounter_condition

        protocol = load_encounter_condition(cond_name)
    except FileNotFoundError:
        protocol = None

    from clinosim.locale.text import resolve_text

    raw_chief = (protocol or condition).get("chief_complaint", cond_name)
    chief = resolve_text(raw_chief, lang_for(country))

    encounter = create_inpatient_encounter(
        patient.patient_id,
        visit_time,
        chief_complaint=chief,
    )
    # Issue #360 G1 (iris4h-ai 2026-07-22): store JP chief on the JP field
    # regardless of the country param so a downstream JP FHIR emission on a
    # US-generated CIF still has a JP fallback (rare but supported).
    _chief_ja = resolve_text(raw_chief, language="ja")
    _chief_en = resolve_text(raw_chief, language="en")
    if _chief_ja and _chief_ja != _chief_en:
        encounter.chief_complaint_ja = _chief_ja
    proto_enc_type = (protocol or condition).get("encounter_type", "emergency")
    encounter.encounter_type = EncounterType.OUTPATIENT if proto_enc_type == "outpatient" else EncounterType.EMERGENCY
    encounter.status = EncounterStatus.COMPLETED
    if encounter.encounter_type == EncounterType.EMERGENCY:
        # Issue #2623: an ED visit takes place in the ED. Set after creation:
        # the department is part of the encounter-id hash, so creating with
        # it would change every ED encounter id (and the per-order lab seeds
        # derived from it).
        encounter.department_id = ED_DEPARTMENT_ID
        encounter.ward_id = ED_WARD_ID
        count("encounter.ed.placed")

    # Issue #915: ED encounters must draw the attending physician from the
    # emergency-medicine pool (DR-EM-*), not the internal-medicine pool. The
    # pre-fix hardcoded "internal_medicine" left every generated DR-EM
    # practitioner unreferenced by any Encounter — a real ED is staffed by
    # emergency-medicine specialists, not internists moonlighting.
    # ``assign_staff`` falls through to any physician if the roster has no
    # DR-EM (small hospitals / test fixtures), so the change is safe when
    # the ED specialty pool is empty.
    staff = assign_staff("admission", "emergency_medicine", roster, rng)
    encounter.attending_physician_id = staff.get("attending_physician", FALLBACK_PHYSICIAN_ID)

    # ED stay duration from protocol or default
    if protocol:
        # Shared categorical severity primitive (FP-SEV-MODEL). ED encounter YAML
        # carries no modifiers/minimum, so pass []/None; the sampled category is the
        # single source used for triage + ed_stay_hours.
        # Issue #345: enumeration mode passes force_severity to skip
        # stochastic sampling so every (encounter × severity) combination is
        # exercised deterministically.
        if force_severity is not None:
            severity = force_severity
        else:
            sev_dist = protocol.get("severity_distribution", {})
            if allowed_severities is not None:
                # Issue #2132: severities the hospital admits are not ED-only visits.
                sev_dist = {s: (p if s in allowed_severities else 0.0) for s, p in sev_dist.items()}
            severity = sample_severity_category(sev_dist, [], patient, rng, None)
        stay_cfg = protocol.get("ed_stay_hours", {}).get(severity, {"mean": 3, "sd": 1})
        ed_hours = float(rng.normal(stay_cfg["mean"], stay_cfg["sd"]))
    else:
        severity = force_severity or "moderate"
        ed_hours = float(rng.normal(3.5, 1.0))
    encounter.discharge_datetime = visit_time + timedelta(hours=max(1, ed_hours))
    # AD-65 Bug C fix: persist sampled severity onto the Encounter so the
    # POST_ENCOUNTER triage_enricher (clinosim/modules/triage/engine.py) can read
    # it instead of silently defaulting to "moderate" for every ED encounter
    # (root cause of all-L2-L4, zero-L1/L5 triage_level distribution).
    encounter.severity = severity

    # Pre-assign a lab tech for this visit's labs
    lab_tech_assignment = assign_staff("lab_collection", "laboratory", roster, rng)
    lab_tech_id = lab_tech_assignment.get("performing_technician", "")

    _state = _ed_presenting_state(patient, protocol, severity, visit_time)
    lab_orders, lab_results = _ed_lab_orders(
        patient, protocol, _state, severity, visit_time, encounter, lab_tech_id, country, rng
    )
    imaging_orders = _ed_imaging_orders(patient, protocol, visit_time, encounter, country, rng)

    # The visit's diagnosis code (one source for the drug-safety indications
    # here and the encounter diagnosis below).
    icd_code = ed_diagnosis_code(protocol or condition, patient, country=country, encounter_id=encounter.encounter_id)
    _indication_codes: list[str] = [icd_code]
    for _cc in patient.chronic_conditions:
        _cc_code = getattr(_cc, "code", None) or getattr(_cc, "icd10_code", None)
        if _cc_code:
            _indication_codes.append(str(_cc_code))

    orders = (
        lab_orders
        + imaging_orders
        + _ed_treatment_orders(patient, protocol, visit_time, encounter, country, cond_name, _indication_codes, rng)
    )

    # Vitals — physiology-driven via the same derivation path as inpatient (AD-57):
    # true values come from the comorbidity-adjusted state, then measurement noise.
    ed_nurse_id = assign_staff("medication_administration", "emergency_medicine", roster, rng).get(
        "administering_nurse", ""
    )  # noqa: E501
    encounter.triage_nurse_id = ed_nurse_id  # Issue #3703: authors the triage note
    vit_time = visit_time + timedelta(minutes=ED_VITALS_OFFSET_MINUTES)
    # Issue #3063: a presentation defined by a fever charts a triage
    # temperature in the protocol's band.
    _band = ((protocol or {}).get("triage_temperature_c") or {}).get(severity)
    # AVPU (Issue #2081): ED triage assesses consciousness from the state
    # (consciousness axis, then perfusion); scheduled clinic visits do not
    # assess it, so no AVPU / GCS is recorded for them.
    count("ed.arrival_vitals.recorded")
    vitals = [
        ed_arrival_vitals(
            _state,
            patient,
            vit_time,
            rng,
            measured_by=ed_nurse_id,
            assess_avpu=proto_enc_type != "outpatient",
            temperature=presenting_temperature(_band, rng) if _band else None,
        )
    ]

    # Post-treatment reassessment before treat-and-release (Issue #2090): one
    # treatment round, reassessment vitals shortly before departure, and
    # observation extensions (with another treatment round) until the release
    # criteria are met. Scheduled clinic visits are not reassessed.
    if proto_enc_type != "outpatient":
        _cond_id = str((protocol or condition).get("condition_id") or cond_name)
        _copd = _cond_id.startswith("copd")
        _reassess = ed_treatment_response(_state)
        # Issue #3063: an infant transferred to a pediatric facility leaves
        # when accepted; the treat-and-release criteria (adult blood pressure)
        # are for patients sent home.
        _transferred = ed_disposition(protocol, severity) == DischargeDisposition.OTHER_HCF
        for _round in range(ed_values.reassessment.max_extensions + 1):
            _t = encounter.discharge_datetime - timedelta(minutes=ed_values.reassessment.minutes_before_departure)
            _t = max(_t, vit_time + timedelta(minutes=ed_values.reassessment.minutes_before_departure))
            _raw = derive_observed_vitals(
                _reassess,
                patient.baseline_vitals,
                _t,
                rng,
                age_months=age_in_completed_months(patient.date_of_birth, _t),
            )
            _pain = int(min(MAX_ED_PAIN, max(MIN_ED_PAIN, round(_reassess.pain_level * PAIN_SCORE_SCALE))))
            _avpu = avpu_from_state(_reassess, "", 0, rng)
            count("avpu.caller.ed_reassessment")
            count("ed.reassessment.recorded")
            vitals.append(
                VitalSignRecord(
                    recorded_datetime=_t,
                    temperature_celsius=round(_raw["temperature"], 1),
                    heart_rate=int(round(_raw["heart_rate"])),
                    systolic_bp=int(round(_raw["systolic_bp"])),
                    diastolic_bp=int(round(_raw["diastolic_bp"])),
                    respiratory_rate=int(round(_raw["respiratory_rate"])),
                    spo2=round(_raw["spo2"], 1),
                    pain_score=_pain,
                    consciousness_level=_avpu,
                    measured_by=ed_nurse_id,
                    data_source="manual",
                    nursing_note="reassessment",
                )
            )
            if (
                _round == ed_values.reassessment.max_extensions
                or _transferred
                or is_ed_release_safe(
                    spo2=_raw["spo2"], sbp=int(round(_raw["systolic_bp"])), avpu=_avpu, pain=_pain, copd=_copd
                )
            ):
                break
            encounter.discharge_datetime += timedelta(hours=ed_values.reassessment.observation_extension_hours)
            _reassess = ed_treatment_response(_reassess)

    # Enrich medication orders + assign encounter_id
    from clinosim.modules.order.engine import enrich_medication_order
    from clinosim.modules.order.placed_order_mar import administrations_for

    ed_mars = []
    for o in orders:
        if o.order_type == OrderType.MEDICATION:
            # Issue #2866: a dose given in the department is a one-time order
            # (not a daily schedule) and is recorded as administered.
            given_once = not o.frequency
            if given_once:
                o.frequency = "once"
            enrich_medication_order(o)
            if given_once and o.frequency == "once":
                # Issue #4569: a dose given once runs no course, so it is not a
                # running order beside another order of its drug.
                o.single_dose = True
                given = o.ordered_datetime + timedelta(minutes=ed_values.medication_delay_minutes)
                if encounter.discharge_datetime is not None:
                    given = min(given, encounter.discharge_datetime)
                ed_mars.extend(administrations_for(o, [given], ed_nurse_id))
    # Issue #5334: a dose of the visit is judged on the vital signs recorded before it.
    apply_vital_holds(ed_mars, vitals, patient.baseline_vitals, orders)
    attach_orders(orders, encounter)
    # An ED visit is not an admission: it has no admit source (Issue #2878;
    # a via-ED admission's inpatient encounter carries ``emd``).
    finalize_encounter(
        encounter,
        admit_source="",
        disposition=ed_disposition(protocol, severity),
        priority=ActPriority.EM,
    )
    discharge_rx = _ed_discharge_prescription(
        protocol,
        patient,
        encounter,
        _indication_codes,
        country,
        cond_name,
        rng,
        ed_medications=[str(o.display_name) for o in orders if o.order_type == OrderType.MEDICATION and o.display_name],
    )

    # C1-09: emit bedside procedures for ED severe cases.
    # Reuse the existing procedure engine (already keyed by internal condition
    # id) so we don't duplicate the SNOMED / CPT / K-code table. Sampled at the
    # the ED encounter rng stream.
    from clinosim.modules.procedure.engine import generate_bedside_procedures

    ed_procedures = (
        generate_bedside_procedures(
            patient.patient_id,
            encounter.encounter_id,
            cond_name,
            encounter.admission_datetime,
            severity,
            rng,
            country=country,
            performer_id=encounter.attending_physician_id,
        )
        if severity in ("moderate", "severe")
        else []
    )
    # Issue #3063: procedures the protocol performs at an age (lumbar
    # puncture for a febrile infant 8-21 days old); only a site detail draws.
    _age_rules = (protocol or {}).get("procedures_by_age_days") or []
    if _age_rules and patient.date_of_birth is not None:
        from clinosim.modules.procedure.engine import age_gated_procedures

        ed_procedures = ed_procedures + age_gated_procedures(
            patient.patient_id,
            encounter.encounter_id,
            _age_rules,
            (visit_time.date() - patient.date_of_birth).days,
            encounter.admission_datetime,
            len(ed_procedures),
            country=country,
            performer_id=encounter.attending_physician_id,
            rng=rng,
        )
    # Issue #2863: on the visit's own workflow, inside the ED stay.
    from clinosim.simulator.ed_procedures import time_ed_procedures

    time_ed_procedures(ed_procedures, orders, encounter)

    # Issue #2640: each culture drawn in the visit gets its microbiology
    # result, from the condition's microbiology.yaml profile.
    _mb_cond = str((protocol or condition).get("condition_id") or cond_name)
    microbiology = culture_results(
        _mb_cond,
        culture_draws(orders, encounter.encounter_id),
        encounter.encounter_id,
        int(getattr(config, "random_seed", 0) or 0),
    )

    record = CIFPatientRecord(
        patient=patient,
        encounters=[encounter],
        orders=orders,
        vital_signs=vitals,
        lab_results=lab_results,
        microbiology=microbiology,
        procedures=ed_procedures,
        discharge_prescription=discharge_rx,
        medication_administrations=ed_mars,
        home_medications_at_admission=home_medications_at_arrival,
        condition_event=ConditionEvent(
            condition_id=f"COND-{patient.patient_id}-ED",
            condition_type="ed_visit",
            ground_truth_diseases=[cond_name],
        ),
        clinical_diagnosis=encounter_diagnosis(
            icd_code,
            country,
            external_cause_code=external_cause_code(protocol or condition, encounter.encounter_id, country),
        ),
    )

    # POST_ENCOUNTER stage for ED encounters (α-min-2 Task 14 fix)
    # triage_enricher (order=93) populates triage_data; document_enricher (order=95)
    # dispatches ED_NOTE + ED_TRIAGE_NOTE for EMERGENCY encounters.
    # Only fires when config is provided (engine.py passes it; cli test-ed does not).
    if config is not None:
        from clinosim.simulator.enrichers import POST_ENCOUNTER, run_stage
        from clinosim.types.enricher import EnricherContext

        # Issue #3294: the visit's imaging reads with the report templates of
        # its condition (the imaging enricher's transient ``_disease_id`` key),
        # where the condition has any.
        if _mb_cond in load_impression_templates():
            record.extensions["_disease_id"] = _mb_cond
        try:
            count("enricher.context.post_encounter.emergency")
            run_stage(
                POST_ENCOUNTER,
                EnricherContext(
                    config=config,
                    master_seed=config.random_seed,
                    records=[record],
                    roster=roster,
                ),
            )
        finally:
            record.extensions.pop("_disease_id", None)

    return record


def _ed_presenting_state(
    patient: PatientProfile, protocol: dict | None, severity: str, visit_time: datetime
) -> PhysiologicalState:
    """The physiological state the patient presents with: comorbidity baseline plus the acute impact.

    Both the work-up labs and the vital signs of the visit derive from it. No draw.
    """
    from clinosim.modules.physiology.discharge_carry import carry_discharge_state
    from clinosim.modules.physiology.engine import apply_disease_onset, initialize_state

    # A baseline state built from the patient's chronic conditions (CKD → high Cr, etc.), AD-57.
    _state = initialize_state(patient.physiological_profile, patient.chronic_conditions, patient.patient_id)
    # The acute offsets left from the patient's last discharge, decayed (Issue #4544).
    carry_discharge_state(_state, patient, visit_time)
    _state.state_datetime = visit_time
    # Acute-presentation injection (AD-57): fold the ED scenario's physiological impact (by
    # the sampled severity) into the state so BOTH labs and vitals reflect the acute illness
    # (e.g. UTI → WBC/CRP/temp up, gastroenteritis → dehydration), not just the comorbidity
    # baseline. Data-driven from the encounter YAML's optional initial_state_impact, reusing
    # the same physiology entry point as inpatient onset. No new RNG draws (determinism).
    if protocol and protocol.get("initial_state_impact"):
        _state = apply_disease_onset(
            _state,
            severity,
            protocol["initial_state_impact"],
            acid_base_type=protocol.get("acid_base_type", "metabolic"),
        )
    return _state


def _ed_lab_orders(
    patient: PatientProfile,
    protocol: dict | None,
    state: PhysiologicalState,
    severity: str,
    visit_time: datetime,
    encounter: Encounter,
    lab_tech_id: str,
    country: str,
    rng: np.random.Generator,
) -> tuple[list[Order], list[OrderResult]]:
    """The lab work-up of an ED visit: its orders and the results they produce.

    Every draw (the default triage panel of a visit without a protocol, and each
    lab order's probability, order time, noise and result time) comes from the
    visit ``rng``.
    """
    ed_values = load_ed_workflow()
    from clinosim.modules.observation.engine import (
        anticoagulation_indication,
        canonical_lab_name,
        determine_flag,
        generate_lab_result,
        is_qualitative_test,
    )
    from clinosim.modules.observation.microbiology import specimen_for_order
    from clinosim.modules.physiology.engine import medication_flags_from_context, scenario_flags_from_protocol

    orders: list[Order] = []
    lab_results: list[OrderResult] = []

    # Labs from protocol workup
    count("ed.workup.labs")
    workup = (protocol or {}).get("workup", {})
    lab_specs = workup.get("labs", [])
    if not lab_specs and not protocol:
        # Default: basic triage-lab panel (ed_workflow.yaml)
        if rng.random() < ed_values.default_workup.probability:
            lab_specs = list([t.model_dump() for t in ed_values.default_workup.panel])

    # Comorbidity-aware true values via the same physiology path as inpatient (AD-57):
    # a baseline state built from the patient's chronic conditions (CKD → high Cr, etc.),
    # then derive_lab_values. baseline_values is the reference-normal fallback for analytes
    # physiology doesn't model (HbA1c/WBC/CRP etc. resolve via _true_labs first). DET-6.
    from clinosim.modules.observation.engine import BASELINE_LAB_NORMALS

    baseline_values = BASELINE_LAB_NORMALS
    # J5 (Phase 2a): wire all scenario flags (causes_myocardial_injury,
    # causes_vte) through the helper. Pre-Phase-2a, the ED path passed no
    # flag — ED-presentation MI patients had no troponin upshift.
    # Phase 2b (2026-06-24): also merge medication flags (on_warfarin).
    # ED is admit-day; no in-hospital ramp (no MAR / day-into-stay applies) —
    # chronic-only path runs via patient.current_medications.
    _flags = {
        **scenario_flags_from_protocol(protocol),
        **medication_flags_from_context(patient),
    }
    _true_labs = patient_true_labs(state, patient, visit_time, _flags)
    for i, lab_spec in enumerate(lab_specs):
        test = lab_spec.get("test", "")
        order_id = f"ORD-{encounter.encounter_id}-ED-L{i}"
        prob = lab_spec.get("probability", 1.0)
        if rng.random() > prob:
            continue
        # A vital sign or a history item (tetanus status) is not a lab order (Issue #2583).
        if not lab_order_targets(test):
            continue
        # Skip non-quantitative diagnostics (e.g. ECG) misfiled under labs — not lab
        # analytes, must not get a fabricated value (AD-57 cleanup).
        canon = canonical_lab_name(test)
        # Qualitative tests (urinalysis, urine drug screen, …) have no numeric
        # baseline but are real results (Issue #2138: previously dropped), and
        # a culture is reported by its microbiology result (Issue #3063: an ED
        # blood culture was dropped here).
        if (
            canon not in _true_labs
            and canon not in baseline_values
            and not is_qualitative_test(canon)
            and not specimen_for_order(test)
        ):
            continue
        order = Order(
            order_id=order_id,
            patient_id=patient.patient_id,
            order_type=OrderType.LAB,
            display_name=test,
            urgency="stat",
            clinical_intent=t("encounter_intent.ed_workup", "en", test=test),
            # Issue #871: JA display for JP SR reasonCode.text.
            clinical_intent_ja=t("encounter_intent.ed_workup", "ja", test=order_test_display(test, "ja")),
            # Issue #3957: a negative draw does not place the order before the arrival.
            ordered_datetime=place_in_window(
                visit_time
                + timedelta(
                    minutes=int(
                        rng.normal(ed_values.lab.order_offset_minutes.mean, ed_values.lab.order_offset_minutes.sd)
                    )
                ),
                EncounterWindow(visit_time),
            ),
            ordered_by=encounter.attending_physician_id,
            status=OrderStatus.PLACED,
        )
        # Issue #2640: a culture is reported by its microbiology result (below), not a lab value.
        if specimen_for_order(test):
            orders.append(order)
            continue
        true_val = ed_lab_true_value(lab_spec, severity, _true_labs.get(canon, baseline_values.get(canon, 1.0)))
        dist = lab_spec.get("result_distribution")
        observed: float | str
        if dist and is_qualitative_test(canon):
            # Condition-specific categorical result (Issue #2138), e.g. pyuria
            # in cystitis rather than the generic dipstick mix.
            observed = str(rng.choice(list(dist["options"]), p=list(dist["weights"])))
        else:
            observed = generate_lab_result(canon, true_val, rng)
        # Issue #4372: an ED visit's indication is the patient's chronic condition.
        flag = determine_flag(
            canon,
            observed,
            sex=patient.sex,
            country=country,
            medications=patient.current_medications,
            age=patient.age,
            indication=anticoagulation_indication(chronic_conditions=patient.chronic_conditions),
        )
        order.result = OrderResult(
            result_datetime=ed_lab_result_time(
                visit_time,
                order.ordered_datetime,
                int(rng.normal(ed_values.lab.result_offset_minutes.mean, ed_values.lab.result_offset_minutes.sd)),
            ),
            performed_by=lab_tech_id,
            lab_name=canon,
            value=observed,
            unit=get_lab_unit(canon),
            flag=flag,
        )
        order.status = OrderStatus.RESULTED
        orders.append(order)
        lab_results.append(order.result)
        repeat = _serial_repeat(
            order, lab_spec, canon, true_val, patient, country, encounter, lab_tech_id, rng, flag=flag
        )
        if repeat is not None and repeat.result is not None:
            orders.append(repeat)
            lab_results.append(repeat.result)
    # Issue #3019: an eGFR is the equation on the creatinine drawn with it.
    _dropped = {id(r) for r in relate_egfr_to_creatinine(orders, patient, country)}
    lab_results[:] = [r for r in lab_results if id(r) not in _dropped]
    return orders, lab_results


def _ed_imaging_orders(
    patient: PatientProfile,
    protocol: dict | None,
    visit_time: datetime,
    encounter: Encounter,
    country: str,
    rng: np.random.Generator,
) -> list[Order]:
    """The imaging orders of an ED visit, one probability and one order-time draw per study on the visit ``rng``."""
    ed_values = load_ed_workflow()
    workup = (protocol or {}).get("workup", {})
    orders: list[Order] = []
    # Imaging from protocol. Issue #3238: a red flag orders the study even
    # when the probability draw skips it.
    count("ed.workup.imaging")
    for i, img_spec in enumerate(workup.get("imaging", [])):
        test = img_spec.get("test", "")
        # Issue #3294: a study listed for other countries is not ordered here.
        if not is_study_in_country(img_spec, country):
            continue
        # Issue #3680: a study listed for a wound site is ordered only for it.
        if not is_study_in_site(img_spec, ed_diagnosis_variant(protocol or {}, encounter.encounter_id)):
            continue
        if rng.random() > img_spec.get("probability", 1.0) and not has_imaging_red_flag(img_spec, patient, visit_time):
            continue
        order_offset = rng.normal(
            ed_values.imaging.order_offset_minutes.mean, ed_values.imaging.order_offset_minutes.sd
        )
        orders.append(
            Order(
                order_id=f"ORD-{encounter.encounter_id}-ED-I{i}",
                patient_id=patient.patient_id,
                order_type=OrderType.IMAGING,
                display_name=test,
                urgency="stat",
                clinical_intent=t("encounter_intent.ed_imaging", "en", test=test),
                # Issue #871: JA display for JP SR reasonCode.text.
                clinical_intent_ja=t("encounter_intent.ed_imaging", "ja", test=order_test_display(test, "ja")),
                ordered_datetime=place_in_window(
                    visit_time + timedelta(minutes=int(order_offset)), EncounterWindow(visit_time)
                ),
                ordered_by=encounter.attending_physician_id,
                status=OrderStatus.PLACED,
                # Issue #3294: the share of reads abnormal, by severity.
                imaging_spec_meta={"abnormal_rate_by_severity": dict(img_spec.get("abnormal_rate_by_severity") or {})},
            )
        )
    return orders


def _ed_order_of_same_drug(drug_name: str, orders: Sequence[Order]) -> Order | None:
    """The medication order of ``orders`` (the visit's orders so far) that gives
    the drug of ``drug_name``, or None (Issue #4571; spec principle 2, one order
    per drug). The drug identity is :func:`clinosim.codes.drugs.same_drug`, the
    key the record invariant ``medication.ingredient_running_twice`` compares;
    the route does not matter (the JP low back pain order set lists IV and oral
    acetaminophen 1000 mg). Draws nothing."""
    from clinosim.codes.drugs import is_same_drug

    return next(
        (
            o
            for o in orders
            if o.order_type == OrderType.MEDICATION and o.display_name and is_same_drug(str(o.display_name), drug_name)
        ),
        None,
    )


def _ed_treatment_orders(
    patient: PatientProfile,
    protocol: dict | None,
    visit_time: datetime,
    encounter: Encounter,
    country: str,
    cond_name: str,
    indication_codes: list[str],
    rng: np.random.Generator,
) -> list[Order]:
    """The treatment orders of an ED visit: one probability and one order-time draw per item on the visit ``rng``.

    A drug already ordered in the visit is one ordered by this step (the lab
    and imaging steps order no drug). Issue #4571: an item of a drug the visit
    has already ordered is not placed; the earlier order is given once and
    states it in a note.
    """
    ed_values = load_ed_workflow()
    from clinosim.modules import drug_safety

    orders: list[Order] = []
    # Issue #1316 / #1328: demographic contraindication gate. Pediatric
    # Aspirin (Reye's syndrome), pediatric Nitroglycerin, and non-adult-male
    # Tamsulosin all leaked into ED treatment orders through this loop
    # before the gate was wired. The gate runs on MEDICATION-classified
    # entries only; PROCEDURE / THERAPY entries (e.g. "Foley catheter
    # insertion", "IV normal saline") never carry age/sex contraindications
    # in the current catalog. Gate rules are declarative
    # (drug_safety/reference_data/demographic_gates.yaml); adding a new
    # rule requires no changes to this dispatcher.

    # Treatment orders from protocol — classify via the canonical
    # treatment_classifier (single source of truth shared with the inpatient
    # supportive path in modules/order/engine.py; J5 pattern prevention).
    # Default is MEDICATION; non-drug names route to PROCEDURE or THERAPY.
    # Issue #1323: locale-aware treatment name — a ``treatment[]`` item may
    # carry an optional ``locale_name: {jp: "...", us: "..."}`` map that
    # picks the country-appropriate drug string (e.g. Prednisolone JP /
    # Prednisone US for the same active corticosteroid). Old entries with
    # only ``name`` keep working unchanged. Country key mirrors the disease-
    # yaml supportive[] ``locale_detail`` split in modules/order/engine.py.
    count("ed.workup.treatment")
    _tx_country_key = country_slot(country)
    treatments = (protocol or {}).get("treatment", [])

    def _place(i: int, tx: dict, offset_minutes: Callable[[], float]) -> bool:
        """Place treatment item ``i`` unless a gate drops it; True when it was placed."""
        _locale_name = tx.get("locale_name") or {}
        _tx_name = str(_locale_name.get(_tx_country_key) or tx.get("name", ""))
        _order_type = classify_encounter_treatment(_tx_name)
        if _order_type == OrderType.MEDICATION:
            # Issue #2857: a child gets a weight-based dose (or no dose below the drug's minimum age).
            _ped_name = ed_pediatric_dose_name(_tx_name, patient, encounter, visit_time, country)
            if _ped_name is None:
                return False
            # Issue #3012: a single dose within the country's label (JP ibuprofen 200 mg).
            _tx_name = within_label(_ped_name, "", country)[0]
            _active_ed = drug_safety.active_medications(
                patient,
                [str(o.display_name) for o in orders if o.order_type == OrderType.MEDICATION and o.display_name],
            )
            if _is_ed_medication_skipped(
                _tx_name,
                patient,
                indication_codes,
                _active_ed,
                encounter.encounter_id,
                visit_time,
                cond_name,
                "ed_treatment",
                same_drug_reorder=True,
            ):
                return False
        if _order_type == OrderType.MEDICATION:
            # Issue #4571: one order of a drug per visit (the JP IV acetaminophen
            # that replaces ketorolac and the order set's oral acetaminophen were
            # both given at once, 2000 mg). The earlier order is given and says
            # so.
            _earlier = _ed_order_of_same_drug(_tx_name, orders)
            if _earlier is not None:
                _lang = lang_for(country)
                _note = t(
                    "order_intent.ed_one_order_per_drug",
                    _lang,
                    drug=localize_drug_name(str(_earlier.display_name), _lang),
                )
                if all(n.get("text") != _note for n in _earlier.notes):
                    _earlier.notes.append({"text": _note})
                count("ed.treatment.same_drug_not_placed")
                return False
        _ordered_at = place_in_window(
            visit_time + timedelta(minutes=int(offset_minutes())),
            EncounterWindow(visit_time),
        )
        orders.append(
            Order(
                order_id=f"ORD-{encounter.encounter_id}-ED-T{i}",
                patient_id=patient.patient_id,
                order_type=_order_type,
                display_name=_tx_name,
                # Issue #2352: the protocol's declared route; without it the
                # order fell to the name heuristic, which defaults to PO.
                route=_ed_order_route(tx) if _order_type == OrderType.MEDICATION else "",
                urgency="stat",
                clinical_intent=t("encounter_intent.ed_treatment", "en", intent=tx.get("intent", _tx_name)),
                # Issue #871: JA display for JP SR reasonCode.text. `tx["intent"]`
                # or `_tx_name` are kept as-is (may be EN or already-JA
                # depending on the source); the shell is translated.
                # Issue #3107: without an authored intent the treatment is named
                # in Japanese.
                clinical_intent_ja=t(
                    "encounter_intent.ed_treatment",
                    "ja",
                    intent=treatment_intent_display(tx["intent"], "ja")
                    if tx.get("intent")
                    else localize_free_text(_tx_name, "ja"),
                ),
                ordered_datetime=_ordered_at,
                ordered_by=encounter.attending_physician_id,
                status=OrderStatus.PLACED,
            )
        )
        return True

    for i, tx in enumerate(treatments):
        if country.upper() in {str(c).upper() for c in tx.get("locale_exclude") or []}:
            continue  # not marketed in this country (Issue #2136)
        if rng.random() > tx.get("probability", 1.0):
            continue
        _place(
            i,
            tx,
            lambda: rng.normal(
                ed_values.treatment_order_offset_minutes.mean, ed_values.treatment_order_offset_minutes.sd
            ),
        )
    # Issue #4889: a group of ``at_least_one`` items (the analgesics of a painful
    # visit) always has a member. When the independent draws ordered none, one
    # is added: the first by weighted choice, then the others by weight when a
    # gate drops it. The choice has its own stream, seeded by the encounter id
    # and the group, so the visit stream and the other visits do not shift.
    ordered_ids = {o.order_id for o in orders}
    for group in dict.fromkeys(str(tx["at_least_one"]) for tx in treatments if tx.get("at_least_one")):
        members = [
            (i, tx)
            for i, tx in enumerate(treatments)
            if tx.get("at_least_one") == group
            and country.upper() not in {str(c).upper() for c in tx.get("locale_exclude") or []}
        ]
        if not members or any(f"ORD-{encounter.encounter_id}-ED-T{i}" in ordered_ids for i, _ in members):
            continue
        weights = [float(tx.get("probability", 1.0)) for _, tx in members]
        if sum(weights) <= 0:
            weights = [1.0] * len(members)
        salt = f"at-least-one|{encounter.encounter_id}|{group}"
        labels = tuple(str(i) for i, _ in members)
        first = labels.index(determinism.sha_weighted_choice(salt + "|pick", labels, tuple(weights)))

        def _offset() -> float:
            return determinism.sha_normal(
                salt + "|time",
                ed_values.treatment_order_offset_minutes.mean,
                ed_values.treatment_order_offset_minutes.sd,
            )

        for k in sorted(range(len(members)), key=lambda k: (k != first, -weights[k], k)):
            if _place(*members[k], _offset):
                count("ed.treatment.at_least_one_added")
                break
    orders.sort(key=lambda o: int(o.order_id.rsplit("-ED-T", 1)[-1]))
    return orders
