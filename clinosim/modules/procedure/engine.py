"""Procedure engine — surgical and procedural workflow simulation.

Generates procedure events (surgery, bedside procedures) with timing,
team assignment, complications, and physiological state changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.codes import data_table
from clinosim.codes.procedures import (
    bedside_procedures,
    country_procedure_code,
    procedure_duration,
    procedure_implants,
    procedure_specimens,
)
from clinosim.countries import country_slot
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.locale.loader import load_care_practice, load_code_mapping
from clinosim.modules.disease import known_disease_ids
from clinosim.modules.encounter import known_condition_ids
from clinosim.modules.procedure._bedside_thresholds import (
    BEDSIDE_DURATION_MEAN_MIN,
    BEDSIDE_DURATION_MIN_MIN,
    BEDSIDE_DURATION_STD_MIN,
    BEDSIDE_HOURS_OFFSET_EXPONENTIAL_MEAN,
    BEDSIDE_HOURS_OFFSET_MIN,
    BEDSIDE_SEVERITY_MILD_MULTIPLIER,
    BEDSIDE_SEVERITY_MODERATE_MULTIPLIER,
    BEDSIDE_SEVERITY_MULTIPLIER_FALLBACK,
    BEDSIDE_SEVERITY_SEVERE_MULTIPLIER,
)
from clinosim.modules.procedure._rehab_thresholds import (
    REHAB_IMPROVED_MIN_POD,
    REHAB_PAIN_BASE_SCORE,
    REHAB_PAIN_DECAY_PER_POD,
    REHAB_PAIN_FAIR_PARTICIPATION_THRESHOLD,
    REHAB_PAIN_MAX_SCORE,
    REHAB_PAIN_MIN_SCORE,
    REHAB_PAIN_STD,
    REHAB_PHASE_EARLY_MAX_POD,
    REHAB_PHASE_MID_MAX_POD,
    REHAB_REFUSAL_PROBABILITY,
    REHAB_SESSION_START_HOUR,
    REHAB_SKIP_DAY_PROBABILITY,
    REHAB_START_POD,
)
from clinosim.modules.procedure._surgery_thresholds import (
    ASA_AGE_HIGH_THRESHOLD,
    ASA_AGE_LOW_THRESHOLD,
    ASA_BASE_CLASS,
    ASA_COMORBIDITY_HIGH_THRESHOLD,
    ASA_COMORBIDITY_LOW_THRESHOLD,
    ASA_HIGH_CLASS,
    ASA_LOW_CLASS,
    DEFAULT_EBL_MEAN_ML,
    DEFAULT_EBL_STD_ML,
    DEFAULT_SURGERY_DURATION_MEAN_MIN,
    DEFAULT_SURGERY_DURATION_STD_MIN,
    EBL_ANEMIA_LIFT_DIVISOR,
    EBL_ANEMIA_LIFT_THRESHOLD_ML,
    EBL_MAJOR_BLEED_PERFUSION_PENALTY,
    EBL_MAJOR_BLEED_THRESHOLD_ML,
    EBL_MIN_ML,
    INTRAOP_ANESTHESIA_HYPOTENSION_PROBABILITY,
    INTRAOP_EBL_BLEEDING_MULTIPLIER,
    INTRAOP_EXCESSIVE_BLEEDING_PROBABILITY,
    SPINAL_ANESTHESIA_PROBABILITY_WHEN_ALLOWED,
    SURGERY_DURATION_MIN_MIN,
    SURGERY_INFLAMMATION_LIFT,
    SURGERY_VOLUME_LIFT,
)
from clinosim.modules.procedure.details import procedure_details
from clinosim.types.procedure import ProcedureRecord, RehabSession

__all__ = ["ProcedureRecord", "RehabSession"]


def _hours_to_surgery(proc_data: dict, country: str, rng: np.random.Generator) -> float:
    """Hours from admission to incision: one normal draw.

    Uses the disease YAML's ``procedure.time_to_surgery.<us|japan>``
    (``mean_hours`` / ``sd_hours``) when present (Issue #2067), otherwise the
    country defaults. The floor is the country default floor, lowered to half
    the declared mean for emergent / same-day pathways (acute SDH ~3 h,
    elective TKA ~3 h); YAMLs that declare the defaults draw identically.
    """
    # Issue #3142: the country default (locale/<cc>/care_practice.yaml).
    default = load_care_practice(country).time_to_surgery_hours
    mean, sd, floor = default.mean, default.sd, default.floor
    declared = (proc_data.get("time_to_surgery") or {}).get(country_slot(country, scheme="legacy_japan"))
    if declared:
        mean = float(declared.get("mean_hours", mean))
        sd = float(declared.get("sd_hours", sd))
        floor = min(floor, mean / 2)
    return max(floor, float(rng.normal(mean, sd)))


def choose_by_probability(options: list[dict[str, Any]], rng: np.random.Generator) -> dict[str, Any]:
    """One of ``options`` by one ``rng.random()`` draw (Issue #4501): the first
    option whose cumulative ``probability`` exceeds the draw; the last option
    states none and takes the rest (``protocol_blocks.ProcedureAlternative``)."""
    draw = rng.random()
    cumulative = 0.0
    for option in options[:-1]:
        cumulative += float(option["probability"])
        if draw < cumulative:
            return option
    return options[-1]


def procedure_alternative(alternatives: list[dict[str, Any]], rng: np.random.Generator) -> tuple[str, str, list[str]]:
    """The operation drawn among the protocol's ``procedure.alternatives``
    (Issue #4501): its type, procedure-code mapping key and implants. One draw
    for the operation, and a second only when it has an ``implant_choice``."""
    chosen = choose_by_probability(alternatives, rng)
    choice = chosen.get("implant_choice")
    if choice:
        implants = [str(choose_by_probability(choice, rng)["implant"])]
    else:
        implants = [str(i) for i in chosen.get("implants") or []]
    return str(chosen["type"]), str(chosen["procedure_mapping_key"]), implants


def simulate_surgery(
    patient: Any,
    disease_id: str,
    encounter_id: str,
    admission_time: datetime,
    protocol: Any,
    rng: np.random.Generator,
    country: str,
    surgeon_id: str = "",
    anesthesiologist_id: str = "",
    operating_rooms: int = 2,
    overrides: dict[str, Any] | None = None,
) -> tuple[ProcedureRecord, dict[str, float]]:
    """Simulate a surgical procedure. Returns the record and state impacts.

    The operation is the protocol's ``procedure`` (merged with the diagnosis
    ``overrides``), or one drawn among its ``alternatives`` (hip fracture: ORIF
    or hemiarthroplasty).
    """
    proc_data = protocol.procedure if hasattr(protocol, "procedure") and protocol.procedure else {}
    # Issue #3258: the operation the stay's diagnosis calls for
    # (``procedure.by_diagnosis``) replaces the protocol's default one.
    proc_data = {**proc_data, **(overrides or {})}
    override_key = proc_data.get("procedure_mapping_key")

    hours_to_surgery = _hours_to_surgery(proc_data, country, rng)

    surgery_start = admission_time + timedelta(hours=hours_to_surgery)

    # Duration
    dur_config = proc_data.get(
        "typical_duration_minutes",
        {"mean": DEFAULT_SURGERY_DURATION_MEAN_MIN, "sd": DEFAULT_SURGERY_DURATION_STD_MIN},
    )
    duration = int(
        max(
            SURGERY_DURATION_MIN_MIN,
            rng.normal(
                dur_config.get("mean", DEFAULT_SURGERY_DURATION_MEAN_MIN),
                dur_config.get("sd", DEFAULT_SURGERY_DURATION_STD_MIN),
            ),
        )
    )

    # Anesthesia
    anesthesia = proc_data.get("anesthesia", "spinal or general")
    if "spinal" in anesthesia:
        anesthesia_type = "spinal" if rng.random() < SPINAL_ANESTHESIA_PROBABILITY_WHEN_ALLOWED else "general"
    else:
        anesthesia_type = "general"

    # ASA class
    age = patient.age if hasattr(patient, "age") else 75
    n_conditions = len(patient.chronic_conditions) if hasattr(patient, "chronic_conditions") else 1
    asa = ASA_BASE_CLASS
    if n_conditions >= ASA_COMORBIDITY_LOW_THRESHOLD or age >= ASA_AGE_LOW_THRESHOLD:
        asa = ASA_LOW_CLASS
    if n_conditions >= ASA_COMORBIDITY_HIGH_THRESHOLD and age >= ASA_AGE_HIGH_THRESHOLD:
        asa = ASA_HIGH_CLASS

    # EBL
    ebl_config = proc_data.get("estimated_blood_loss_ml", {"mean": DEFAULT_EBL_MEAN_ML, "sd": DEFAULT_EBL_STD_ML})
    ebl = int(
        max(
            EBL_MIN_ML,
            rng.normal(ebl_config.get("mean", DEFAULT_EBL_MEAN_ML), ebl_config.get("sd", DEFAULT_EBL_STD_ML)),
        )
    )

    # Intraop complications
    intraop_comps = []
    if rng.random() < INTRAOP_EXCESSIVE_BLEEDING_PROBABILITY:
        intraop_comps.append("excessive_bleeding")
        ebl = int(ebl * INTRAOP_EBL_BLEEDING_MULTIPLIER)
    if rng.random() < INTRAOP_ANESTHESIA_HYPOTENSION_PROBABILITY:
        intraop_comps.append("anesthesia_hypotension")

    # Procedure type
    if override_key:
        proc_type = str(proc_data.get("type", "surgery"))
        proc_code_jp = load_code_mapping("procedure", "JP")[override_key]
        proc_code_us = load_code_mapping("procedure", "US")[override_key]
        implants = [str(i) for i in proc_data.get("implants") or []]
    elif proc_data.get("alternatives"):
        # Issue #4501: one of the protocol's alternative operations (hip
        # fracture: ORIF or hemiarthroplasty), drawn here from the stay's stream.
        count("procedure.alternative.chosen")
        proc_type, mapping_key, implants = procedure_alternative(proc_data["alternatives"], rng)
        proc_code_jp = load_code_mapping("procedure", "JP")[mapping_key]
        proc_code_us = load_code_mapping("procedure", "US")[mapping_key]
    else:
        # Read procedure codes from disease YAML
        proc_type = proc_data.get("type", "surgery").split("/")[0].strip().split(" or ")[0].strip()
        proc_code_jp = proc_data.get("procedure_code_jp", "")
        proc_code_us = proc_data.get("procedure_code_us", "")
        # Issue #3406: the protocol's own list, else what the procedure type leaves by definition.
        implants = [str(i) for i in proc_data.get("implants") or procedure_implants(str(proc_type))]

    # Primary code for this country
    proc_code = country_procedure_code(country, {"k-codes": proc_code_jp, "cpt": proc_code_us})

    # Surgical approach from disease YAML (protocol.procedure.approach)
    approach_map = proc_data.get("approach", {}) or {}
    approach = approach_map.get(proc_type, "") if isinstance(approach_map, dict) else str(approach_map)

    # Metadata (SNOMED category / body site), outcome, location
    meta = _PROCEDURE_METADATA.get(proc_type) or _PROCEDURE_METADATA["surgery"]
    or_number = int(rng.integers(1, max(2, operating_rooms + 1)))
    location_id = f"loc-or-{or_number}"
    # Issue #3549: the side of a paired-site operation, from the stay's stream.
    site = procedure_details(str(proc_type), encounter_id, rng, disease_id)

    record = ProcedureRecord(
        procedure_id=f"PROC-{patient.patient_id}-001",
        patient_id=patient.patient_id,
        encounter_id=encounter_id,
        procedure_type=proc_type,
        procedure_code=proc_code,
        procedure_code_jp=proc_code_jp,
        procedure_code_us=proc_code_us,
        start_datetime=surgery_start,
        end_datetime=surgery_start + timedelta(minutes=duration),
        duration_minutes=duration,
        primary_surgeon_id=surgeon_id,
        anesthesiologist_id=anesthesiologist_id,
        anesthesia_type=anesthesia_type,
        asa_class=asa,
        estimated_blood_loss_ml=ebl,
        implants_used=implants,
        intraop_complications=intraop_comps,
        preop_diagnosis=disease_id,
        postop_diagnosis=disease_id,
        approach=approach,
        # Issue #3284: the tissue a resection sends to pathology (catalog data,
        # no draw).
        specimens_sent=list(procedure_specimens(proc_type)),
        category_code=meta.category_code,
        outcome_code=_derive_outcome(intraop_comps),
        complication_codes=_map_complications(intraop_comps),
        location_id=location_id,
        body_site_code=site.body_site_code or meta.body_site_code,
        laterality=site.laterality,
        access_site=site.access_site,
        target_vessel=site.target_vessel,
    )

    # State impacts from surgery
    state_impacts: dict[str, float] = {}
    # Blood loss → anemia
    if ebl > EBL_ANEMIA_LIFT_THRESHOLD_ML:
        state_impacts["anemia_level"] = ebl / EBL_ANEMIA_LIFT_DIVISOR
    # Fluid administration
    state_impacts["volume_status"] = SURGERY_VOLUME_LIFT
    # Inflammation from tissue trauma
    state_impacts["inflammation_level"] = SURGERY_INFLAMMATION_LIFT
    # Excessive bleeding → perfusion impact
    if ebl > EBL_MAJOR_BLEED_THRESHOLD_ML:
        state_impacts["perfusion_status"] = EBL_MAJOR_BLEED_PERFUSION_PENALTY

    return record, state_impacts


# ============================================================
# SNOMED CT codes used by this module (resolved via clinosim.codes at output time)
# ============================================================
# SNOMED CT category / outcome sentinels, complication map, and the
# per-procedure_type metadata table all live in
# `clinosim/codes/data/procedure-snomed-metadata.yaml`. The module-level aliases below preserve the historical
# Python names so every call site (`simulate_surgery`,
# `generate_bedside_procedures`, `_map_complications`, `_derive_outcome`)
# stays unchanged.
#
# feedback FB-F8: SNOMED 103693007 is inactive; active 386053000
# "Evaluation procedure" replaces it (cycle 8 extension). The replacement
# is applied in the yaml.


@cache
def _procedure_snomed_metadata() -> dict[str, Any]:
    """Load the procedure-SNOMED metadata authority yaml."""
    return data_table("procedure-snomed-metadata")


def _sct_category(key: str) -> str:
    return str((_procedure_snomed_metadata().get("category") or {}).get(key) or "")


def _sct_outcome(key: str) -> str:
    return str((_procedure_snomed_metadata().get("outcome") or {}).get(key) or "")


_SCT_CATEGORY_SURGICAL = _sct_category("surgical")
_SCT_CATEGORY_DIAGNOSTIC = _sct_category("diagnostic")
_SCT_CATEGORY_THERAPEUTIC = _sct_category("therapeutic")

_SCT_OUTCOME_SUCCESS = _sct_outcome("success")
_SCT_OUTCOME_PARTIAL = _sct_outcome("partial")
_SCT_OUTCOME_UNSUCCESS = _sct_outcome("unsuccess")


# Complication key → SNOMED code.
def _complication_sct_from_yaml() -> dict[str, str]:
    raw = _procedure_snomed_metadata().get("complications", {}) or {}
    return {str(k): str(v) for k, v in raw.items()}


_COMPLICATION_SCT: dict[str, str] = _complication_sct_from_yaml()


# ============================================================
# Procedure metadata table
# ============================================================
# Maps procedure_type → FHIR Procedure category + body site (SNOMED).
# Used by both simulate_surgery and generate_bedside_procedures to populate
# the structural FHIR fields.
@dataclass(frozen=True)
class ProcedureMeta:
    """Coding metadata of a procedure type: the SNOMED CT category code and, when it applies, the
    body-site code.
    """

    category_code: str  # SNOMED category
    body_site_code: str = ""  # SNOMED body site (empty if n/a)


def _procedure_metadata_from_yaml() -> dict[str, ProcedureMeta]:
    raw = _procedure_snomed_metadata()
    cat_map: dict[str, str] = {str(k): str(v) for k, v in (raw.get("category") or {}).items()}
    out: dict[str, ProcedureMeta] = {}
    for key, row in (raw.get("procedures", {}) or {}).items():
        if not isinstance(row, dict):
            continue
        cat_key = str(row.get("category") or "")
        out[str(key)] = ProcedureMeta(
            category_code=cat_map.get(cat_key, ""),
            body_site_code=str(row.get("body_site") or ""),
        )
    return out


_PROCEDURE_METADATA: dict[str, ProcedureMeta] = _procedure_metadata_from_yaml()


def _derive_outcome(complications: list[str]) -> str:
    """Derive SNOMED outcome code from complication list."""
    if not complications:
        return _SCT_OUTCOME_SUCCESS
    # Anesthesia hypotension / minor bleeding → partially successful
    return _SCT_OUTCOME_PARTIAL


def _map_complications(intraop_comps: list[str]) -> list[str]:
    """Map internal complication keys → SNOMED codes."""
    return [_COMPLICATION_SCT[c] for c in intraop_comps if c in _COMPLICATION_SCT]


# ============================================================
# Bedside / routine inpatient procedures
# ============================================================

# (procedure_type, CPT, K-code, name_en, name_ja, anesthesia) — built from the
# procedure catalog (codes/data/clinosim-procedure-catalog.yaml, Issue #2263).
_BEDSIDE_PROCEDURES: list[tuple[str, str, str, str, str, str]] = [
    (
        str(e["type"]),
        str(e.get("cpt") or ""),
        str(e.get("k_code") or ""),
        str(e["name"]["en"]),
        str(e["name"]["ja"]),
        str(e["anesthesia"]),
    )
    for e in bedside_procedures()
]

# Procedure dispatch per disease / ED condition, from
# reference_data/procedure_rules.yaml (Issue #2525): `bedside_rules` draw from
# the encounter RNG; `isolated_rules` (Issue #939 — PCI, pacemaker, craniotomy,
# ileus tube, bowel resection) are dispatched in a second loop, also from the
# encounter RNG.
_ProcedureRules = list[tuple[list[str], list[tuple[str, float]]]]


class _Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diseases: list[str] = Field(min_length=1)
    procedures: dict[str, float] = Field(min_length=1)

    @field_validator("diseases")
    @classmethod
    def _known_diseases(cls, diseases: list[str]) -> list[str]:
        # Matching is exact, so an unknown id would never fire (Issue #2526).
        known = {*known_disease_ids(), *known_condition_ids()}
        unknown = sorted(set(diseases) - known)
        if unknown:
            raise ValueError(f"procedure_rules.yaml: unknown disease / ED condition ids {unknown}")
        return diseases

    @field_validator("procedures")
    @classmethod
    def _known_procedures(cls, procedures: dict[str, float]) -> dict[str, float]:
        known = {p[0] for p in _BEDSIDE_PROCEDURES}
        unknown = sorted(set(procedures) - known)
        if unknown:
            raise ValueError(f"procedure_rules.yaml: unknown procedures {unknown}")
        bad = sorted(k for k, v in procedures.items() if not 0.0 <= v <= 1.0)
        if bad:
            raise ValueError(f"procedure_rules.yaml: probabilities outside [0, 1] for {bad}")
        return procedures


class _TransfusionRule(BaseModel):
    """Diseases whose stay transfuses red cells when a hemoglobin result falls below the trigger."""

    model_config = ConfigDict(extra="forbid")

    diseases: list[str] = Field(min_length=1)
    hemoglobin_below_g_dl: float = Field(gt=0.0)
    shock_index_at_or_above: float | None = Field(default=None, gt=0.0)
    shock_window_hours: float | None = Field(default=None, gt=0.0)

    @model_validator(mode="after")
    def _window_needs_shock_index(self) -> _TransfusionRule:
        if (self.shock_window_hours is None) != (self.shock_index_at_or_above is None):
            raise ValueError("procedure_rules.yaml: shock_index_at_or_above and shock_window_hours go together")
        return self

    @field_validator("diseases")
    @classmethod
    def _known_diseases(cls, diseases: list[str]) -> list[str]:
        known = {*known_disease_ids(), *known_condition_ids()}
        unknown = sorted(set(diseases) - known)
        if unknown:
            raise ValueError(f"procedure_rules.yaml: unknown disease ids in transfusion_rules {unknown}")
        return diseases


class _TransfusionRules(BaseModel):
    """The ``transfusion_rules`` block of procedure_rules.yaml."""

    model_config = ConfigDict(extra="forbid")

    delay_minutes: int = Field(ge=0)
    rules: list[_TransfusionRule]


class _ProcedureRulesConfig(BaseModel):
    """Shape of procedure_rules.yaml (validated at load)."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    bedside_rules: list[_Rule]
    transfusion_rules: _TransfusionRules
    isolated_rules: list[_Rule]

    @model_validator(mode="after")
    def _transfusion_only_by_hemoglobin(self) -> _ProcedureRulesConfig:
        # A probability-drawn transfusion would bypass the hemoglobin trigger (Issue #5084).
        for rule in (*self.bedside_rules, *self.isolated_rules):
            if "blood_transfusion" in rule.procedures:
                raise ValueError("procedure_rules.yaml: blood_transfusion is dispatched by transfusion_rules only")
        return self


_TRANSFUSION_TRIGGERS: dict[str, float] = {}
_TRANSFUSION_SHOCK_INDEX: dict[str, tuple[float, float]] = {}
_TRANSFUSION_DELAY_MIN: int = 0


def transfusion_shock_index_trigger(disease_id: str) -> tuple[float, float] | None:
    """``(shock index, window hours)`` for a stay of ``disease_id``: a vital-sign set within the window from
    admission whose shock index (heart rate / systolic pressure) is at or above the first value transfuses red
    cells whatever the hemoglobin. None when the disease has no such rule (an acute-hemorrhage indication)."""
    return _TRANSFUSION_SHOCK_INDEX.get(disease_id)


def transfusion_hemoglobin_trigger(disease_id: str) -> float | None:
    """The hemoglobin (g/dL) below which a stay of ``disease_id`` transfuses red cells, or None when the
    disease has no transfusion rule (reference_data/procedure_rules.yaml ``transfusion_rules``)."""
    return _TRANSFUSION_TRIGGERS.get(disease_id)


def transfusion_delay_minutes() -> int:
    """Minutes from the low hemoglobin result to the start of the transfusion (``transfusion_rules``)."""
    return _TRANSFUSION_DELAY_MIN


def _load_procedure_rules() -> tuple[_ProcedureRules, _ProcedureRules]:
    """Both rule tables, validated by ``_ProcedureRulesConfig``: every disease
    names a disease or ED condition YAML, every procedure is in the bedside
    catalog, and every probability lies in [0, 1]."""
    data = load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "procedure_rules.yaml")
    config = _ProcedureRulesConfig.model_validate(data)
    for t_rule in config.transfusion_rules.rules:
        for disease in t_rule.diseases:
            _TRANSFUSION_TRIGGERS[disease] = t_rule.hemoglobin_below_g_dl
            if t_rule.shock_index_at_or_above is not None:
                _TRANSFUSION_SHOCK_INDEX[disease] = (t_rule.shock_index_at_or_above, t_rule.shock_window_hours or 0.0)
    global _TRANSFUSION_DELAY_MIN
    _TRANSFUSION_DELAY_MIN = config.transfusion_rules.delay_minutes
    return (
        [(list(r.diseases), list(r.procedures.items())) for r in config.bedside_rules],
        [(list(r.diseases), list(r.procedures.items())) for r in config.isolated_rules],
    )


_PROCEDURE_RULES, _ISSUE939_PROCEDURE_RULES = _load_procedure_rules()

# Procedure types dispatched from `_ISSUE939_PROCEDURE_RULES` — used to guard
# against accidental duplication into `_PROCEDURE_RULES` in future edits.
_ISSUE939_PROCEDURE_TYPES: frozenset[str] = frozenset(
    proc_type for _match, rules in _ISSUE939_PROCEDURE_RULES for proc_type, _prob in rules
)


def build_transfusion_procedure(
    patient_id: str,
    encounter_id: str,
    start: datetime,
    country: str,
    procedure_id: str,
    *,
    performer_id: str,
) -> ProcedureRecord:
    """One red-cell transfusion given for a hemoglobin below the disease's trigger (Issue #5084): the
    catalogue's ``blood_transfusion`` (CPT 36430 / K-code K920) for its mean duration, no RNG draw."""
    return build_dialysis_session_procedure(
        patient_id, encounter_id, start, country, procedure_id, "blood_transfusion", performer_id=performer_id
    )


def _bedside_mean_duration(proc_type: str) -> int:
    """The mean duration (minutes) of a bedside procedure type: the catalog's
    (Issue #3550), else the default. No random draw."""
    spec = procedure_duration(proc_type)
    return int(spec.mean) if spec else int(BEDSIDE_DURATION_MEAN_MIN)


def _bedside_duration(proc_type: str, rng: np.random.Generator) -> int:
    """Duration (minutes) of one bedside procedure: one normal draw from the
    type's catalog distribution (Issue #3550), else the default one, clipped to
    its bounds. The draw count is the same for every type, so the stream
    position does not depend on the catalog values."""
    spec = procedure_duration(proc_type)
    mean, sd, floor, cap = (
        (spec.mean, spec.sd, spec.min, spec.max)
        if spec
        else (BEDSIDE_DURATION_MEAN_MIN, BEDSIDE_DURATION_STD_MIN, BEDSIDE_DURATION_MIN_MIN, None)
    )
    value = max(floor, rng.normal(mean, sd))
    return int(min(cap, value) if cap is not None else value)


def build_intubation_procedure(
    patient_id: str,
    encounter_id: str,
    start: datetime,
    country: str,
    procedure_id: str,
    *,
    performer_id: str,
) -> ProcedureRecord:
    """Endotracheal intubation performed when the state crosses the airway
    threshold (Issue #2091): CPT 31500 / K-code J044, sedation, fixed duration
    (no RNG draw), performed by ``performer_id`` (Issue #3257)."""
    spec = {p[0]: p for p in _BEDSIDE_PROCEDURES}["intubation"]
    _, cpt, kcode, _name_en, _name_ja, anesthesia = spec
    meta = _PROCEDURE_METADATA.get("intubation")
    return ProcedureRecord(
        procedure_id=procedure_id,
        patient_id=patient_id,
        encounter_id=encounter_id,
        procedure_type="intubation",
        procedure_code=country_procedure_code(country, {"k-codes": kcode, "cpt": cpt}),
        procedure_code_jp=kcode,
        procedure_code_us=cpt,
        start_datetime=start,
        end_datetime=start + timedelta(minutes=_bedside_mean_duration("intubation")),
        duration_minutes=_bedside_mean_duration("intubation"),
        primary_surgeon_id=performer_id,
        anesthesia_type=anesthesia,
        category_code=meta.category_code if meta else _SCT_CATEGORY_THERAPEUTIC,
        body_site_code=meta.body_site_code if meta else "",
        outcome_code=_SCT_OUTCOME_SUCCESS,
        complication_codes=[],
        location_id="",
    )


def build_dialysis_session_procedure(
    patient_id: str,
    encounter_id: str,
    start: datetime,
    country: str,
    procedure_id: str,
    proc_type: str,
    *,
    performer_id: str,
) -> ProcedureRecord:
    """One intermittent hemodialysis session of an AKI stay (Issue #3830): the
    catalogue's ``proc_type`` (``dialysis_acute``) for its mean duration, no
    RNG draw, performed by ``performer_id``."""
    spec = {p[0]: p for p in _BEDSIDE_PROCEDURES}[proc_type]
    _, cpt, kcode, _name_en, _name_ja, anesthesia = spec
    meta = _PROCEDURE_METADATA.get(proc_type)
    duration = _bedside_mean_duration(proc_type)
    return ProcedureRecord(
        procedure_id=procedure_id,
        patient_id=patient_id,
        encounter_id=encounter_id,
        procedure_type=proc_type,
        procedure_code=country_procedure_code(country, {"k-codes": kcode, "cpt": cpt}),
        procedure_code_jp=kcode,
        procedure_code_us=cpt,
        start_datetime=start,
        end_datetime=start + timedelta(minutes=duration),
        duration_minutes=duration,
        primary_surgeon_id=performer_id,
        anesthesia_type=anesthesia,
        category_code=meta.category_code if meta else _SCT_CATEGORY_THERAPEUTIC,
        body_site_code=meta.body_site_code if meta else "",
        outcome_code=_SCT_OUTCOME_SUCCESS,
        complication_codes=[],
        location_id="",
    )


def _bedside_record(
    patient_id: str,
    encounter_id: str,
    proc_type: str,
    spec: tuple[str, str, str, str, str, str],
    code: str,
    start: datetime,
    duration: int,
    proc_idx: int,
    fallback_category: str,
    performer_id: str,
    disease_id: str = "",
    *,
    rng: np.random.Generator,
) -> ProcedureRecord:
    """One bedside procedure of the catalogue ``spec`` (names resolved downstream, AD-30),
    performed by ``performer_id`` under the catalogue's anesthesia. Blood loss and
    ASA class stay unrecorded (None): the catalogue has no modelled value for them
    (Issue #3257)."""
    _, cpt, kcode, _name_en, _name_ja, anesthesia = spec
    meta = _PROCEDURE_METADATA.get(proc_type)
    # Issue #3549: the side / access / vessel / vein, from the stay's stream.
    site = procedure_details(proc_type, encounter_id, rng, disease_id)
    return ProcedureRecord(
        procedure_id=f"PROC-{patient_id}-{proc_idx + 2:03d}",
        patient_id=patient_id,
        encounter_id=encounter_id,
        procedure_type=proc_type,
        procedure_code=code,
        procedure_code_jp=kcode,
        procedure_code_us=cpt,
        start_datetime=start,
        end_datetime=start + timedelta(minutes=duration),
        duration_minutes=duration,
        primary_surgeon_id=performer_id,
        anesthesia_type=anesthesia,
        specimens_sent=list(procedure_specimens(proc_type)),
        implants_used=list(procedure_implants(proc_type)),
        category_code=meta.category_code if meta else fallback_category,
        outcome_code=_SCT_OUTCOME_SUCCESS,
        complication_codes=[],
        location_id="",
        # A recorded insertion vein replaces the type-level body site.
        body_site_code=site.body_site_code or (meta.body_site_code if meta else ""),
        laterality=site.laterality,
        access_site=site.access_site,
        target_vessel=site.target_vessel,
    )


def build_pci_record(
    patient_id: str,
    encounter_id: str,
    start: datetime,
    country: str,
    proc_index: int,
    *,
    performer_id: str,
    disease_id: str,
    rng: np.random.Generator,
) -> ProcedureRecord:
    """The stent procedure of an acute myocardial infarction stay, starting at ``start`` (Issue #4699).
    Numbered like a bedside procedure; draws its duration and site details from ``rng``."""
    spec = {p[0]: p for p in _BEDSIDE_PROCEDURES}["coronary_pci"]
    _, cpt, kcode, *_ = spec
    return _bedside_record(
        patient_id,
        encounter_id,
        "coronary_pci",
        spec,
        country_procedure_code(country, {"k-codes": kcode, "cpt": cpt}),
        start,
        _bedside_duration("coronary_pci", rng),
        proc_index,
        _SCT_CATEGORY_SURGICAL,
        performer_id,
        disease_id,
        rng=rng,
    )


def age_gated_procedures(
    patient_id: str,
    encounter_id: str,
    rules: list[dict],
    age_days: int,
    start: datetime,
    first_index: int,
    country: str,
    *,
    performer_id: str,
    rng: np.random.Generator,
) -> list[ProcedureRecord]:
    """The protocol's ``procedures_by_age_days`` performed for a patient
    ``age_days`` old (Issue #3063), numbered from ``first_index``, by
    ``performer_id``. Each rule in its age range is performed, for the mean
    bedside duration; the only draw is the site detail of a procedure type that
    records one (from ``rng``)."""
    proc_lookup = {p[0]: p for p in _BEDSIDE_PROCEDURES}
    results: list[ProcedureRecord] = []
    for rule in rules:
        if not int(rule["min_age_days"]) <= age_days <= int(rule["max_age_days"]):
            continue
        proc_type = str(rule["procedure"])
        spec = proc_lookup[proc_type]
        code = country_procedure_code(country, {"k-codes": spec[2], "cpt": spec[1]})
        results.append(
            _bedside_record(
                patient_id,
                encounter_id,
                proc_type,
                spec,
                code,
                start,
                _bedside_mean_duration(proc_type),
                first_index + len(results),
                _SCT_CATEGORY_THERAPEUTIC,
                performer_id,
                rng=rng,
            )
        )
    return results


def generate_bedside_procedures(
    patient_id: str,
    encounter_id: str,
    disease_id: str,
    admission_time: datetime,
    severity: str,
    rng: np.random.Generator,
    country: str,
    *,
    performer_id: str,
) -> list[ProcedureRecord]:
    """Generate bedside/routine procedures based on disease and severity.

    Uses rule-based matching: disease_id is matched against _PROCEDURE_RULES,
    and each candidate procedure fires with its probability, scaled by severity.
    Every record is performed by ``performer_id`` (the encounter's attending;
    Issue #3257).
    """
    severity_mult = {
        "severe": BEDSIDE_SEVERITY_SEVERE_MULTIPLIER,
        "moderate": BEDSIDE_SEVERITY_MODERATE_MULTIPLIER,
        "mild": BEDSIDE_SEVERITY_MILD_MULTIPLIER,
    }.get(severity, BEDSIDE_SEVERITY_MULTIPLIER_FALLBACK)
    proc_lookup = {p[0]: p for p in _BEDSIDE_PROCEDURES}

    triggered: dict[str, float] = {}  # procedure_type → max probability
    for disease_match, proc_list in _PROCEDURE_RULES:
        if disease_id not in disease_match:
            continue
        for proc_type, prob in proc_list:
            # Take the highest probability across matching rules
            triggered[proc_type] = max(triggered.get(proc_type, 0), prob)

    results: list[ProcedureRecord] = []
    proc_idx = 0
    for proc_type, base_prob in triggered.items():
        prob = min(1.0, base_prob * severity_mult)
        if rng.random() >= prob:
            continue
        spec = proc_lookup.get(proc_type)
        if not spec:
            continue

        _, cpt, kcode, *_ = spec
        # A procedure without a code in this country (JP peripheral IV: no
        # separate fee; US oxygen: no CPT) is still recorded; the FHIR
        # Procedure then carries its name and the other country's coding,
        # never an empty code (Issue #2340).
        code = country_procedure_code(country, {"k-codes": kcode, "cpt": cpt})
        # Names not stored — FHIR adapter resolves via code_lookup (AD-30)

        # Timing: most bedside procedures happen within first 24h
        hours_offset = max(BEDSIDE_HOURS_OFFSET_MIN, float(rng.exponential(BEDSIDE_HOURS_OFFSET_EXPONENTIAL_MEAN)))
        proc_time = admission_time + timedelta(hours=hours_offset)
        duration = _bedside_duration(proc_type, rng)

        results.append(
            _bedside_record(
                patient_id,
                encounter_id,
                proc_type,
                spec,
                code,
                proc_time,
                duration,
                proc_idx,
                _SCT_CATEGORY_THERAPEUTIC,
                performer_id,
                disease_id,
                rng=rng,
            )
        )
        proc_idx += 1

    # Issue #939 — dispatch of the cardiology / neurosurgery / GI-obstruction
    # interventions. Runs AFTER the bedside loop so `proc_idx` continues
    # incrementing (procedure_id uniqueness); it draws from the same stay `rng`.
    for disease_match, proc_list in _ISSUE939_PROCEDURE_RULES:
        if disease_id not in disease_match:
            continue
        for proc_type, base_prob in proc_list:
            prob = min(1.0, base_prob * severity_mult)
            if rng.random() >= prob:
                continue
            spec = proc_lookup.get(proc_type)
            if not spec:
                continue

            _, cpt, kcode, *_ = spec
            # An intervention without a code in the country's procedure code
            # system is not dispatched (Issue #3144; every catalogued
            # intervention has both a CPT and a K-code).
            code = country_procedure_code(country, {"k-codes": kcode, "cpt": cpt})
            if not code:
                continue

            hours_offset = max(
                BEDSIDE_HOURS_OFFSET_MIN,
                float(rng.exponential(BEDSIDE_HOURS_OFFSET_EXPONENTIAL_MEAN)),
            )
            proc_time = admission_time + timedelta(hours=hours_offset)
            duration = _bedside_duration(proc_type, rng)

            results.append(
                _bedside_record(
                    patient_id,
                    encounter_id,
                    proc_type,
                    spec,
                    code,
                    proc_time,
                    duration,
                    proc_idx,
                    _SCT_CATEGORY_SURGICAL,
                    performer_id,
                    disease_id,
                    rng=rng,
                )
            )
            proc_idx += 1

    return results


def generate_rehab_sessions(
    patient_id: str,
    encounter_id: str,
    surgery_date: datetime,
    total_days: int,
    rng: np.random.Generator,
    country: str,
    therapist_id: str = "",
) -> list[RehabSession]:
    """Generate rehabilitation sessions for post-surgical recovery.

    ``therapist_id`` is the roster physical therapist of the stay
    (``assign_rehab_therapist``), recorded on every session (Issue #3319); it
    is an input, so no draw is added to ``rng``."""
    sessions: list[RehabSession] = []

    # Rehab starts POD 1 (day after surgery)
    start_day = REHAB_START_POD
    duration = load_care_practice(country).rehab_session_minutes  # Issue #3142

    activities_by_phase = {
        "early": ["bed exercises", "sitting up", "standing with assist"],
        "mid": ["walker ambulation", "stair practice", "transfer training"],
        "late": ["independent ambulation", "ADL practice", "stair climbing"],
    }

    for day_offset in range(start_day, total_days):
        # Skip some days randomly (weekend reduction, patient fatigue); the first
        # post-operative day is never skipped, so an operated stay always starts
        # its rehabilitation (Issue #4728).
        if rng.random() < REHAB_SKIP_DAY_PROBABILITY and sessions:
            continue

        # Determine phase
        if day_offset <= REHAB_PHASE_EARLY_MAX_POD:
            phase = "early"
        elif day_offset <= REHAB_PHASE_MID_MAX_POD:
            phase = "mid"
        else:
            phase = "late"

        activities = list(
            rng.choice(activities_by_phase[phase], size=min(3, len(activities_by_phase[phase])), replace=False)
        )  # noqa: E501

        pain = int(
            max(
                REHAB_PAIN_MIN_SCORE,
                min(
                    REHAB_PAIN_MAX_SCORE,
                    rng.normal(REHAB_PAIN_BASE_SCORE - day_offset * REHAB_PAIN_DECAY_PER_POD, REHAB_PAIN_STD),
                ),
            )
        )

        participation = "good"
        if pain > REHAB_PAIN_FAIR_PARTICIPATION_THRESHOLD:
            participation = "fair"
        if rng.random() < REHAB_REFUSAL_PROBABILITY:
            participation = "refused"

        progress = "improved" if day_offset > REHAB_IMPROVED_MIN_POD else "stable"
        if participation == "refused":
            progress = "unable_to_assess"

        session = RehabSession(
            session_id=f"REHAB-{patient_id}-{day_offset:03d}",
            patient_id=patient_id,
            encounter_id=encounter_id,
            therapy_type="PT",
            therapist_id=therapist_id,
            session_date=surgery_date + timedelta(days=day_offset, hours=REHAB_SESSION_START_HOUR),
            duration_minutes=duration,
            day_post_op=day_offset,
            activities=activities,
            patient_participation=participation,
            pain_score=pain,
            functional_progress=progress,
        )
        sessions.append(session)

    return sessions
