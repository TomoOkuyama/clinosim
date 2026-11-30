"""Observation engine — v0.1-alpha: Layer 3 noise, missingness, rounding.

Applies realistic variability to physiology-derived lab values.
Three sources: biological variation (CVi), pre-analytical, analytical (CVa).
"""

from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from clinosim.datafiles import load_validated_yaml
from clinosim.fired_counters import count
from clinosim.modules.observation._reference_models import LabAliases, LabConstants, MedicationEffectWashout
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
def _lab_aliases() -> dict[str, str]:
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
    return _lab_aliases().get(name, name)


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
    """
    if true_value <= 0:
        return 0.0

    cvi = BIOLOGICAL_CV.get(lab_name, DEFAULT_BIOLOGICAL_CV)
    if serial:
        cvi = SERIAL_BIOLOGICAL_CV.get(lab_name, cvi)
    cva = ANALYTICAL_CV.get(lab_name, DEFAULT_ANALYTICAL_CV)

    bio_noise = rng.normal(0, true_value * cvi)
    analytical_noise = rng.normal(0, true_value * cva)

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
        name = lab.get("lab_name") if isinstance(lab, dict) else getattr(lab, "lab_name", "")
        value = lab.get("value") if isinstance(lab, dict) else getattr(lab, "value", None)
        unit = lab.get("unit") if isinstance(lab, dict) else getattr(lab, "unit", "")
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


# Drugs whose lab effect needs a loading period when started in hospital:
# warfarin lifts INR only after the vitamin-K-dependent factors deplete
# (loading-dose 3-day rule). Home medications are in effect from day 0.
IN_HOSPITAL_LOADING_DAYS: dict[str, int] = {"warfarin": 3}


def medication_name(med: Any) -> str:
    """Drug name of a home medication, an order or a plain string."""
    if isinstance(med, str):
        return med
    if isinstance(med, dict):
        return str(med.get("drug_name") or med.get("display_name") or "")
    return str(getattr(med, "drug_name", "") or getattr(med, "display_name", "") or "")


def _as_date(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        from datetime import datetime

        try:
            return datetime.fromisoformat(value).date()
        except ValueError:
            return None
    return value.date() if hasattr(value, "date") else None


@lru_cache(maxsize=1)
def medication_effect_washout_days() -> dict[str, int]:
    """Catalog drug id → days the drug keeps acting on lab values after its
    stop (``reference_data/medication_effect_washout.yaml``, Issue #4178)."""
    data = load_validated_yaml(_REF_DIR / "medication_effect_washout.yaml", MedicationEffectWashout)
    return {str(k): int(v) for k, v in (data.get("washout_days") or {}).items()}


def _course_view_orders(medication_orders: Any) -> list[Order]:
    """The medication orders as typed placed ``Order`` objects for the course
    view (``order.medication_course``): orders and CIF dicts alike, a datetime
    or an ISO string. An order the post-stay flip marked ``stopped`` was placed
    and counts; a cancelled one, or one without an order time, does not."""
    from datetime import datetime

    typed: list[Order] = []
    for order in medication_orders or []:
        get = order.get if isinstance(order, dict) else lambda key, o=order: getattr(o, key, None)
        if str(get("order_type") or OrderType.MEDICATION) != OrderType.MEDICATION:
            continue
        if str(get("status") or OrderStatus.PLACED) not in (OrderStatus.PLACED, OrderStatus.STOPPED):
            continue
        ordered = get("ordered_datetime")
        if isinstance(ordered, str):
            try:
                ordered = datetime.fromisoformat(ordered)
            except ValueError:
                continue
        if not isinstance(ordered, datetime):
            continue
        typed.append(
            Order(
                order_id=str(get("order_id") or ""),
                order_type=OrderType.MEDICATION,
                display_name=str(get("display_name") or ""),
                drug_id=str(get("drug_id") or ""),
                ordered_datetime=ordered,
                status=OrderStatus.PLACED,
            )
        )
    return typed


def _stop_day(drug_id: str, medication_orders: Any, admission_date: Any, current_day: int) -> int | None:
    """The stay day of the stop that ended ``drug_id``'s latest course begun by
    ``current_day``; ``None`` when that course still runs, or no course of the
    drug began by then. Read from the course view
    (``medication_courses_in_time_order``); a stop marker of another drug, or
    no marker of this drug at all, leaves the drug running.

    Before the first course of the drug in the stay, a marker of the drug placed
    no later than that course's start (or with no course at all) ends the
    course the patient was on before admission (Issue #4270: a home medication
    a disease protocol holds on admission, whose marker stops no order of the
    stay); its day is the stop day."""
    from clinosim.codes.drugs import drug_key, same_drug

    if not any(
        is_stop_marker(medication_name(o)) and same_drug(stopped_drug(medication_name(o)), drug_id)
        for o in medication_orders
    ):
        return None
    key = drug_key(drug_id)
    typed = _course_view_orders(medication_orders)
    courses = [c for c in medication_courses_in_time_order(typed) if c.drug_id == key]
    begun = [c for c in courses if (c.start.date() - admission_date).days <= current_day]
    if begun:
        latest = begun[-1]
        return None if latest.stop is None else (latest.stop.date() - admission_date).days
    first_start = courses[0].start if courses else None
    home_stops = [
        o.ordered_datetime
        for o in typed
        if is_stop_marker(o.display_name)
        and drug_key(stopped_drug(o.display_name)) == key
        and (first_start is None or o.ordered_datetime <= first_start)
    ]
    count("observation.medications_in_effect.home_course_stop", when=bool(home_stops))
    if not home_stops:
        return None
    stop_day = (min(home_stops).date() - admission_date).days
    return stop_day if stop_day <= current_day else None


def remaining_effect_after_stop(
    drug_id: str, medication_orders: Any, admission_date: Any, current_day: int | None
) -> float:
    """The share (0.0 to 1.0) of ``drug_id``'s effect on lab values left on
    ``current_day`` of a stay (Issue #4178): 1.0 while the drug's course runs,
    then falling linearly from 1.0 on the stop day to 0.0 at the end of the
    drug's washout (:func:`medication_effect_washout_days`). 1.0 for a drug
    without a washout and without orders, admission date or day. Says nothing
    about whether the drug is taken at all: read it for a drug
    :func:`medications_in_effect` returns."""
    washout = medication_effect_washout_days().get(drug_id)
    if washout is None or not medication_orders or admission_date is None or current_day is None:
        return 1.0
    stop_day = _stop_day(drug_id, medication_orders, admission_date, current_day)
    if stop_day is None:
        return 1.0
    return min(1.0, max(0.0, 1.0 - (current_day - stop_day) / washout))


def medications_in_effect(
    home_medications: Any,
    medication_orders: Any = None,
    admission_date: Any = None,
    current_day: int | None = None,
) -> list[Any]:
    """The medications acting on lab values on ``current_day`` of a stay: the
    home medications plus the catalog id of each in-hospital drug ordered at
    least its loading period ago (:data:`IN_HOSPITAL_LOADING_DAYS`), less every
    drug whose washout after a stop is over (Issue #4178).

    The one "is the patient on drug X" decision (Issue #2293): INR generation,
    result flagging and the FHIR therapeutic reference range all read it, via
    :func:`clinosim.codes.drugs.same_drug` on the returned entries. Orders
    and medications may be objects or dicts; order datetimes may be ISO
    strings. Without orders, admission date or day, only home medications
    count (outpatient and ED paths). ``DISCONTINUE: X`` marker orders are
    not orders to give X and never count.

    A stop marker ends the drug's course (``order.medication_course``); a drug
    listed in :func:`medication_effect_washout_days` stays in effect from the
    stop day until its washout is over (:func:`remaining_effect_after_stop`
    reaches 0.0), and from then on neither its home medication entry nor its
    order counts, until a new course of it begins. A drug without a washout
    stays in effect after a stop, as before.

    The list returned for a stay day is a ``MedicationsInEffect`` whose
    ``in_washout`` names the drugs from the day after their stop day until
    their washout is over: in effect, but no longer given
    (:func:`medications_being_given`, Issue #4280).
    """
    from clinosim.codes.drugs import same_drug

    meds = list(home_medications or [])
    if not medication_orders or admission_date is None or current_day is None:
        return meds
    remaining = {
        drug_id: remaining_effect_after_stop(drug_id, medication_orders, admission_date, current_day)
        for drug_id in medication_effect_washout_days()
    }
    worn_off = [drug_id for drug_id, share in remaining.items() if share <= 0.0]
    count("observation.medications_in_effect.in_washout", when=any(0.0 < s < 1.0 for s in remaining.values()))
    count("observation.medications_in_effect.washout_over", when=bool(worn_off))
    if worn_off:
        meds = [m for m in meds if not any(same_drug(medication_name(m), d) for d in worn_off)]
    for drug_id, loading_days in IN_HOSPITAL_LOADING_DAYS.items():
        if drug_id in worn_off:
            continue
        if current_day < loading_days or any(same_drug(medication_name(m), drug_id) for m in meds):
            continue
        for order in medication_orders:
            name = medication_name(order)
            # A "DISCONTINUE: X" marker stops X; it is not an order to give it.
            count("stop_marker.medications_in_effect.marker", when=is_stop_marker(name))
            if is_stop_marker(name) or not same_drug(name, drug_id):
                continue
            ordered = getattr(order, "ordered_datetime", None)
            if ordered is None and isinstance(order, dict):
                ordered = order.get("ordered_datetime")
            ordered_date = _as_date(ordered)
            if ordered_date is None:
                continue
            if current_day - (ordered_date - admission_date).days >= loading_days:
                meds.append(drug_id)
                break
    # Issue #4280: the drugs in their washout act on the value but are no longer given.
    return MedicationsInEffect(meds, in_washout=[d for d, share in remaining.items() if 0.0 < share < 1.0])


def medications_being_given(medications: Any) -> list[Any]:
    """The entries of an in-effect list (:func:`medications_in_effect`) whose
    drug is still being given on the day: every entry but those of a drug in
    its washout after a stop (``MedicationsInEffect.in_washout``, Issue
    #4280). The drug's effect on a lab value follows the in-effect list (the
    INR falls over the washout); the range the value is judged by follows this
    list, so from the day after a stop or an admission hold a PT-INR is judged
    against the general reference range, not the warfarin therapeutic range.
    :func:`therapeutic_range` reads it, so the simulator's flag and the FHIR
    reference range agree. A plain list (no washout recorded) is given whole."""
    from clinosim.codes.drugs import same_drug

    washing_out = getattr(medications, "in_washout", ())
    given = [m for m in medications or [] if not any(same_drug(medication_name(m), d) for d in washing_out)]
    count("observation.medications_being_given.washout_dropped", when=len(given) < len(medications or []))
    return given


def therapeutic_range(
    lab_name: str,
    country: str,
    *,
    medications: Any = None,
    age: int | None = None,
) -> tuple[float, float, str] | None:
    """``(low, high, text)`` of the drug-specific therapeutic range for the
    patient, or ``None`` when no listed drug is taken (Issue #2205).

    Read from ``therapeutic_ranges`` in the locale's reference_range_lab.yaml
    (e.g. INR on warfarin). ``drugs`` are catalog drug ids, matched against
    ``medications`` through the catalog names (Issue #2293); pass
    :func:`medications_in_effect` so a drug started in hospital counts.
    """
    from clinosim.codes.drugs import same_drug
    from clinosim.locale.loader import load_reference_ranges

    rows = ((load_reference_ranges(country) or {}).get("therapeutic_ranges") or {}).get(lab_name) or []
    if not rows or not medications:
        return None
    # Issue #4280: only a drug still being given sets the range.
    names = [medication_name(med) for med in medications_being_given(medications)]
    for row in rows:
        drugs = [str(d) for d in row.get("drugs") or []]
        if not any(same_drug(n, d) for d in drugs for n in names):
            continue
        if row.get("age_min") is not None and (age is None or age < int(row["age_min"])):
            continue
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
) -> str | None:
    """Determine H/L/critical flag for a lab value.

    Reference ranges are loaded from ``clinosim/locale/<country>/reference_range_lab.yaml``
    (JCCLS 共用基準範囲 for JP; standard US clinical reference for US) so the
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
    therapeutic = therapeutic_range(lab_name, country, medications=medications, age=age)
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
