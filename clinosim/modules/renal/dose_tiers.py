"""Clearance-based dose tiers of venous thromboembolism prophylaxis: a reduced dose when the
creatinine clearance is below a threshold, using the Cockcroft-Gault formula; the constants are in
prophylaxis_rules.yaml and passed in by the callers. They are pure functions with no random draw
and set the prophylaxis doses of generated stays.

Clearance-based dose tiers of VTE prophylaxis (Issue #3449), owned by ``renal`` (Issue #4200).

Pure functions, no RNG. The constants (equation terms, the CrCl threshold, the
reduced dose) live in ``reference_data/prophylaxis_rules.yaml``; the callers
pass them in. The clearance itself is the shared Cockcroft-Gault formula
(``clinosim.modules.renal.clearance.cockcroft_gault``, Issue #4136).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from clinosim.modules.observation.engine import canonical_lab_name

_CREATININE = "Creatinine"


def creatinine_series(record: Any, unit: str) -> list[tuple[datetime, float]]:
    """The record's resulted creatinine values in ``unit``, oldest first (a result
    without a time, a value or in another unit is left out)."""
    found: set[tuple[datetime, float]] = set()
    results = list(getattr(record, "lab_results", None) or [])
    results += [getattr(o, "result", None) for o in (getattr(record, "orders", None) or [])]
    for res in results:
        if res is None:
            continue
        when = getattr(res, "result_datetime", None)
        value = getattr(res, "value", None)
        res_unit = getattr(res, "unit", None)
        if (
            isinstance(when, datetime)
            and isinstance(value, (int, float))
            and value > 0
            and (res_unit in (None, "", unit))
            and canonical_lab_name(str(getattr(res, "lab_name", "") or "")) == _CREATININE
        ):
            found.add((when, float(value)))
    return sorted(found)


def dose_periods(
    series: list[tuple[datetime, float]],
    *,
    start: datetime,
    end: datetime,
    crcl_of: Any,
    crcl_below: float,
) -> list[tuple[datetime, bool]]:
    """``[(from, reduced), ...]``: when each dose tier begins over ``start`` to ``end``.

    The tier at ``start`` follows the latest result at or before it (the standard
    dose with none). The dose is reduced once and stays reduced: the first result
    after ``start`` with a clearance below ``crcl_below`` starts the reduced tier
    at its result time (a dose is not stepped back up on a noisy later value).
    ``crcl_of(creatinine)`` gives the clearance, or None when it cannot be
    computed (the standard tier)."""

    def reduced(creatinine: float) -> bool:
        crcl = crcl_of(creatinine)
        return crcl is not None and crcl < crcl_below

    prior = [v for t, v in series if t <= start]
    if prior and reduced(prior[-1]):
        return [(start, True)]
    for when, value in series:
        if start < when < end and reduced(value):
            return [(start, False), (when, True)]
    return [(start, False)]
