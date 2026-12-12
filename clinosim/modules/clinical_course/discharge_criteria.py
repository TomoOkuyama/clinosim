"""The list of named reasons that block an early discharge or keep a patient in hospital at the
length-of-stay ceiling. The daily loop releases a patient early only when no reason blocks release.
It sets the length of stay of inpatients in the generated data.

The inpatient discharge criteria: a list of named criteria (Issue #4142, AD-72).

Every hospital day of an inpatient stay ends with the discharge decision of the
day loop (``simulator/daily_loop.py``): release the patient early, keep the
patient one more day at the stay ceiling, or stop at the ceiling. The reasons
that block an early release or keep the patient at the ceiling are listed here,
in ``DISCHARGE_CRITERIA``; each function lives in the module that owns the
reason. The loop releases a patient early only when no criterion blocks release
(``any(blocks_release)``) and the state-based gate is met, and keeps a patient
at the ceiling when the gate's own state check or any criterion keeps them
(``any(keeps_at_ceiling)``). The state-based checks (``_check_discharge_ready``
and ``extend_stay_for_symptoms`` in ``simulator/discharge_gate.py``) are the
gate's own logic, not criteria.

The criteria read only ``DischargeInputs``, the values the loop has already
computed for the day, and are side-effect free and draw nothing. One
observability effect remains: the findings criterion reads its cap through
``renal.aki_response.discharge_extension_days``, which counts an
``aki.discharge_extension.*`` fired counter. The loop therefore evaluates the
list in its order and stops at the first criterion that keeps the patient, and
the findings criterion is listed last, so that counter counts the days on which
the cap decided the extension.

A new criterion is a function pair in its owner module and one entry here (plus
a field of ``DischargeInputs`` and its value in the loop when the criterion
needs a value the loop does not pass yet).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from clinosim.modules.critical_care.discharge_holds import (
    vasoactive_support_blocks_release,
    vasoactive_support_keeps_at_ceiling,
    ventilation_blocks_release,
    ventilation_keeps_at_ceiling,
)
from clinosim.modules.observation.ventricular_rate import (
    ventricular_rate_blocks_release,
    ventricular_rate_keeps_at_ceiling,
)
from clinosim.modules.renal.aki_response import (
    AkiCourse,
    findings_unresolved_blocks_release,
    findings_unresolved_keeps_at_ceiling,
)
from clinosim.types.encounter import OrderResult, VitalSignRecord


@dataclass(frozen=True)
class DischargeInputs:
    """The values of one hospital day that the discharge criteria read, built once by the loop."""

    target_los: int
    """The sampled length of stay (days), where the stay ceiling starts."""
    max_los: int | None
    """The protocol's maximum length of stay (days); None when it has none."""
    ventilated: bool
    """On the ventilator or on NIV on or after the start of the day."""
    on_vasoactive_support: bool
    """A vasopressor / inotrope infusion ran within the observation days up to the day."""
    vasoactive_max_extension_days: int
    """Days past ``max_los`` a patient on vasoactive support may be kept (``vasoactive_weaning.yaml``)."""
    ventricular_rate_uncontrolled: bool
    """The ventricular rate at the end of the day is at or above the protocol's discharge rate."""
    findings_unresolved: bool
    """``renal.aki_response.discharge_findings_unresolved`` of the day."""
    aki: AkiCourse
    """The stay's AKI course."""
    vitals: Sequence[VitalSignRecord]
    """The stay's vital signs so far."""
    lab_results: Sequence[OrderResult]
    """The stay's lab results so far."""
    dialysis_recent: bool
    """A hemodialysis session within the last ``discharge_defer_days`` days."""


@dataclass(frozen=True)
class DischargeCriterion:
    """One named reason to hold an inpatient: whether it blocks an early release
    today, and whether it keeps the patient at the stay ceiling ``los_ceiling``."""

    name: str
    blocks_release: Callable[[DischargeInputs], bool]
    keeps_at_ceiling: Callable[[DischargeInputs, int], bool]


DISCHARGE_CRITERIA: tuple[DischargeCriterion, ...] = (
    DischargeCriterion(
        "ventilation",
        blocks_release=lambda i: ventilation_blocks_release(i.ventilated),
        keeps_at_ceiling=lambda i, los_ceiling: ventilation_keeps_at_ceiling(i.ventilated),
    ),
    DischargeCriterion(
        "vasoactive_support",
        blocks_release=lambda i: vasoactive_support_blocks_release(i.on_vasoactive_support),
        keeps_at_ceiling=lambda i, los_ceiling: vasoactive_support_keeps_at_ceiling(
            i.on_vasoactive_support, los_ceiling, i.max_los, i.vasoactive_max_extension_days
        ),
    ),
    DischargeCriterion(
        "ventricular_rate",
        blocks_release=lambda i: ventricular_rate_blocks_release(i.ventricular_rate_uncontrolled),
        keeps_at_ceiling=lambda i, los_ceiling: ventricular_rate_keeps_at_ceiling(
            i.ventricular_rate_uncontrolled, los_ceiling, i.max_los
        ),
    ),
    # Last: its cap counts a fired counter when read (module docstring).
    DischargeCriterion(
        "findings_unresolved",
        blocks_release=lambda i: findings_unresolved_blocks_release(i.findings_unresolved),
        keeps_at_ceiling=lambda i, los_ceiling: findings_unresolved_keeps_at_ceiling(
            i.findings_unresolved,
            los_ceiling,
            i.target_los,
            i.aki,
            i.vitals,
            i.lab_results,
            dialysis_recent=i.dialysis_recent,
        ),
    ),
)
"""The discharge criteria of an inpatient stay, in evaluation order."""


def first_blocking_criterion(
    inputs: DischargeInputs, criteria: Sequence[DischargeCriterion] = DISCHARGE_CRITERIA
) -> DischargeCriterion | None:
    """The first criterion, in list order, that blocks an early release today (None: none does).

    The same evaluation as ``any(c.blocks_release(inputs) for c in DISCHARGE_CRITERIA)`` (the first
    blocking criterion ends it), returning the criterion so the decision log can name it (Issue #4594).
    ``criteria`` is the list the loop evaluates (the loop passes its own binding of ``DISCHARGE_CRITERIA``,
    which a test may replace).
    """
    return next((c for c in criteria if c.blocks_release(inputs)), None)


def first_keeping_criterion(
    inputs: DischargeInputs, los_ceiling: int, criteria: Sequence[DischargeCriterion] = DISCHARGE_CRITERIA
) -> DischargeCriterion | None:
    """The first criterion, in list order, that keeps the patient at the stay ceiling (None: none does).

    The same evaluation as ``any(c.keeps_at_ceiling(inputs, los_ceiling) for c in DISCHARGE_CRITERIA)``,
    returning the criterion so the decision log can name it (Issue #4594).
    """
    return next((c for c in criteria if c.keeps_at_ceiling(inputs, los_ceiling)), None)
