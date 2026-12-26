"""The amount of medicine a supply period holds: the prescribed dose times the whole doses in it.

Shared by ``MedicationDispense.quantity`` and ``MedicationRequest.dispenseRequest.quantity``.
"""

from __future__ import annotations

import math
from typing import Any

from clinosim.modules.output.fhir_r4.lib.sig_dose import sig_dose_codes

# Days in one unit of Timing.repeat.periodUnit. A month is taken as 30 days so that a
# 30-day supply of a monthly medicine is exactly one dose.
_PERIOD_UNIT_DAYS = {"d": 1.0, "wk": 7.0, "mo": 30.0}
_PLAIN_REPEAT_KEYS = frozenset({"frequency", "period", "periodUnit"})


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
