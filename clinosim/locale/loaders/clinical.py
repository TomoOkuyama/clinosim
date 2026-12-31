"""Clinical / population locale loaders — specialty routing, chronic
medications, pregnancy substitutions, perinatal / actuarial / mortality /
chemo configs, lab reference ranges, chronic follow-up, health screening,
IV infusion defaults.

Extracted from the historical god-file ``clinosim/locale/loader.py`` as
step C2a of the full-review Phase C locale split, continuing the B1
pattern (narrative loader cluster → ``locale/loaders/narrative.py``).

Every function is re-exported at module scope on ``clinosim.locale.loader``
so each historical ``from clinosim.locale.loader import load_X`` call
site keeps working unchanged.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import cache, lru_cache
from typing import Any

from pydantic import BaseModel, ConfigDict

from clinosim.locale._io import _LOCALE_DIR, _country_dir, _load_yaml


@cache
def load_specialty_routing() -> list[dict[str, Any]]:
    """Load Phase 1 specialty-routing table (chronic → specialty + cadence).

    Issue #1698 Phase 1. Returns the ``routes:`` list from
    ``clinosim/locale/shared/specialty_routing.yaml`` or ``[]`` when the
    file is missing / malformed. Each row carries ``requires_chronic`` or
    ``requires_chronic_prefix`` (list[str]) or ``requires_concept_group``
    (a value-set name, Issue #2290) + ``specialty`` (str) +
    ``cadence`` (str ∈ {"annual", "semi_annual", "quarterly"}) +
    ``clinical_basis`` (free-text citation).
    """
    data = _load_yaml(_LOCALE_DIR / "shared" / "specialty_routing.yaml", fallback={})
    routes = data.get("routes") if isinstance(data, dict) else None
    return list(routes) if isinstance(routes, list) else []


@cache
def load_chronic_medications() -> dict[str, Any]:
    """Load chronic condition home medications and monitoring rules.

    Issue #458: import-time route vocabulary validation. Same silent-no-op
    class as the disease / encounter YAMLs; an unknown `route:` string here
    would silently emit `{"text": VALUE}` with no SNOMED coding on the FHIR
    side.
    """
    data = _load_yaml(_LOCALE_DIR / "shared" / "chronic_medications.yaml", fallback={})
    _validate_chronic_medications_route_vocabulary(data)
    return data


def _validate_chronic_medications_route_vocabulary(data: Any) -> None:
    """Delegate to the single-sourced canonical validator (Issue #458)."""
    from clinosim.codes.route import iter_route_values, validate_yaml_route_value

    for raw in iter_route_values(data):
        validate_yaml_route_value(raw, source="chronic_medications.yaml")
    from clinosim.codes.frequency import iter_frequency_values, validate_yaml_frequency_label

    for raw in iter_frequency_values(data):
        validate_yaml_frequency_label(raw, source="chronic_medications.yaml")


@cache
def load_pregnancy_substitutions() -> dict[str, dict[str, Any]]:
    """Load pregnancy-contraindicated → pregnancy-safe drug substitution table
    (Issue #1321, META #1392 Cluster A part 5).

    Returned as ``{original_drug_name: {substitute: ..., dose: ..., ...}}``
    for direct O(1) lookup at outpatient prescription-renewal time. Falls
    back to empty dict if the YAML is missing (defensive)."""
    data = _load_yaml(_LOCALE_DIR / "shared" / "pregnancy_substitutions.yaml", fallback={})
    return data.get("substitutions", {}) or {}


@cache
def load_perinatal_config() -> dict[str, Any]:
    """Load perinatal delivery configuration (Issue #957 Tier-3-B).

    Consumers query the ``encounter`` block for admission/discharge
    diagnosis + LOS + department, the ``procedure`` block for the
    JP/US billing code emitted on the delivery encounter, and the
    ``scheduling`` block for the delivery-month range used by the
    healthcare-calendar delivery-event scheduler.
    """
    return _load_yaml(_LOCALE_DIR / "shared" / "perinatal.yaml", fallback={})


class DeliveryOrderRow(BaseModel):
    """One medication of a delivery order set (perinatal.yaml, Issue #4199)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id_suffix: str
    drug_name: str
    dose: float
    unit: str
    route: str
    offset_minutes: int
    intent_key: str


class _DeliveryOrderSets(BaseModel):
    """The two order-set blocks of perinatal.yaml; the rest of the file is not modelled."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cesarean: list[DeliveryOrderRow]
    vaginal: list[DeliveryOrderRow]


@cache
def load_delivery_order_sets() -> dict[str, list[dict[str, Any]]]:
    """Load the delivery order sets, validated (Issue #4199).

    Returns ``{"cesarean": [...], "vaginal": [...]}``: the rows of
    ``cesarean.intraoperative_orders`` and ``vaginal.intrapartum_orders`` in file
    order, each ``{id_suffix, drug, dose, unit, route, offset_minutes, intent_key}``.
    """
    cfg = load_perinatal_config()
    sets = _DeliveryOrderSets.model_validate(
        {
            "cesarean": (cfg.get("cesarean") or {}).get("intraoperative_orders"),
            "vaginal": (cfg.get("vaginal") or {}).get("intrapartum_orders"),
        }
    )
    return {
        "cesarean": [r.model_dump() for r in sets.cesarean],
        "vaginal": [r.model_dump() for r in sets.vaginal],
    }


@cache
def load_actuarial_life_table() -> dict[str, Any]:
    """Load all-cause age × sex annual mortality qx for US + JP (Issue #1114 C11g-1).

    Top-level shape:
        annual_mortality_qx.<country>.<sex>.<age_lower> -> qx  (float, [0, 1])
        community_death_share.<country> -> float
        provenance.<country> -> {source, reference_year, document, tables_consulted}

    Values are 5-year band means of single-year qx from national period
    life tables (US CDC NVSR 71-01 2020; JP 厚労省 第23回完全生命表 2020).
    ``community_death_share.<country>`` is the calibrated fraction of
    all-cause deaths drawn as community deaths. Consumed by
    ``clinosim.modules.population.mortality`` (Issue #2167).
    """
    return _load_yaml(_LOCALE_DIR / "shared" / "actuarial_life_table.yaml", fallback={})


@cache
def load_condition_mortality_smr() -> dict[str, Any]:
    """Load the sparse per-ICD SMR table used by the forward community
    mortality draw (``clinosim.modules.population.mortality``, Issue #2167).

    Top-level shape:
        smr_table.<icd> -> float (≥ 1.0 typically)
        combine_method -> str ("geometric_mean")
    """
    return _load_yaml(_LOCALE_DIR / "shared" / "condition_mortality_smr.yaml", fallback={})


@cache
def load_comorbidity_progression_multipliers() -> dict[str, Any]:
    """Load comorbidity interaction config for the aging hook's
    ``_disease_progression`` pass. Describes how one chronic condition
    accelerates another's stage progression — e.g. diabetes with poor
    glycemic control accelerating CKD stage transitions (diabetic
    nephropathy).

    Top-level shape:
        comorbidity_progression_multipliers.<target_icd>.<rule_name>
          .requires_any_chronic -> list[str] (any-match trigger ICDs)
          .glycemic_tiers -> list[{gc_lt: float, multiplier: float}]
                             (optional; applied in listed order, first
                             matching tier wins)
          .default_multiplier -> float (optional; applied when the
                             trigger matches but no gc tier matches)

    Looked up by ``_comorbidity_multiplier`` at the point of applying
    the Bernoulli draw on the target's annual_advance_probability.
    """
    return _load_yaml(_LOCALE_DIR / "shared" / "comorbidity_progression_multipliers.yaml", fallback={})


@cache
def load_single_gene_diseases() -> dict[str, Any]:
    """Load per-disease single-gene inheritance config for Issue #1581
    Phase C.3. Returns the shape documented in
    ``clinosim/locale/shared/single_gene_diseases.yaml``.

    Top-level shape:
        single_gene_diseases.<icd>.display -> str
        single_gene_diseases.<icd>.inheritance_pattern -> str
          ("autosomal_recessive" | "x_linked_recessive")
        single_gene_diseases.<icd>.carrier_frequency_by_race ->
          dict[str, float]  # race → carrier frequency (hetero + homo)
    """
    return _load_yaml(_LOCALE_DIR / "shared" / "single_gene_diseases.yaml", fallback={})


@cache
def load_chemo_regimens() -> dict[str, Any]:
    """Load chemotherapy regimen library + per-cancer assignment table.

    Issue #957 Tier-3-A: cycle-based chemotherapy scheduling. Consumers
    (population healthcare-calendar generator, chemo_visit emit path)
    query the top-level ``regimens`` dict for cycle interval / drugs /
    course_cycles, ``by_cancer`` for the per-cancer-code assignment
    probability distribution, ``procedure`` for the JP/US billing code
    on the emitted Procedure resource, and ``encounter`` for the visit
    reason string.
    """
    return _load_yaml(_LOCALE_DIR / "shared" / "chemo_regimens.yaml", fallback={})


def chemo_regimen_days(regimen: dict[str, Any]) -> list[int]:
    """The days of a regimen's cycle on which it is given, ascending (Issue
    #4620): the distinct ``day`` values of its ``cycle_orders`` entries, 1 when
    an entry states none. A regimen without entries is given on Day 1."""
    days = {int(e.get("day") or 1) for e in regimen.get("cycle_orders") or [] if isinstance(e, dict)}
    return sorted(days) or [1]


def chemo_orders_of_day(regimen: dict[str, Any], day: int) -> list[dict[str, Any]]:
    """The ``cycle_orders`` entries a regimen gives on cycle ``day`` (an entry
    without ``day`` is a Day-1 entry), in the regimen's order (Issue #4620)."""
    return [e for e in regimen.get("cycle_orders") or [] if isinstance(e, dict) and int(e.get("day") or 1) == day]


def regimen_emetic_risk(regimen: dict[str, Any], country: str) -> str:
    """The emetic-risk class of a regimen in ``country`` (Issue #4878): the regimen's
    ``emetic_risk`` is one word for both countries or a ``{US: .., JP: ..}`` map;
    a regimen that states none is ``minimal`` (no premedication)."""
    risk = regimen.get("emetic_risk") or "minimal"
    if isinstance(risk, dict):
        return str(risk.get(country.upper()) or "minimal")
    return str(risk)


def chemo_premedication(regimen: dict[str, Any], day: int, country: str) -> tuple[list[dict[str, Any]], int]:
    """The antiemetic premedication a chemotherapy visit of cycle ``day`` gives and how many
    minutes before the first antineoplastic drug (Issue #4878): the ``antiemetic_premedication``
    entries of the regimen's emetic-risk class in ``country``, on the days the regimen lists in
    ``premedication_days`` (Day 1 when it lists none); empty for a minimal-risk regimen."""
    if day not in (regimen.get("premedication_days") or [1]):
        return [], 0
    table = load_chemo_regimens().get("antiemetic_premedication") or {}
    entries = ((table.get("classes") or {}).get(regimen_emetic_risk(regimen, country)) or {}).get(country.upper()) or []
    return [dict(e) for e in entries], int(table.get("lead_minutes") or 0)


@lru_cache(maxsize=8)
def load_reference_ranges(country: str) -> dict[str, Any]:
    """Load lab reference range data for a country.

    Returns dict with 'source_url', 'source_name', and 'ranges' keys.
    Example: load_reference_ranges("JP") -> {"ranges": {"CRP": [{"low": 0, ...}], ...}}
    """
    return _load_yaml(_country_dir(country) / "reference_range_lab.yaml", fallback={})


def checkup_criterion(lab_name: str, country: str) -> dict[str, Any] | None:
    """The statutory health-checkup criterion of ``lab_name`` (Issue #2300,
    #3167): ``{"high", "unit", "text"}`` from ``reference_range_lab.yaml``
    ``checkup_ranges``, where ``high`` means "H at or above this value".
    ``None`` when the country has no criterion for the analyte."""
    criterion = (load_reference_ranges(country).get("checkup_ranges") or {}).get(lab_name)
    return dict(criterion) if criterion else None


@cache
def load_chronic_age_limits() -> dict[str, Any]:
    """Per-code age limits (``chronic_onset_min_age.yaml``; Issue #2286):
    ``codes`` (onset floor), ``implied_chronic_min_years`` (inpatient
    implied-chronic gate) and ``adult_only_codes`` (eval pediatric check)."""
    return _load_yaml(_LOCALE_DIR / "shared" / "chronic_onset_min_age.yaml", fallback={})


_FOLLOWUP_PROCEDURE_CADENCES = ("every_visit", "baseline_only", "annual", "semi_annual")


def _check_followup_procedure_cadences(data: dict[str, Any]) -> None:
    """``frequency`` of a follow-up procedure is one of the four cadences the visit code branches on
    (``simulator.outpatient``); another word would be done at every visit without a message."""
    for code, block in data.items():
        for entry in (block.get("procedures") or []) if isinstance(block, dict) else []:
            if entry.get("frequency") not in _FOLLOWUP_PROCEDURE_CADENCES:
                raise ValueError(
                    f"chronic_followup.yaml {code}: procedure frequency {entry.get('frequency')!r} "
                    f"not in {_FOLLOWUP_PROCEDURE_CADENCES}"
                )


def _check_followup_procedure_types(data: dict[str, Any]) -> None:
    """A follow-up procedure is named by its id in the procedure catalog, which gives its name in each
    language; the id is what the record keeps (``ProcedureRecord.procedure_type``)."""
    from clinosim.codes.procedures import catalog_procedure_types

    for code, block in data.items():
        for entry in (block.get("procedures") or []) if isinstance(block, dict) else []:
            if entry.get("type") not in catalog_procedure_types():
                raise ValueError(
                    f"chronic_followup.yaml {code}: procedure type {entry.get('type')!r} is not an id of the "
                    "procedure catalog (codes/data/clinosim-procedure-catalog.yaml); add it there with its names"
                )


@cache
def load_chronic_followup() -> dict[str, Any]:
    """Load chronic disease outpatient follow-up schedules."""
    data = _load_yaml(_LOCALE_DIR / "shared" / "chronic_followup.yaml", fallback={})
    _check_followup_procedure_cadences(data)
    _check_followup_procedure_types(data)
    return data


# Vitals tokens in chronic_followup.yaml → VitalSignRecord field groups.
_FOLLOWUP_VITAL_FIELDS: dict[str, str] = {
    "systolic_bp": "bp",
    "diastolic_bp": "bp",
    "heart_rate": "hr",
    "spo2": "spo2",
    "respiratory_rate": "rr",
    "temperature": "temp",
    "weight": "weight",
}


def chronic_followup_vitals(code: str) -> frozenset[str] | None:
    """Vital-sign groups measured at a follow-up visit for ``code`` (``bp`` /
    ``hr`` / ``spo2`` / ``rr`` / ``temp`` / ``weight``), from its ``vitals`` list
    in chronic_followup.yaml; ``None`` when the code has no list (Issue #2287).

    Looks up the code, then its ICD category (``E11.9`` → ``E11``).
    """
    data = load_chronic_followup()
    spec = data.get(code) or data.get(code.split(".")[0]) if code else None
    vitals = spec.get("vitals") if isinstance(spec, dict) else None
    if not vitals:
        return None
    unknown = [v for v in vitals if v not in _FOLLOWUP_VITAL_FIELDS]
    if unknown:
        raise ValueError(f"chronic_followup.yaml: {code} has unknown vitals {unknown}")
    return frozenset(_FOLLOWUP_VITAL_FIELDS[v] for v in vitals)


def visit_vitals(key: str) -> frozenset[str] | None:
    """Vital-sign groups measured at the non-follow-up visit ``key`` (the
    ``_visit_vitals`` table of chronic_followup.yaml, Issue #3464); ``None``
    when the table has no entry."""
    vitals = (load_chronic_followup().get("_visit_vitals") or {}).get(key)
    if not vitals:
        return None
    unknown = [v for v in vitals if v not in _FOLLOWUP_VITAL_FIELDS]
    if unknown:
        raise ValueError(f"chronic_followup.yaml: _visit_vitals.{key} has unknown vitals {unknown}")
    return frozenset(_FOLLOWUP_VITAL_FIELDS[v] for v in vitals)


def well_child_vitals(disease_id: str, age_years: int | None) -> frozenset[str] | None:
    """Vital-sign groups a well-child visit of ``disease_id`` for a child of
    ``age_years`` measures beyond temperature and heart rate (the
    ``_well_child_vitals`` table of chronic_followup.yaml, Issue #3653);
    ``None`` when the table does not apply (another visit, a younger child, an
    unknown age)."""
    spec = load_chronic_followup().get("_well_child_vitals") or {}
    if age_years is None or disease_id not in (spec.get("disease_ids") or []):
        return None
    if age_years < int(spec["min_age_years"]):
        return None
    unknown = [v for v in spec["vitals"] if v not in _FOLLOWUP_VITAL_FIELDS]
    if unknown:
        raise ValueError(f"chronic_followup.yaml: _well_child_vitals has unknown vitals {unknown}")
    return frozenset(_FOLLOWUP_VITAL_FIELDS[v] for v in spec["vitals"])


class _ChronicFollowupIntervals(BaseModel):
    """``chronic_followup_interval.yaml`` of a country: the months between a
    chronic condition's follow-up visits where the country's practice differs
    from the shared ``chronic_followup.yaml`` (Issue #5057)."""

    model_config = ConfigDict(extra="forbid")

    follow_up_interval_months: dict[str, int]
    max_visits_per_year: int | None = None


@lru_cache(maxsize=4)
def load_chronic_followup_interval_overrides(country: str) -> dict[str, int]:
    """Months between follow-up visits per chronic condition code that
    ``country`` sets itself (``locale/<cc>/chronic_followup_interval.yaml``);
    empty for a country without the file, which keeps the shared intervals."""
    data = _load_yaml(_country_dir(country) / "chronic_followup_interval.yaml", fallback={})
    if not data:
        return {}
    intervals = _ChronicFollowupIntervals.model_validate(data).follow_up_interval_months
    shared = load_chronic_followup()
    for code, months in intervals.items():
        if not isinstance(shared.get(code), dict):
            raise ValueError(
                f"chronic_followup_interval.yaml ({country}): {code} has no schedule in chronic_followup.yaml"
            )
        if months < 1:
            raise ValueError(f"chronic_followup_interval.yaml ({country}): {code} needs a positive interval")
    return dict(intervals)


def chronic_visits_max_per_year(country: str, default: int) -> int:
    """Most chronic-management visits a patient has in a year: the country's own
    ``max_visits_per_year`` in ``chronic_followup_interval.yaml`` (Japan, Issue #5062,
    where diagnosed patients are seen about monthly), else ``default``."""
    value = _max_visits_per_year(country)
    return default if value is None else value


@lru_cache(maxsize=32)
def _max_visits_per_year(country: str) -> int | None:
    """The country's own ``max_visits_per_year``, or ``None``; read once per country (it is asked for per patient)."""
    data = _load_yaml(_country_dir(country) / "chronic_followup_interval.yaml", fallback={})
    if not data:
        return None
    value = _ChronicFollowupIntervals.model_validate(data).max_visits_per_year
    if value is None:
        return None
    if value < 1:
        raise ValueError(f"chronic_followup_interval.yaml ({country}): max_visits_per_year must be positive")
    return int(value)


def chronic_followup_interval_months(codes: Iterable[str], country: str) -> int | None:
    """Months between a patient's chronic follow-up visits: the shortest
    ``follow_up_interval_months`` (default 3) among their followed-up codes, as
    the population calendar schedules them; ``None`` when no code is followed
    up (Issue #2287). A ``country`` that sets its own interval for a code
    (``chronic_followup_interval.yaml``, Issue #5057) uses it in place of the
    shared one; any other country reads the shared value."""
    data = load_chronic_followup()
    own = load_chronic_followup_interval_overrides(country)
    months = [
        int(own[c]) if c in own else int(spec.get("follow_up_interval_months", 3))
        for c in codes
        if isinstance(spec := data.get(c), dict)
    ]
    return min(months) if months else None


@cache
def load_health_screening_visit_reason() -> dict[str, Any]:
    """Load cross-locale visit-reason display for `health_screening` events.

    Keyed by screening sub-kind (`event.disease_id`); each entry carries
    `en` + `ja` display. A `fallback` key supplies the generic bilingual
    pair when a sub-kind has no explicit row. Consumed by
    ``clinosim/simulator/engine.py`` at the `generate_healthcare_calendar`
    emission point — hardcoded-review Phase A7.
    """
    return _load_yaml(
        _LOCALE_DIR / "shared" / "health_screening_visit_reason.yaml",
        fallback={},
    )


@cache
def load_iv_infusion_defaults() -> dict[str, Any]:
    """Load per-drug default IV infusion rate / bolus duration catalog.

    Referenced by ``clinosim.modules.output.fhir_r4.lib.dosage
    .resolve_iv_infusion_default`` when emitting ``MedicationRequest
    .dosageInstruction.doseAndRate.rateQuantity`` (continuous drips) or
    ``dosageInstruction.timing.repeat.duration`` (intermittent bolus) for
    IV-route orders — Issue #966.

    Returned shape:

        {
          "drugs":  {<normalized name>: {"mode": ..., "rate_value": N, ...}},
          "aliases": {<shorthand>: <catalog key>},
          "default": {"mode": "bolus", "duration_minutes": 30},
        }

    Single source of truth for tunable clinical constants
    (feedback_constants_live_in_external_config.md); the Python side holds
    only mode dispatch logic and the fallback default block.
    """
    return _load_yaml(_LOCALE_DIR / "shared" / "iv_infusion_defaults.yaml", fallback={})


@lru_cache(maxsize=4)
def load_ckd_under60_prevalence(country: str) -> list[dict[str, Any]]:
    """Age bands for RNG-neutral N18 assignment below 60 (empty when absent)."""
    data = _load_yaml(_country_dir(country) / "ckd_under60_prevalence.yaml", fallback={})
    return list((data or {}).get("bands") or [])


class _MaintenanceDialysisShare(BaseModel):
    """``maintenance_dialysis_share.yaml``: the share of CKD stage G5 patients
    on maintenance dialysis (Issue #4644)."""

    model_config = ConfigDict(extra="forbid")

    share: float


@lru_cache(maxsize=4)
def load_maintenance_dialysis_share(country: str) -> float:
    """Share of CKD stage G5 patients on maintenance dialysis in ``country``
    (``0.0`` for a country without the file: no patient is marked)."""
    data = _load_yaml(_country_dir(country) / "maintenance_dialysis_share.yaml", fallback={})
    if not data:
        return 0.0
    return _MaintenanceDialysisShare.model_validate(data).share


class _StageBand(BaseModel):
    """One age band of a country's starting stage mix."""

    model_config = ConfigDict(extra="forbid")

    min_age: int
    max_age: int
    distribution: dict[str, float]


class _StageInitialMix(BaseModel):
    """A country's starting stage mix of one staged condition."""

    model_config = ConfigDict(extra="forbid")

    initial_distribution: dict[str, float]
    initial_distribution_by_age: list[_StageBand] = []


# Unbounded on purpose: the key is (country, name) and the longitudinal engine asks for every
# onset event and staged condition of every person-year; a bound of 8 below the 35 event names
# evicted every entry and re-read the YAML on each call (Issue #5071).
@cache
def load_stage_initial_mix(country: str, icd_base: str) -> _StageInitialMix | None:
    """The country's own starting stage mix of the staged condition ``icd_base``
    (``locale/<country>/stage_initial_distribution.yaml``), or ``None`` when the
    country keeps the shared mix of the longitudinal stage model (Issue #5065)."""
    data = _load_yaml(_country_dir(country) / "stage_initial_distribution.yaml", fallback={})
    body = (data or {}).get(icd_base)
    return _StageInitialMix.model_validate(body) if body else None


class _OnsetRateBand(BaseModel):
    """One age band of a country's yearly onset rate."""

    model_config = ConfigDict(extra="forbid")

    min_age: int
    max_age: int
    rate: float


class _OnsetRates(BaseModel):
    """A country's own yearly onset rates of one onset event."""

    model_config = ConfigDict(extra="forbid")

    base_rate_by_age_band: list[_OnsetRateBand]


# Unbounded on purpose: the key is (country, name) and the longitudinal engine asks for every
# onset event and staged condition of every person-year; a bound of 8 below the 35 event names
# evicted every entry and re-read the YAML on each call (Issue #5071).
@cache
def load_onset_rate_bands(country: str, event_name: str) -> list[_OnsetRateBand] | None:
    """The country's own yearly onset rates by age band of the onset event ``event_name``
    (``locale/<country>/chronic_onset_rates.yaml``), or ``None`` when the country keeps the shared
    rate of the longitudinal event file (Issue #5065)."""
    data = _load_yaml(_country_dir(country) / "chronic_onset_rates.yaml", fallback={})
    body = (data or {}).get(event_name)
    return _OnsetRates.model_validate(body).base_rate_by_age_band if body else None
