"""Public tables of the stage labels (modified Rankin Scale) and discharge-time stage weights of
stroke sequelae (I69.3 ischemic, I69.1 hemorrhagic), which other packages import so that the
stroke-to-sequela promotion at discharge does not reach into a private module. They set the sequela
stage of stroke survivors.

Public stroke-sequela stage tables of the ``patient`` module (Issue #4129).

The modified Rankin Scale stage labels and the discharge-time stage weights of
I69.3 (ischemic) and I69.1 (hemorrhagic) stroke sequelae. The values are the
initial distributions of the ``stroke_sequela_stage_i69_*`` longitudinal stage
YAMLs, loaded and validated in the private ``_severity_activation`` module
(which stays private); this module is the name other packages import, so the
simulator's stroke-to-sequela promotion at discharge does not reach into the
private module.
"""

from __future__ import annotations

from clinosim.modules.patient._severity_activation import (
    I69_1_STAGE_WEIGHTS,
    I69_3_STAGE_WEIGHTS,
    I69_3_STAGES,
)

__all__ = ["I69_1_STAGE_WEIGHTS", "I69_3_STAGES", "I69_3_STAGE_WEIGHTS"]
