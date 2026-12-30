"""Triage engine: loads and validates the triage protocols, then samples the triage level (JTAS or
ESI) and the arrival mode of an emergency encounter. It sets the triage level of generated ED
encounters.

Loader + 6-layer validator + JTAS/ESI level + arrival_mode sampling.
POST_ENCOUNTER enricher entry:triage_enricher。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim import determinism
from clinosim.country_profile import implementation, register_implementation
from clinosim.datafiles import load_validated_yaml
from clinosim.fired_counters import count
from clinosim.modules._shared import normalize_probabilities

_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"

SUPPORTED_LEVEL_SYSTEMS: frozenset[str] = frozenset({"JTAS", "ESI"})


# Triage scales (Issue #3144): registered under ``triage_scale`` and selected by
# the country profile (``implementations.triage_scale``). Each returns the
# level-system name the scale's levels are recorded under; both scales draw
# their level from the same severity distribution (:func:`sample_triage_level`).
# JTAS is in ``clinosim/countries/jp/triage.py``.
@register_implementation("triage_scale", "esi")
def _esi_scale() -> str:
    """Emergency Severity Index."""
    return "ESI"


def triage_scale(country: str) -> str:
    """Level system (``ESI`` / ``JTAS``) of the triage scale ``country`` uses."""
    return str(implementation("triage_scale", country)())


SUPPORTED_ARRIVAL_MODES: frozenset[str] = frozenset({"walk-in", "ambulance", "police", "helicopter", "private_vehicle"})
SUPPORTED_SEVERITIES: frozenset[str] = frozenset({"mild", "moderate", "severe"})


class _TriageSystem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    levels: dict[str, Any] = {}


class _ResourceRule(BaseModel):
    """ESI v4 resource rule (decision point C): the level for 0 / 1 / >= 2
    resource types, and which medication routes and procedure orders count."""

    model_config = ConfigDict(extra="forbid")

    level_by_count: list[str]
    parenteral_routes: list[str]
    non_resource_procedures: list[str]

    @field_validator("level_by_count")
    @classmethod
    def _three_levels(cls, levels: list[str]) -> list[str]:
        if len(levels) != 3 or any(lv not in {"3", "4", "5"} for lv in levels):
            raise ValueError(f"resource_rule.level_by_count must be 3 levels in 3-5, got {levels}")
        return levels


class TriageProtocols(BaseModel):
    """Shape of triage_protocols.yaml: both level systems with levels 1-5,
    the supported arrival modes, and a severity → level distribution that
    sums to ~1.0 for each severity."""

    model_config = ConfigDict(extra="forbid")

    triage_systems: dict[str, _TriageSystem]
    arrival_modes: list[str]
    severity_to_triage_distribution: dict[str, dict[str, float]]
    arrival_mode_base_distribution: dict[str, float]
    resource_rule: _ResourceRule
    arrival_mode_severity_multipliers: dict[str, dict[str, float]]
    admitted_ed_stay_minutes: int = Field(gt=0)

    @model_validator(mode="before")
    @classmethod
    def _not_empty(cls, data: Any) -> Any:
        if not data:
            raise ValueError("triage_protocols.yaml: empty top-level")
        if not isinstance(data.get("triage_systems"), dict):
            raise ValueError("triage_protocols.yaml: missing 'triage_systems' key")
        return data

    @field_validator("triage_systems")
    @classmethod
    def _both_systems_with_five_levels(cls, ts: dict[str, _TriageSystem]) -> dict[str, _TriageSystem]:
        if set(ts) != SUPPORTED_LEVEL_SYSTEMS:
            missing, extra = SUPPORTED_LEVEL_SYSTEMS - set(ts), set(ts) - SUPPORTED_LEVEL_SYSTEMS
            raise ValueError(
                f"triage_protocols.yaml triage_systems ↔ SUPPORTED_LEVEL_SYSTEMS "
                f"drift: missing={sorted(missing)}, extra={sorted(extra)} "
                f"(must be exactly JTAS+ESI)"
            )
        for sys_name, system in ts.items():
            if set(system.levels) != {"1", "2", "3", "4", "5"}:
                raise ValueError(
                    f"triage_protocols.yaml[{sys_name}]: levels must be exactly 1-5, got {sorted(system.levels)}"
                )
        return ts

    @field_validator("arrival_modes")
    @classmethod
    def _supported_arrival_modes(cls, modes: list[str]) -> list[str]:
        if set(modes) != SUPPORTED_ARRIVAL_MODES:
            raise ValueError("triage_protocols.yaml arrival_modes ↔ SUPPORTED_ARRIVAL_MODES drift")
        return modes

    @field_validator("severity_to_triage_distribution")
    @classmethod
    def _every_severity_sums_to_one(cls, dist: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
        if set(dist) != SUPPORTED_SEVERITIES:
            raise ValueError("triage_protocols.yaml severity_to_triage_distribution keys drift")
        for sev, probs in dist.items():
            total = sum(probs.values())
            if not (0.99 <= total <= 1.01):
                raise ValueError(f"triage_protocols.yaml[severity={sev}] probs must sum to ~1.0, got {total}")
        return dist

    @field_validator("arrival_mode_base_distribution")
    @classmethod
    def _base_distribution_covers_the_arrival_modes(cls, base: dict[str, float]) -> dict[str, float]:
        if set(base) != SUPPORTED_ARRIVAL_MODES:
            raise ValueError("arrival_mode_base_distribution keys drift")
        return base


@cache
def load_triage_protocols() -> dict[str, Any]:
    """Load triage_protocols.yaml + validate."""
    return load_validated_yaml(_REF_DIR / "triage_protocols.yaml", TriageProtocols)


def admitted_ed_stay() -> timedelta:
    """How long a patient admitted through the ED stays in the ED before the
    admission (Issue #3243): the ED phase is ``[admission - this, admission]``."""
    return timedelta(minutes=int(load_triage_protocols()["admitted_ed_stay_minutes"]))


def ed_phase_window(admission: datetime) -> tuple[datetime, datetime]:
    """The two instants of the ED phase of a via-ED admission:
    ``(admission - admitted_ed_stay(), admission)`` (Issue #4137). Whether the
    end belongs to the phase (closed ``[start, end]`` or half-open
    ``[start, end)``) is the caller's comparison, pending the encounter-window
    work."""
    return admission - admitted_ed_stay(), admission


def ed_arrival(admission: datetime) -> datetime:
    """The ED arrival of a via-ED admission, the start of ``ed_phase_window``."""
    return ed_phase_window(admission)[0]


def ed_bridge_encounter_id(inpatient_encounter_id: str) -> str:
    """The id of the synthesized ED encounter of a via-ED admission,
    ``{inpatient encounter id}-ED`` (Issue #4196): the one place the suffix is
    spelled, so the writer of ``admit_source_encounter_id`` and the sites that
    build or recognize the bridge encounter agree."""
    return f"{inpatient_encounter_id}-ED"


def sample_triage_level(
    severity: str, level_system: str, rng: np.random.Generator, bounds: tuple[int, int] = (1, 5)
) -> str:
    """Sample triage level given severity + system (JTAS or ESI use same
    distribution), restricted to the ``bounds`` (most, least urgent) level
    (Issue #2864). When the severity puts no weight inside the bounds, the
    unrestricted draw is clamped into them. Either way one ``choice`` draw."""
    if level_system not in SUPPORTED_LEVEL_SYSTEMS:
        raise ValueError(f"unsupported level_system: {level_system}")
    protocols = load_triage_protocols()
    dist = protocols["severity_to_triage_distribution"][severity]
    lo, hi = bounds
    inside = [k for k in dist if lo <= int(k) <= hi and dist[k] > 0]
    if not inside:
        levels = list(dist.keys())
        probs = normalize_probabilities([dist[k] for k in levels], fallback="raise")
        return str(min(max(int(rng.choice(levels, p=probs)), lo), hi))
    probs = normalize_probabilities([dist[k] for k in inside], fallback="raise")
    return str(rng.choice(inside, p=probs))


def resource_count(orders: list[Any]) -> int:
    """Number of distinct ESI v4 resource types among the ED orders (Issue
    #2864): labs, imaging, parenteral treatment (IV fluids and IV / IM /
    nebulized medications) and procedures each count once; PO / topical
    medications, therapy orders and the simple procedures listed in
    ``resource_rule.non_resource_procedures`` are not resources."""
    rule = load_triage_protocols()["resource_rule"]
    parenteral = {r.casefold() for r in rule["parenteral_routes"]}
    simple = [k.casefold() for k in rule["non_resource_procedures"]]
    kinds: set[str] = set()
    for order in orders:
        order_type = str(_o(order, "order_type", "") or "")
        if order_type in ("lab", "imaging"):
            kinds.add(order_type)
        elif order_type == "medication" and str(_o(order, "route", "") or "").strip().casefold() in parenteral:
            kinds.add("parenteral")
        elif order_type == "procedure":
            name = str(_o(order, "display_name", "") or "").casefold()
            if not any(k in name for k in simple):
                kinds.add("procedure")
    return len(kinds)


def resource_level(orders: list[Any]) -> int:
    """ESI v4 level 3 / 4 / 5 for >= 2 / 1 / 0 resource types (Issue #2864)."""
    by_count = load_triage_protocols()["resource_rule"]["level_by_count"]
    return int(by_count[min(resource_count(orders), len(by_count) - 1)])


# Issue #2082: physiological floor on top of the severity-based draw (ESI /
# JTAS share the 1-5 numbering). Thresholds follow ESI v4 danger-zone vitals.
TRIAGE_DANGER_ZONE_HEART_RATE: int = 100
TRIAGE_DANGER_ZONE_RR: int = 20
TRIAGE_DANGER_ZONE_SPO2: float = 92.0
TRIAGE_CRITICAL_SPO2: float = 90.0
TRIAGE_CRITICAL_SBP: int = 90
TRIAGE_SEVERE_PAIN: int = 7


def triage_level_cap(vitals: Any) -> int:
    """Highest (least urgent) level compatible with the triage vitals: 1 for an
    unresponsive patient; 2 for AVPU P, SpO2 < 90 or SBP < 90; 3 for
    danger-zone HR / RR / SpO2 or pain >= 7; otherwise 5 (no cap)."""
    loc = str(_o(vitals, "consciousness_level", "") or "")
    hr = _o(vitals, "heart_rate", None)
    rr = _o(vitals, "respiratory_rate", None)
    spo2 = _o(vitals, "spo2", None)
    sbp = _o(vitals, "systolic_bp", None)
    pain = _o(vitals, "pain_score", None)
    if loc == "U":
        return 1
    if (
        loc == "P"
        or (spo2 is not None and spo2 < TRIAGE_CRITICAL_SPO2)
        or (sbp is not None and sbp < TRIAGE_CRITICAL_SBP)
    ):
        return 2
    if (
        (hr is not None and hr > TRIAGE_DANGER_ZONE_HEART_RATE)
        or (rr is not None and rr > TRIAGE_DANGER_ZONE_RR)
        or (spo2 is not None and spo2 < TRIAGE_DANGER_ZONE_SPO2)
        or (pain is not None and pain > TRIAGE_SEVERE_PAIN - 1)
    ):
        return 3
    return 5


def sample_arrival_mode(severity: str, rng: np.random.Generator) -> str:
    """Sample arrival mode given severity."""
    protocols = load_triage_protocols()
    base = protocols["arrival_mode_base_distribution"]
    mults = protocols["arrival_mode_severity_multipliers"][severity]
    weights = {m: base[m] * mults.get(m, 1.0) for m in base}
    modes = list(weights.keys())
    probs = normalize_probabilities([weights[m] for m in modes], fallback="raise")
    return str(rng.choice(modes, p=probs))


# ---------------------------------------------------------------------------
# POST_ENCOUNTER enricher
# ---------------------------------------------------------------------------


from clinosim.modules._shared import (  # noqa: E402
    ED_TRIAGE_DATA_SOURCE,
    ORDER_SET_ADMISSION_INITIAL,
    get_or_create_container,
    is_admitted_via_ed,
)
from clinosim.modules._shared import get_attr_or_key as _o  # noqa: E402
from clinosim.seeding import ENRICHER_SEED_OFFSETS, derive_sub_seed  # noqa: E402
from clinosim.types.triage import TriageData  # noqa: E402

ED_ENCOUNTER_TYPES: frozenset[str] = frozenset({"emergency"})


def _condition_spec(record: Any) -> dict[str, Any]:
    from clinosim.modules.encounter.protocol import load_all_encounter_conditions

    event = _o(record, "condition_event", None)
    names = _o(event, "ground_truth_diseases", None) or []
    return (load_all_encounter_conditions().get(str(names[0])) if names else None) or {}


def _triage_template(spec: dict[str, Any]) -> dict[str, Any]:
    return (spec.get("narrative") or {}).get("ed_triage_template") or {}


def _disease_triage_level_max(record: Any) -> int | None:
    """The least urgent level the disease protocol of an admitted presentation allows (``max_triage_level``,
    Issue #4764: an acute stroke is an ESI 1 or 2)."""
    from clinosim.modules.disease.protocol import load_disease_protocol

    names = _o(_o(record, "condition_event", None), "ground_truth_diseases", None) or []
    if not names:
        return None
    try:
        return load_disease_protocol(str(names[0])).max_triage_level
    except FileNotFoundError:
        return None


def condition_triage_bounds(record: Any) -> tuple[int, int]:
    """(most, least) urgent level the ED condition allows: the range of the
    encounter YAML's ``narrative.ed_triage_template.common_triage_levels``
    (Issue #2864), narrowed by ``min_triage_level`` / ``max_triage_level``
    (Issue #2124: suicidal ideation is an ESI v4 high-risk situation, level 2
    but not 1 without unstable vitals); (1, 5) when unset or the condition is
    unknown."""
    spec = _condition_spec(record) or {"max_triage_level": _disease_triage_level_max(record)}
    common = [int(lv) for lv in _triage_template(spec).get("common_triage_levels") or []]
    lo, hi = (min(common), max(common)) if common else (1, 5)
    lo = max(lo, int(spec.get("min_triage_level") or 1))
    hi = min(hi, int(spec.get("max_triage_level") or 5))
    return (lo, hi) if lo <= hi else (hi, hi)


def has_high_risk_order(record: Any, orders: list[Any]) -> bool:
    """True when the visit orders a treatment the condition lists under
    ``ed_triage_template.high_risk_orders`` (Issue #2864): an ESI v4 high-risk
    presentation such as anaphylaxis treated with IM epinephrine."""
    high_risk = set(_triage_template(_condition_spec(record)).get("high_risk_orders") or [])
    return any(str(_o(o, "display_name", "") or "") in high_risk for o in orders)


def _ed_orders(record: Any, enc: Any) -> list[Any]:
    """The orders of the ED phase of ``enc``: the visit's orders, or for a
    stay admitted through the ED its initial order set, which the ED
    physician writes (Issue #3242)."""
    enc_id = _o(enc, "encounter_id", "")
    orders = [o for o in (_o(record, "orders", []) or []) if _o(o, "encounter_id", "") in ("", enc_id)]
    if is_admitted_via_ed(enc):
        orders = [o for o in orders if _o(o, "order_set", "") == ORDER_SET_ADMISSION_INITIAL]
    return orders


def _ed_vitals(record: Any, enc: Any) -> list[Any]:
    """The timestamped vital-sign sets of the ED phase of ``enc``: every set
    of an ED visit, the ED arrival set of a stay admitted through the ED."""
    vitals = [v for v in (_o(record, "vital_signs", []) or []) if _o(v, "recorded_datetime", None) is not None]
    if is_admitted_via_ed(enc):
        vitals = [v for v in vitals if _o(v, "data_source", "") == ED_TRIAGE_DATA_SOURCE]
    return vitals


def triage_level(record: Any, enc: Any, drawn: int) -> int:
    """Triage level of an ED encounter from the bounded severity draw (Issue
    #2864): a drawn 1-2 stands; a drawn 3-5 becomes the ESI v4 resource level;
    a high-risk order makes it 2 at most; the result stays inside the
    condition bounds. The vitals cap (Issue #2082) applies last and may go
    below the bounds. For a stay admitted through the ED the orders and
    vitals are those of its ED phase (Issue #3243)."""
    orders = _ed_orders(record, enc)
    level = drawn if drawn <= 2 else resource_level(orders)
    if has_high_risk_order(record, orders):
        level = min(level, 2)
    lo, hi = condition_triage_bounds(record)
    level = min(max(level, lo), hi)
    enc_vitals = _ed_vitals(record, enc)
    if enc_vitals:
        arrival = min(enc_vitals, key=lambda v: _o(v, "recorded_datetime", None))
        level = min(level, triage_level_cap(arrival))
    return level


def _presenting_ventricular_rate(record: Any, enc: Any) -> float | None:
    """The presenting ventricular rate of the stay ``enc`` when its disease
    protocol declares one (Issue #3274) — the rate its ward vitals start
    from, before any rate control; None otherwise."""
    from clinosim.modules.disease.protocol import load_all_disease_protocols
    from clinosim.modules.observation.ventricular_rate import presenting_ventricular_rate

    names = _o(_o(record, "condition_event", None), "ground_truth_diseases", None) or []
    protocol = load_all_disease_protocols().get(str(names[0])) if names else None
    spec = getattr(protocol, "ventricular_rate", None)
    if spec is None:
        return None
    count("ventricular_rate.arrival.presenting")
    return presenting_ventricular_rate(spec, _o(enc, "severity", "") or "", _o(enc, "encounter_id", ""))


def _record_ed_arrival_vitals(ctx: Any, record: Any, enc: Any, arrival: datetime, rng: np.random.Generator) -> None:
    """Append the arrival vital-sign set of a stay ``enc`` admitted through
    the ED (Issue #3243), measured by an ED nurse at the triage-vitals offset
    after ``arrival`` from the state the patient was admitted in
    (``physiological_states[0]``; the nurse is also recorded as
    ``enc.triage_nurse_id``, Issue #3703), with its GCS when AVPU is recorded, and
    the protocol's presenting ventricular rate (Issue #3274). The doses given
    before the first ward reading are then judged on it (Issue #5323). No-op
    without a recorded state."""
    from clinosim.modules.drug_safety.vital_holds import apply_arrival_vital_holds
    from clinosim.modules.observation.nursing import compute_gcs
    from clinosim.modules.staff.engine import assign_staff
    from clinosim.modules.triage._triage_thresholds import ED_VITALS_OFFSET_MINUTES
    from clinosim.modules.triage.arrival_vitals import ed_arrival_vitals

    states = _o(record, "physiological_states", []) or []
    if not states:
        return
    roster = _o(ctx, "roster", None)
    nurse = (
        assign_staff("medication_administration", "emergency_medicine", roster, rng).get("administering_nurse", "")
        if roster is not None
        else ""
    )
    if nurse:
        # Issue #3703: the nurse who charted the triage vitals authors the
        # ED triage note of the ED phase.
        enc.triage_nurse_id = nurse
    count("triage.arrival_vitals.recorded")
    vitals = ed_arrival_vitals(
        states[0],
        _o(record, "patient", None),
        arrival + timedelta(minutes=ED_VITALS_OFFSET_MINUTES),
        rng,
        measured_by=nurse,
        data_source=ED_TRIAGE_DATA_SOURCE,
        ventricular_rate=_presenting_ventricular_rate(record, enc),
    )
    if vitals.consciousness_level:
        vitals.gcs_score = compute_gcs(vitals.consciousness_level, perfusion_status=1.0, rng=rng)
    recorded = get_or_create_container(record, "vital_signs", list)
    recorded.append(vitals)
    # Issue #5323: the first doses of the stay are judged on this reading.
    apply_arrival_vital_holds(
        _o(record, "medication_administrations", []) or [],
        recorded,
        vitals,
        _o(_o(record, "patient", None), "baseline_vitals", None),
        _o(record, "orders", []) or [],
    )


def triage_enricher(ctx: Any) -> None:
    """POST_ENCOUNTER enricher: populate triage_data on ED encounters and on
    stays admitted through the ED (Issue #3243), whose triage time is the ED
    arrival (``admitted_ed_stay`` before the admission) and which also get
    the ED arrival vital-sign set.

    Country-gated: JP→JTAS、US→ESI。
    Determinism via derive_sub_seed(master, ENRICHER_SEED_OFFSETS["triage"],
    encounter_id)。Master stream 不変。

    Country resolution: primary source is ``ctx.config.country`` (production
    EnricherContext shape; matches document_enricher). Falls back to
    ``ctx.country`` for test-fixture SimpleNamespace ctx that sets country
    directly on the ctx object (backwards-compat with pre-2026-07-01 tests).
    """
    # Prefer ctx.config.country (production EnricherContext shape); fall back to
    # ctx.country (SimpleNamespace test fixtures). Without the ctx.config path
    # every production call defaulted to "us" → JP cohort silently produced ESI
    # instead of JTAS.
    config = _o(ctx, "config", None)
    country = (_o(config, "country", None) or _o(ctx, "country", "us") or "us").lower()
    level_system = triage_scale(country)
    records = _o(ctx, "records", []) or []
    for record in records:
        encounters = _o(record, "encounters", []) or []
        for enc in encounters:
            enc_type = _o(enc, "encounter_type", "")
            # enum vs str dual-access
            enc_type_str = enc_type.value if hasattr(enc_type, "value") else str(enc_type)
            # Issue #3243: a stay admitted through the ED was triaged in the ED.
            admitted = enc_type_str.lower() not in ED_ENCOUNTER_TYPES and is_admitted_via_ed(enc)
            if enc_type_str.lower() not in ED_ENCOUNTER_TYPES and not admitted:
                continue
            severity = _o(enc, "severity", "moderate") or "moderate"
            enc_id = _o(enc, "encounter_id", "")
            sub_seed = derive_sub_seed(ctx.master_seed, ENRICHER_SEED_OFFSETS["triage"], enc_id)
            rng = determinism.default_rng(sub_seed)
            admission_dt = _o(enc, "admission_datetime", None)
            triage_datetime = admission_dt if isinstance(admission_dt, datetime) else None
            roster = _o(ctx, "roster", None)
            if admitted and roster is not None:
                from clinosim.modules.staff.engine import assign_ed_physician

                # Issue #3874: an ED physician attends the ED phase (RNG-free pick).
                enc.ed_physician_id = assign_ed_physician(roster, enc_id)
            if admitted and triage_datetime is not None:
                triage_datetime = ed_arrival(triage_datetime)
                _record_ed_arrival_vitals(ctx, record, enc, triage_datetime, rng)
            drawn = sample_triage_level(severity, level_system, rng, condition_triage_bounds(record))
            level = str(triage_level(record, enc, int(drawn)))
            arrival_mode = sample_arrival_mode(severity, rng)
            enc.triage_data = TriageData(
                level=level,
                level_system=level_system,
                arrival_mode=arrival_mode,
                triage_datetime=triage_datetime,
                acuity_score=None,  # acuity_score is not populated by this module
                chief_complaint_summary=_o(enc, "chief_complaint", "") or "",
            )
