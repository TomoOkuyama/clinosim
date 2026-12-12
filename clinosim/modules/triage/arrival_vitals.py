"""Records the vital-sign set that an emergency department triage nurse takes on arrival. It is called
by the triage enricher (a stay admitted through the ED) and by the ED simulator (an ED-only visit);
the pain model and the capture offset are in _triage_thresholds. It sets the arrival vital signs of
ED patients.

The vital-sign set an ED triage nurse records on arrival (Issue #4003).

``ed_arrival_vitals`` is called by the triage enricher (a stay admitted through
the ED) and by the ED simulator (an ED-only visit); the ED rules belong to
``triage`` (design: modular hooks, section 3.2). The constants it reads (the
ED pain model and the vital-sign capture offset) are in ``_triage_thresholds``.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np

from clinosim.fired_counters import count
from clinosim.modules.observation.avpu import avpu_from_state
from clinosim.modules.observation.pediatric_ranges import age_in_completed_months
from clinosim.modules.physiology._vital_signs_thresholds import PAIN_SCORE_SCALE
from clinosim.modules.physiology.engine import derive_observed_vitals
from clinosim.modules.triage._triage_thresholds import (
    ED_PAIN_BASELINE,
    ED_PAIN_INFLAMMATION_SCALE,
    ED_PAIN_MAX,
    ED_PAIN_MIN,
    ED_PAIN_NOISE_STD,
)
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import VitalSignRecord
from clinosim.types.patient import PatientProfile


def ed_arrival_vitals(
    state: PhysiologicalState,
    patient: PatientProfile,
    timestamp: datetime,
    rng: np.random.Generator,
    *,
    measured_by: str = "",
    assess_avpu: bool = True,
    temperature: float | None = None,
    data_source: str = "manual",
    ventricular_rate: float | None = None,
) -> VitalSignRecord:
    """The full vital-sign set the ED triage nurse records on arrival.

    Physiology-derived like every other reading (AD-57): the true values come
    from ``state``, then measurement noise. ED presentations are acute, so the
    pain score follows the ED model (inflammation-scaled, floored by the
    state's pain axis). ``assess_avpu`` records AVPU from the state (a
    scheduled clinic visit does not assess it). ``temperature`` replaces the
    derived reading (a presentation defined by fever, Issue #3063).
    ``ventricular_rate`` is the presenting ventricular response of an
    arrhythmia (Issue #3274). Draws, in order: the vitals noise, one pain
    draw, then the AVPU draws.
    """
    raw = derive_observed_vitals(
        state,
        patient.baseline_vitals,
        timestamp,
        rng,
        age_months=age_in_completed_months(patient.date_of_birth, timestamp),
        ventricular_rate=ventricular_rate,
    )
    if temperature is not None:
        raw["temperature"] = temperature
    pain_mean = state.inflammation_level * ED_PAIN_INFLAMMATION_SCALE + ED_PAIN_BASELINE
    pain = int(max(ED_PAIN_MIN, min(ED_PAIN_MAX, rng.normal(pain_mean, ED_PAIN_NOISE_STD))))
    if state.pain_level:
        pain = max(pain, int(min(ED_PAIN_MAX, round(state.pain_level * PAIN_SCORE_SCALE))))
        count("ed_arrival_vitals.pain_axis_floor")
    count("ed_arrival_vitals.recorded")
    count("avpu.caller.ed_arrival", when=assess_avpu)
    return VitalSignRecord(
        timestamp=timestamp,
        temperature_celsius=round(raw["temperature"], 1),
        heart_rate=int(round(raw["heart_rate"])),
        systolic_bp=int(round(raw["systolic_bp"])),
        diastolic_bp=int(round(raw["diastolic_bp"])),
        respiratory_rate=int(round(raw["respiratory_rate"])),
        spo2=round(raw["spo2"], 1),
        pain_score=pain,
        consciousness_level=avpu_from_state(state, "", 0, rng) if assess_avpu else "",
        measured_by=measured_by,
        data_source=data_source,
    )
