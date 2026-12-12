"""Decides the trigger of an as-needed short-acting bronchodilator: it is given on demand, not on a
fixed clock, when a vitals round shows respiratory distress. The thresholds are a modelling
convention in prn_bronchodilator_trigger.yaml. It draws nothing and sets when such doses are given.

The trigger of an as-needed short-acting bronchodilator (Issue #4048).

A PRN order of a ``bronchodilator.saba`` drug is given on demand, not on a
fixed clock (the way ``mar_schedule.prn_category`` classes the triggers of
analgesics and benzodiazepines): a vitals round that shows respiratory
distress calls for a dose. The thresholds live in
``reference_data/prn_bronchodilator_trigger.yaml`` (a modelling convention,
stated there). Draws nothing.
"""

from __future__ import annotations

import functools
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_data_yaml
from clinosim.types.encounter import VitalSignRecord

__all__ = ["bronchodilator_due"]


class _Trigger(BaseModel):
    """Schema of ``reference_data/prn_bronchodilator_trigger.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    spo2_below_pct: float = Field(gt=0, le=100)
    respiratory_rate_at_least: float = Field(gt=0)


@functools.cache
def _trigger() -> _Trigger:
    path = Path(__file__).resolve().parent / "reference_data" / "prn_bronchodilator_trigger.yaml"
    return _Trigger.model_validate(load_data_yaml(path))


def bronchodilator_due(vs: VitalSignRecord) -> bool:
    """True when the round shows respiratory distress: a saturation below the
    limit or a respiratory rate at or above it (a value not measured does not
    call for a dose)."""
    trigger = _trigger()
    low_spo2 = vs.spo2 is not None and vs.spo2 < trigger.spo2_below_pct
    fast = vs.respiratory_rate is not None and vs.respiratory_rate >= trigger.respiratory_rate_at_least
    return low_spo2 or fast
