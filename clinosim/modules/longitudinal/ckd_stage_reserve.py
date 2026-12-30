"""Sets the kidney reserve of a person with a staged chronic kidney disease so that the eGFR (kidney
filtration rate) of their baseline creatinine lies in the category of the stage. It keeps the stage a
record states and the creatinine it shows in the same category, and draws no random number.

The yearly stage of chronic kidney disease is drawn by the longitudinal ladder; the baseline
creatinine comes from the person's kidney reserve and the severity score of the stage; the eGFR is
the country's equation on that creatinine with the person's age and sex. The three did not have to
agree: a stage "CKD G3b" could stand beside an eGFR of 68, and ``stage_refresh`` then restated the
stage once the eGFR had held for 90 days, so the stage changed inside a year. Here the reserve of
the year is derived from the stage: the reserve whose baseline creatinine gives an eGFR at the
person's place inside the stage's category (``ckd.stage_egfr`` of ``stage_from_labs.yaml``). The
place follows the reserve that was drawn, so two people of one stage still differ.

See Issue #5347.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from clinosim.modules.longitudinal.stage_refresh import load_stage_from_labs_rules

__all__ = ["ckd_stage_egfr_target", "profile_for_ckd_stage", "renal_reserve_for_ckd_stage"]

_RESERVE_MIN = 0.01
_STEPS = 40  # bisection steps: the reserve is found to about 1e-12


def ckd_stage_egfr_target(stage: str, reserve: float) -> float | None:
    """The eGFR (mL/min/1.73 m2) a person of ``stage`` ("CKD G3a") and drawn ``reserve`` has at
    baseline: a place inside the stage's category that rises with the reserve. ``None`` when
    ``stage`` is not a category of ``stage_from_labs.yaml``."""
    rules = load_stage_from_labs_rules().ckd
    place = rules.stage_egfr
    upper = rules.stages[0].min_egfr + place.open_category_width
    for row in rules.stages:
        if rules.format.format(stage=row.stage) == stage:
            span = (reserve - place.reserve_at_low) / (place.reserve_at_high - place.reserve_at_low)
            share = place.low + (place.high - place.low) * min(1.0, max(0.0, span))
            return row.min_egfr + (upper - row.min_egfr) * share
        upper = row.min_egfr
    return None


def profile_for_ckd_stage(patient: Any, conditions: list[Any] | None = None) -> Any:
    """The physiological profile of ``patient`` with the kidney reserve of
    :func:`renal_reserve_for_ckd_stage` for ``conditions`` (the patient's own when omitted): what
    a profile becomes when a stay puts a staged chronic kidney disease on the problem list after
    the activation. The same object when the reserve does not change."""
    profile = patient.physiological_profile
    reserve = renal_reserve_for_ckd_stage(
        profile,
        list(patient.chronic_conditions) if conditions is None else conditions,
        age=int(patient.age or 0),
        sex=str(patient.sex or ""),
        height_cm=patient.height_cm,
        country=str(patient.address.country or "US"),
    )
    return profile if reserve == profile.renal_reserve else dataclasses.replace(profile, renal_reserve=reserve)


def renal_reserve_for_ckd_stage(
    profile: Any, conditions: list[Any], *, age: int, sex: str, height_cm: float | None, country: str
) -> float:
    """The kidney reserve of the year for a person with ``profile`` and ``conditions``: for a
    staged chronic kidney disease, the reserve whose baseline creatinine
    (``physiology.chronic_creatinine``) has the eGFR of :func:`ckd_stage_egfr_target` with the
    country's equation, or the nearest the reserve can reach (0 to 1); otherwise the reserve of
    ``profile`` unchanged (no staged problem with the bare code N18, or an age the equation does not cover)."""
    from clinosim.modules.physiology.egfr import estimated_gfr
    from clinosim.modules.physiology.engine import chronic_creatinine

    rules = load_stage_from_labs_rules().ckd
    drawn = float(profile.renal_reserve)
    # The simulator's own problem lists carry the bare code. A code that names a stage itself (a
    # forced scenario's "N18.5") is left alone: its stage text is drawn apart from the code.
    staged = [c for c in conditions if str(c.code).upper() == rules.icd_base]
    target = ckd_stage_egfr_target(str(staged[0].stage or ""), drawn) if staged else None
    if target is None:
        return drawn

    def egfr(reserve: float) -> float | None:
        creatinine = chronic_creatinine(dataclasses.replace(profile, renal_reserve=reserve), conditions, sex, age)
        return estimated_gfr(creatinine, age, sex, height_cm, country)

    low, high = _RESERVE_MIN, 1.0
    at_high = egfr(high)
    if at_high is None:
        return drawn
    if at_high <= target:
        return high
    for _ in range(_STEPS):
        middle = (low + high) / 2
        value = egfr(middle)
        if value is None:
            return drawn
        if value < target:
            low = middle
        else:
            high = middle
    return (low + high) / 2
