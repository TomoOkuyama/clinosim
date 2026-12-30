"""Observation engine — v0.1-alpha: Layer 3 noise, missingness, rounding.

Applies realistic variability to physiology-derived lab values.
Three sources: biological variation (CVi), pre-analytical, analytical (CVa).
"""

from __future__ import annotations

import math
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from clinosim.datafiles import load_validated_yaml
from clinosim.fired_counters import count
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.observation._reference_models import (
    AnticoagulationIndications,
    LabAliases,
    LabConstants,
    MedicationEffectOnset,
    MedicationEffectReversal,
    MedicationEffectWashout,
)
from clinosim.modules.observation._variability_defaults import (
    DEFAULT_ANALYTICAL_CV,
    DEFAULT_BIOLOGICAL_CV,
    RAPID_STREP_RESULT_DIST,
    TETANUS_STATUS_RESULT_DIST,
    URINALYSIS_RESULT_DIST,
    URINE_CULTURE_RESULT_DIST,
    URINE_DRUG_SCREEN_RESULT_DIST,
)
from clinosim.modules.observation.lab_panels import load_lab_panels
from clinosim.modules.order.medication_course import medication_courses_in_time_order
from clinosim.modules.order.stop_marker import is_stop_marker, stopped_drug
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.medication_course import MedicationsInEffect

_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"


@lru_cache(maxsize=1)
def _load_lab_aliases() -> dict[str, str]:
    path = _REF_DIR / "lab_aliases.yaml"
    if path.exists():
        return load_validated_yaml(path, LabAliases) or {}
    return {}


@lru_cache(maxsize=1)
def _lab_panels() -> dict[str, list[str]]:
    """Panel name → component analytes, from the one panel definition
    (``lab_panels.yaml``, shared with FHIR grouping; Issue #2332)."""
    panels = load_lab_panels()
    return {name: list(spec.get("components") or []) for name, spec in panels.items()}


def canonical_lab_name(name: str) -> str:
    """Resolve a protocol lab order name to the canonical analyte (AD-55, data-driven)."""
    return _load_lab_aliases().get(name, name)


def lab_panel_components(name: str) -> list[str]:
    """Component analytes for a panel order (e.g. ABG → pH/pCO2/pO2/HCO3); [] if scalar."""
    return list(_lab_panels().get(canonical_lab_name(name), []))


# Per-analyte constants live in reference_data/lab_constants.yaml (Issue #2302),
# keyed by canonical lab name; see that file for the sources and units.
_LAB_CONSTANTS: dict[str, dict[str, Any]] = load_validated_yaml(_REF_DIR / "lab_constants.yaml", LabConstants)

BIOLOGICAL_CV: dict[str, float] = dict(_LAB_CONSTANTS["biological_cv"])

# Biological CV of a serial inpatient draw, where it differs from the
# within-subject CV of unselected subjects above (Issue #3870).
SERIAL_BIOLOGICAL_CV: dict[str, float] = dict(_LAB_CONSTANTS["serial_biological_cv"])

ANALYTICAL_CV: dict[str, float] = dict(_LAB_CONSTANTS["analytical_cv"])

# Analytes whose variation is drawn on the log scale (Issue #5337).
LOG_SCALE_VARIATION: frozenset[str] = frozenset(_LAB_CONSTANTS["log_scale_variation"])

PRECISION: dict[str, int] = dict(_LAB_CONSTANTS["precision"])

LAB_UNITS: dict[str, str] = dict(_LAB_CONSTANTS["units"])


PHYSIOLOGIC_LIMITS: dict[str, tuple[float, float]] = {
    lab: (v[0], v[1]) for lab, v in _LAB_CONSTANTS["physiologic_limits"].items()
}


BASELINE_LAB_NORMALS: dict[str, float] = dict(_LAB_CONSTANTS["baseline_normals"])


def get_lab_unit(lab_name: str) -> str:
    """Standard unit of a lab test, by canonical name (aliases resolve; Issue #2299)."""
    return LAB_UNITS.get(canonical_lab_name(lab_name), "")


