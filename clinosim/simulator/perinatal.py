"""Perinatal delivery encounter emission (Issue #957 Tier-3-B; the
scheduling side was extended to a full lifecycle in META #957 Incr 1).

Mother-side delivery + newborn Patient chain for a pregnant woman whose
active pregnancy period's planned_delivery_date falls in the current
sim year. Slice-2 scope:
  * Mother's inpatient delivery encounter (admission dx O80, discharge
    dx Z37.0 single liveborn, delivery Procedure).
  * Newborn Patient resource (birthDate = delivery date, sex sampled
    per-patient sub-RNG, household inherited from mother).
  * Newborn inpatient Encounter with ``admitSource = born`` and
    ``partOf`` pointing at the mother's delivery encounter (FHIR-
    standard mother→baby link).
  * Newborn Z38.0 (single liveborn, born in hospital, delivered
    without mention of caesarean section) discharge diagnosis.

Prenatal visits (weeks 12 / 24 / 36) + postpartum visits × 2
(7 d / 28 d post-delivery) are scheduled by the pregnancy-lifecycle
generator (``_pregnancy_lifecycle_events`` in ``population/engine.py``)
and dispatch through the standard chronic-followup path, routed to
obstetrics_gynecology via ``_CHRONIC_DISEASE_SPECIALTY``.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import numpy as np

from clinosim import determinism
from clinosim.codes.drugs import drug_display
from clinosim.codes.hl7_encounter import ActPriority, AdmitSource, DischargeDisposition
from clinosim.codes.procedures import country_procedure_code
from clinosim.countries import country_slot
from clinosim.country_profile import country_profile
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.locale.loader import load_delivery_order_sets, load_perinatal_config
from clinosim.modules.encounter.engine import create_inpatient_encounter
from clinosim.modules.population.encounter_anthropometry import age_at_measurement
from clinosim.modules.staff.engine import FALLBACK_PHYSICIAN_ID, StaffRoster, assign_staff
from clinosim.seeding import (
    epds_screening_seed,
    newborn_conditions_seed,
    newborn_seed,
    text_seed,
)
from clinosim.simulator.encounter_setup import (
    attach_orders,
    cut_open_stay_at_snapshot,
    cut_open_stay_course_at_snapshot,
    encounter_diagnosis,
    finalize_encounter,
    snapshot_end_of_day,
)
from clinosim.simulator.hospital_ops import perinatal_ward, resolve_department
from clinosim.simulator.medication_pipeline import allergy_blocked
from clinosim.types.clinical import ConditionEvent
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import EncounterStatus, EncounterType, OrderType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import ChronicCondition, PatientProfile


def _assign_perinatal_bed(encounter: Any, role: str, hospital_ops: dict | None, key: str) -> None:
    """Admit to the hospital's maternity ward / newborn nursery (Issue #2641).

    The bed comes from a key-scoped sub-RNG so no other stream moves. A
    hospital config without ``perinatal_wards`` leaves the encounter as before.
    """
    ward = perinatal_ward(hospital_ops, role)
    if not ward:
        return
    capacity = int(((hospital_ops or {}).get("ward_capacity") or {}).get(ward, 1) or 1)
    bed_rng = determinism.default_rng(newborn_seed(key))
    encounter.ward_id = ward
    encounter.bed_number = f"{ward}-{int(bed_rng.integers(1, capacity + 1)):02d}"


def simulate_abortion_encounter(
    patient: PatientProfile,
    visit_date: datetime,
    discharge_dx: str,
    roster: StaffRoster,
    rng: np.random.Generator,
    country: str,
    config: object | None = None,  # noqa: ARG001 — enricher parity
    hospital_ops: dict | None = None,
) -> list[CIFPatientRecord]:
    """Emit a single outpatient (AMB) day-surgery abortion encounter for
    the mother. Discharge dx is ``O03.9`` (spontaneous) or ``O04.5``
    (induced) per ``population._pregnancy.resolve_pregnancy_outcome``. Newborn Patient
    chain is NOT emitted — abortion by definition does not produce a
    liveborn baby.

    Returns a list (of length 1) so the caller can treat delivery /
    abortion dispatch uniformly (both return ``list[CIFPatientRecord]``).
    """
    from clinosim.types.procedure import ProcedureRecord

    cfg = load_perinatal_config()
    ab_cfg = (cfg.get("abortion") or {}).get("encounter") or {}
    proc_cfg = (cfg.get("abortion") or {}).get("procedure") or {}

    dept = resolve_department(ab_cfg.get("department") or "obstetrics_gynecology", hospital_ops)
    encounter = create_inpatient_encounter(
        patient.patient_id,
        visit_date,
        chief_complaint=(ab_cfg.get("visit_reason") or {}).get("en") or "Pregnancy termination",
        department_id=dept,
        visit_number=0,
    )
    ja_reason = (ab_cfg.get("visit_reason") or {}).get("ja") or ""
    if ja_reason:
        encounter.chief_complaint_ja = ja_reason
    # AMB (outpatient day-surgery) — LOS < 1 day.
    encounter.encounter_type = EncounterType.OUTPATIENT
    encounter.status = EncounterStatus.COMPLETED
    duration_min = int(proc_cfg.get("duration_minutes") or 90)
    encounter.discharge_datetime = visit_date + timedelta(minutes=duration_min)

    staff = assign_staff("rounds", dept, roster, rng)
    encounter.attending_physician_id = staff.get("attending_physician", FALLBACK_PHYSICIAN_ID)
    finalize_encounter(
        encounter, admit_source=AdmitSource.OUTP, disposition=DischargeDisposition.HOME, priority=ActPriority.R
    )

    # Admission dx = O03 spontaneous or O04 induced (WHO parent); discharge
    # dx = the specific billable leaf resolved earlier.
    admit_dx = "O03" if discharge_dx.startswith("O03") else "O04"
    clinical_diagnosis = encounter_diagnosis(admit_dx, country, discharge_code=discharge_dx)
    condition_event = ConditionEvent(
        condition_id=f"COND-{patient.patient_id}-ABORTION",
        condition_type="pregnancy_termination",
        ground_truth_diseases=[discharge_dx],
    )

    proc_code_jp = str(proc_cfg.get("jp_code") or "")
    proc_code_us = str(proc_cfg.get("us_code") or "")
    proc_code = country_procedure_code(country, {"k-codes": proc_code_jp, "cpt": proc_code_us})
    procedure = ProcedureRecord(
        procedure_id=f"PROC-{patient.patient_id}-ABORTION-{encounter.encounter_id[:8]}",
        patient_id=patient.patient_id,
        encounter_id=encounter.encounter_id,
        procedure_type="pregnancy_termination",
        procedure_code=proc_code,
        procedure_code_jp=proc_code_jp,
        procedure_code_us=proc_code_us,
        start_datetime=visit_date,
        end_datetime=visit_date + timedelta(minutes=duration_min),
        primary_surgeon_id=encounter.attending_physician_id,
    )
    procedure.sync_duration()  # Issue #4622: the length of the period, not the 90-minute default

    return [
        CIFPatientRecord(
            patient=patient,
            encounters=[encounter],
            orders=[],
            vital_signs=[],
            lab_results=[],
            procedures=[procedure],
            condition_event=condition_event,
            clinical_diagnosis=clinical_diagnosis,
            discharge_prescription=None,
            physiological_states=[],
        )
    ]


def _is_perinatal_code(code: str) -> bool:
    """Classify newborn condition code as perinatal-only vs persistent.

    Issue #1699: codes starting with ``P`` (ICD-10 chapter XVI "Certain
    conditions originating in the perinatal period") and ``Z38`` (liveborn
    birth admission) are one-time episode codes that do not persist as
    chronic. Everything else (L20.9 atopic dermatitis and any
    future first-year chronic additions) stays in ``chronic_conditions``.
    """
    return code.startswith("P") or code.startswith("Z38")


def _sample_newborn_conditions(
    mother_id: str, delivery_date: date, gestational_days: int | None = None
) -> tuple[list[ChronicCondition], list[ChronicCondition]]:
    """Sample newborn conditions from ``perinatal.yaml::newborn_conditions``.

    Returns ``(persistent, perinatal)`` tuple. ``persistent`` entries land
    on ``PatientProfile.chronic_conditions`` (first-year chronic that
    carries forward); ``perinatal`` entries land on
    ``PatientProfile.perinatal_history`` (one-time episode codes:
    P-chapter + Z38, per Issue #1699).

    Per-mother sub-RNG (``newborn_conditions_seed``) makes the
    outcome deterministic per birth and RNG-neutral against every
    other patient in the cohort.

    Issue #3669: every row is still drawn, so the stream is unchanged, but a
    ``derived_from`` row (P59.9, derived from the bilirubin reading) is not
    kept, and a ``gestational_weeks_below`` row (P07.3 preterm, with its
    triggers) is kept only for a birth before that age.
    """
    cfg = load_perinatal_config()
    entries = cfg.get("newborn_conditions") or []
    persistent: list[ChronicCondition] = []
    perinatal: list[ChronicCondition] = []
    if not entries:
        return persistent, perinatal
    rng = determinism.default_rng(newborn_conditions_seed(mother_id))
    onset = delivery_date

    def _route(cond: ChronicCondition) -> None:
        if _is_perinatal_code(cond.code):
            perinatal.append(cond)
        else:
            persistent.append(cond)

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        code = str(entry.get("code") or "")
        if not code:
            continue
        prob = float(entry.get("probability") or 0.0)
        if float(rng.random()) >= prob:
            continue
        below = entry.get("gestational_weeks_below")
        keep = not entry.get("derived_from") and (
            below is None or (gestational_days is not None and gestational_days < float(below) * 7)
        )
        if keep:
            _route(ChronicCondition(code=code, onset_date=onset))
        # Conditional triggers (e.g. preterm → RDS)
        for trig in entry.get("triggers") or []:
            if not isinstance(trig, dict):
                continue
            trig_code = str(trig.get("code") or "")
            trig_prob = float(trig.get("conditional_probability") or 0.0)
            if trig_code and float(rng.random()) < trig_prob and keep:
                _route(ChronicCondition(code=trig_code, onset_date=onset))
    return persistent, perinatal


def _newborn_patient_id(mother_id: str, birth_order: int = 1) -> str:
    """Derive a stable newborn PatientId from the mother's ID.

    Format (Issue #1758):
      * ``birth_order == 1`` → ``<mother_id>-BABY`` (backward compat
        with the pre-#1758 cohort snapshot and every ``endswith("-BABY")``
        downstream hook).
      * ``birth_order >= 2`` → ``<mother_id>-<N>-BABY`` (the ordinal is
        a prefix before the ``-BABY`` suffix so the suffix invariant
        — exercised by ``modules/output/cif_writer.py`` for growth-chart
        anthropometry and by narrative baby-detection — stays satisfied).

    Birth-order is one-indexed. 0 or negative values are a caller bug
    (never a legitimate parity) and raise ``ValueError``.
    """
    if birth_order < 1:
        raise ValueError(f"_newborn_patient_id: birth_order must be >= 1 (got {birth_order})")
    if birth_order == 1:
        return f"{mother_id}-BABY"
    return f"{mother_id}-{birth_order}-BABY"


_NEWBORN_NAMING_WINDOW_DAYS: int = 14
"""Days after birth within which a Japanese newborn's given name is
typically not yet registered. 戸籍法第 49 条 mandates birth registration
within 14 days, and it is standard EHR practice for the given-name field
to stay empty (or a temporary placeholder) until then. After the window
the name is sampled from the locale's given-name pool. #1247."""


def _sample_newborn_given(baby_id: str, sex: str, country: str) -> dict:
    """Deterministically sample a newborn's given-name entry (``kanji`` /
    ``kana`` for JP, ``name`` elsewhere) from the same locale name pool used
    for adult patients (population.engine helpers). Uses a fresh sub-seed
    keyed on baby_id so the RNG cascade of the caller is untouched — the
    name is a pure derivative of (baby_id, country, sex). Empty without a
    name pool.
    """
    from clinosim.modules.population.person_identity import load_name_data, sample_given_name

    name_data = load_name_data(country)
    if not name_data:
        return {}
    # Sub-seed derived from baby_id — independent of any RNG stream so
    # perinatal callers see byte-identical output for their own draws.
    sub = text_seed(f"newborn-given|{baby_id}|{country}|{sex}")
    rng = determinism.default_rng(sub)
    count("newborn.given_name.sampled")
    return dict(sample_given_name(name_data, sex, rng))


def _newborn_phonetic(mother: PatientProfile, given_entry: dict) -> str | None:
    """The newborn's kana reading (Issue #3017): the family reading shared
    with the mother (同じ戸籍) followed by the reading of the newborn's own
    given name from its name-pool entry; the family reading alone while
    the newborn is unnamed. None when the mother has no reading (no
    phonetic name in the locale)."""
    mother_reading = mother.name.phonetic if mother.name is not None else None
    if not mother_reading:
        return None
    family = mother_reading.split(" ", 1)[0]
    given = str(given_entry.get("kana") or "")
    return f"{family} {given}" if given else family


def _newborn_contact_from_mother(mother: PatientProfile, country: str):
    """Build a newborn `ContactInfo` seeded with the mother as the
    emergency contact (#1246). Direct telecom for the baby stays empty
    (a newborn cannot answer a phone); the mother's channels populate
    `emergency_contact_*` so downstream FHIR emit renders a
    `RelatedPerson` with `relationship = MTH` (Issue #3182).
    """
    from clinosim.types.patient import ContactInfo

    m_contact = getattr(mother, "contact", None) or ContactInfo()
    m_name = getattr(mother, "name", None)
    _family = _given = ""
    if m_name is not None:
        _family = str(getattr(m_name, "family_name", "") or "")
        _given = str(getattr(m_name, "given_name", "") or "")
        # Written name order from the country profile (Issue #3141; Issue
        # #2880 — the US contact read "Hsu Karen").
        _display_parts = country_profile(country).formats.name_parts(_family, _given)
        mother_name_text = " ".join(part for part in _display_parts if part)
    else:
        mother_name_text = ""
    emergency_phone = str(getattr(m_contact, "phone_mobile", "") or "") or str(
        getattr(m_contact, "phone_home", "") or ""
    )
    return ContactInfo(
        phone_home=str(getattr(m_contact, "phone_home", "") or ""),
        phone_mobile="",
        phone_primary=str(getattr(m_contact, "phone_home", "") or ""),
        email="",
        emergency_contact_name=mother_name_text,
        emergency_contact_phone=emergency_phone,
        emergency_contact_relationship="MTH" if (mother_name_text or emergency_phone) else "",
        # Issue #3599: the mother is a woman and the contact's name parts are hers.
        emergency_contact_sex="F" if (mother_name_text or emergency_phone) else "",
        emergency_contact_role="MTH" if (mother_name_text or emergency_phone) else "",
        emergency_contact_family_name=_family,
        emergency_contact_given_name=_given,
    )


def _build_newborn_patient(
    mother: PatientProfile,
    delivery_date: date,
    sex: str,
    snapshot_date: date | None = None,
    *,
    country: str,
    birth_order: int = 1,
) -> PatientProfile:
    """Build the newborn's PatientProfile — enough fields for the FHIR
    Patient emit to produce a valid resource (id, name, sex, DOB,
    household link inherited from mother, blood type inherited from
    mother ABO/Rh crossed with locale allele distribution).

    Household inheritance: babies live with the mother, so
    ``household_id`` mirrors the mother's. Family name is inherited.
    Given name (Issue #1247): empty within
    :data:`_NEWBORN_NAMING_WINDOW_DAYS` of birth (Japanese 戸籍法 window
    / US "Baby <family>" convention); sampled from the locale name pool
    afterwards. Requires ``snapshot_date`` — without it (test fixtures
    that predate this signature) the name stays empty, matching the
    pre-#1247 behaviour.

    Blood type inheritance (Issue #1581 Phase C.1): ABO phenotype is
    sampled from mother's phenotype crossed with the locale ABO
    allele frequencies (father-side draw). Rh factor is the same
    pattern with the locale d-allele frequency. Both derivations are
    deterministic SHA-based so they do not consume the master RNG
    and byte-identity across runs with the same seed is preserved.
    """
    from clinosim.modules.population.inheritance import (
        derive_newborn_blood_type,
        derive_newborn_rh_factor,
    )
    from clinosim.types.patient import Address, BaselineVitals, PersonName

    newborn_id = _newborn_patient_id(mother.patient_id, birth_order=birth_order)
    newborn_blood_type = derive_newborn_blood_type(
        newborn_id,
        getattr(mother, "blood_type", "A") or "A",
        country=country,
    )
    newborn_rh_factor = derive_newborn_rh_factor(
        newborn_id,
        getattr(mother, "rh_factor", "+") or "+",
        country=country,
    )
    given_entry: dict = {}
    if snapshot_date is not None and (snapshot_date - delivery_date).days > _NEWBORN_NAMING_WINDOW_DAYS:
        given_entry = _sample_newborn_given(newborn_id, sex, country)
    given = str(given_entry.get("kanji") or given_entry.get("name") or "")
    # Issue #1252 (N1): seed neonatal-specific `baseline_vitals` from
    # `perinatal.yaml::newborn.baseline_vitals` — term-newborn medians
    # (HR ~130 / BP ~68/40 / RR ~40) rather than the PatientProfile
    # adult defaults (HR 72 / BP 120/75 / RR 16). Same locale-config file
    # already carries every other newborn parameter (LOS / cesarean rate
    # / newborn conditions). Occupation defaults to the framework's
    # existing developmental-stage label "infant" (乳児 / Infant) rather
    # than the adult fallback "other" — same file, same section.
    _newborn_cfg = (load_perinatal_config() or {}).get("newborn") or {}
    _bv_cfg = _newborn_cfg.get("baseline_vitals") or {}
    baseline_vitals = BaselineVitals(
        temperature=float(_bv_cfg.get("temperature", 36.7)),
        heart_rate=int(_bv_cfg.get("heart_rate", 130)),
        systolic_bp=int(_bv_cfg.get("systolic_bp", 68)),
        diastolic_bp=int(_bv_cfg.get("diastolic_bp", 40)),
        respiratory_rate=int(_bv_cfg.get("respiratory_rate", 40)),
        spo2=float(_bv_cfg.get("spo2", 97)),
        reference_age_months=0,  # Issue #2988: set at birth, carried to each later visit's age
    )
    occupation = str(_newborn_cfg.get("occupation") or "infant")
    # Issue #1581 Phase C.1 / #3017 — the JP kana reading: the family
    # reading is a per-household property (同じ戸籍) taken from the mother;
    # the given reading is the newborn's own, from its name-pool entry.
    newborn_phonetic = _newborn_phonetic(mother, given_entry)
    # Issue #1699: route sampled newborn conditions into chronic vs perinatal.
    _newborn_persistent, _newborn_perinatal = _sample_newborn_conditions(
        mother.patient_id,
        delivery_date,
        _birth_data(mother, datetime.combine(delivery_date, datetime.min.time()), False)["gestational_age_days"],
    )
    return PatientProfile(
        patient_id=newborn_id,
        household_id=mother.household_id,
        name=PersonName(
            family_name=mother.name.family_name,
            given_name=given,
            phonetic=newborn_phonetic,
        ),
        age=0,
        sex=sex,
        date_of_birth=delivery_date,
        # Anthropometrics are age-appropriate infant defaults —
        # modules/population/reference_data/anthropometric_reference.yaml handles per-age
        # medians on emit; here we set the Layer-2 profile fallback
        # values so any consumer reading patient.height_cm / weight_kg
        # sees a plausible newborn. The birth weight / length are replaced by
        # the baby's own birth-day measurements once its birth encounter
        # exists (Issue #3667); these are the placeholder until then.
        height_cm=50.0,
        weight_kg=3.2,
        bmi=12.8,  # neonate BMI is not clinically meaningful but keeps the float non-zero
        blood_type=newborn_blood_type,
        rh_factor=newborn_rh_factor,
        baseline_vitals=baseline_vitals,
        occupation=occupation,
        # Newborn-specific demographic constants: single (never married) and
        # no employment status (not applicable to a newborn; "unemployed"
        # would say the newborn is seeking work, Issue #3658). Overrides the
        # PatientProfile dataclass defaults (``marital_status=""`` and
        # ``employment_status="retired"``) so downstream consumers reading
        # these fields for the newborn see clinically sensible values rather
        # than a schema fallback.
        marital_status="S",
        employment_status="",
        address=Address(**{k: v for k, v in vars(mother.address).items()}) if mother.address else Address(),
        # Issue #1246: newborns cannot be contacted directly (no personal
        # phone / email), so `Patient.telecom` stays empty — but every
        # real pediatric EHR carries the parent's phone as the emergency
        # contact so the baby is reachable via the guardian. Inherit the
        # mother's contact channels:
        #   * `phone_home` — household landline is shared (baby lives at
        #     the same address), so the number is copied verbatim.
        #   * `phone_mobile` / `email` — personal channels, left empty.
        #   * `emergency_contact_*` — mother's name + preferred phone,
        #     relationship = "MTH" (the delivery path is mother-only;
        #     father / other guardian is a follow-up scope).
        contact=_newborn_contact_from_mother(mother, country),
        preferred_language=mother.preferred_language,
        # Issue #1751: forward mother's race + ethnicity to the newborn
        # PatientProfile so the delivery-day Patient resource emits with
        # the us-core-race / us-core-ethnicity extensions. The audit at
        # p=10000 5y US found 80% of `-BABY` patients had `race=''`
        # because this construction path skipped the inheritance even
        # though PR #1588 added it to the PersonRecord shape. Empty
        # mother race → empty baby race (don't fabricate; honour the
        # `feedback_empty_vs_wrong_assertion` rule). `getattr` default
        # handles the duck-typed `_FakeMother` test stub without an
        # attribute (older tests predate the race / ethnicity shape).
        race=getattr(mother, "race", "") or "",
        ethnicity=getattr(mother, "ethnicity", "") or "",
        # Issue #1772: forward mother's insurance_type too. The
        # PatientProfile dataclass defaults ``insurance_type`` to
        # the JP sentinel ``"NHI_employee"`` because the field was
        # originally added for the JP cohort; without an explicit
        # forward here, US-cohort babies inherited the dataclass
        # default and 80% of -BABY patients in the audit emitted
        # with JP insurance (`NHI_employee`) even though their
        # mothers carried US insurance (`private_employer`,
        # `medicaid`, `uninsured`, …). Same `getattr` defensive
        # access pattern as race / ethnicity above.
        insurance_type=getattr(mother, "insurance_type", "") or "",
        # Issue #1699: Z38.0 (single liveborn admission dx) and perinatal
        # P-chapter codes (P07 preterm, P22 RDS, P59 jaundice) are
        # one-time episode codes — not chronic. They route to
        # ``perinatal_history`` instead. First-year chronic entries
        # (L20.9 atopic dermatitis) land on
        # ``chronic_conditions`` as before. Z38 remains on the delivery
        # Encounter.diagnosis via the ClinicalDiagnosis emit below, so
        # FHIR output preserves the birth lineage without stamping it
        # as an active indefinite problem-list item.
        chronic_conditions=_newborn_persistent,
        perinatal_history=[
            ChronicCondition(code="Z38.0", onset_date=delivery_date),
            *_newborn_perinatal,
        ],
    )


def _maternal_vital_times(admission: datetime, discharge: datetime, cesarean: bool) -> list[datetime]:
    """When a delivery admission records the mother's vitals (Issue #3007):
    ``first_day_offsets_hours`` after admission over the first 24 hours,
    then each ``later_day_hours`` clock hour until discharge
    (``perinatal.yaml`` ``maternal_vitals``)."""
    cfg = (load_perinatal_config() or {}).get("maternal_vitals") or {}
    offsets = (cfg.get("first_day_offsets_hours") or {}).get("cesarean" if cesarean else "vaginal") or []
    times = [admission + timedelta(hours=float(h)) for h in offsets]
    first_day_end = admission + timedelta(hours=24)
    day = first_day_end.date()
    while day <= discharge.date():
        for hour in cfg.get("later_day_hours") or []:
            at = datetime.combine(day, datetime.min.time()) + timedelta(hours=int(hour))
            if first_day_end <= at < discharge:
                times.append(at)
        day += timedelta(days=1)
    return sorted(at for at in times if admission <= at < discharge)


def _maternal_vitals(
    patient: PatientProfile,
    encounter_id: str,
    admission: datetime,
    discharge: datetime,
    cesarean: bool,
    nurse_id: str,
    bp_override: dict | None = None,
) -> list:
    """The mother's vital signs over the delivery admission (Issue #3007):
    a full set at each ``_maternal_vital_times`` time, derived from a
    healthy postpartum physiological state through the shared vitals
    derivation. Drawn from a sub-RNG keyed on the encounter, so no shared
    stream moves. ``bp_override`` (a complication's effect, Issue #3662) sets
    the blood pressure of the sets up to its ``until`` time from its own
    sub-seed; every other value of the set is the healthy one."""
    from clinosim.modules.observation.avpu import avpu_from_state
    from clinosim.modules.physiology.engine import derive_observed_vitals
    from clinosim.types.clinical import PhysiologicalState
    from clinosim.types.encounter import VitalSignRecord

    rng = determinism.default_rng(text_seed(f"maternal-vitals|{encounter_id}"))
    state = PhysiologicalState()
    out = []
    for at in _maternal_vital_times(admission, discharge, cesarean):
        raw = derive_observed_vitals(state, patient.baseline_vitals, at, rng)
        if bp_override is not None and at < bp_override["until"]:
            raw["systolic_bp"], raw["diastolic_bp"] = bp_override["draw"](at)
        count("avpu.caller.perinatal")
        out.append(
            VitalSignRecord(
                timestamp=at,
                temperature_celsius=round(raw["temperature"], 1),
                heart_rate=int(round(raw["heart_rate"])),
                systolic_bp=int(round(raw["systolic_bp"])),
                diastolic_bp=int(round(raw["diastolic_bp"])),
                respiratory_rate=int(round(raw["respiratory_rate"])),
                spo2=round(raw["spo2"], 1),
                consciousness_level=avpu_from_state(state, "", (at.date() - admission.date()).days, rng),
                measured_by=nurse_id,
                data_source="manual",
            )
        )
    return out


def _maternal_adl(patient: PatientProfile, admission: datetime, discharge: datetime, cesarean: bool) -> list:
    """The mother's Barthel assessment on each hospital day of the delivery
    stay, admission date to discharge date (Issue #3665): the
    ``maternal_adl.<mode>.barthel_by_day`` target of the day, within the
    per-item ceiling of any staged chronic functional condition. No random
    draw."""
    from clinosim.simulator.adl_ceiling import barthel_item_caps
    from clinosim.simulator.vitals_pipeline import barthel_assessment

    targets = (
        (load_perinatal_config().get("maternal_adl") or {}).get("cesarean" if cesarean else "vaginal") or {}
    ).get("barthel_by_day") or []
    if not targets:
        return []
    caps = barthel_item_caps(patient)
    ceiling = sum(caps.values())
    first = admission.date()
    return [
        barthel_assessment(min(int(targets[min(day, len(targets) - 1)]), ceiling), caps, first + timedelta(days=day))
        for day in range((discharge.date() - first).days + 1)
    ]


def _estimated_blood_loss_ml(encounter_id: str, cesarean: bool) -> int:
    """The delivery's estimated blood loss in mL (Issue #3663): normal around
    the mode's ``delivery_outcome.ebl_ml`` mean, clamped to its band. Drawn
    from a sub-seed keyed on the encounter, so no shared stream moves."""
    band = ((load_perinatal_config().get("delivery_outcome") or {}).get("ebl_ml") or {})[
        "cesarean" if cesarean else "vaginal"
    ]
    rng = determinism.default_rng(text_seed(f"delivery-ebl|{encounter_id}"))
    value = float(rng.normal(float(band["mean"]), float(band["sd"])))
    return int(round(max(float(band["min"]), min(float(band["max"]), value))))


def _gestational_days(mother: PatientProfile, delivered_at: datetime) -> int | None:
    """The delivery date minus the LMP of the pregnancy period that delivers on
    it; ``None`` when no period gives an LMP. No random draw."""
    delivery_day = delivered_at.date()
    gestational_days: int | None = None
    for period in getattr(mother, "state_periods", None) or []:
        if getattr(period, "state_type", "") != "pregnancy":
            continue
        lmp = (getattr(period, "metadata", None) or {}).get("lmp")
        lmp_day = date.fromisoformat(str(lmp)[:10]) if lmp else None
        if lmp_day is not None and lmp_day <= delivery_day and period.is_active_at(delivery_day):
            gestational_days = (delivery_day - lmp_day).days
    return gestational_days


def _applicable_complications(
    rows: list[dict[str, Any]], codes: list[str], gestational_days: int | None, is_cesarean: bool
) -> list[str]:
    """The drawn complication ``codes`` that fit this delivery (Issue #3661).

    A row of ``perinatal.yaml complications.bernoulli_draws`` may restrict its
    code to a gestational age (``gestational_weeks_below``) and to delivery
    modes (``modes``). A code with no row, or a row without a restriction,
    applies. A gestational-age restriction cannot be met when the record has
    no gestational age. Pure filter: no random draw.
    """
    by_code = {str(r.get("code") or ""): r for r in rows}
    mode = "cesarean" if is_cesarean else "vaginal"
    kept: list[str] = []
    for code in codes:
        row = by_code.get(code) or {}
        below = row.get("gestational_weeks_below")
        if below is not None and (gestational_days is None or gestational_days >= float(below) * 7):
            continue
        modes = row.get("modes")
        if modes and mode not in modes:
            continue
        kept.append(code)
    return kept


def _birth_data(mother: PatientProfile, delivered_at: datetime, cesarean: bool) -> dict[str, Any]:
    """What the mother's record says about the birth, for the newborn's H&P
    (Issue #3245): ``gestational_age_days`` (the delivery date minus the LMP of
    the pregnancy period that delivers on it; ``None`` when no period gives an
    LMP), ``delivery_mode``, ``maternal_age`` and the mother's chronic
    condition codes. No random draw."""
    return {
        "gestational_age_days": _gestational_days(mother, delivered_at),
        "delivery_mode": "cesarean" if cesarean else "vaginal",
        "maternal_age": age_at_measurement(mother, delivered_at)[0],
        "maternal_condition_codes": [c.code for c in getattr(mother, "chronic_conditions", None) or [] if c.code],
    }


def _delivery_stay_cut_at(config: object | None, planned_discharge: datetime) -> datetime | None:
    """The end of the snapshot day when the delivery stay is still open at it, else None (Issue #4631, AD-32).

    The stay is open when its planned discharge is after the snapshot day, the
    test the stay of a known disease (``inpatient._record_discharge``) and of an
    unknown condition use. Without a configured snapshot day no stay is cut.
    """
    snapshot_date = getattr(config, "snapshot_date", None) if config is not None else None
    if isinstance(snapshot_date, date):
        snapshot_date = snapshot_date.isoformat()
    snapshot_dt = snapshot_end_of_day(snapshot_date if isinstance(snapshot_date, str) else None)
    if snapshot_dt is not None and planned_discharge > snapshot_dt:
        return snapshot_dt
    return None


def _drop_after_snapshot(rec: CIFPatientRecord, snapshot_dt: datetime) -> None:
    """Keep of a delivery record only what is dated by the end of the snapshot day (Issue #4631).

    The orders, vital signs, laboratory results, administrations, assessments and
    procedures of a stay still open at the snapshot, the same cut of a known
    disease's stay in ``inpatient._record_discharge``. It runs before and after the
    post-encounter stage, whose newborn enrichers date their own items.
    """
    rec.orders = [o for o in rec.orders if o.ordered_datetime <= snapshot_dt]
    rec.vital_signs = [v for v in rec.vital_signs if v.timestamp <= snapshot_dt]
    rec.lab_results = [r for r in rec.lab_results if r.result_datetime <= snapshot_dt]
    rec.medication_administrations = [
        m for m in rec.medication_administrations if (m.actual_datetime or m.scheduled_datetime) <= snapshot_dt
    ]
    rec.adl_assessments = [a for a in rec.adl_assessments if a.date <= snapshot_dt.date()]
    rec.procedures, rec.rehab_sessions, rec.intake_output_records = cut_open_stay_at_snapshot(
        snapshot_dt, rec.procedures, rec.rehab_sessions, rec.intake_output_records
    )


def _open_delivery_stay(records: list[CIFPatientRecord], snapshot_dt: datetime) -> None:
    """Leave the mother's and the newborn's encounters in progress, with no discharge or later item.

    The delivery stay is built to its planned end; this is the cut the stay of a
    known disease gets in ``inpatient._record_discharge`` and the stay of an
    unknown condition in ``unknown_condition._simulate_unknown_condition``: the
    encounter is in progress without a discharge, the discharge prescription is
    not yet issued, and nothing after the snapshot day is kept. Draws nothing.
    """
    for rec in records:
        for enc in rec.encounters:
            enc.status = EncounterStatus.IN_PROGRESS
            enc.discharge_datetime = None
            enc.discharge_disposition = ""  # not yet discharged
            enc.discharging_physician_id = ""
        rec.discharge_prescription = None
        _drop_after_snapshot(rec, snapshot_dt)
    count("simulator.snapshot.delivery_open_stay")


def simulate_delivery_encounter(
    patient: PatientProfile,
    visit_date: datetime,
    roster: StaffRoster,
    rng: np.random.Generator,
    country: str,
    config: SimulatorConfig | None = None,
    hospital_ops: dict | None = None,
    # Issue #1564 Phase 1: when provided, the freshly-built newborn
    # ``PatientProfile`` is also promoted to a long-lived ``PersonRecord``
    # on this registry so later aging / pediatric-calendar work can see
    # the baby. ``None`` keeps the existing behaviour (newborn exists
    # only as a one-shot delivery-admission entity), used by tests that
    # exercise the perinatal builder in isolation.
    population_registry: object | None = None,
) -> list[CIFPatientRecord]:
    """Build the delivery encounter chain: mother's IMP encounter +
    (Slice 2) the newborn's Patient + IMP Encounter + Z38.0.

    Returns a list so the caller (``simulator/engine.py`` delivery
    dispatch) can extend ``patient_records`` with every record the
    delivery produced. Slice-2 emits exactly two records: mother
    then newborn. If newborn Patient generation ever becomes
    optional (e.g. Z37.1 stillbirth), the list shape lets us return
    just the mother without breaking the caller.

    Mother-side shape:
      * ``class = "inpatient"``, admission_datetime = ``visit_date``,
        discharge_datetime = ``visit_date + LOS`` (LOS from
        ``perinatal.yaml.encounter.length_of_stay_days.{jp|us}``).
      * ``admission_diagnosis_code = "O80"`` (WHO ICD-10 single
        spontaneous delivery) is also the ``discharge_diagnosis_code``;
        ``secondary_diagnosis_codes = ["Z37.0"]`` (single liveborn,
        mother-side outcome of delivery; Issue #3913).
      * One Procedure with the JP/US billing code from
        ``perinatal.yaml.procedure``.

    Newborn-side shape (Slice 2):
      * ``class = "inpatient"``, admission_datetime = delivery
        datetime, discharge_datetime = mother's discharge datetime
        (well-baby discharges with mother by convention).
      * ``admitSource = born``, ``partOf = <mother's delivery
        encounter>`` (FHIR mother→baby link).
      * ``discharge_diagnosis_code = "Z38.0"`` (single liveborn, born
        in hospital, delivered without mention of caesarean section).
      * Newborn Patient resource on the sibling patient list —
        ``household_id`` inherited from mother.
    """
    cfg = load_perinatal_config()
    enc_cfg = cfg.get("encounter") or {}
    proc_cfg = cfg.get("procedure") or {}

    # ── Cesarean-section roll (session 98 F7 — Incr 1.5) ─────────────
    # Real-world share: US 32.1 %, JP 20.4 %. Pre-fix all deliveries
    # emitted as O80 (spontaneous vaginal), which produced 100 %
    # vaginal cohorts — clinically unrealistic. Roll per-mother via
    # a dedicated sub-RNG (isolated from the main rng cursor so
    # activating this feature is byte-neutral for any non-perinatal
    # patient).
    cs_cfg = cfg.get("cesarean") or {}
    cs_prob = float(cs_cfg["probability"][country_slot(country)])
    cs_rng = determinism.default_rng(newborn_seed(f"cesarean|{patient.patient_id}"))
    is_cesarean = float(cs_rng.random()) < cs_prob
    count("perinatal.delivery.cesarean" if is_cesarean else "perinatal.delivery.vaginal")

    dept = resolve_department(enc_cfg.get("department") or "obstetrics_gynecology", hospital_ops)

    # ── Mother-side delivery encounter ───────────────────────────────
    # Issue #1317: when the roll picks cesarean, prefer the
    # ``cesarean.visit_reason`` override so the encounter's
    # chief_complaint matches the O82 admission diagnosis and CPT 59510
    # procedure. Falls back to the vaginal-delivery visit_reason when
    # the cesarean block does not override.
    _reason_cfg = enc_cfg.get("visit_reason") or {}
    if is_cesarean:
        _cs_reason_cfg = cs_cfg.get("visit_reason") or {}
        if _cs_reason_cfg:
            _reason_cfg = _cs_reason_cfg
    encounter = create_inpatient_encounter(
        patient.patient_id,
        visit_date,
        chief_complaint=_reason_cfg.get("en") or "Delivery",
        department_id=dept,
        visit_number=0,
    )
    ja_reason = _reason_cfg.get("ja") or ""
    if ja_reason:
        encounter.chief_complaint_ja = ja_reason
    encounter.encounter_type = EncounterType.INPATIENT
    encounter.status = EncounterStatus.COMPLETED
    # Issue #3686: admitted in labor, before the delivery (the encounter id,
    # derived from the delivery time above, and every sub-seed keyed on it
    # stay as they were). The procedure, the newborn's admission and the
    # delivery-time orders are anchored on ``visit_date``, the delivery.
    labor_hours = float(
        (enc_cfg.get("labor_hours_before_delivery") or {}).get("cesarean" if is_cesarean else "vaginal") or 0
    )
    encounter.admission_datetime = visit_date - timedelta(hours=labor_hours)
    if is_cesarean:
        cs_los = int(cs_cfg["length_of_stay_days"][country_slot(country)])
        los_days = cs_los
    else:
        los_days = int(enc_cfg["length_of_stay_days"][country_slot(country)])
    encounter.discharge_datetime = visit_date + timedelta(days=los_days)

    staff = assign_staff("rounds", dept, roster, rng)
    encounter.attending_physician_id = staff.get("attending_physician", FALLBACK_PHYSICIAN_ID)
    _assign_perinatal_bed(encounter, "maternity", hospital_ops, f"maternity-bed|{patient.patient_id}")
    finalize_encounter(
        encounter, admit_source=AdmitSource.OUTP, disposition=DischargeDisposition.HOME, priority=ActPriority.R
    )

    if is_cesarean:
        admit_dx = str(cs_cfg.get("admission_diagnosis_code") or "O82")
    else:
        admit_dx = str(enc_cfg.get("admission_diagnosis_code") or "O80")
    # Z37.0 (single liveborn — outcome) applies to both delivery modes; ICD-10
    # does not sub-divide Z37 by mode. It is a secondary diagnosis of the
    # mother's record, never the principal or the sole one (ICD-10-CM Official
    # Guidelines I.C.15.b.5; Issue #3913).
    outcome_dx = str(enc_cfg.get("outcome_diagnosis_code") or "Z37.0")

    # Issue #1285: surface pre-sampled pregnancy complications on the
    # delivery encounter. `_pregnancy_lifecycle_events` (population/
    # engine.py) samples per-pregnancy Bernoulli complications at
    # conception (from `perinatal.yaml::complications.bernoulli_draws`)
    # and stores them on the pregnancy `TemporalStatePeriod.metadata`.
    # The delivery encounter reads them back and renders them as:
    #   * secondary working_diagnoses entries — FHIR emit picks these
    #     up as secondary Conditions attached to the delivery encounter
    #     (same shape used by in-hospital complication tracking, see
    #     ``simulator/engine.py::_record_complication_on_active_encounter``);
    #   * additional ground_truth_diseases entries on the ConditionEvent
    #     so downstream consumers see the actual clinical burden.
    # Aborted pregnancies never reach this builder, so no O-chapter
    # complication codes leak into an abortion event.
    complications: list[str] = []
    for period in getattr(patient, "state_periods", []) or []:
        if getattr(period, "state_type", "") != "pregnancy":
            continue
        if getattr(period, "outcome", "") == "aborted":
            continue
        meta = getattr(period, "metadata", {}) or {}
        pd = meta.get("planned_delivery_date")
        # Match this delivery to its own pregnancy period. A patient can
        # accumulate multiple periods across sim years — pick the one
        # whose planned_delivery_date matches visit_date.
        if isinstance(pd, date) and pd == visit_date.date():
            complications = [str(c) for c in (meta.get("complications") or []) if c]
            break

    # Issue #3661: keep only the complications that fit this delivery (a
    # preterm-delivery code needs a preterm gestational age, obstructed labor
    # a cesarean). The draws were made at conception; this is a pure filter.
    gestational_days = _gestational_days(patient, visit_date)
    complications = _applicable_complications(
        (cfg.get("complications") or {}).get("bernoulli_draws") or [], complications, gestational_days, is_cesarean
    )
    # A complicated delivery is not "uncomplicated": the first complication is
    # the principal diagnosis (ICD convention) and the rest are working
    # diagnoses; O80 / O82 stand only for an uncomplicated delivery.
    if complications:
        admit_dx, secondary = complications[0], complications[1:]
    else:
        secondary = []

    working_diagnoses: list[dict] = []
    for code in secondary:
        working_diagnoses.append(
            {
                "disease_id": code,
                "onset_day": 0,
                "onset_datetime": visit_date.isoformat(),
            }
        )

    # The stay's principal obstetric code (O80 / O82, or the first
    # complication) is also its discharge diagnosis; the outcome of delivery
    # follows as a secondary diagnosis.
    clinical_diagnosis = encounter_diagnosis(
        admit_dx,
        country,
        discharge_code=admit_dx,
        working_diagnoses=working_diagnoses,
        secondary_diagnosis_codes=[outcome_dx],
    )
    condition_event = ConditionEvent(
        condition_id=f"COND-{patient.patient_id}-DELIVERY",
        condition_type=("mixed" if complications else "perinatal_delivery"),
        ground_truth_diseases=[outcome_dx, *complications],
    )

    from clinosim.types.procedure import ProcedureRecord

    if is_cesarean:
        cs_proc = cs_cfg.get("procedure") or {}
        proc_code_jp = str(cs_proc.get("jp_code") or "")
        proc_code_us = str(cs_proc.get("us_code") or "")
        proc_duration_min = int(cs_proc.get("duration_minutes") or 60)
        proc_anesthesia = str(cs_proc.get("anesthesia") or "")
    else:
        proc_code_jp = str(proc_cfg.get("jp_code") or "")
        proc_code_us = str(proc_cfg.get("us_code") or "")
        proc_duration_min = int(proc_cfg.get("duration_minutes") or 90)
        # Vaginal delivery: labour analgesia (epidural or none) is not
        # modelled, so the record states no anesthesia type (Issue #3257).
        proc_anesthesia = str(proc_cfg.get("anesthesia") or "")
    proc_code = country_procedure_code(country, {"k-codes": proc_code_jp, "cpt": proc_code_us})
    procedure = ProcedureRecord(
        procedure_id=f"PROC-{patient.patient_id}-DELIVERY-{encounter.encounter_id[:8]}",
        patient_id=patient.patient_id,
        encounter_id=encounter.encounter_id,
        procedure_type="delivery",
        procedure_code=proc_code,
        procedure_code_jp=proc_code_jp,
        procedure_code_us=proc_code_us,
        start_datetime=visit_date,
        end_datetime=visit_date + timedelta(minutes=proc_duration_min),
        primary_surgeon_id=encounter.attending_physician_id,
        anesthesia_type=proc_anesthesia,
        estimated_blood_loss_ml=_estimated_blood_loss_ml(encounter.encounter_id, is_cesarean),
    )
    procedure.sync_duration()  # Issue #4622: a cesarean lasts its own 60 minutes, not the 90-minute default

    # Issue #1285: the cesarean intraoperative medication bundle and the Issue
    # #1336 vaginal intrapartum bundle are reference data (perinatal.yaml
    # cesarean.intraoperative_orders / vaginal.intrapartum_orders, Issue #4199;
    # sources and timing anchors are commented there). Pure deterministic
    # emission, no RNG consumption.
    orders: list = []
    if is_cesarean:
        from clinosim.types.encounter import Order, OrderStatus

        _attending = encounter.attending_physician_id
        # Postop analgesic: the country's drug, or the allergy substitute
        # when the mother's allergies rule it out (perinatal.yaml
        # cesarean.postop_analgesic, Issue #3184).
        _analgesic_cfg = cs_cfg["postop_analgesic"]
        _analgesic_key = _analgesic_cfg["by_country"][country_slot(country)]
        _substitute_key = _analgesic_cfg["allergy_substitute"]
        _analgesic = _analgesic_cfg["drugs"][_analgesic_key]
        _substitute = _analgesic_cfg["drugs"][_substitute_key]
        if _analgesic_key != _substitute_key and allergy_blocked(
            patient,
            _analgesic["name"],
            encounter_id=encounter.encounter_id,
            timestamp=visit_date,
            substituted_with=_substitute["name"],
        ):
            _analgesic = _substitute
        _analgesic_sfx = str(_analgesic["order_suffix"])
        _cs_ord_specs: list[tuple[str, str, str, str, float, str, str, timedelta]] = [
            # (id_suffix, display_name, intent_en, intent_ja, dose, unit, route, timing_delta)
            (
                r["id_suffix"],
                r["drug"],
                t(f"perinatal_intent.{r['intent_key']}", "en"),
                t(f"perinatal_intent.{r['intent_key']}", "ja"),
                r["dose"],
                r["unit"],
                r["route"],
                timedelta(minutes=r["offset_minutes"]),
            )
            for r in load_delivery_order_sets()["cesarean"]
        ] + [
            # Issue #1315 / #2924: the postop analgesic chosen above.
            (
                _analgesic_sfx,
                str(_analgesic["name"]),
                t(f"perinatal_intent.{_analgesic_sfx}", "en"),
                t(f"perinatal_intent.{_analgesic_sfx}", "ja"),
                float(_analgesic["dose"]),
                str(_analgesic["unit"]),
                str(_analgesic["route"]),
                timedelta(minutes=60),
            ),
        ]
        for _sfx, _name, _intent_en, _intent_ja, _dose, _unit, _route, _delta in _cs_ord_specs:
            orders.append(
                Order(
                    order_id=f"ORD-{encounter.encounter_id}-{_sfx}-01",
                    encounter_id=encounter.encounter_id,
                    patient_id=patient.patient_id,
                    order_type=OrderType.MEDICATION,
                    display_name=_name,
                    urgency="stat",
                    clinical_intent=_intent_en,
                    clinical_intent_ja=_intent_ja,
                    ordered_datetime=visit_date + _delta,
                    ordered_by=_attending,
                    status=OrderStatus.PLACED,
                    dose_quantity=_dose,
                    dose_unit=_unit,
                    frequency="once",
                    frequency_per_day=1,
                    route=_route,
                    duration_days=1,
                )
            )
    else:
        from clinosim.types.encounter import Order, OrderStatus

        _vd_attending = encounter.attending_physician_id
        _vd_ord_specs: list[tuple[str, str, str, str, float, str, str, timedelta]] = [
            # (id_suffix, display_name, intent_en, intent_ja, dose, unit, route, timing_delta)
            (
                r["id_suffix"],
                r["drug"],
                t(f"perinatal_intent.{r['intent_key']}", "en"),
                t(f"perinatal_intent.{r['intent_key']}", "ja"),
                r["dose"],
                r["unit"],
                r["route"],
                timedelta(minutes=r["offset_minutes"]),
            )
            for r in load_delivery_order_sets()["vaginal"]
        ]
        for _sfx, _name, _intent_en, _intent_ja, _dose, _unit, _route, _delta in _vd_ord_specs:
            orders.append(
                Order(
                    order_id=f"ORD-{encounter.encounter_id}-{_sfx}-01",
                    encounter_id=encounter.encounter_id,
                    patient_id=patient.patient_id,
                    order_type=OrderType.MEDICATION,
                    display_name=_name,
                    urgency="routine",
                    clinical_intent=_intent_en,
                    clinical_intent_ja=_intent_ja,
                    ordered_datetime=visit_date + _delta,
                    ordered_by=_vd_attending,
                    status=OrderStatus.PLACED,
                    dose_quantity=_dose,
                    dose_unit=_unit,
                    frequency="continuous" if _unit == "mL/h" else "once",
                    frequency_per_day=24 if _unit == "mL/h" else 1,
                    route=_route,
                    duration_days=1,
                )
            )

    # Issue #3662: what a kept complication leaves in the record (vital signs,
    # laboratory results, drug orders), from perinatal.yaml complications.effects.
    from clinosim.simulator import _perinatal_complications as _cx

    _cx_effects = _cx.effects_for(cfg, complications)
    _cx_labs = _cx.lab_orders(
        _cx_effects,
        patient=patient,
        encounter=encounter,
        country=country,
        ordered_by=encounter.attending_physician_id,
    )
    _cx_drugs = _cx.drug_orders(
        _cx_effects,
        patient=patient,
        encounter=encounter,
        delivered_at=visit_date,
        allowed=lambda drug: (
            not allergy_blocked(patient, drug, encounter_id=encounter.encounter_id, timestamp=visit_date)
        ),
    )
    orders.extend(_cx_drugs)
    orders.extend(_cx_labs)

    # Issue #1313: postpartum discharge prescription. Real delivery
    # encounters (vaginal + cesarean both) send the mother home on a
    # short-course analgesic bundle. Pre-fix ``discharge_prescription``
    # was ``None`` for every delivery encounter, so narrative CIF
    # documents rendered "No discharge medications" for O80 / O82
    # deliveries — a silent gap contradicting standard postpartum
    # care. The intraop bundle (Cefazolin / Bupivacaine / Fentanyl /
    # Ondansetron / Oxytocin / Ketorolac|Acetaminophen) is administered
    # during surgery and lives in ``medication_administrations`` +
    # per-encounter ``orders``; it does NOT belong in discharge_
    # medications (the patient does not take Bupivacaine home). Instead
    # emit a small, clinically-real postpartum take-home bundle here.
    #
    # Content follows ACOG / ASA postpartum analgesia guidelines
    # (Acetaminophen + Ibuprofen multimodal; opioid step-up reserved
    # for breakthrough pain and NOT emitted at the routine-discharge
    # level to avoid over-prescribing signal in downstream analytics).
    # C-section adds a 3-5 day scheduled NSAID course; vaginal
    # delivery is PRN-only. Both locales share the same drug set —
    # names localise via the drug_ja fields already present in the
    # locale/*/code_mapping_drug.yaml files.
    _mother_rx_items: list[dict] = [
        {
            "drug_name": "Acetaminophen",
            "drug_name_ja": drug_display("Acetaminophen", "ja") or "",
            "dose": "500mg",
            "route": "PO",
            "frequency": "q6h PRN",
            "duration_days": 7,
        },
        {
            "drug_name": "Ibuprofen",
            "drug_name_ja": drug_display("Ibuprofen", "ja") or "",
            "dose": "400mg",
            "route": "PO",
            "frequency": "tid" if is_cesarean else "q6h PRN",
            "duration_days": 5 if is_cesarean else 3,
        },
    ]
    # Issue #2924: an item the mother's allergies rule out is not prescribed.
    _mother_rx_items = [
        item
        for item in _mother_rx_items
        if not allergy_blocked(
            patient,
            str(item["drug_name"]),
            encounter_id=encounter.encounter_id,
            timestamp=encounter.discharge_datetime or visit_date,
        )
    ]
    # Issue #3012: each item within the country's label dose (JP ibuprofen
    # 200 mg, at most three doses a day).
    from clinosim.modules.order.label_dose import within_label

    for item in _mother_rx_items:
        _labelled, item["frequency"] = within_label(
            f"{item['drug_name']} {item['dose']}", str(item["frequency"]), country
        )
        item["dose"] = _labelled[len(str(item["drug_name"])) :].strip()
    # Issue #3463: the mother's maintenance home medications go on after the
    # delivery (28 days, structured dose/route/frequency), so the discharge
    # summary does not report them stopped and later visits agree with it.
    from clinosim.simulator.outpatient import home_medication_continuation_items

    _mother_rx_items += home_medication_continuation_items(
        patient,
        encounter,
        encounter.discharge_datetime or visit_date,
        exclude_drugs=frozenset(str(i["drug_name"]) for i in _mother_rx_items),
    )
    from clinosim.types.encounter import PrescriptionRecord as _PrescriptionRecord

    _mother_discharge_rx = _PrescriptionRecord(
        prescription_id=f"RX-{patient.patient_id}-DELIVERY",
        patient_id=patient.patient_id,
        prescriber_id=encounter.attending_physician_id,
        issue_date=encounter.discharge_datetime or visit_date,
        items=_mother_rx_items,
    )

    # Issue #2607: the intrapartum / intraoperative bundle is given at its
    # ordered time (the order times above are the administration anchors).
    from clinosim.modules.order.placed_order_mar import administrations_for, stable_nurse

    _bundle_nurse = stable_nurse(roster, encounter.encounter_id, ward=encounter.ward_id or "", department=dept)
    # Every order lies inside the stay (the admission is in labor, Issue
    # #3686), so each is given at its ordered time.
    _bundle_mars = [
        m
        for o in orders
        if o.order_type == OrderType.MEDICATION
        for m in administrations_for(o, [o.ordered_datetime], _bundle_nurse)
    ]

    attach_orders(orders, encounter)  # every encounter kind links its orders the same way
    mother_record = CIFPatientRecord(
        patient=patient,
        # Issue #2995: the home medications at admission, for the admission H&P.
        home_medications_at_admission=list(patient.current_medications),
        encounters=[encounter],
        orders=orders,
        medication_administrations=_bundle_mars,
        vital_signs=_maternal_vitals(
            patient,
            encounter.encounter_id,
            encounter.admission_datetime,
            encounter.discharge_datetime or visit_date,
            is_cesarean,
            _bundle_nurse,
            _cx.bp_override(_cx_effects, encounter.encounter_id, encounter.admission_datetime),
        ),
        adl_assessments=_maternal_adl(
            patient, encounter.admission_datetime, encounter.discharge_datetime or visit_date, is_cesarean
        ),
        lab_results=[o.result for o in _cx_labs if o.result is not None],
        procedures=[procedure],
        condition_event=condition_event,
        clinical_diagnosis=clinical_diagnosis,
        discharge_prescription=_mother_discharge_rx,
        physiological_states=[],
        # Issue #3661: the structured facts of the delivery, read by the notes.
        extensions={
            "delivery": {
                "mode": "cesarean" if is_cesarean else "vaginal",
                "gestational_age_days": gestational_days,
                "complication_codes": list(complications),
                "estimated_blood_loss_ml": procedure.estimated_blood_loss_ml,
            }
        },
    )

    # ── Newborn-side chain (Slice 2 — Issue #957 Tier-3-B follow-up) ─
    # Per-mother sub-RNG for newborn sex (isolated from calendar RNG
    # so activating newborn emission does not shift any other patient's
    # stream).
    baby_rng = determinism.default_rng(newborn_seed(patient.patient_id))
    baby_sex = "M" if float(baby_rng.random()) < 0.514 else "F"  # ~51.4% male at birth (JP MHLW / US CDC)
    delivery_date = visit_date.date()
    # Issue #1247: pass snapshot_date so `_build_newborn_patient` decides
    # given-name assignment (empty within 14 days of birth per JP 戸籍法,
    # sampled from the locale name pool afterwards). `config.snapshot_date`
    # is a `date` (or None on test paths without a config).
    _snap = getattr(config, "snapshot_date", None) if config is not None else None
    if isinstance(_snap, str):
        try:
            _snap = date.fromisoformat(_snap[:10])
        except ValueError:
            _snap = None
    # Issue #1758: disambiguate ``POP-NNN-BABY`` for multi-parity mothers.
    # Count existing registered newborns on the shared registry whose id
    # already matches the mother's -BABY pattern; the next delivery is
    # one past that count. Without a registry (test fixtures invoking the
    # builder in isolation) birth_order stays 1 — collisions only happen
    # for multi-parity mothers running through the full population loop,
    # which always carries a registry.
    _birth_order = 1
    if population_registry is not None and hasattr(population_registry, "persons"):
        _mother_pid = patient.patient_id
        _bare = f"{_mother_pid}-BABY"
        _prefix = f"{_mother_pid}-"
        for _existing_pid in population_registry.persons:
            if _existing_pid == _bare or (
                _existing_pid.startswith(_prefix) and _existing_pid.endswith("-BABY") and _existing_pid != _bare
            ):
                _birth_order += 1
    newborn = _build_newborn_patient(
        patient,
        delivery_date,
        baby_sex,
        snapshot_date=_snap,
        country=country,
        birth_order=_birth_order,
    )

    # Issue #1564 Phase 1: promote the newborn to a long-lived
    # ``PersonRecord`` on the shared population registry when the caller
    # provided one. Scaffold only — the pediatric calendar does not yet
    # fire visits for the registered newborn (follow-up PR). Resolves
    # the mother's `PersonRecord` from the registry so the newborn joins
    # the correct household. When the mother is not registered (test
    # fixtures that build a `PatientProfile` directly without going
    # through population generation), registration is skipped silently.
    if population_registry is not None:
        from clinosim.modules.population.engine import PopulationRegistry
        from clinosim.modules.population.newborn import register_newborn as _register_newborn

        assert isinstance(population_registry, PopulationRegistry), (
            "population_registry must be a PopulationRegistry when provided"
        )
        _mother_record = population_registry.persons.get(patient.patient_id)
        if _mother_record is not None:
            _register_newborn(population_registry, _mother_record, newborn, config=config)
            # The birth record's profile was built before registration assigned
            # the identity; copy it over (and align insurance_type with the
            # enrollment, as the activator does) so the delivery-day Patient
            # gets a Coverage even if the baby is never seen again.
            _registered = population_registry.persons.get(newborn.patient_id)
            _identity = getattr(_registered, "identity", None)
            if _identity is not None:
                newborn.identity = _identity
                _enrollment = _identity.current_enrollment()
                if _enrollment is not None and _enrollment.category:
                    newborn.insurance_type = _enrollment.category

    newborn_encounter = create_inpatient_encounter(
        newborn.patient_id,
        visit_date,
        chief_complaint=t("encounter_intent.newborn_inborn", "en"),
        department_id=dept,
        visit_number=0,
    )
    newborn_encounter.chief_complaint_ja = t("encounter_intent.newborn_inborn", "ja")
    newborn_encounter.encounter_type = EncounterType.INPATIENT
    newborn_encounter.status = EncounterStatus.COMPLETED
    # Newborn stays with mother — same LOS.
    newborn_encounter.discharge_datetime = visit_date + timedelta(days=los_days)
    # FHIR mother→baby link via Encounter.partOf on the newborn's encounter.
    newborn_encounter.admit_source_encounter_id = encounter.encounter_id
    newborn_encounter.attending_physician_id = encounter.attending_physician_id
    _assign_perinatal_bed(newborn_encounter, "nursery", hospital_ops, f"nursery-bed|{newborn.patient_id}")
    finalize_encounter(
        newborn_encounter, admit_source=AdmitSource.BORN, disposition=DischargeDisposition.HOME, priority=ActPriority.R
    )

    # Issue #3667: the birth weight and length are the baby's own birth-day
    # measurements, those of its body-weight / height Observations (the same
    # function, so they agree by construction), not a constant profile default.
    from clinosim.modules.population.encounter_anthropometry import encounter_anthropometrics

    _birth_anthro = encounter_anthropometrics(
        newborn, newborn_encounter.encounter_id, newborn_encounter.admission_datetime, country
    )
    newborn.height_cm = _birth_anthro["height_cm"]
    newborn.weight_kg = _birth_anthro["weight_kg"]
    newborn.bmi = _birth_anthro["bmi"]
    if population_registry is not None:
        _registered_baby = population_registry.persons.get(newborn.patient_id)
        if _registered_baby is not None:
            _registered_baby.bmi = newborn.bmi

    # Issue #1581 audit — write the birth admission to the newborn's
    # ``PersonRecord.hospitalization_history`` + ``last_encounter_id`` +
    # ``last_discharge_date`` so a readmission check against this child
    # sees that they have in fact been admitted. Previously the newborn's
    # Layer-1 inpatient-history fields stayed at their dataclass defaults
    # (empty list / None / None), making "退院後は他市民と同一管理" break
    # on the first readmission-aware event. ``_mother_record`` is non-
    # None here when the perinatal path is driven through the engine's
    # population registry — test fixtures that bypass the registry get
    # the pre-#1581 behaviour (newborn exists in CIF records but not in
    # ``population.persons``).
    if population_registry is not None and _mother_record is not None:
        from clinosim.types.population import HospitalizationSummary as _HospitalizationSummary

        _nb_person = population_registry.persons.get(newborn.patient_id)
        if _nb_person is not None:
            _admission_date = visit_date.date()
            _planned_discharge = (visit_date + timedelta(days=los_days)).date()
            # Issue #4636: a stay still open at the snapshot has no discharge to record. As for a
            # known disease (``helpers._deactivate_to_layer1``) ``last_discharge_date`` is not set and the
            # summary carries the admission date where the discharge date would be.
            _stay_open_at = _delivery_stay_cut_at(config, visit_date + timedelta(days=los_days))
            _discharge_date = _admission_date if _stay_open_at is not None else _planned_discharge
            _recorded_los = (_stay_open_at.date() - _admission_date).days if _stay_open_at is not None else los_days
            _nb_person.hospitalization_history.append(
                _HospitalizationSummary(
                    encounter_id=newborn_encounter.encounter_id,
                    disease_id="newborn_birth",
                    admission_date=_admission_date,
                    discharge_date=_discharge_date,
                    los_days=max(1, _recorded_los),
                    outcome="discharged",
                    discharge_diagnoses=["Z38.0"],
                    discharge_medications=[],
                    was_readmission=False,
                )
            )
            _nb_person.last_encounter_id = newborn_encounter.encounter_id
            # Issue #2168: the newborn joins the simulated population the
            # day after the birth stay ends; the stay itself (including
            # birth-dose vaccines) belongs to this birth encounter. A stay still open
            # at the snapshot has not ended by it: the day after the snapshot day.
            if _stay_open_at is None:
                _nb_person.last_discharge_date = _discharge_date
                _nb_person.enrolled_from = _discharge_date + timedelta(days=1)
            else:
                _nb_person.enrolled_from = _stay_open_at.date() + timedelta(days=1)
            _nb_person.has_visited_hospital = True
            _nb_person.visit_count = max(1, _nb_person.visit_count + 1)

    # Z38.0: single liveborn, born in hospital, without cesarean
    # Issue #3669: every other sampled perinatal condition is a diagnosis of
    # the birth encounter too (the mother's complications use the same shape).
    newborn_diagnosis = encounter_diagnosis(
        "Z38.0",
        country,
        working_diagnoses=[
            {"disease_id": c.code, "onset_day": 0, "onset_datetime": visit_date.isoformat()}
            for c in newborn.perinatal_history
            if c.code != "Z38.0"
        ],
    )
    newborn_condition_event = ConditionEvent(
        condition_id=f"COND-{newborn.patient_id}-BIRTH",
        condition_type="newborn_birth",
        ground_truth_diseases=["Z38.0"],
    )

    newborn_record = CIFPatientRecord(
        patient=newborn,
        # Issue #3245: the birth data the mother's delivery gives the newborn's
        # record (gestational age from the pregnancy period's LMP, the mode of
        # delivery, the mother's age and chronic conditions); the birth weight
        # and length are the newborn profile's own.
        extensions={"newborn": {"birth": _birth_data(patient, visit_date, is_cesarean)}},
        home_medications_at_admission=[],  # Issue #2995: a newborn takes nothing at home
        encounters=[newborn_encounter],
        orders=[],
        vital_signs=[],
        lab_results=[],
        procedures=[],
        condition_event=newborn_condition_event,
        clinical_diagnosis=newborn_diagnosis,
        discharge_prescription=None,
        physiological_states=[],
    )

    records = [mother_record, newborn_record]

    # Issue #4631 (AD-32): a stay whose planned discharge is after the snapshot day
    # is still open at it, as for a known disease and an unknown condition.
    _open_at = _delivery_stay_cut_at(config, visit_date + timedelta(days=los_days))
    if _open_at is not None:
        _open_delivery_stay(records, _open_at)

    # POST_ENCOUNTER stage — session-98 F3 follow-up. Delivery + newborn
    # inpatient encounters previously skipped the enricher stage,
    # producing 4 IMP encounters / p=1000 (2 Z37.0 mothers + 2 Z38.0
    # newborns) with ZERO Compositions in the extended verify. Documents
    # / nursing / ADL / I/O are the exact EHR-record integrity signals a
    # downstream reader expects on ANY inpatient stay; birth admissions
    # are physically real inpatient stays. Guarded on ``config is not
    # None`` for test parity (the enricher stage requires config.country).
    if config is not None:
        from clinosim.simulator.enrichers import POST_ENCOUNTER, run_stage
        from clinosim.types.enricher import EnricherContext

        # Runtime callers always pass the concrete SimulatorConfig instance via
        # `simulator/engine.py::simulate`; unit tests may pass a stand-in, hence
        # the `getattr` for the seed.
        _seed = int(getattr(config, "random_seed", 0))
        for _rec in records:
            count("enricher.context.post_encounter.perinatal")
            run_stage(
                POST_ENCOUNTER,
                EnricherContext(
                    config=config,
                    master_seed=_seed,
                    records=[_rec],
                    roster=roster,
                ),
            )
            # Issue #4631: the stage's own outputs (a document, a culture, a state)
            # end at the snapshot too, as after the post-encounter stage of a known disease.
            if _open_at is not None:
                from clinosim.modules.hai import cut_at_snapshot

                cut_at_snapshot(_rec, _open_at)
                cut_open_stay_course_at_snapshot(_rec, _open_at)
                _drop_after_snapshot(_rec, _open_at)

    return records


def _epds_score_weights(cutoff: int, max_score: int, negative_ratio: float, positive_ratio: float) -> list[float]:
    """Unnormalised weight of each EPDS total score ``0..max_score``: below
    the cutoff ``(s + 1) * negative_ratio**s``, from it ``positive_ratio**(s -
    cutoff)``. Built by repeated multiplication, so it is bit-identical on
    every platform."""
    weights: list[float] = []
    power = 1.0
    for s in range(cutoff):
        weights.append((s + 1) * power)
        power *= negative_ratio
    power = 1.0
    for _ in range(cutoff, max_score + 1):
        weights.append(power)
        power *= positive_ratio
    return weights


def epds_screening_cutoff(country: str) -> int | None:
    """The EPDS total score at or above which a screen is positive in
    ``country`` (``perinatal.yaml`` ``postpartum_depression_screen``); None
    when the country has no screen configured."""
    entry = (load_perinatal_config().get("postpartum_depression_screen") or {}).get(country.lower())
    return int(entry["cutoff"]) if entry else None


def sample_epds_score(encounter_id: str, country: str) -> int | None:
    """The Edinburgh Postnatal Depression Scale total score (0-30) of a
    postpartum visit (Issue #3751), or None when ``country`` has no screen
    configured.

    The share at or above the country's cutoff is its configured positive
    rate; the score within each side follows the configured shape. Drawn from
    a sub-RNG of the encounter id, so no other stream moves.
    """
    cfg = load_perinatal_config().get("postpartum_depression_screen") or {}
    entry = cfg.get(country.lower())
    if not entry:
        return None
    cutoff = int(entry["cutoff"])
    top = int(cfg.get("max_score", 30))
    weights = _epds_score_weights(cutoff, top, float(cfg["negative_ratio"]), float(cfg["positive_ratio"]))
    rng = determinism.default_rng(epds_screening_seed(encounter_id))
    positive = float(rng.random()) < float(entry["positive_rate"])
    lo, hi = (cutoff, top) if positive else (0, cutoff - 1)
    window = weights[lo : hi + 1]
    point = float(rng.random()) * sum(window)
    acc = 0.0
    for offset, weight in enumerate(window):
        acc += weight
        if point < acc:
            return lo + offset
    return hi
