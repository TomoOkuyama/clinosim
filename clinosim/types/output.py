"""CIF (Clinosim Intermediate Format) output types."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from clinosim.types.clinical import (
    ClinicalDiagnosis,
    ClinicalDocument,
    ConditionEvent,
    PhysiologicalState,
)
from clinosim.types.encounter import (
    ADLAssessment,
    Encounter,
    ImmunizationRecord,
    IntakeOutputRecord,
    MedicationAdministration,
    NursingRiskAssessment,
    Order,
    OrderResult,
    PrescriptionRecord,
    VitalSignRecord,
)
from clinosim.types.family_history import FamilyMemberHistoryRecord
from clinosim.types.microbiology import MicrobiologyResult
from clinosim.types.patient import HomeMedication, PatientProfile
from clinosim.types.procedure import ProcedureRecord, RehabSession

# Version of the shape of the CIF files (``cif/metadata.json`` and the per-encounter
# records). An integer, independent of ``clinosim_version`` and of the narrative
# ``manifest.json``. Bump it when a reader written for the previous version would
# misread a file: a field removed, renamed or changed in meaning. An additive optional
# field that readers ignore does not bump it. Spec: ``clinosim/modules/output/SPEC.md``
# ("CIF schema version").
CIF_SCHEMA_VERSION = 1


@dataclass
class CIFMetadata:
    """Metadata of a CIF dataset: the clinosim version, the CIF schema version, when it was generated, the random
    seed and
    the country."""

    clinosim_version: str = ""
    cif_schema_version: int = CIF_SCHEMA_VERSION
    generation_timestamp: datetime = field(default_factory=datetime.now)
    random_seed: int = 0
    country: str = ""
    hospital_scale: str = ""
    simulation_period_start: date | None = None
    simulation_period_end: date | None = None
    snapshot_date: str | None = None  # YYYY-MM-DD; current-state cutoff
    total_patients: int = 0  # distinct patients across the records
    total_records: int = 0  # CIF record files (one per encounter episode)
    llm_mode: str = "none"


@dataclass
class CIFPatientRecord:
    """Complete patient record for CIF. Contains ALL data layers."""

    patient: PatientProfile = field(default_factory=PatientProfile)
    encounters: list[Encounter] = field(default_factory=list)
    orders: list[Order] = field(default_factory=list)
    vital_signs: list[VitalSignRecord] = field(default_factory=list)
    lab_results: list[OrderResult] = field(default_factory=list)

    # Condition & diagnosis (AD-28)
    condition_event: ConditionEvent = field(default_factory=ConditionEvent)
    clinical_diagnosis: ClinicalDiagnosis = field(default_factory=ClinicalDiagnosis)
    complications_occurred: list[dict[str, Any] | str] = field(default_factory=list)
    """Adverse events / mid-admission complications recorded during the stay.

    Schema (2026-09-22, Phase 1a): each entry is a dict of shape
    ``{"name": str, "onset_day": int | None, "onset_datetime": str | None,
    "source": str}`` where ``onset_day`` is 0-indexed calendar days from
    admission (matches ``ClinicalDiagnosis.working_diagnoses[i].onset_day``
    and ``NarrativeContext.day_index``) and ``source`` is one of
    ``"daily_loop"`` / ``"in_hospital_new_disease"`` / ``"lab_derived"`` /
    ``"scenario_forced"`` / ``"legacy"``.

    Backward compat: the type annotation retains ``str`` so pre-Phase-1
    CIF JSON files (v0.6.x releases and older dataset artefacts) still
    load. Downstream reads MUST route through ``normalize_complication``
    (``clinosim.modules.clinical_course.complications``) which coerces both str and
    dict forms to the canonical dict shape. Producers should ALWAYS
    write the dict form.
    """
    procedures: list[ProcedureRecord] = field(default_factory=list)
    rehab_sessions: list[RehabSession] = field(default_factory=list)
    documents: list[ClinicalDocument] = field(default_factory=list)  # ClinicalDocument stubs (text="" in Stage 1)
    medication_administrations: list[MedicationAdministration] = field(default_factory=list)
    intake_output_records: list[IntakeOutputRecord] = field(default_factory=list)
    adl_assessments: list[ADLAssessment] = field(default_factory=list)
    nursing_risk_assessments: list[NursingRiskAssessment] = field(default_factory=list)
    immunizations: list[ImmunizationRecord] = field(default_factory=list)
    family_history: list[FamilyMemberHistoryRecord] = field(default_factory=list)  # AD-55 Base (codes only)
    code_status: str = ""  # AD-55 Base: SNOMED resuscitation-status code (codes only)
    care_level: str = ""  # AD-55 Base: JP 要介護度 (jp-care-level code; JP only)
    microbiology: list[MicrobiologyResult] = field(default_factory=list)  # AD-55 Base (codes only)
    discharge_prescription: PrescriptionRecord | None = None
    # Issue #2995: the patient's home medications when the stay began (the
    # list the admission medication reconciliation reads). ``patient`` is the
    # patient's profile at the end of the simulation, whose
    # ``current_medications`` later encounters replace; the admission H&P
    # and the HPI read this snapshot. Issue #3262: ED and outpatient records
    # carry the list at the start of the visit too. ``None`` for CIF
    # written before it existed. Issue #4577: the CIF writer writes this list
    # (``medication_timeline.medications_of_record``) as the record's
    # ``patient.current_medications``.
    home_medications_at_admission: list[HomeMedication] | None = None
    icu_transferred: bool = False
    # Issue #3551: the airway threshold was crossed and the patient had decided
    # against intubation, so none was performed.
    airway_declined: bool = False
    # C5-22 (imaging chain closure): day (0-indexed LOS day) at
    # which the patient was transferred to ICU. -1 when no transfer. Used
    # by `_fhir_encounter._build_class_history` to emit FHIR
    # Encounter.classHistory segments (ward → ICU transition point).
    icu_transferred_day: int = -1
    # Issue #3555: the hospital day (0-based) the patient moved back to the ward
    # from the ICU (the same clock-time convention as ``icu_transferred_day``).
    # None while the patient was still in the ICU at discharge or death, and
    # for a stay with no ICU transfer.
    icu_discharge_day: int | None = None
    deceased: bool = False
    death_day: int | None = None

    # Readmission tracking
    is_readmission: bool = False
    prior_encounter_id: str | None = None
    readmission_number: int = 0  # 0 = first admission, 1 = first readmission

    # Hidden state (for validation/debugging, not exported to clinical formats)
    physiological_states: list[PhysiologicalState] = field(default_factory=list)

    # Opt-in module data (AD-55/AD-56). Base data uses typed fields above; modules
    # write under extensions[<module_name>] so they never edit this core type.
    extensions: dict[str, Any] = field(default_factory=dict)

    # cleanup (g.3): typed views onto `orders` filtered by
    # `Order.order_type`. `orders` is still the mixed source of truth
    # (backwards-compat with 30+ callers); these views are read-only
    # convenience for new code so it does not have to inline
    # `for o in record.orders: if o.order_type == X` at every call site.
    # Matches FHIR emit-side type separation (MedicationRequest / ServiceRequest
    # category=lab / ServiceRequest category=imaging).

    @property
    def medication_orders(self) -> list[Order]:
        return [o for o in self.orders if _order_type_value(o) == "medication"]

    @property
    def lab_orders(self) -> list[Order]:
        return [o for o in self.orders if _order_type_value(o) == "lab"]

    @property
    def imaging_orders(self) -> list[Order]:
        return [o for o in self.orders if _order_type_value(o) == "imaging"]


def _order_type_value(order: Any) -> str:
    """Extract Order.order_type value robustly (Enum, str, or dict fallback)."""
    ot = getattr(order, "order_type", None)
    if ot is None and isinstance(order, dict):
        ot = order.get("order_type", "")
    # Enum objects expose `.value`; strings fall through to the `str(ot or "")` path.
    if ot is not None and hasattr(ot, "value"):
        return str(ot.value)
    return str(ot or "")


@dataclass
class CIFDataset:
    """The whole simulation output held in memory before it is written as CIF files: metadata, patient records, hospital
    staff roster and hospital configuration."""

    metadata: CIFMetadata = field(default_factory=CIFMetadata)
    patients: list[CIFPatientRecord] = field(default_factory=list)
    hospital_roster: list = field(default_factory=list)  # list[StaffMember]
    hospital_config: dict = field(default_factory=dict)  # ops yaml content


def distinct_patient_count(records: list[CIFPatientRecord]) -> int:
    """Number of distinct patients in ``records`` (a patient has one record per
    encounter episode, so this is not ``len(records)``)."""
    return len({r.patient.patient_id for r in records})
