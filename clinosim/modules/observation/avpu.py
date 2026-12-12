"""Infers the AVPU consciousness level (Alert, Verbal, Pain, Unresponsive) of a patient from the
consciousness-impairment axis of the physiological state, then perfusion and disease context. The
vital-sign pipelines and the emergency triage use it. It sets the recorded consciousness level and
the Glasgow Coma Scale derived from it.

The AVPU consciousness level inferred from a physiological state (Issue #4003).

``avpu_from_state`` infers a discrete AVPU level (Alert / Verbal / Pain /
Unresponsive) from the ``consciousness_impairment`` state axis first (Issue
#2058), then the patient's perfusion status and disease context. It is read by
the vital-sign pipelines of the simulator (ward readings, the terminal course,
the perinatal vitals, the ED reassessment) and by the ED arrival vital signs of
the triage module; the GCS derived from the level is ``nursing.compute_gcs``.

The draws are taken from the stream passed in, in the order of the function: the
level of a reading is the same whoever calls it.
"""

from __future__ import annotations

from clinosim.fired_counters import count
from clinosim.modules.disease.traits import traits_of
from clinosim.modules.observation._loc_thresholds import (
    LOC_MODERATE_HYPOPERFUSION_THRESHOLD,
    LOC_MODERATE_V_OVER_P_PROBABILITY,
    LOC_NEURO_MILD_HYPOPERFUSION_THRESHOLD,
    LOC_NEURO_MILD_V_OVER_A_PROBABILITY,
    LOC_PERFUSION_ACUTE_MAX_DAY,
    LOC_REFRACTORY_SHOCK_THRESHOLD,
    LOC_REFRACTORY_U_OVER_P_PROBABILITY,
)
from clinosim.modules.physiology._vital_signs_thresholds import (
    CONSCIOUSNESS_AVPU_NOISE_SD,
    CONSCIOUSNESS_AVPU_P_THRESHOLD,
    CONSCIOUSNESS_AVPU_U_THRESHOLD,
    CONSCIOUSNESS_AVPU_V_THRESHOLD,
)
from clinosim.modules.physiology.engine import perfusion_acute_reading


def avpu_from_state(state, disease_id, day, rng):
    """Infer AVPU consciousness level."""
    impaired = getattr(state, "consciousness_impairment", 0.0)
    if impaired:
        observed = impaired + float(rng.normal(0.0, CONSCIOUSNESS_AVPU_NOISE_SD))
        if observed >= CONSCIOUSNESS_AVPU_U_THRESHOLD:
            count("avpu.band.consciousness_axis")
            return "U"
        if observed >= CONSCIOUSNESS_AVPU_P_THRESHOLD:
            count("avpu.band.consciousness_axis")
            return "P"
        if observed >= CONSCIOUSNESS_AVPU_V_THRESHOLD:
            count("avpu.band.consciousness_axis")
            return "V"
    # Issue #4539: an acute reader — a chronic perfusion shortfall is not drowsiness.
    perfusion = perfusion_acute_reading(state)
    if perfusion < LOC_REFRACTORY_SHOCK_THRESHOLD:
        # Refractory shock / severe neuro insult — matches the sepsis.yaml
        # severe-septic-shock complication threshold (perfusion_status < 0.2).
        count("avpu.band.refractory_shock")
        return "U" if rng.random() < LOC_REFRACTORY_U_OVER_P_PROBABILITY else "P"
    # Issue #3519: the draws are taken on every day, but beyond the acute
    # window a perfusion band alone does not reduce the level (a compensated
    # plateau is not drowsiness); the consciousness axis and refractory shock
    # above still do.
    acute = day <= LOC_PERFUSION_ACUTE_MAX_DAY
    if perfusion < LOC_MODERATE_HYPOPERFUSION_THRESHOLD:
        reduced = "V" if rng.random() < LOC_MODERATE_V_OVER_P_PROBABILITY else "P"
        count("avpu.band.moderate_hypoperfusion")
        return reduced if acute else "A"
    # Issue #4499: the diseases whose protocol sets ``traits.neurological_hypoperfusion``.
    if perfusion < LOC_NEURO_MILD_HYPOPERFUSION_THRESHOLD and traits_of(disease_id).neurological_hypoperfusion:
        reduced = "V" if rng.random() < LOC_NEURO_MILD_V_OVER_A_PROBABILITY else "A"
        count("avpu.band.neuro_mild_hypoperfusion")
        return reduced if acute else "A"
    count("avpu.band.alert")
    return "A"
