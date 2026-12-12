"""Numeric thresholds that decide airway securing, shock and ICU escalation: the level of
consciousness and the oxygenation impairment that require an airway, the perfusion and inflammation
levels of shock, and the oxygen requirement that needs intensive care. They are modelling choices
of this simulator. They decide which patients are intubated or moved to ICU in the generated data.

Airway, shock and ICU escalation thresholds (Issues #637, #2091, #2110).

The constants of the model that ``escalation.py`` compares a physiological
state with: the level of consciousness and of oxygenation impairment that
secures the airway, the perfusion and inflammation of shock, and the oxygen
requirement that needs ICU care. They moved here unchanged from
``clinosim/simulator/_daily_loop_thresholds.py`` (Issue #3995).
"""

from __future__ import annotations

__all__ = [
    "AIRWAY_CONSCIOUSNESS_MIN",
    "AIRWAY_OXYGENATION_MIN",
    "ICU_DISTRIBUTIVE_SHOCK_INFLAMMATION",
    "ICU_DISTRIBUTIVE_SHOCK_PERFUSION_MAX",
    "ICU_HIGH_FLOW_OXYGENATION",
    "ICU_SHOCK_PERFUSION_MAX",
]

# ---------------------------------------------------------------------------
# State-driven airway / ICU escalation (Issue #2091)
# ---------------------------------------------------------------------------

AIRWAY_CONSCIOUSNESS_MIN: float = 0.62
"""``consciousness_impairment`` at or above which the airway is secured
(deep P / U range, GCS <= 8): intubation + ICU transfer. Just above the
severe hemorrhagic-stroke presentation (0.60), so severe cases are intubated
when they deteriorate (hematoma expansion, edema, herniation)."""

AIRWAY_OXYGENATION_MIN: float = 0.6
"""``oxygenation_impairment`` at or above which hypoxemia is refractory
(room-air SpO2 ~80%, poor response to oxygen): intubation + ICU transfer."""

ICU_SHOCK_PERFUSION_MAX: float = 0.3
"""``perfusion_status`` below which the patient is in shock and is
transferred to the ICU (vasopressor-level care)."""

ICU_DISTRIBUTIVE_SHOCK_INFLAMMATION: float = 0.98
"""``inflammation_level`` at or above which distributive (septic) shock needs
vasopressors and ICU care (Issue #2110). Septic hypotension is applied to
the displayed BP (``DISTRIBUTIVE_SBP_COEFF``) rather than to
``perfusion_status``, so the perfusion threshold alone never caught it."""

ICU_HIGH_FLOW_OXYGENATION: float = 0.5
"""``oxygenation_impairment`` at or above which the oxygen requirement needs
high-flow / non-invasive ventilation in an ICU or step-down setting
(room-air SpO2 below ~85%), short of intubation (Issue #2110)."""

ICU_DISTRIBUTIVE_SHOCK_PERFUSION_MAX: float = 0.8
"""Distributive shock also requires some hypoperfusion (``perfusion_status``
below 0.8, lactate rising): maximal inflammation with preserved perfusion
is treated on the ward (Issue #2110)."""
