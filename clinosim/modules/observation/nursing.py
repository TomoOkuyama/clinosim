"""Nursing score computation functions (NEWS2, GCS, Braden, Morse).

All functions are pure — rng is injected as a parameter, no global random state (AD-16).
Data-driven via reference_data/nursing_scores.yaml (authoritative published instruments).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from clinosim.datafiles import load_validated_yaml
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.observation._nursing_score_thresholds import (
    BARTHEL_DEFAULT,
    BRADEN_MOISTURE_HIGH_THRESHOLD,
    BRADEN_MOISTURE_LOW_THRESHOLD,
    BRADEN_MOISTURE_MID_THRESHOLD,
    BRADEN_NUTRITION_JITTER_HIGH,
    BRADEN_NUTRITION_JITTER_LOW,
    GCS_JITTER_HIGH,
    GCS_JITTER_LOW,
    GCS_PERFUSION_DECREMENT_SCALE,
)
from clinosim.modules.observation._reference_models import NursingScores

_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"


@lru_cache(maxsize=1)
def _load_scores() -> dict:
    return load_validated_yaml(_REF_DIR / "nursing_scores.yaml", NursingScores)


def barthel_items() -> list[dict]:
    """The ten Barthel Index items: CIF field, item LOINC and the LOINC answer
    per score (Issue #2693)."""
    return list(_load_scores().get("barthel_items") or [])


def _band_points(value, bands) -> int:
    """bands: list of [low|null, high|null, points]; inclusive bounds."""
    if value is None:
        return 0
    for low, high, pts in bands:
        if (low is None or value >= low) and (high is None or value <= high):
            return int(pts)
    return 0


def _clamp(total: int, score_range: list[int]) -> int:
    """``total`` held inside the ``[lowest, highest]`` range of an instrument."""
    low, high = score_range
    return max(low, min(high, total))


def news2_min_age_years() -> int:
    """The youngest age, in completed years, that gets a NEWS2 score."""
    return int(_load_scores()["news2"]["min_age_years"])


def has_complete_news2_inputs(vs: dict) -> bool:
    """True when ``vs`` records every parameter NEWS2 aggregates (the
    ``required_inputs`` of ``nursing_scores.yaml``; RCP 2017: respiratory rate,
    SpO2, temperature, systolic BP, pulse, consciousness). A temperature-only
    recheck or an HR/SpO2 monitor row is not a NEWS2 set (Issue #3644); the
    supplemental-oxygen flag is a measured yes/no on every SpO2 row, so it is
    not listed."""
    return all(vs.get(name) not in (None, "") for name in _load_scores()["news2"]["required_inputs"])


def compute_news2(vs: dict) -> int:
    """Compute the NEWS2 early warning score (National Early Warning Score 2) from a set of vital
    signs by summing the points of each band of the published scale; the band tables are in
    nursing_scores.yaml. Returns the total score.
    """
    cfg = _load_scores()["news2"]
    total = 0
    total += _band_points(vs.get("respiratory_rate"), cfg["respiratory_rate"])
    total += _band_points(vs.get("spo2"), cfg["spo2_scale1"])
    if vs.get("on_supplemental_oxygen"):
        total += int(cfg["on_supplemental_oxygen"])
    total += _band_points(vs.get("temperature_celsius"), cfg["temperature_celsius"])
    total += _band_points(vs.get("systolic_bp"), cfg["systolic_bp"])
    total += _band_points(vs.get("heart_rate"), cfg["heart_rate"])
    total += int(cfg["consciousness"].get(vs.get("consciousness_level", "A"), 0))
    return _clamp(total, cfg["score_range"])


def news2_urgent_response_threshold() -> int:
    """The NEWS2 aggregate at or above which a reading calls for an urgent
    clinical response (Issue #3239)."""
    return int(_load_scores()["news2"]["urgent_response_threshold"])


def compute_gcs(consciousness_level: str, perfusion_status: float, rng: np.random.Generator) -> int:
    """Compute the Glasgow Coma Scale total (3 to 15) from the AVPU level of consciousness with a
    small downward nudge for poor perfusion. An Alert patient is always 15; other bands get a
    random jitter of one point.
    """
    cfg = _load_scores()["gcs"]
    base = int(cfg["avpu_base"].get(consciousness_level, 15))
    # Poor perfusion (shock/encephalopathy) nudges GCS down slightly, deterministic + small noise.
    decrement = int(round((1.0 - perfusion_status) * GCS_PERFUSION_DECREMENT_SCALE))
    # Issue #911: for AVPU ``A`` (Alert) the GCS is strictly 15 by definition —
    # an Alert patient is fully conscious, so the downward jitter is not drawn.
    # Consumers (per the audit) treat "Alert with GCS < 15" as a clinical
    # contradiction. Non-Alert bands keep the ±1 jitter for realism.
    jitter = 0 if consciousness_level == "A" else int(rng.integers(GCS_JITTER_LOW, GCS_JITTER_HIGH, endpoint=True))
    score = base - decrement - jitter
    return max(cfg["min"], min(cfg["max"], score))


def gcs_components(total: int) -> tuple[int, int, int]:
    """The (eye, verbal, motor) components of a GCS ``total`` (Issue #2646)."""
    eye, verbal, motor = _load_scores()["gcs"]["components"][int(total)]
    return (int(eye), int(verbal), int(motor))


def _barthel_step(barthel: int, table: list[list[int]]) -> int:
    """The value of the highest ``[barthel_low_inclusive, value]`` step reached, 1 below the first."""
    sub = 1
    for low, val in table:
        if barthel >= low:
            sub = int(val)
    return sub


def compute_braden(adl: dict, consciousness_level: str, volume_status: float, rng: np.random.Generator) -> dict:
    """Compute the Braden score of pressure-injury risk (sum of six subscales, lower is higher risk)
    from the activities-of-daily-living (Barthel) score, the level of consciousness and the volume
    status. Returns the subscales and the total.
    """
    barthel = adl.get("barthel_score", BARTHEL_DEFAULT) if adl else BARTHEL_DEFAULT
    cfg = _load_scores()["braden"]
    activity = _barthel_step(barthel, cfg["barthel_to_subscale"])
    mobility = _barthel_step(barthel, cfg["barthel_to_subscale"])
    # Sensory perception subscale tracks AVPU 1:1 (published range 1-4):
    # unresponsive patients cannot sense/respond to pressure-related discomfort.
    # A level outside AVPU scores as Alert.
    by_avpu = cfg["sensory_by_avpu"]
    sensory = by_avpu.get(consciousness_level, by_avpu["A"])
    # Higher volume (edema/incontinence proxy) → more moisture risk (lower subscale).
    if volume_status > BRADEN_MOISTURE_HIGH_THRESHOLD:
        moisture = 1
    elif volume_status > BRADEN_MOISTURE_MID_THRESHOLD:
        moisture = 2
    elif volume_status > BRADEN_MOISTURE_LOW_THRESHOLD:
        moisture = 3
    else:
        moisture = 4
    nutrition = max(
        1,
        min(4, activity + int(rng.integers(BRADEN_NUTRITION_JITTER_LOW, BRADEN_NUTRITION_JITTER_HIGH, endpoint=True))),
    )
    friction = _barthel_step(barthel, cfg["friction_by_barthel"])
    total = sensory + moisture + activity + mobility + nutrition + friction
    return {
        "braden_sensory": sensory,
        "braden_moisture": moisture,
        "braden_activity": activity,
        "braden_mobility": mobility,
        "braden_nutrition": nutrition,
        "braden_friction": friction,
        "braden_total": _clamp(total, cfg["score_range"]),
    }


def has_morse_fall_history(age: int, unit: float) -> bool:
    """Whether the patient fell in the 3 months before the stay (Issue #2692),
    from a stable uniform ``unit`` and the age-banded probability."""
    prob = 0.0
    for low, p in _load_scores()["morse"].get("fall_history_probability_by_age") or []:
        if age >= int(low):
            prob = float(p)
    return unit < prob


def morse_forgets_limitations_from(chronic_conditions: Iterable[Any], complications: Iterable[Any]) -> date | None:
    """The first day on which an alert patient scores the Morse mental-status
    item ("forgets limitations", Issue #3307): ``date.min`` for a chronic
    condition at a listed stage (staged dementia), else the onset date of the
    earliest listed in-hospital complication (delirium; ``date.min`` when its
    onset is not recorded), else None. The rule is
    ``morse.forgets_limitations`` in ``nursing_scores.yaml``."""
    from clinosim.modules.clinical_course.complications import normalized_complications

    rule = _load_scores()["morse"]["forgets_limitations"]
    stages = rule["chronic_condition_stages"]
    for cc in chronic_conditions:
        code = str(get_attr_or_key(cc, "code", "") or "")
        stage = str(get_attr_or_key(cc, "stage", "") or "")
        if any(code.startswith(prefix) and stage in listed for prefix, listed in stages.items()):
            return date.min
    onsets = [
        date.fromisoformat(c["onset_datetime"][:10]) if c["onset_datetime"] else date.min
        for c in normalized_complications(list(complications))
        if c["name"] in rule["complications"]
    ]
    return min(onsets) if onsets else None


def compute_morse_fall_risk(
    age: int,
    adl: dict,
    consciousness_level: str,
    has_iv: bool,
    has_secondary_diagnosis: bool = False,
    fell_recently: bool | None = None,
    forgets_limitations: bool = False,
) -> tuple[int, str, dict[str, int]]:
    """Morse Fall Scale: ``(total, risk level, items)`` (Issue #2692).

    The six published items are scored and the total is their sum, so it is
    always a valid Morse score (a multiple of 5), and nothing is drawn. The
    mental-status item scores an impaired level of consciousness or a
    patient who ``forgets_limitations`` (Issue #3307).
    """
    cfg = _load_scores()["morse"]
    barthel = adl.get("barthel_score", BARTHEL_DEFAULT) if adl else BARTHEL_DEFAULT
    items = {
        # ``fell_recently`` comes from the stay (Issue #2692, a fall during the stay); without it the
        # age proxy applies.
        "morse_history": cfg["history_of_falling"]
        if (fell_recently if fell_recently is not None else age >= cfg["history_age_without_stay_answer"])
        else 0,
        "morse_secondary_dx": cfg["secondary_diagnosis"] if has_secondary_diagnosis else 0,
        "morse_ambulatory_aid": int(
            (cfg.get("ambulatory_aid_by_barthel_mobility") or {}).get(int((adl or {}).get("mobility", 15)), 0)
        ),
        "morse_iv": cfg["iv_access"] if has_iv else 0,
        "morse_gait": (
            cfg["gait_impaired"]
            if barthel < cfg["gait_impaired_below_barthel"]
            else cfg["gait_weak"]
            if barthel < cfg["gait_weak_below_barthel"]
            else 0
        ),
        "morse_mental": cfg["mental_status_forgets_limits"] if consciousness_level != "A" or forgets_limitations else 0,
    }
    score = _clamp(sum(items.values()), cfg["score_range"])
    level = "low"
    for low, lvl in cfg["risk_levels"]:
        if score >= low:
            level = lvl
    return score, level, items
