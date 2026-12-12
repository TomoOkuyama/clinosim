"""Decides the oxygen therapy of each room-air oxygen saturation (SpO2) reading: the SpO2 below which
oxygen starts, the choice of on or off, flow and device, and the SpO2 recorded on a given flow. It
sets the oxygen devices, flows and SpO2 values of generated stays.

The per-reading oxygen therapy of a room-air SpO2 (Issues #2083, #4188).

``o2_target`` is the room-air SpO2 below which oxygen starts, ``o2_for`` the
per-reading dispatch (on, flow, device) and ``spo2_on_oxygen`` the SpO2
recorded on a given flow. The vital-sign loop (``simulator/vitals_pipeline.py``)
and the terminal course (``clinical_course/terminal_course.py``) call them for
each reading and pass the result to ``OxygenCourse.resolve``. ``o2_for`` draws
its flow from the ``rng`` it is given (the caller's stream; the number and order
of draws are the caller's); the other two are pure. Constants in
``_oxygen_therapy_thresholds.py`` and ``clinosim.modules.observation.oxygenation``.
"""

from __future__ import annotations

from clinosim.fired_counters import count
from clinosim.modules.critical_care._oxygen_therapy_thresholds import (
    O2_COPD_SPO2_CAP,
    O2_MODERATE_FLOW_LPM_MAX,
    O2_MODERATE_FLOW_LPM_MIN,
    O2_NASAL_CANNULA_FLOW_MAX_LPM,
    O2_NON_REBREATHER_FLOW_MIN_LPM,
    O2_REFRACTORY_SHUNT_FACTOR,
    O2_SEVERE_FLOW_LPM_MAX,
    O2_SEVERE_FLOW_LPM_MIN,
    O2_SPO2_CAP,
    O2_SPO2_GAIN_PER_LPM,
    SPO2_TARGET_COPD,
)
from clinosim.modules.disease.traits import traits_of
from clinosim.modules.observation.oxygenation import SPO2_HYPOXEMIA_TRIGGER, SPO2_SEVERE_HYPOXEMIA


def _hypercapnic_risk(disease_id: str) -> bool:
    """The disease's protocol sets ``traits.oxygen_target: hypercapnic_risk``
    (a COPD exacerbation; Issue #4500)."""
    return traits_of(disease_id).oxygen_target == "hypercapnic_risk"


def o2_target(disease_id: str) -> float:
    """Room-air SpO2 below which oxygen starts (88% for a disease with the
    hypercapnic-risk oxygen target, a COPD exacerbation)."""
    if _hypercapnic_risk(disease_id):
        count("oxygen.target.hypercapnic_risk")
        return SPO2_TARGET_COPD
    return SPO2_HYPOXEMIA_TRIGGER


def o2_for(spo2, disease_id, rng):
    """Return (on_o2, flow, device) for a room-air SpO2 reading.

    Oxygen starts only below the target (92%; 88% for the hypercapnic-risk
    target of a COPD exacerbation) and is
    weaned as the room-air SpO2 recovers (Issue #2083). Previously every
    respiratory / heart-failure patient received oxygen at every round.
    """
    target = o2_target(disease_id)
    if spo2 >= target:
        return False, None, ""
    if spo2 < SPO2_SEVERE_HYPOXEMIA and not _hypercapnic_risk(disease_id):
        flow = float(rng.uniform(O2_SEVERE_FLOW_LPM_MIN, O2_SEVERE_FLOW_LPM_MAX))
        device = "non-rebreather" if flow >= O2_NON_REBREATHER_FLOW_MIN_LPM else "simple_mask"
    else:
        flow = float(rng.uniform(O2_MODERATE_FLOW_LPM_MIN, O2_MODERATE_FLOW_LPM_MAX))
        device = "nasal_cannula" if flow <= O2_NASAL_CANNULA_FLOW_MAX_LPM else "simple_mask"
    return True, flow, device


def spo2_on_oxygen(room_air_spo2: float, flow: float, state, disease_id: str) -> float:
    """SpO2 recorded on supplemental oxygen (Issue #2083): the room-air value
    plus a flow-proportional rise, reduced in shunt physiology (high
    ``oxygenation_impairment``); the hypercapnic-risk target (COPD) is titrated
    to the 88-92% band."""
    impairment = getattr(state, "oxygenation_impairment", 0.0)
    gain = flow * O2_SPO2_GAIN_PER_LPM * (1.0 - impairment * O2_REFRACTORY_SHUNT_FACTOR)
    cap = O2_COPD_SPO2_CAP if _hypercapnic_risk(disease_id) else O2_SPO2_CAP
    return max(room_air_spo2, min(cap, room_air_spo2 + gain))