def clamp_to_physiologic_limits(lab_name: str, value: float) -> float:
    """Clip an observed lab value to the analyte's PHYSIOLOGIC_LIMITS band.

    Issue #735: pre-analytical perturbations (measurement noise,
    hemolysis, etc.) can push observed values past life-incompatible
    extremes on top of an already-clamped physiology-derived true value.
    Apply this after any perturbation that scales / adds noise to a lab
    value so a K > 10 mmol/L or CRP > 663 mg/L never reaches downstream
    output. Analytes without an entry in PHYSIOLOGIC_LIMITS are passed
    through, only the negative-value floor is enforced (mirrors the old
    apply_realistic_variability fallback).
    """
    limit = PHYSIOLOGIC_LIMITS.get(lab_name)
    if limit is not None:
        lo, hi = limit
        return float(min(max(value, lo), hi))
    return max(0.0, value)


def apply_realistic_variability(
    lab_name: str,
    true_value: float,
    rng: np.random.Generator,
    *,
    serial: bool = False,
) -> float:
    """Apply 3-layer variability model to a physiology-derived lab value.

    ``serial`` marks a repeated draw of one inpatient stay: an analyte with a
    ``serial_biological_cv`` uses it instead of the unselected-subject CV, since
    the course of the stay already comes from the physiological state (Issue
    #3870). Both normal draws are taken either way, so the stream is unchanged.

    An analyte of ``log_scale_variation`` turns the same two draws into one
    log-normal factor of the same mean and CV, so a result with a wide variation
    stays above zero (Issue #5337).
    """
    if true_value <= 0:
        return 0.0

    cvi = BIOLOGICAL_CV.get(lab_name, DEFAULT_BIOLOGICAL_CV)
    if serial:
        cvi = SERIAL_BIOLOGICAL_CV.get(lab_name, cvi)
    cva = ANALYTICAL_CV.get(lab_name, DEFAULT_ANALYTICAL_CV)

    bio_noise = rng.normal(0, true_value * cvi)
    analytical_noise = rng.normal(0, true_value * cva)

    if lab_name in LOG_SCALE_VARIATION:
        cv = math.hypot(cvi, cva)
        if cv > 0:
            log_sd = math.sqrt(math.log1p(cv * cv))
            standard = (bio_noise + analytical_noise) / (true_value * cv)
            return clamp_to_physiologic_limits(lab_name, true_value * math.exp(log_sd * standard - log_sd * log_sd / 2))
    observed = true_value + bio_noise + analytical_noise
    return clamp_to_physiologic_limits(lab_name, observed)


def round_to_precision(lab_name: str, value: float) -> float:
    """Round lab value to clinically reported precision."""
    decimals = PRECISION.get(lab_name, 1)
    return round(value, decimals)


