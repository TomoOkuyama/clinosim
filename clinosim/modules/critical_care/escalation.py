"""Pure functions that decide, from a patient's physiological state, whether the airway must be
secured, whether the patient is in shock and whether ICU care is needed. The daily loop uses them
to intubate and transfer to ICU. They draw no random number.

Airway, shock and ICU escalation predicates of a physiological state (Issues #2091, #2110, #3270, #3962).

Pure functions of a :class:`~clinosim.types.clinical.PhysiologicalState`; the
thresholds are in ``_critical_care_thresholds.py``. They draw nothing. The
daily loop reads them to secure the airway and transfer to the ICU, the
vasopressor and step-down logic read ``in_shock`` and
``icu_escalation_needed``, and the device removal rule reads
``icu_escalation_needed`` (Issue #4000).
"""

from __future__ import annotations

from clinosim.fired_counters import count
from clinosim.modules.critical_care._critical_care_thresholds import (
    AIRWAY_CONSCIOUSNESS_MIN,
    AIRWAY_OXYGENATION_MIN,
    ICU_DISTRIBUTIVE_SHOCK_INFLAMMATION,
    ICU_DISTRIBUTIVE_SHOCK_PERFUSION_MAX,
    ICU_HIGH_FLOW_OXYGENATION,
    ICU_SHOCK_PERFUSION_MAX,
)
from clinosim.modules.physiology.engine import perfusion_relative_to_baseline
from clinosim.types.clinical import PhysiologicalState


def airway_escalation_needed(state: PhysiologicalState) -> bool:
    """GCS <= 8 range or refractory hypoxemia: secure the airway (Issue #2091)."""
    needed = (
        state.consciousness_impairment >= AIRWAY_CONSCIOUSNESS_MIN
        or state.oxygenation_impairment >= AIRWAY_OXYGENATION_MIN
    )
    count("critical_care.airway_escalation_needed", when=needed)
    return needed


def in_shock(state: PhysiologicalState) -> bool:
    """Shock-level perfusion or distributive (septic) shock: vasopressor-level
    care (Issues #2110, #3270). The perfusion bounds apply to the drop below the
    patient's chronic baseline (Issue #3962), as the lactate does: a chronic
    reduction alone is not shock."""
    perfusion = perfusion_relative_to_baseline(state)
    shock = perfusion < ICU_SHOCK_PERFUSION_MAX or (
        state.inflammation_level >= ICU_DISTRIBUTIVE_SHOCK_INFLAMMATION
        and perfusion < ICU_DISTRIBUTIVE_SHOCK_PERFUSION_MAX
    )
    count("critical_care.in_shock", when=shock)
    return shock


def icu_escalation_needed(state: PhysiologicalState) -> bool:
    """Airway escalation, shock-level perfusion, distributive shock or a
    high-flow oxygen requirement: ICU care (Issues #2091, #2110)."""
    needed = (
        airway_escalation_needed(state) or in_shock(state) or state.oxygenation_impairment >= ICU_HIGH_FLOW_OXYGENATION
    )
    count("critical_care.icu_escalation_needed", when=needed)
    return needed
