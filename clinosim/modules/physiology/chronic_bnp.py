"""The BNP level of stable chronic heart failure by NYHA class: a person with a heart failure problem
keeps the BNP of the class outside an exacerbation and returns to it afterwards. It draws nothing
and sets the BNP results of these patients.

``chronic_bnp_level`` reads the stage of a person's heart failure problem and
returns the level of ``reference_data/chronic_heart_failure_bnp.yaml``; the BNP
derivation (``engine._add_cardiac_labs``) adds the acute rise of the moment on
top of it. Draws nothing.

See Issue #5327.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count

__all__ = ["chronic_bnp_level", "load_chronic_heart_failure_bnp_rules"]

_HEART_FAILURE_CODE = "I50"


class _ChronicHeartFailureBnp(BaseModel):
    """Shape of ``reference_data/chronic_heart_failure_bnp.yaml`` (validated at load)."""

    model_config = ConfigDict(extra="forbid")

    stage_bnp_pg_ml: dict[str, float] = Field(min_length=1)


@cache
def load_chronic_heart_failure_bnp_rules() -> _ChronicHeartFailureBnp:
    path = Path(__file__).resolve().parent / "reference_data" / "chronic_heart_failure_bnp.yaml"
    return _ChronicHeartFailureBnp.model_validate(load_data_yaml(path) or {})


def chronic_bnp_level(conditions: Iterable[object] | None) -> float | None:
    """The stable BNP (pg/mL) of a person with these chronic ``conditions``: the
    level of the stage of the heart failure problem (the highest when several
    are listed), or ``None`` without a heart failure problem or when its stage
    has no level (the BNP then follows the state alone)."""
    levels = load_chronic_heart_failure_bnp_rules().stage_bnp_pg_ml
    found = [
        levels[stage]
        for c in conditions or ()
        if str(getattr(c, "code", "") or "").upper().startswith(_HEART_FAILURE_CODE)
        and (stage := str(getattr(c, "stage", "") or "")) in levels
    ]
    count("physiology.chronic_bnp.applied", when=bool(found))
    return max(found) if found else None
