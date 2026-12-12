"""Anemia of chronic kidney disease by stage and dialysis status: the anemia level of a person with
kidney disease is lifted by an amount for the stage or, for a person on maintenance dialysis, by
the amount that reproduces the hemoglobin of the treated dialysis population. It draws nothing and
sets the hemoglobin of these patients.

Anemia of kidney disease by CKD stage and dialysis status (Issue #4670).

``initialize_state`` lifts ``anemia_level`` of a person with a CKD problem by
the value of ``reference_data/ckd_anemia.yaml``: the lift of the problem's
stage, or, for a person on maintenance dialysis (CKD G5 with the Z99.2
problem), the lift that reproduces the hemoglobin of the treated dialysis
population. The blood count derivation puts a person on maintenance dialysis
at one registry hemoglobin for either sex (Issue #4674). Draws nothing.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_data_yaml

__all__ = ["ckd_anemia_rules"]


class _CkdAnemia(BaseModel):
    """Shape of ``reference_data/ckd_anemia.yaml`` (validated at load)."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    stage_lift: dict[str, float]
    maintenance_dialysis_lift: float = Field(ge=0, le=1)
    maintenance_dialysis_hb_g_dl: float = Field(gt=0, le=20)


@cache
def ckd_anemia_rules() -> _CkdAnemia:
    path = Path(__file__).resolve().parent / "reference_data" / "ckd_anemia.yaml"
    return _CkdAnemia.model_validate(load_data_yaml(path) or {})
