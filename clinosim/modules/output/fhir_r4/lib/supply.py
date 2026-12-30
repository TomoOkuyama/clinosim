"""The amount of medicine a supply period holds: the prescribed dose times the whole doses in it.

Shared by ``MedicationDispense.quantity`` and ``MedicationRequest.dispenseRequest.quantity``.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from clinosim.datafiles import load_validated_yaml
from clinosim.modules.output.fhir_r4.lib.sig_dose import sig_dose_codes

# Days in one unit of Timing.repeat.periodUnit. A month is taken as 30 days so that a
# 30-day supply of a monthly medicine is exactly one dose.
_PERIOD_UNIT_DAYS = {"d": 1.0, "wk": 7.0, "mo": 30.0}
_PLAIN_REPEAT_KEYS = frozenset({"frequency", "period", "periodUnit"})


_UNITS_FILE = Path(__file__).resolve().parents[1] / "reference_data" / "dispense_quantity_units.yaml"


class _DispenseUnits(BaseModel):
    """Shape of dispense_quantity_units.yaml."""

    model_config = ConfigDict(extra="forbid")

    dispensable_unit_codes: list[str]


@lru_cache(maxsize=1)
def load_dispensable_unit_codes() -> frozenset[str]:
    """The UCUM codes of the doses whose count is an amount a pharmacy hands over."""
    return frozenset(load_validated_yaml(_UNITS_FILE, _DispenseUnits)["dispensable_unit_codes"])


def _whole_or_float(value: float) -> int | float:
    rounded = round(value, 3)
    return int(rounded) if rounded == int(rounded) else rounded


def supply_quantity(mr: dict, days: int | None) -> dict[str, Any] | None:
    """The amount to dispense: the prescribed dose times the whole doses in ``days``
    days, in the dose's unit; ``None`` when the dosage gives no exact count."""
    if days is None:
        return None
    dosage = (mr.get("dosageInstruction") or [{}])[0]
    dose = ((dosage.get("doseAndRate") or [{}])[0] or {}).get("doseQuantity") or {}
    repeat = (dosage.get("timing") or {}).get("repeat") or {}
    value = dose.get("value")
    if dose.get("code") in sig_dose_codes():
        return None  # drops and centimetres of ointment are not dispensed as a count
    if not isinstance(value, (int, float)) or value <= 0 or not (set(repeat) <= _PLAIN_REPEAT_KEYS):
        return None
    frequency, period = repeat.get("frequency"), repeat.get("period")
    unit_days = _PERIOD_UNIT_DAYS.get(str(repeat.get("periodUnit")))
    if not frequency or not period or unit_days is None or not dose.get("unit"):
        return None
    doses = math.floor(frequency * days / (period * unit_days))
    if doses < 1:
        return None
    out = {k: dose[k] for k in ("system", "unit", "code") if k in dose}
    return {"value": _whole_or_float(value * doses), **out}
