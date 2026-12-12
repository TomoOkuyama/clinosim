"""Carries the discharge state into later encounters: a stay ends with acute offsets on the axes that
have a chronic baseline (renal function, anemia, sodium), for example a creatinine still above the
home value, and the person's next encounter starts from the chronic baseline plus that offset,
decayed over the days since discharge. It sets the lab values of later encounters.

The discharge state carried into later encounters (Issue #4544).

A stay ends with acute offsets on the axes with a chronic baseline
(``CHRONIC_BASELINE_AXES``: renal function, anemia, sodium): a creatinine
still above the home value, a hemoglobin still below it. The next encounter
of the person (an outpatient visit, an ED visit, an admission) starts from
the chronic baseline plus that offset, decayed over the days since the
discharge, instead of from the chronic baseline alone.

Rules (physiology SPEC "Discharge state carried into later encounters"):

- At a live discharge, :func:`discharge_state` records each axis' offset from
  its chronic baseline in the worsening direction (renal below, anemia above,
  sodium away from 0 beyond the baseline) and the part of it the stay added
  beyond the offset carried into it.
- An encounter on day ``d`` carries the offsets of the person's last
  discharge on or before ``d``: ``offset × 0.5 ** (days / half_life_days)``,
  nothing after ``window_days`` (``reference_data/discharge_carry.yaml``).
- Cap: the carried size of an axis is at most the largest offset a single
  stay of the person added on its own, so offsets carried over repeated
  readmissions do not stack beyond the worst single stay.

Draws nothing; reads only the person's own discharge states.
"""

from __future__ import annotations

from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.physiology.engine import CHRONIC_BASELINE_AXES, _variable_range, clamp
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.patient import DischargeState

__all__ = [
    "carried_offsets",
    "carry_discharge_state",
    "discharge_state",
]

# The chronic baseline attribute of each axis of CHRONIC_BASELINE_AXES.
_BASELINE_ATTR: dict[str, str] = {
    "renal_function": "renal_baseline",
    "anemia_level": "anemia_baseline",
    "sodium_status": "sodium_baseline",
}

# Offsets smaller than this are not recorded (float noise of a recovery that
# stopped at the baseline).
_OFFSET_EPSILON = 1e-6


class _AxisCarry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    half_life_days: float = Field(gt=0)
    window_days: int = Field(ge=0)


class _DischargeCarry(BaseModel):
    """Shape of ``reference_data/discharge_carry.yaml`` (validated at load)."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    axes: dict[str, _AxisCarry]

    @field_validator("axes")
    @classmethod
    def _known_axes(cls, axes: dict[str, _AxisCarry]) -> dict[str, _AxisCarry]:
        unknown = sorted(set(axes) - set(CHRONIC_BASELINE_AXES))
        if unknown:
            raise ValueError(f"discharge_carry.yaml: axes without a chronic baseline {unknown}")
        return axes


@cache
def _carry_rules() -> dict[str, _AxisCarry]:
    path = Path(__file__).resolve().parent / "reference_data" / "discharge_carry.yaml"
    return _DischargeCarry.model_validate(load_data_yaml(path) or {}).axes


def _worsening_offset(state: PhysiologicalState, axis: str) -> float | None:
    """The offset of ``axis`` from its chronic baseline when it is in the
    worsening direction, else ``None`` (no baseline, or at / better than it)."""
    baseline = getattr(state, _BASELINE_ATTR[axis], None)
    if baseline is None:
        return None
    offset = float(getattr(state, axis)) - float(baseline)
    direction = CHRONIC_BASELINE_AXES[axis]
    if direction == 0:  # toward-zero axis: worse is anywhere but between the baseline and 0
        value = baseline + offset
        worse = not min(baseline, 0.0) <= value <= max(baseline, 0.0)
    else:  # direction is the recovery direction; worse is the opposite sign
        worse = offset * direction < 0
    return offset if worse and abs(offset) > _OFFSET_EPSILON else None


def discharge_state(
    final: PhysiologicalState, carried_in: dict[str, float], discharge_on: date
) -> DischargeState | None:
    """The discharge state of a stay that ended in ``final`` and started with
    the offsets ``carried_in`` (``carried_offsets`` at its admission). ``None``
    when the state has no chronic baseline (not built by ``initialize_state``)."""
    if all(getattr(final, attr, None) is None for attr in _BASELINE_ATTR.values()):
        return None
    acute: dict[str, float] = {}
    own: dict[str, float] = {}
    for axis in CHRONIC_BASELINE_AXES:
        offset = _worsening_offset(final, axis)
        if offset is None:
            continue
        acute[axis] = offset
        before = carried_in.get(axis, 0.0)
        added = offset - before if offset * before > 0 else offset
        if abs(added) > _OFFSET_EPSILON and added * offset > 0:
            own[axis] = added
    return DischargeState(discharge_on=discharge_on, acute_offsets=acute, own_offsets=own)


def carried_offsets(discharges: list[DischargeState], on: date) -> dict[str, float]:
    """The offsets an encounter on ``on`` starts with: those of the last
    discharge on or before ``on``, decayed by the days since it, each capped
    at the largest offset one stay added on its own (discharges up to ``on``)."""
    past = [d for d in discharges if d.discharge_on <= on]
    if not past:
        return {}
    last = max(past, key=lambda d: d.discharge_on)
    days = (on - last.discharge_on).days
    rules = _carry_rules()
    out: dict[str, float] = {}
    for axis, offset in last.acute_offsets.items():
        rule = rules.get(axis)
        if rule is None or days > rule.window_days:
            continue
        cap = max((abs(d.own_offsets.get(axis, 0.0)) for d in past), default=0.0)
        size = min(abs(offset) * 0.5 ** (days / rule.half_life_days), cap)
        if size > _OFFSET_EPSILON:
            out[axis] = size if offset > 0 else -size
    return out


def carry_discharge_state(state: PhysiologicalState, patient: Any, at: datetime | date) -> dict[str, float]:
    """Add the offsets carried from the patient's last discharge to ``state``
    (a fresh chronic state of an encounter starting at ``at``), clamped to the
    axis range; returns the offsets added. Reads
    ``patient.visit_ledger.discharge_states``; a patient without one carries
    nothing."""
    ledger = getattr(patient, "visit_ledger", None)
    discharges = getattr(ledger, "discharge_states", None) or []
    on = at.date() if isinstance(at, datetime) else at
    offsets = carried_offsets(discharges, on)
    for axis, offset in offsets.items():
        lo, hi = _variable_range(axis)
        setattr(state, axis, clamp(float(getattr(state, axis)) + offset, lo, hi))
    count("physiology.discharge_carry.applied", when=bool(offsets))
    return offsets