def format_lab_value(lab_name: str, value: Any, unit: str = "") -> str:
    """A lab value as text at the analyte's reported precision (Issue #3230):
    ``WBC 13214.0`` -> ``13214``, ``Creatinine 1.7`` -> ``1.70``. A value in
    another unit than the analyte's own (a country reporting unit, already
    rounded by :func:`reported_lab_value`) or of an analyte without a
    precision keeps its digits, without a trailing ``.0``. Text values are
    returned unchanged."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    canon = canonical_lab_name(lab_name)
    decimals = PRECISION.get(canon)
    if decimals is not None and (not unit or unit == LAB_UNITS.get(canon, unit)):
        return f"{float(value):.{decimals}f}"
    as_float = float(value)
    return str(int(as_float)) if as_float.is_integer() else str(as_float)


def panic_side(lab_name: str, value: Any) -> str | None:
    """``"low"`` / ``"high"``: the panic threshold a value is beyond (the side
    of a ``critical`` flag), else ``None``."""
    limits = _PANIC_THRESHOLDS.get(canonical_lab_name(lab_name))
    if limits is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    low, high = limits
    if low is not None and value < low:
        return "low"
    if high is not None and value >= high:
        return "high"
    return None


_QUALITATIVE_TESTS = {"Urinalysis", "Urine_culture", "Rapid_Strep", "Tetanus_status", "Urine_drug_screen"}


def is_qualitative_test(lab_name: str) -> bool:
    """Whether the analyte reports a categorical result (no numeric baseline)."""
    return lab_name in _QUALITATIVE_TESTS


def generate_lab_result(
    lab_name: str,
    true_value: float,
    rng: np.random.Generator,
    *,
    serial: bool = False,
) -> float | str:
    """Full pipeline: variability + rounding. Returns string for qualitative tests.

    ``serial``: see :func:`apply_realistic_variability` (inpatient serial draws)."""
    if lab_name in _QUALITATIVE_TESTS:
        return _generate_qualitative_result(lab_name, rng)
    noisy = apply_realistic_variability(lab_name, true_value, rng, serial=serial)
    return round_to_precision(lab_name, noisy)


def _generate_qualitative_result(lab_name: str, rng: np.random.Generator) -> str:
    """Return categorical result for qualitative tests.

    Distribution vectors (options + weights per test) live in
    ``_variability_defaults.py`` (Issue #637); this function only owns
    the per-test dispatch.
    """
    if lab_name == "Urinalysis":
        return str(rng.choice(URINALYSIS_RESULT_DIST.options, p=URINALYSIS_RESULT_DIST.weights))
    if lab_name == "Urine_culture":
        return str(rng.choice(URINE_CULTURE_RESULT_DIST.options, p=URINE_CULTURE_RESULT_DIST.weights))
    if lab_name == "Rapid_Strep":
        return str(rng.choice(RAPID_STREP_RESULT_DIST.options, p=RAPID_STREP_RESULT_DIST.weights))
    if lab_name == "Urine_drug_screen":
        return str(rng.choice(URINE_DRUG_SCREEN_RESULT_DIST.options, p=URINE_DRUG_SCREEN_RESULT_DIST.weights))
    if lab_name == "Tetanus_status":
        return str(rng.choice(TETANUS_STATUS_RESULT_DIST.options, p=TETANUS_STATUS_RESULT_DIST.weights))
    return "Negative"


_PANIC_THRESHOLDS: dict[str, tuple[float | None, float | None]] = {
    lab: (v[0], v[1]) for lab, v in _LAB_CONSTANTS["panic_thresholds"].items()
}


def _reporting_units(country: str) -> dict[str, dict[str, Any]]:
    from clinosim.locale.loader import load_reference_ranges

    return dict((load_reference_ranges(country) or {}).get("reporting_units") or {})


def reported_lab_value(lab_name: str, value: Any, unit: str, country: str) -> tuple[Any, str]:
    """``(value, unit)`` of a lab result as ``country`` reports it (Issue
    #3011): the locale's ``reference_range_lab.yaml`` ``reporting_units``
    convert an analyte held in its internal unit (JP CRP: mg/L → mg/dL,
    x 0.1); any other result, a non-numeric value or another unit is
    returned unchanged."""
    spec = _reporting_units(country).get(canonical_lab_name(lab_name))
    if not spec or str(unit or "") != str(spec.get("from", "")) or isinstance(value, bool):
        return value, unit
    if not isinstance(value, (int, float)):
        return value, unit
    return round(float(value) * float(spec["factor"]), int(spec.get("decimals", 2))), str(spec["unit"])


def reported_lab_results(lab_results: list, country: str) -> list:
    """``lab_results`` with every value in the country's reporting unit
    (:func:`reported_lab_value`), for narrative quoting. Entries that change
    are copies; the CIF entries are not modified."""
    out = []
    for lab in lab_results or []:
        name = get_attr_or_key(lab, "lab_name")
        value = get_attr_or_key(lab, "value")
        unit = get_attr_or_key(lab, "unit")
        new_value, new_unit = reported_lab_value(str(name or ""), value, str(unit or ""), country)
        if (new_value, new_unit) == (value, unit):
            out.append(lab)
        elif isinstance(lab, dict):
            out.append({**lab, "value": new_value, "unit": new_unit})
        else:
            out.append(replace(lab, value=new_value, unit=new_unit))
    return out


@lru_cache(maxsize=2)
def _reference_ranges_by_sex(country: str) -> dict[str, dict[str, tuple[float, float]]]:
    """Transform the YAML `ranges: {lab: [{low, high, sex?}]}` shape into a
    `{lab_name: {sex: (low, high)}}` dict that ``determine_flag`` consumes.

    Entries without a ``sex`` field become the ``"all"`` key so the caller can
    look up ``ranges.get(sex, ranges.get("all"))``. Cached per country
    (``maxsize=2`` = JP + US).
    """
    from clinosim.locale.loader import load_reference_ranges

    raw = load_reference_ranges(country) or {}
    ranges_yaml = raw.get("ranges") or {}
    reporting = _reporting_units(country)
    out: dict[str, dict[str, tuple[float, float]]] = {}
    for lab_name, entries in ranges_yaml.items():
        if not isinstance(entries, list):
            continue
        by_sex: dict[str, tuple[float, float]] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            low = entry.get("low")
            high = entry.get("high")
            if low is None or high is None:
                continue
            key = entry.get("sex") or "all"
            # Issue #3011: a range stated in the country's reporting unit
            # (JP CRP mg/dL) is judged against the internal value.
            factor = float((reporting.get(lab_name) or {}).get("factor", 1.0))
            by_sex[key] = (round(float(low) / factor, 9), round(float(high) / factor, 9))
        if by_sex:
            out[lab_name] = by_sex
    return out


def medication_name(med: Any) -> str:
    """Drug name of a home medication, an order or a plain string."""
    if isinstance(med, str):
        return med
    if isinstance(med, dict):
        return str(med.get("drug_name") or med.get("display_name") or "")
    return str(getattr(med, "drug_name", "") or getattr(med, "display_name", "") or "")


@lru_cache(maxsize=1)
def load_medication_effect_washout_days() -> dict[str, int]:
    """Catalog drug id → days the drug keeps acting on lab values after its
    stop (``reference_data/medication_effect_washout.yaml``, Issue #4178)."""
    data = load_validated_yaml(_REF_DIR / "medication_effect_washout.yaml", MedicationEffectWashout)
    return {str(k): int(v) for k, v in (data.get("washout_days") or {}).items()}


@lru_cache(maxsize=1)
def load_medication_effect_onset_days() -> dict[str, int]:
    """Catalog drug id → days from the start of a course to the drug's full
    effect on lab values (``reference_data/medication_effect_onset.yaml``,
    Issue #4274)."""
    data = load_validated_yaml(_REF_DIR / "medication_effect_onset.yaml", MedicationEffectOnset)
    return {str(k): int(v) for k, v in (data.get("onset_days") or {}).items()}


@lru_cache(maxsize=1)
def load_medication_effect_reversal_drugs() -> dict[str, tuple[str, ...]]:
    """Catalog drug id → the catalog drug ids whose order in the stay ends its
    effect on lab values from the day after the order day
    (``reference_data/medication_effect_reversal.yaml``, Issue #4306)."""
    data = load_validated_yaml(_REF_DIR / "medication_effect_reversal.yaml", MedicationEffectReversal)
    return {str(k): tuple(str(d) for d in v) for k, v in (data.get("reversed_by") or {}).items()}


def _course_view_orders(medication_orders: Any) -> list[Order]:
    """The medication orders as typed placed ``Order`` objects for the course
    view (``order.medication_course``): orders and CIF dicts alike, a datetime
    or an ISO string. An order the post-stay flip marked ``stopped`` was placed
    and counts; a cancelled one, or one without an order time, does not."""
    from datetime import datetime

    typed: list[Order] = []
    for order in medication_orders or []:
        if str(get_attr_or_key(order, "order_type") or OrderType.MEDICATION) != OrderType.MEDICATION:
            continue
        if str(get_attr_or_key(order, "status") or OrderStatus.PLACED) not in (OrderStatus.PLACED, OrderStatus.STOPPED):
            continue
        ordered = get_attr_or_key(order, "ordered_datetime")
        if isinstance(ordered, str):
            try:
                ordered = datetime.fromisoformat(ordered)
            except ValueError:
                continue
        if not isinstance(ordered, datetime):
            continue
        typed.append(
            Order(
                order_id=str(get_attr_or_key(order, "order_id") or ""),
                order_type=OrderType.MEDICATION,
                display_name=str(get_attr_or_key(order, "display_name") or ""),
                drug_id=str(get_attr_or_key(order, "drug_id") or ""),
                ordered_datetime=ordered,
                status=OrderStatus.PLACED,
            )
        )
    return typed


def _advance_effect(level: float, running: bool, days: int, onset: int | None, washout: int | None) -> float:
    """The effect share ``days`` stay days after ``level``: rising by 1 /
    ``onset`` per day while the course runs (at once to full without an onset),
    falling by 1 / ``washout`` per day after a stop (kept without a washout)."""
    if days <= 0:
        return level
    if running:
        return 1.0 if onset is None else min(1.0, level + days / onset)
    return level if washout is None else max(0.0, level - days / washout)


def _effect_course(
    drug_id: str, home_medications: Any, medication_orders: Any, admission_date: Any, current_day: int
) -> tuple[float, bool, bool, bool]:
    """``(share, running, taken, washing_out)`` of ``drug_id`` on
    ``current_day`` (Issue #4274): the share of its effect on lab values,
    whether a course of it runs that day, whether the patient took it by then
    (a home medication, or a course of the stay begun by that day), and whether
    it is in its washout: its course has ended before that day (the day after
    the stop day or later) and some effect is left (Issue #4280). A drug rising
    over its onset is not in its washout.

    Walks the drug's courses in time order (``medication_courses_in_time_order``):
    a home medication starts the stay at full effect with its course running; a
    marker of the drug placed no later than the drug's first course of the stay
    (or with no such course) ends that home course (Issue #4270); each course of
    the stay starts on its first order's day and ends on its stop marker's day.
    Between these days the share moves by :func:`_advance_effect`, so a start
    rises from the level the drug is at and a stop falls from the level reached.
    An order of a drug that reverses it (:func:`medication_effect_reversal_drugs`,
    Issue #4306) leaves no effect from the day after its order day.
    Day counts are stay days, as for the washout (Issue #4178)."""
    from clinosim.codes.drugs import drug_key, is_same_drug

    on_home = any(is_same_drug(medication_name(m), drug_id) for m in home_medications or [])
    key = drug_key(drug_id)
    typed = _course_view_orders(medication_orders)
    courses = [c for c in medication_courses_in_time_order(typed) if c.drug_id == key]
    events: list[tuple[int, bool]] = []
    if on_home:
        first_start = courses[0].start if courses else None
        home_stops = [
            o.ordered_datetime
            for o in typed
            if is_stop_marker(o.display_name)
            and drug_key(stopped_drug(o.display_name)) == key
            and (first_start is None or o.ordered_datetime <= first_start)
        ]
        count("observation.medications_in_effect.home_course_stop", when=bool(home_stops))
        if home_stops:
            events.append(((min(home_stops).date() - admission_date).days, False))
    for course in courses:
        events.append(((course.start.date() - admission_date).days, True))
        if course.stop is not None:
            events.append(((course.stop.date() - admission_date).days, False))
    # Issue #4306: a reversal of the drug ends its effect from the day after the
    # reversal's order day (an order before the admission date is a day-0 order).
    reversing = {drug_key(d) for d in load_medication_effect_reversal_drugs().get(drug_id, ())}
    reset_days = sorted(
        {
            max(0, (o.ordered_datetime.date() - admission_date).days) + 1
            for o in typed
            if reversing and not is_stop_marker(o.display_name) and drug_key(o.drug_id or o.display_name) in reversing
        }
    )
    count("observation.medications_in_effect.reversal", when=bool(reset_days))
    timeline: list[tuple[int, bool | None]] = list(events)
    if reset_days:
        timeline = sorted([*timeline, *((day, None) for day in reset_days)], key=lambda event: event[0])
    onset = load_medication_effect_onset_days().get(drug_id)
    washout = load_medication_effect_washout_days().get(drug_id)
    level = 1.0 if on_home else 0.0
    running = taken = on_home
    last_day = min([0, *(day for day, _ in events)])
    for day, starts in timeline:
        if day > current_day:
            break
        level = _advance_effect(level, running, day - last_day, onset, washout)
        last_day = day
        if starts is None:
            level = 0.0  # reversed: no effect is left; a running course rises again over its onset
            continue
        running = starts
        taken = taken or starts
    share = _advance_effect(level, running, current_day - last_day, onset, washout)
    return share, running, taken, not running and taken and share > 0.0 and current_day > last_day


def medication_effect_share(
    drug_id: str, home_medications: Any, medication_orders: Any, admission_date: Any, current_day: int | None
) -> float:
    """The share (0.0 to 1.0) of ``drug_id``'s effect on lab values on
    ``current_day`` of a stay (Issues #4178, #4274): a course begun in the stay
    raises it linearly over the drug's onset (:func:`medication_effect_onset_days`)
    from the level on its order day, and a stop lowers it linearly over the
    drug's washout (:func:`medication_effect_washout_days`) from the level
    reached. A home medication is at full effect on the admission day, and an
    order of it in the stay does not restart the onset. Without orders,
    admission date or day: 1.0 for a home medication, else 0.0. Read it for a
    drug :func:`medications_in_effect` returns."""
    if not medication_orders or admission_date is None or current_day is None:
        from clinosim.codes.drugs import is_same_drug

        return 1.0 if any(is_same_drug(medication_name(m), drug_id) for m in home_medications or []) else 0.0
    return _effect_course(drug_id, home_medications, medication_orders, admission_date, current_day)[0]


def medications_in_effect(
    home_medications: Any,
    medication_orders: Any = None,
    admission_date: Any = None,
    current_day: int | None = None,
) -> list[Any]:
    """The medications acting on lab values on ``current_day`` of a stay: the
    home medications plus the catalog id of each drug with an onset
    (:func:`medication_effect_onset_days`) whose effect share
    (:func:`medication_effect_share`) is above 0.0, less every drug whose
    share is 0.0 (its washout after a stop is over, Issue #4178).

    The one "is the patient on drug X" decision (Issue #2293): INR generation,
    result flagging and the FHIR therapeutic reference range all read it, via
    :func:`clinosim.codes.drugs.same_drug` on the returned entries. Orders
    and medications may be objects or dicts; order datetimes may be ISO
    strings. Without orders, admission date or day, only home medications
    count (outpatient and ED paths). ``DISCONTINUE: X`` marker orders are
    not orders to give X and never count.

    A drug started in the stay counts from the first day its share is above
    0.0: the day after its order day (Issue #4274; formerly from the third day
    after it, at full effect). A stop marker ends the drug's course
    (``order.medication_course``); a drug with a washout stays in effect from
    the stop day until its share falls to 0.0, and from then on neither its
    home medication entry nor its order counts, until a new course of it
    begins. A drug without a washout stays in effect after a stop, as before.

    The list returned for a stay day is a ``MedicationsInEffect`` whose
    ``in_washout`` names the drugs from the day after their stop day until
    their washout is over: in effect, but no longer given
    (:func:`medications_being_given`, Issue #4280). A drug rising over its
    onset is given and is not in its washout.
    """
    from clinosim.codes.drugs import is_same_drug

    meds = list(home_medications or [])
    if not medication_orders or admission_date is None or current_day is None:
        return meds
    onset_drugs = load_medication_effect_onset_days()
    states = {
        drug_id: _effect_course(drug_id, meds, medication_orders, admission_date, current_day)
        for drug_id in sorted({*onset_drugs, *load_medication_effect_washout_days()})
    }
    worn_off = [drug_id for drug_id, (share, _, _, _) in states.items() if share <= 0.0]
    in_washout = [drug_id for drug_id, (_, _, _, washing_out) in states.items() if washing_out]
    count(
        "observation.medications_in_effect.in_washout",
        when=any(0.0 < s < 1.0 and not running for s, running, _, _ in states.values()),
    )
    count(
        "observation.medications_in_effect.in_onset",
        when=any(0.0 < s < 1.0 and running for s, running, _, _ in states.values()),
    )
    count(
        "observation.medications_in_effect.washout_over",
        when=any(s <= 0.0 and taken and not running for s, running, taken, _ in states.values()),
    )
    if worn_off:
        meds = [m for m in meds if not any(is_same_drug(medication_name(m), d) for d in worn_off)]
    for drug_id in onset_drugs:
        if drug_id in worn_off or any(is_same_drug(medication_name(m), drug_id) for m in meds):
            continue
        meds.append(drug_id)
    # Issue #4280: the drugs in their washout act on the value but are no longer given.
    return MedicationsInEffect(meds, in_washout=in_washout)


def medications_being_given(medications: Any) -> list[Any]:
    """The entries of an in-effect list (:func:`medications_in_effect`) whose
    drug is still being given on the day: every entry but those of a drug in
    its washout after a stop (``MedicationsInEffect.in_washout``, Issue
    #4280). The drug's effect on a lab value follows the in-effect list (the
    INR falls over the washout); the range the value is judged by follows this
    list, so from the day after a stop or an admission hold a PT-INR is judged
    against the general reference range, not the warfarin therapeutic range.
    :func:`therapeutic_range` reads it, so the simulator's flag and the FHIR
    reference range agree. A plain list (no washout recorded) is given whole.
    A drug rising over its onset after a start is being given (Issue #4274)."""
    from clinosim.codes.drugs import is_same_drug

    washing_out = getattr(medications, "in_washout", ())
    given = [m for m in medications or [] if not any(is_same_drug(medication_name(m), d) for d in washing_out)]
    count("observation.medications_being_given.washout_dropped", when=len(given) < len(medications or []))
    return given


@lru_cache(maxsize=1)
def load_anticoagulation_indications() -> list[dict[str, Any]]:
    """The indications a patient is anticoagulated for, in lookup order
    (``reference_data/anticoagulation_indications.yaml``, Issue #4372): each
    ``{"id", "diseases", "chronic_conditions"}``."""
    data = load_validated_yaml(_REF_DIR / "anticoagulation_indications.yaml", AnticoagulationIndications)
    return [dict(entry) for entry in data.get("indications") or []]


def _condition_code(condition: Any) -> str:
    if isinstance(condition, str):
        return condition
    if isinstance(condition, dict):
        return str(condition.get("code") or "")
    return str(getattr(condition, "code", "") or "")


def anticoagulation_indication(diseases: Any = (), chronic_conditions: Any = ()) -> str | None:
    """The indication a result of a patient on an anticoagulant is judged by
    (Issue #4372): the indication of the stay's disease protocol
    (``diseases``, protocol ids), else the first indication of
    ``anticoagulation_indications.yaml`` whose ICD-10 category one of
    ``chronic_conditions`` (objects, dicts or codes) has, else ``None`` (the
    rows without an indication apply). The stay's protocol wins: its order
    states the target the stay titrates to. Pass it to
    :func:`therapeutic_range` / :func:`determine_flag` as ``indication``."""
    table = load_anticoagulation_indications()
    for disease in diseases or ():
        for entry in table:
            if str(disease) in entry["diseases"]:
                return str(entry["id"])
    codes = [_condition_code(c) for c in chronic_conditions or ()]
    for entry in table:
        if any(code.startswith(str(category)) for category in entry["chronic_conditions"] for code in codes):
            return str(entry["id"])
    return None


def anticoagulation_indications_of(chronic_conditions: Any = ()) -> list[str]:
    """Every indication of ``anticoagulation_indications.yaml`` one of
    ``chronic_conditions`` (objects, dicts or codes) has, in lookup order
    (Issue #4768). :func:`anticoagulation_indication` picks one for a result
    when the stay's protocol does not name it; a reader of a FHIR export, which
    carries no protocol, judges a result by all the patient's indications."""
    codes = [_condition_code(c) for c in chronic_conditions or ()]
    return [
        str(entry["id"])
        for entry in load_anticoagulation_indications()
        if any(code.startswith(str(category)) for category in entry["chronic_conditions"] for code in codes)
    ]


def record_anticoagulation_indication(record: Any) -> str | None:
    """:func:`anticoagulation_indication` of a CIF record (object or dict):
    its first ground-truth disease (the stay's protocol id for an inpatient
    stay; an ICD-10 code or an encounter condition, which names no indication,
    for other visits) and its patient's chronic conditions. The FHIR export and
    the post-record enrichers read it; the simulator passes the same inputs
    while the encounter runs (Issue #4372)."""

    event = get_attr_or_key(record, "condition_event") or {}
    diseases = list(get_attr_or_key(event, "ground_truth_diseases") or [])[:1]
    patient = get_attr_or_key(record, "patient") or {}
    return anticoagulation_indication(diseases, get_attr_or_key(patient, "chronic_conditions") or [])


def therapeutic_range(
    lab_name: str,
    country: str,
    *,
    medications: Any = None,
    age: int | None = None,
    indication: str | None = None,
) -> tuple[float, float, str] | None:
    """``(low, high, text)`` of the drug-specific therapeutic range for the
    patient, or ``None`` when no listed drug is taken (Issue #2205).

    Read from ``therapeutic_ranges`` in the locale's reference_range_lab.yaml
    (e.g. INR on warfarin). ``drugs`` are catalog drug ids, matched against
    ``medications`` through the catalog names (Issue #2293); pass
    :func:`medications_in_effect` so a drug started in hospital counts.
    A row with an ``indication`` applies only to a patient anticoagulated for
    it (``indication``, from :func:`anticoagulation_indication`); a row
    without one applies to any (Issue #4372). The first matching row wins.
    """
    from clinosim.codes.drugs import is_same_drug
    from clinosim.locale.loader import load_reference_ranges

    rows = ((load_reference_ranges(country) or {}).get("therapeutic_ranges") or {}).get(lab_name) or []
    if not rows or not medications:
        return None
    # Issue #4280: only a drug still being given sets the range.
    names = [medication_name(med) for med in medications_being_given(medications)]
    for row in rows:
        drugs = [str(d) for d in row.get("drugs") or []]
        if not any(is_same_drug(n, d) for d in drugs for n in names):
            continue
        if row.get("indication") is not None and row["indication"] != indication:
            continue
        if row.get("min_age") is not None and (age is None or age < int(row["min_age"])):
            continue
        count("observation.therapeutic_range.indication_row", when=row.get("indication") is not None)
        return float(row["low"]), float(row["high"]), str(row.get("text") or "")
    return None


def determine_flag(
    lab_name: str,
    value: float | str,
    sex: str = "F",
    *,
    country: str,
    medications: Any = None,
    age: int | None = None,
    indication: str | None = None,
) -> str | None:
    """Determine H/L/critical flag for a lab value.

    Reference ranges are loaded from ``clinosim/locale/<country>/reference_range_lab.yaml``
    (JP reference range for JP; standard US clinical reference for US) so the
    CIF ``flag`` and the FHIR ``Observation.interpretation`` (which reads the
    same YAML via ``_fhir_common.build_reference_range``) agree on every lab
    (Issue #542 single-source-of-truth fix).

    Panic / critical thresholds (:data:`_PANIC_THRESHOLDS`, from
    ``lab_constants.yaml``) are safety-critical absolute cutoffs shared across
    locales. A high cut-off is the lowest critical value (a result at it is
    critical, K 6.5 mmol/L = "severe" hyperkalaemia); a low cut-off is the
    highest non-critical value (critical only below it).

    Qualitative results (``value: str`` from ``generate_lab_result`` for
    Urinalysis / Rapid_Strep / etc.) return ``None`` (unflagged) — they have
    no numeric range.
    """
    if isinstance(value, str):
        return None

    ranges = _reference_ranges_by_sex(country)
    range_entry = ranges.get(lab_name)
    if not range_entry:
        return None

    low, high = range_entry.get(sex, range_entry.get("all", (0.0, 9999.0)))
    # Issue #2872: a child is judged against the interval for their age.
    from clinosim.modules.observation.pediatric_ranges import pediatric_lab_range

    pediatric = pediatric_lab_range(lab_name, age, sex)
    if pediatric is not None:
        low, high = pediatric[0], pediatric[1]
    # Issue #2205: a patient on e.g. warfarin is judged against the
    # therapeutic range, so a therapeutic INR is not flagged high.
    # Issue #4372: the row of the indication the patient is anticoagulated for.
    therapeutic = therapeutic_range(lab_name, country, medications=medications, age=age, indication=indication)
    if therapeutic is not None:
        low, high = therapeutic[0], therapeutic[1]

    if lab_name in _PANIC_THRESHOLDS:
        p_lo, p_hi = _PANIC_THRESHOLDS[lab_name]
        if p_lo is not None and value < p_lo:
            return "critical"
        if p_hi is not None and value >= p_hi:
            return "critical"

    if value < low:
        return "L"
    if value > high:
        return "H"
    return None
