"""Newborn birth-admission workup, as pure event creation: reads the locale protocol
(newborn_screening.yaml) and returns the events every neonatal chart carries, such as the vitamin K
prophylaxis, Apgar scores, hearing and metabolic screens, bilirubin and critical congenital heart
disease oxygen-saturation checks, and eye prophylaxis. It changes no record itself; the enricher
appends the events.

Newborn birth-admission clinical workup — pure event emission (#1252).

Reads `reference_data/newborn_screening.yaml` for locale-specific
protocol parameters and emits the clinical events every real neonatal
chart carries during the birth admission: Vitamin K prophylaxis
plus Apgar / hearing screen / metabolic screen /
bilirubin / CCHD SpO2 / ophthalmic prophylaxis.

Pure engine — no CIF mutation here; the enricher (enricher.py) walks
records and appends the returned events.

Trigger contract: only fires on records whose ``condition_event
.condition_type == "newborn_birth"`` (set by simulator/perinatal.py at
delivery encounter construction). Any other record is a no-op.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveInt, field_validator

from clinosim.codes import code_exists
from clinosim.codes.loinc import loinc_for
from clinosim.codes.procedures import procedure_anesthesia
from clinosim.codes.snomed import snomed_for, snomed_map
from clinosim.countries import country_slot
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.locale.localized import language_slot, localized_field
from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.types.encounter import MedicationAdministration, VitalSignRecord
from clinosim.types.procedure import ProcedureRecord

_HERE = Path(__file__).resolve().parent


def _code(system: str, code: str) -> str:
    if not code_exists(system, code, exact=True):
        raise ValueError(f"newborn_screening.yaml {system} code {code!r} is not registered in codes/data/")
    return code


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Bilirubin(_Strict):
    schedule_days: list[int] = Field(min_length=1)
    hour_of_day: int = Field(ge=0, le=23)
    mean_by_day: dict[int, float]
    std_by_day: dict[int, float]
    level_correlation: float = Field(ge=0, lt=1)
    documentation_threshold_mg_dl: float = Field(gt=0)
    clamp_min: float
    clamp_max: float


class _PulseOx(_Strict):
    hours_after_admission: int = Field(ge=0)
    right_hand_spo2_mean: float
    right_hand_spo2_std: float = Field(ge=0)
    foot_spo2_mean: float
    foot_spo2_std: float = Field(ge=0)
    clamp_min: float
    clamp_max: float = Field(le=100)


class _Dose(_Strict):
    drug_name: str
    dose: str = ""
    route: str = ""
    within_hours_of_birth: int | None = Field(default=None, ge=0)
    schedule_days: list[int] = Field(default_factory=list)


class _PerformerOrg(_Strict):
    """The laboratory that performs a screen, per country (Issue #3357)."""

    id: str = Field(min_length=1)
    type_code: str
    name: dict[str, str]

    @field_validator("type_code")
    @classmethod
    def _org_type(cls, code: str) -> str:
        return _code("hl7-organization-type", code)

    @field_validator("name")
    @classmethod
    def _has_name(cls, name: dict[str, str]) -> dict[str, str]:
        if not name:
            raise ValueError("performer_organization name needs at least one language")
        return name


class _Turnaround(_Strict):
    """Days from collection to the reported result (weights) and the reporting hours."""

    days: dict[PositiveInt, NonNegativeFloat]
    hour_range: tuple[Annotated[int, Field(ge=0, le=23)], Annotated[int, Field(ge=0, le=23)]]

    @field_validator("days")
    @classmethod
    def _days(cls, days: dict[int, float]) -> dict[int, float]:
        if not days or sum(days.values()) <= 0:
            raise ValueError("newborn_screening.yaml result_turnaround days need a positive weight")
        return days

    @field_validator("hour_range")
    @classmethod
    def _hours(cls, hr: tuple[int, int]) -> tuple[int, int]:
        if hr[0] > hr[1]:
            raise ValueError(f"newborn_screening.yaml result_turnaround hour_range low > high: {hr}")
        return hr


class _Screen(_Strict):
    result_weights: dict[str, float]
    procedure_code: str
    category_code: str
    hours_after_admission: int | None = Field(default=None, ge=0)
    schedule_day: dict[str, int] = Field(default_factory=dict)
    result_turnaround: dict[str, _Turnaround] = Field(default_factory=dict)
    service_request: dict[str, Any] = Field(default_factory=dict)
    specimen: dict[str, Any] = Field(default_factory=dict)
    diagnostic_report: dict[str, Any] = Field(default_factory=dict)
    performer_organization: dict[str, _PerformerOrg] = Field(default_factory=dict)

    @field_validator("procedure_code", "category_code")
    @classmethod
    def _snomed(cls, code: str) -> str:
        return _code("snomed-ct", code)

    @field_validator("result_weights")
    @classmethod
    def _weights(cls, weights: dict[str, float]) -> dict[str, float]:
        if set(weights) != {"pass", "refer"} or any(w < 0 for w in weights.values()) or sum(weights.values()) <= 0:
            raise ValueError("newborn_screening.yaml result_weights must be non-negative pass / refer weights")
        return weights


class _HearingScreen(_Screen):
    # The AABR Procedure is the test itself and no result resource is emitted, so its
    # ``Procedure.outcome`` carries the verdict (README, Issue #4424).
    outcome_pass: str
    outcome_refer: str

    @field_validator("outcome_pass", "outcome_refer")
    @classmethod
    def _outcome_snomed(cls, code: str) -> str:
        return _code("snomed-ct", code)


class _MetabolicScreen(_Screen):
    # ``Procedure.outcome`` of the heel-stick collection (completed, whatever the verdict) and the
    # screening-result concepts that state the verdict on the result Observation / report (Issue #4424).
    procedure_outcome: str
    result_pass: str
    result_refer: str

    @field_validator("procedure_outcome", "result_pass", "result_refer")
    @classmethod
    def _outcome_snomed(cls, code: str) -> str:
        return _code("snomed-ct", code)


class _Apgar(_Strict):
    minute_1_score_weights: dict[int, float]
    minute_5_score_weights: dict[int, float]


class _Measurement(_Strict):
    """Per-measurement variation of one newborn vital (Issue #2989)."""

    sd: float = Field(ge=0)
    range: tuple[float, float] | None = None

    @field_validator("range")
    @classmethod
    def _ordered(cls, rng: tuple[float, float] | None) -> tuple[float, float] | None:
        if rng is not None and rng[0] > rng[1]:
            raise ValueError(f"range low > high: {rng}")
        return rng


class _ShiftVitals(_Strict):
    shift_hours: list[int]
    measurement: dict[
        Literal["temperature", "heart_rate", "systolic_bp", "diastolic_bp", "respiratory_rate", "spo2"], _Measurement
    ] = Field(default_factory=dict)


class _NewbornConfig(_Strict):
    """Shape of newborn_screening.yaml (validated at load)."""

    metadata: dict[str, Any] = Field(default_factory=dict)
    bilirubin: _Bilirubin
    cchd_pulse_ox: _PulseOx
    ophthalmic_prophylaxis: dict[str, _Dose]
    metabolic_screen: _MetabolicScreen
    hearing_screen: _HearingScreen
    apgar: _Apgar
    shift_vitals: _ShiftVitals
    vitamin_k: dict[str, _Dose]


@lru_cache(maxsize=1)
def load_newborn_config() -> dict[str, Any]:
    """Load + cache `newborn_screening.yaml` (validated). Cached singleton."""
    data = load_data_yaml(_HERE / "reference_data" / "newborn_screening.yaml") or {}
    _NewbornConfig.model_validate(data)
    return data


# Issue #1736 — once-per-newborn baseline-screen dedup tracker. Mirrors
# the ``visit_ledger.baseline_procedures`` pattern in
# ``clinosim/simulator/outpatient.py`` (CPAP / polysomnography), scoped
# per-``patient_id`` and per-SNOMED-code. Attribute storage on the
# baby's ``PatientProfile`` is unsuitable here because sibling deliveries
# by the same mother share ``patient_id = f"{mother_id}-BABY"`` but each
# receives a FRESH ``PatientProfile`` instance from the perinatal path,
# so attribute-based dedup would silently miss the sibling re-fire —
# which is exactly the shape the p=2000 US seed=42 5y audit surfaced
# (14 % of ``-BABY`` subjects carried a duplicate hearing + metabolic
# screen Procedure). The module-level dict is reset at the top of
# ``run_beta`` (``clinosim/simulator/engine.py``) so each ``simulate()``
# invocation starts fresh, and tests clear it per-test via the autouse
# fixture in ``tests/conftest.py``.
_PERINATAL_BASELINE_EMITTED: dict[str, set[str]] = {}

# SNOMED CT concept ids of the once-per-newborn screens this tracker
# gates: AABR hearing screen (413083006) + tandem-MS neonatal metabolic
# screen (428447008). Any future CCHD pulse-ox Procedure code would join
# this set.
PERINATAL_BASELINE_SNOMEDS: frozenset[str] = frozenset(snomed_map("newborn_screen").values())


def has_perinatal_baseline_emitted(patient_id: str, snomed: str) -> bool:
    """True iff a once-per-newborn baseline screen with ``snomed`` has
    already been emitted for ``patient_id`` within this simulation run.

    Returns False for an empty ``patient_id`` (defensive — the enricher
    then still goes through the normal emit path, so a mis-shaped record
    is not silently dropped).
    """
    if not patient_id:
        return False
    return snomed in _PERINATAL_BASELINE_EMITTED.get(patient_id, frozenset())


def mark_perinatal_baseline_emitted(patient_id: str, snomed: str) -> None:
    """Record that a once-per-newborn baseline screen with ``snomed`` has
    been emitted for ``patient_id``. No-op on an empty ``patient_id``.
    """
    if not patient_id:
        return
    _PERINATAL_BASELINE_EMITTED.setdefault(patient_id, set()).add(snomed)


def reset_perinatal_baseline_tracker() -> None:
    """Clear the once-per-newborn baseline dedup tracker.

    Called:
    * at the top of ``clinosim.simulator.engine.run_beta`` so each
      ``simulate()`` invocation starts with an empty tracker;
    * from the autouse pytest fixture in ``tests/conftest.py`` so tests
      that re-run ``enrich_newborn`` on a shared ``POP-xxx-BABY`` id
      across sibling tests do not see leaked state.
    """
    _PERINATAL_BASELINE_EMITTED.clear()


def is_newborn_birth_record(record: Any) -> bool:
    """True iff this record represents a newborn's own birth admission
    (perinatal.py sets ``condition_event.condition_type = "newborn_birth"``
    on the newborn-side CIF record). Every clinical-event helper below
    treats this as its firing gate.
    """
    ce = _get(record, "condition_event", None)
    if ce is None:
        return False
    return str(_get(ce, "condition_type", "") or "") == "newborn_birth"


def build_vitamin_k_administrations(
    record: Any,
    country: str,
) -> list[MedicationAdministration]:
    """Vitamin K prophylaxis MedicationAdministrations for a newborn's
    birth admission.

    * JP: Konakion oral syrup 2 mg, days 0 and 7 (schedule per MHLW
      新生児 ビタミン K 欠乏性出血症予防). Only doses whose scheduled
      day falls within the birth-admission LOS are emitted here —
      the 1-month post-discharge dose is not emitted here.
    * US: Vitamin K1 1 mg IM once, within 6 h of birth (AAP guideline).

    Returns an empty list for non-newborn-birth records (defensive; the
    enricher already gates on `is_newborn_birth_record`).
    """
    if not is_newborn_birth_record(record):
        return []
    encounters = _get(record, "encounters", []) or []
    if not encounters:
        return []
    birth_enc = encounters[0]
    admit_dt = _get(birth_enc, "admission_datetime", None)
    if not isinstance(admit_dt, datetime):
        return []
    discharge_dt = _get(birth_enc, "discharge_datetime", None)

    cfg = (load_newborn_config().get("vitamin_k") or {}).get(country_slot(country)) or {}
    if not cfg:
        return []
    schedule_days = list(cfg.get("schedule_days") or [])
    drug_name = str(cfg.get("drug_name") or "")
    dose = str(cfg.get("dose") or "")
    route = str(cfg.get("route") or "")
    within_hours = int(cfg.get("within_hours_of_birth") or 24)
    if not schedule_days or not drug_name:
        return []

    # Encounter identifier for the MAR order_id — matches the pattern
    # used elsewhere in the codebase (see antibiotic engine).
    enc_id = str(_get(birth_enc, "encounter_id", "") or "")
    order_id = f"ORD-{enc_id}-VITK" if enc_id else "ORD-VITK"

    out: list[MedicationAdministration] = []
    for i, day_offset in enumerate(schedule_days):
        # Dose 1 lands `within_hours_of_birth` after admission (a
        # realistic 6-24 h window depending on locale); later doses land
        # at 10:00 on their scheduled day (mimicking the nursing round
        # cadence used elsewhere in the sim).
        if i == 0:
            hours_offset = min(int(within_hours), 24)
            sched = admit_dt + timedelta(hours=hours_offset)
        else:
            sched = datetime(admit_dt.year, admit_dt.month, admit_dt.day, 10, 0) + timedelta(days=int(day_offset))
        # Skip doses that fall past discharge.
        if isinstance(discharge_dt, datetime) and sched > discharge_dt:
            continue
        out.append(
            MedicationAdministration(
                order_id=order_id,
                drug_name=drug_name,
                scheduled_datetime=sched,
                actual_datetime=sched,
                status="given",
                dose=dose,
                route=route,
            )
        )
    return out


def build_newborn_shift_vitals(record: Any, rng: np.random.Generator) -> list[VitalSignRecord]:
    """Shift-cadence vital signs for a newborn's birth admission (#1252 N3).

    The observation module's vitals engine derives per-day vitals from
    `physiological_states` + `baseline_vitals`. Healthy Z38.0 newborns
    have no physiology trajectory (nothing to perturb → engine emits
    nothing), so a real neonatal chart's shift-cadence T / HR / RR /
    SpO2 series is silently missing. This helper closes the gap.

    Emits one `VitalSignRecord` at admission (t=0) and one at each
    subsequent shift boundary (`newborn_screening.yaml::shift_vitals
    .shift_hours`, default night 00:00 / day 08:00 / evening 16:00)
    across the birth admission LOS. Each measurement varies around the
    newborn's own `baseline_vitals` (Issue #2989): Normal(baseline, sd)
    per vital, kept inside the newborn normal range
    (`shift_vitals.measurement`), drawn from ``rng`` (the newborn enricher's
    generator of the birth record).

    Returns an empty list on non-newborn records (defensive; the
    enricher already gates).
    """
    if not is_newborn_birth_record(record):
        return []
    encounters = _get(record, "encounters", []) or []
    if not encounters:
        return []
    birth_enc = encounters[0]
    admit_dt = _get(birth_enc, "admission_datetime", None)
    if not isinstance(admit_dt, datetime):
        return []
    discharge_dt = _get(birth_enc, "discharge_datetime", None)

    patient = _get(record, "patient", None)
    if patient is None:
        return []
    bv = _get(patient, "baseline_vitals", None)
    if bv is None:
        return []

    cfg = load_newborn_config().get("shift_vitals") or {}
    shift_hours = list(cfg.get("shift_hours") or [0, 8, 16])
    if not shift_hours:
        return []
    shift_hours_sorted = sorted(int(h) for h in shift_hours if 0 <= int(h) <= 23)

    # Enumerate every shift boundary from admission through discharge,
    # plus the admission timestamp itself (real charts always record a
    # vital set on arrival, regardless of shift).
    boundaries: list[datetime] = [admit_dt]
    day = datetime(admit_dt.year, admit_dt.month, admit_dt.day)
    end = discharge_dt if isinstance(discharge_dt, datetime) else admit_dt + timedelta(days=1)
    cursor = day
    while cursor <= end:
        for h in shift_hours_sorted:
            t = cursor.replace(hour=h, minute=0, second=0, microsecond=0)
            if t <= admit_dt or t > end:
                continue
            boundaries.append(t)
        cursor += timedelta(days=1)
    boundaries.sort()

    baseline = {
        "temperature": float(_get(bv, "temperature", 36.7) or 36.7),
        "heart_rate": float(_get(bv, "heart_rate", 130) or 130),
        "systolic_bp": float(_get(bv, "systolic_bp", 68) or 68),
        "diastolic_bp": float(_get(bv, "diastolic_bp", 40) or 40),
        "respiratory_rate": float(_get(bv, "respiratory_rate", 40) or 40),
        "spo2": float(_get(bv, "spo2", 97) or 97),
    }
    measurement = cfg.get("measurement") or {}

    def measure(vital: str) -> float:
        spec = measurement.get(vital) or {}
        value = float(rng.normal(baseline[vital], float(spec.get("sd", 0.0))))
        bounds = spec.get("range")
        if bounds:
            value = min(float(bounds[1]), max(float(bounds[0]), value))
        return value

    out = []
    for ts in boundaries:
        # Fixed draw order per set: temperature, HR, SBP, DBP, RR, SpO2.
        v = {vital: measure(vital) for vital in baseline}
        out.append(
            VitalSignRecord(
                timestamp=ts,
                temperature_celsius=round(v["temperature"], 1),
                heart_rate=int(round(v["heart_rate"])),
                systolic_bp=int(round(v["systolic_bp"])),
                diastolic_bp=int(round(v["diastolic_bp"])),
                respiratory_rate=int(round(v["respiratory_rate"])),
                spo2=round(v["spo2"], 1),
                data_source="manual",
            )
        )
    return out


def build_apgar_scores(record: Any, rng: np.random.Generator) -> list[dict[str, Any]]:
    """Apgar score at 1 min + 5 min for a newborn's birth admission (#1252 N4).

    Standard neonatal resuscitation assessment (Virginia Apgar, 1953).
    Each of five components (color / heart rate / reflex / muscle tone /
    respiration) scores 0-2; total 0-10.

    Weighted sample from `newborn_screening.yaml::apgar
    .minute_{1,5}_score_weights`, drawn from ``rng`` (the newborn
    enricher's generator of the birth record).

    Returns a list of `{"minute": 1 | 5, "score": 0..10, "timestamp": datetime}`
    dicts. The FHIR emit layer walks this and renders LOINC 9272-6
    (1-min) / 9274-2 (5-min) Observation resources.

    Empty list for non-newborn records (defensive; the enricher gates).
    """
    if not is_newborn_birth_record(record):
        return []
    encounters = _get(record, "encounters", []) or []
    if not encounters:
        return []
    birth_enc = encounters[0]
    admit_dt = _get(birth_enc, "admission_datetime", None)
    if not isinstance(admit_dt, datetime):
        return []
    patient = _get(record, "patient", None)
    pid = str(_get(patient, "patient_id", "") or "") if patient is not None else ""
    if not pid:
        return []

    cfg = load_newborn_config().get("apgar") or {}
    m1_weights = cfg.get("minute_1_score_weights") or {}
    m5_weights = cfg.get("minute_5_score_weights") or {}
    if not m1_weights or not m5_weights:
        return []

    def _sample(weights: dict) -> int:
        scores = list(weights.keys())
        raw = np.array([float(weights[s]) for s in scores], dtype=float)
        total = float(raw.sum())
        if total <= 0:
            return int(scores[0])
        probs = raw / total
        idx = int(rng.choice(len(scores), p=probs))
        return int(scores[idx])

    return [
        {"minute": 1, "score": _sample(m1_weights), "timestamp": admit_dt + timedelta(minutes=1)},
        {"minute": 5, "score": _sample(m5_weights), "timestamp": admit_dt + timedelta(minutes=5)},
    ]


def build_hearing_screen_procedure(record: Any, rng: np.random.Generator) -> ProcedureRecord | None:
    """AABR hearing screen `ProcedureRecord` for a newborn's birth admission
    (#1252 N5).

    Universal newborn hearing screening — JP 厚生労働省 新生児聴覚検査事業 /
    US EHDI Act, ~95-98 % coverage in modern hospitals. Fires during the
    birth admission (median day 1 per `newborn_screening.yaml
    ::hearing_screen.hours_after_admission`). Result sampled from the
    yaml distribution, drawn from ``rng`` (the newborn enricher's generator of
    the birth record). Real-world well-newborn
    cohort: ~97 % pass, ~3 % refer.

    Returns `None` for non-newborn records or when the screen would land
    past discharge.
    """
    if not is_newborn_birth_record(record):
        return None
    encounters = _get(record, "encounters", []) or []
    if not encounters:
        return None
    birth_enc = encounters[0]
    admit_dt = _get(birth_enc, "admission_datetime", None)
    if not isinstance(admit_dt, datetime):
        return None
    discharge_dt = _get(birth_enc, "discharge_datetime", None)
    patient = _get(record, "patient", None)
    pid = str(_get(patient, "patient_id", "") or "") if patient is not None else ""
    if not pid:
        return None

    cfg = load_newborn_config().get("hearing_screen") or {}
    if not cfg:
        return None
    hours = int(cfg.get("hours_after_admission", 24) or 24)
    sched = admit_dt + timedelta(hours=hours)
    if isinstance(discharge_dt, datetime) and sched > discharge_dt:
        return None
    result_weights = cfg.get("result_weights") or {"pass": 0.97, "refer": 0.03}

    outcomes = list(result_weights.keys())
    raw = np.array([float(result_weights[k]) for k in outcomes], dtype=float)
    probs = raw / raw.sum()
    outcome_key = str(outcomes[int(rng.choice(len(outcomes), p=probs))])

    outcome_code = str(cfg.get("outcome_pass" if outcome_key == "pass" else "outcome_refer") or "")
    proc_code = str(cfg.get("procedure_code") or snomed_for("newborn_screen", "hearing_aabr"))
    category_code = str(cfg.get("category_code") or snomed_for("procedure_category", "evaluation"))

    enc_id = str(_get(birth_enc, "encounter_id", "") or "")
    proc_id = f"PROC-{pid}-HEARING-SCREEN"

    return ProcedureRecord(
        procedure_id=proc_id,
        patient_id=pid,
        encounter_id=enc_id,
        procedure_type="hearing_screen_aabr",
        procedure_code=proc_code,
        procedure_system_key="snomed-ct",  # 413083006 is a SNOMED CT concept id, not CPT
        start_datetime=sched,
        end_datetime=sched + timedelta(minutes=15),
        duration_minutes=15,
        anesthesia_type=procedure_anesthesia("hearing_screen_aabr"),
        category_code=category_code,
        outcome_code=outcome_code,
    )


@dataclass(frozen=True)
class MetabolicScreenDraw:
    """The three uniforms behind one baby's metabolic screen: the verdict, the
    turnaround day and the reporting hour. The heel-stick Procedure and the
    workflow payload both read the result time (the Procedure's outcome is
    withheld while the result is pending), so the enricher draws them once
    (:func:`draw_metabolic_screen`) and hands the same draw to both."""

    verdict: float
    turnaround_day: float
    reporting_hour: float


def draw_metabolic_screen(rng: np.random.Generator) -> MetabolicScreenDraw:
    """Draw the metabolic-screen uniforms of one newborn from ``rng``."""
    verdict, turnaround_day, reporting_hour = (float(u) for u in rng.random(3))
    return MetabolicScreenDraw(verdict, turnaround_day, reporting_hour)


def _pick_weighted(keys: list[Any], weights: list[float], u: float) -> Any:
    """The key whose cumulative share of ``weights`` first exceeds ``u``."""
    total = float(sum(weights))
    acc = 0.0
    for key, weight in zip(keys, weights, strict=True):
        acc += float(weight) / total
        if u < acc:
            return key
    return keys[-1]


def build_metabolic_screen_procedure(
    record: Any, country: str, snapshot_dt: datetime | None = None, *, draw: MetabolicScreenDraw
) -> ProcedureRecord | None:
    """Tandem-MS newborn metabolic screening `ProcedureRecord` (#1252 N6).

    Universal newborn metabolic mass-screening — heel-stick capillary
    blood collected during the birth admission, tested for a panel of
    20+ inborn errors of metabolism. Detection rate ~0.1-0.3 %;
    ~99.7 % pass in real well-newborn cohorts. Locale differs only in
    the scheduled day of collection (JP day 4 before a 5-day discharge;
    US day 1 24 h post-birth before a 2-day discharge — #1263). The
    SNOMED procedure code and result distribution are locale-invariant.

    This function emits only the `Procedure` event for the collection.
    `ServiceRequest` (screening order) + `Specimen` (heel-stick blood)
    + `DiagnosticReport` (per-analyte results) are deliberately deferred
    to a follow-up — the Procedure alone gives evidence "the screening
    was performed with outcome X".

    The result time comes from ``draw`` (the newborn enricher's draw of the
    birth record, shared with the workflow payload). Skipped when
    the target day falls past discharge (defensive; applies to LOS <
    schedule_day edge cases).

    ``Procedure.outcome`` of the heel-stick is the completed collection
    (Successful) for both verdicts; the pass / refer verdict is stated on the
    result Observation and the DiagnosticReport (Issue #4424). The outcome is
    not known until the result is: when the result is reported after
    ``snapshot_dt`` (``_metabolic_screen_result_pending``, the same decision as
    the workflow payload's ``result_pending``, Issue #4387) ``outcome_code`` is
    left empty and ``outcome_pending`` is set; the draw is kept.
    """
    if not is_newborn_birth_record(record):
        return None
    encounters = _get(record, "encounters", []) or []
    if not encounters:
        return None
    birth_enc = encounters[0]
    admit_dt = _get(birth_enc, "admission_datetime", None)
    if not isinstance(admit_dt, datetime):
        return None
    discharge_dt = _get(birth_enc, "discharge_datetime", None)
    patient = _get(record, "patient", None)
    pid = str(_get(patient, "patient_id", "") or "") if patient is not None else ""
    if not pid:
        return None

    cfg = load_newborn_config().get("metabolic_screen") or {}
    if not cfg:
        return None
    sched_cfg = cfg.get("schedule_day", 4)
    locale_key = country_slot(country)
    if isinstance(sched_cfg, dict):
        schedule_day = int(sched_cfg.get(locale_key, sched_cfg.get("jp", 4)) or 4)
    else:
        schedule_day = int(sched_cfg or 4)
    # Collection at 10:00 on day N (mimicking morning-round cadence).
    day_dt = datetime(admit_dt.year, admit_dt.month, admit_dt.day, 10, 0)
    sched = day_dt + timedelta(days=schedule_day)
    if sched <= admit_dt:
        # Same-day birth: shift into afternoon so it does not tie the admit ts.
        sched = admit_dt + timedelta(hours=4)
    if isinstance(discharge_dt, datetime) and sched > discharge_dt:
        return None
    # The verdict is read in ``build_metabolic_screen_workflow_data`` from the same ``draw``.
    # The collection succeeded whatever the screen finds; the verdict is the result's (Issue #4424).
    outcome_code = str(cfg.get("procedure_outcome") or "")
    pending = _metabolic_screen_result_pending(
        _metabolic_screen_result_datetime(cfg, draw, sched, locale_key), snapshot_dt
    )
    if pending:
        outcome_code = ""
    proc_code = str(cfg.get("procedure_code") or snomed_for("newborn_screen", "metabolic"))
    category_code = str(cfg.get("category_code") or snomed_for("procedure_category", "evaluation"))

    enc_id = str(_get(birth_enc, "encounter_id", "") or "")
    proc_id = f"PROC-{pid}-METABOLIC-SCREEN"

    return ProcedureRecord(
        procedure_id=proc_id,
        patient_id=pid,
        encounter_id=enc_id,
        procedure_type="metabolic_screen_tandem_ms",
        procedure_code=proc_code,
        procedure_system_key="snomed-ct",  # 428447008 is a SNOMED CT concept id, not CPT
        start_datetime=sched,
        end_datetime=sched + timedelta(minutes=5),
        duration_minutes=5,
        anesthesia_type=procedure_anesthesia("metabolic_screen_tandem_ms"),
        category_code=category_code,
        outcome_code=outcome_code,
        outcome_pending=pending,
    )


def build_metabolic_screen_workflow_data(
    record: Any, country: str, snapshot_dt: datetime | None = None, *, draw: MetabolicScreenDraw
) -> dict[str, Any] | None:
    """Companion `ServiceRequest` + `Specimen` + `DiagnosticReport` payload
    for the tandem-MS newborn metabolic screen (#1252 N6b).

    Returns a dict stashed under
    ``record.extensions["newborn"]["metabolic_screen"]`` that the FHIR
    bundle-builders (``_bb_newborn_metabolic_screen_service_request`` /
    ``_bb_newborn_metabolic_screen_specimen`` /
    ``_bb_newborn_metabolic_screen_diagnostic_report``) walk to emit
    the diagnostic-workflow evidence a downstream consumer expects when
    querying `ServiceRequest.ndjson` or `DiagnosticReport.ndjson` for a
    newborn screening panel. The physical heel-stick event is separately
    represented as a `Procedure` by
    ``build_metabolic_screen_procedure``; the two share the same
    sampled outcome and result time, which both read the same ``draw``.

    Per-analyte Observations are deferred to a follow-up sub-scope;
    the workflow shape is built here (order → specimen → aggregate
    report) with a single conclusionCode reflecting the pass / refer
    verdict.

    Returns None on non-newborn records / missing admission datetime /
    empty pid / when the screen slot falls past discharge (mirrors the
    gate on ``build_metabolic_screen_procedure`` so the two either both
    emit or both skip).

    ``snapshot_dt`` (the end of the snapshot day, AD-32, Issue #4344): a result
    reported after it is not known at the snapshot, so the payload keeps the
    order and the collection and carries ``result_pending`` instead of
    ``result_datetime`` / ``outcome_key`` / ``outcome_code``. None keeps every
    result.
    """
    if not is_newborn_birth_record(record):
        return None
    encounters = _get(record, "encounters", []) or []
    if not encounters:
        return None
    birth_enc = encounters[0]
    admit_dt = _get(birth_enc, "admission_datetime", None)
    if not isinstance(admit_dt, datetime):
        return None
    discharge_dt = _get(birth_enc, "discharge_datetime", None)
    patient = _get(record, "patient", None)
    pid = str(_get(patient, "patient_id", "") or "") if patient is not None else ""
    if not pid:
        return None

    cfg = load_newborn_config().get("metabolic_screen") or {}
    if not cfg:
        return None
    sched_cfg = cfg.get("schedule_day", 4)
    locale_key = country_slot(country)
    if isinstance(sched_cfg, dict):
        schedule_day = int(sched_cfg.get(locale_key, sched_cfg.get("jp", 4)) or 4)
    else:
        schedule_day = int(sched_cfg or 4)
    day_dt = datetime(admit_dt.year, admit_dt.month, admit_dt.day, 10, 0)
    sched = day_dt + timedelta(days=schedule_day)
    if sched <= admit_dt:
        sched = admit_dt + timedelta(hours=4)
    if isinstance(discharge_dt, datetime) and sched > discharge_dt:
        return None

    result_weights = cfg.get("result_weights") or {"pass": 0.997, "refer": 0.003}
    outcomes = list(result_weights.keys())
    outcome_key = str(_pick_weighted(outcomes, [float(result_weights[k]) for k in outcomes], draw.verdict))
    # The verdict's result concept (the Procedure's own outcome is the completed collection).
    outcome_code = str(cfg.get("result_pass" if outcome_key == "pass" else "result_refer") or "")

    enc_id = str(_get(birth_enc, "encounter_id", "") or "")

    sr_cfg = cfg.get("service_request") or {}
    spec_cfg = cfg.get("specimen") or {}
    dr_cfg = cfg.get("diagnostic_report") or {}

    result_dt = _metabolic_screen_result_datetime(cfg, draw, sched, locale_key)
    payload: dict[str, Any] = {
        "patient_id": pid,
        "encounter_id": enc_id,
        # The order is authored at admission and completed at heel-stick.
        "ordered_datetime": admit_dt,
        "collected_datetime": sched,
    }
    if _metabolic_screen_result_pending(result_dt, snapshot_dt):
        # Reported after the snapshot (Issue #4344): pending at it, no result is known.
        payload["result_pending"] = True
        count("newborn.metabolic_screen.result_pending")
    else:
        # Reported days after the draw (Issue #3358); the FHIR ``issued`` reads this.
        payload["result_datetime"] = result_dt
        payload["outcome_key"] = outcome_key
        payload["outcome_code"] = outcome_code
    return {
        **payload,
        # Copy through the yaml codes so the FHIR emit does not need
        # to re-load the config — same pattern as other newborn
        # extension slots (bilirubin, cchd_pulse_ox).
        "order_loinc": loinc_for("newborn_screen", "panel"),
        "order_display": localized_field(sr_cfg, "order_display", "en", fallback="Newborn screening panel"),
        "order_display_ja": str(
            language_slot(sr_cfg.get("order_display"), "ja") or t("newborn_screen_display.panel", "ja")
        ),
        "order_category_code": str(sr_cfg.get("category_code") or snomed_for("order_category", "laboratory")),
        "order_category_display": str(sr_cfg.get("category_display") or "Laboratory procedure"),
        "specimen_type_code": str(spec_cfg.get("type_code") or "122554006"),
        "specimen_type_display": localized_field(spec_cfg, "type_display", "en", fallback="Capillary blood specimen"),
        "specimen_type_display_ja": str(
            language_slot(spec_cfg.get("type_display"), "ja") or t("newborn_screen_display.capillary_specimen", "ja")
        ),
        "specimen_body_site_en": str(language_slot(spec_cfg.get("body_site_text"), "en") or "Heel"),
        "specimen_body_site_ja": str(
            language_slot(spec_cfg.get("body_site_text"), "ja") or t("newborn_screen_display.heel", "ja")
        ),
        "specimen_method_en": str(
            language_slot(spec_cfg.get("collection_method_text"), "en") or "Heel-stick capillary blood collection"
        ),
        "specimen_method_ja": str(
            language_slot(spec_cfg.get("collection_method_text"), "ja") or t("newborn_screen_display.heel_stick", "ja")
        ),
        "dr_code_loinc": loinc_for("newborn_screen", "panel"),
        "dr_code_display": localized_field(dr_cfg, "code_display", "en", fallback="Newborn screening panel"),
        "dr_code_display_ja": str(
            language_slot(dr_cfg.get("code_display"), "ja") or t("newborn_screen_display.panel", "ja")
        ),
        "dr_category_code": str(dr_cfg.get("category_code") or "LAB"),
        "dr_category_display": str(dr_cfg.get("category_display") or "Laboratory"),
    }


def _metabolic_screen_result_pending(result_dt: datetime, snapshot_dt: datetime | None) -> bool:
    """Whether a screen reported at ``result_dt`` is still pending at the snapshot (AD-32).

    The one decision behind both the workflow payload's ``result_pending`` (Issue #4344) and
    the heel-stick Procedure's withheld outcome (Issue #4387). No snapshot: nothing is pending."""
    return snapshot_dt is not None and result_dt > snapshot_dt


def _metabolic_screen_result_datetime(
    cfg: dict[str, Any], draw: MetabolicScreenDraw, collected: datetime, locale_key: str
) -> datetime:
    """When the screening laboratory reports the result (Issue #3358).

    Days after collection and the reporting hour come from
    ``metabolic_screen.result_turnaround`` for the locale, read at the draw's
    uniforms.
    """
    turn = (cfg.get("result_turnaround") or {}).get(locale_key) or (cfg.get("result_turnaround") or {}).get("us")
    if not turn:
        return collected
    days = sorted(int(d) for d in turn["days"])
    day = int(_pick_weighted(days, [float(turn["days"][d]) for d in days], draw.turnaround_day))
    lo, hi = (int(h) for h in turn["hour_range"])
    time_of_day = timedelta(hours=lo + (hi - lo) * draw.reporting_hour)
    return datetime(collected.year, collected.month, collected.day) + timedelta(days=day) + time_of_day


def build_bilirubin_observations(record: Any, rng: np.random.Generator) -> list[dict[str, Any]]:
    """Transcutaneous bilirubin (TcB) daily readings across the birth
    admission (#1252 N7).

    LOINC 58941-6. One reading per scheduled day (per
    `newborn_screening.yaml::bilirubin.schedule_days`, default day
    1 / 2 / 3), one trajectory per baby: a per-baby level correlated across
    days (`bilirubin.level_correlation`, Issue #3668), each day's marginal the
    configured normal, drawn from ``rng`` (the newborn enricher's generator of
    the birth record). Skipped for days that fall past
    discharge.

    Returns a list of `{"day": N, "timestamp": dt, "value_mg_dl": float,
    "loinc": <bilirubin LOINC>}` dicts. The FHIR emit layer walks this list.
    """
    if not is_newborn_birth_record(record):
        return []
    encounters = _get(record, "encounters", []) or []
    if not encounters:
        return []
    birth_enc = encounters[0]
    admit_dt = _get(birth_enc, "admission_datetime", None)
    if not isinstance(admit_dt, datetime):
        return []
    discharge_dt = _get(birth_enc, "discharge_datetime", None)
    patient = _get(record, "patient", None)
    pid = str(_get(patient, "patient_id", "") or "") if patient is not None else ""
    if not pid:
        return []

    cfg = load_newborn_config().get("bilirubin") or {}
    schedule_days = list(cfg.get("schedule_days") or [1, 2, 3])
    hour_of_day = int(cfg.get("hour_of_day", 10) or 10)
    mean_by_day = cfg.get("mean_by_day") or {}
    std_by_day = cfg.get("std_by_day") or {}
    clamp_min = float(cfg.get("clamp_min", 2.0) or 2.0)
    clamp_max = float(cfg.get("clamp_max", 20.0) or 20.0)
    loinc = loinc_for("newborn_screen", "bilirubin_transcutaneous")

    # Issue #3668: one trajectory per baby. One generator gives the baby's
    # level z (shared by every day) and one variation per scheduled day, drawn
    # for every scheduled day in order whether or not the day falls past
    # discharge, so a reading never depends on the stay length. Each day's
    # standardised value is rho * z + sqrt(1 - rho^2) * eps, which keeps the
    # day's marginal N(mean, std) while consecutive days stay close.
    rho = float(cfg.get("level_correlation", 0.0) or 0.0)
    level = float(rng.normal())
    variation = {str(day): float(rng.normal()) for day in schedule_days}

    day_base = datetime(admit_dt.year, admit_dt.month, admit_dt.day, hour_of_day, 0)
    out: list[dict[str, Any]] = []
    for day in schedule_days:
        try:
            d = int(day)
        except (TypeError, ValueError):
            continue
        ts = day_base + timedelta(days=d)
        if ts <= admit_dt:
            continue
        if isinstance(discharge_dt, datetime) and ts > discharge_dt:
            continue
        mean = float((mean_by_day or {}).get(d) or (mean_by_day or {}).get(str(d)) or 6.0 + d * 2.0)
        std = float((std_by_day or {}).get(d) or (std_by_day or {}).get(str(d)) or 2.0)
        z = rho * level + (1.0 - rho * rho) ** 0.5 * variation[str(day)]
        value = mean + std * z
        value = max(clamp_min, min(clamp_max, value))
        out.append({"day": d, "timestamp": ts, "value_mg_dl": round(value, 1), "loinc": loinc})
    return out


def build_cchd_pulse_ox(record: Any, rng: np.random.Generator) -> list[dict[str, Any]]:
    """CCHD (Critical Congenital Heart Disease) pulse-oximetry screen
    (#1252 N7).

    Right-hand + one-foot SpO2 at ≥ 24 h post-birth. LOINC 59408-5
    with body-site distinction encoded in the emit layer. Well-newborn
    cohort: both readings ~97 %, ~99.9 % pass. Skipped when the 24 h
    slot falls past discharge (defensive).

    Returns a list of `{"site": "right_hand" | "foot", "timestamp": dt,
    "value_pct": int, "loinc": <pulse-oximetry LOINC>}` dicts. The FHIR emit layer
    renders one Observation per body site.
    """
    if not is_newborn_birth_record(record):
        return []
    encounters = _get(record, "encounters", []) or []
    if not encounters:
        return []
    birth_enc = encounters[0]
    admit_dt = _get(birth_enc, "admission_datetime", None)
    if not isinstance(admit_dt, datetime):
        return []
    discharge_dt = _get(birth_enc, "discharge_datetime", None)
    patient = _get(record, "patient", None)
    pid = str(_get(patient, "patient_id", "") or "") if patient is not None else ""
    if not pid:
        return []

    cfg = load_newborn_config().get("cchd_pulse_ox") or {}
    hours = int(cfg.get("hours_after_admission", 24) or 24)
    sched = admit_dt + timedelta(hours=hours)
    if isinstance(discharge_dt, datetime) and sched > discharge_dt:
        return []
    loinc = loinc_for("newborn_screen", "pulse_oximetry")
    clamp_min = int(cfg.get("clamp_min", 90) or 90)
    clamp_max = int(cfg.get("clamp_max", 100) or 100)

    def _sample(mean: float, std: float) -> int:
        v = int(round(float(rng.normal(mean, std))))
        return max(clamp_min, min(clamp_max, v))

    rh_mean = float(cfg.get("right_hand_spo2_mean", 97) or 97)
    rh_std = float(cfg.get("right_hand_spo2_std", 1) or 1)
    ft_mean = float(cfg.get("foot_spo2_mean", 97) or 97)
    ft_std = float(cfg.get("foot_spo2_std", 1) or 1)
    return [
        {"site": "right_hand", "timestamp": sched, "value_pct": _sample(rh_mean, rh_std), "loinc": loinc},
        {"site": "foot", "timestamp": sched, "value_pct": _sample(ft_mean, ft_std), "loinc": loinc},
    ]


def build_ophthalmic_prophylaxis(record: Any, country: str) -> list[MedicationAdministration]:
    """Erythromycin ophthalmic prophylaxis at birth (US only) — #1252 N7.

    CDC-recommended for every US newborn (protection against neonatal
    gonococcal ophthalmia). Not JP standard.

    Config in `newborn_screening.yaml::ophthalmic_prophylaxis` — JP
    branch declares `drug_name = ""` which the engine reads as "not
    administered" and returns an empty list.
    """
    if not is_newborn_birth_record(record):
        return []
    encounters = _get(record, "encounters", []) or []
    if not encounters:
        return []
    birth_enc = encounters[0]
    admit_dt = _get(birth_enc, "admission_datetime", None)
    if not isinstance(admit_dt, datetime):
        return []
    cfg = (load_newborn_config().get("ophthalmic_prophylaxis") or {}).get(country_slot(country)) or {}
    drug_name = str(cfg.get("drug_name") or "")
    if not drug_name:
        return []
    dose = str(cfg.get("dose") or "")
    route = str(cfg.get("route") or "OPH")
    within_hours = int(cfg.get("within_hours_of_birth", 1) or 1)
    sched = admit_dt + timedelta(hours=min(within_hours, 24))
    enc_id = str(_get(birth_enc, "encounter_id", "") or "")
    order_id = f"ORD-{enc_id}-OPH-PROPHYLAXIS" if enc_id else "ORD-OPH-PROPHYLAXIS"
    return [
        MedicationAdministration(
            order_id=order_id,
            drug_name=drug_name,
            scheduled_datetime=sched,
            actual_datetime=sched,
            status="given",
            dose=dose,
            route=route,
        )
    ]
