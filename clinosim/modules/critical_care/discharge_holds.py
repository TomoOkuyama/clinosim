"""Critical-care reasons that keep an inpatient in hospital: no discharge on a day the patient was on
a ventilator or non-invasive ventilation, and none on or within the observation days after a
vasopressor or inotrope infusion. It lengthens the stay of critically ill patients in the generated
data.

Critical-care reasons that hold an inpatient in hospital (Issues #3270, #3535, #3705).

Two discharge criteria of ``clinical_course.discharge_criteria`` (Issue #4142) live here:

- **Ventilation.** No discharge on a hospital day the patient was on the
  ventilator or on non-invasive ventilation (``on_ventilator_or_niv`` over the
  stay's ``OxygenCourse``); at the stay ceiling the patient is kept, without a
  bound of its own (the day loop's length bounds it).
- **Vasoactive support.** No discharge on or within the observation days after
  a vasopressor / inotrope infusion; at the ceiling the patient is kept past the
  protocol's maximum stay by at most the weaning extension
  (``max_extension_days`` of ``simulator/reference_data/vasoactive_weaning.yaml``,
  passed in by the caller).

Every function is side-effect free and draws nothing.
"""

from __future__ import annotations

from datetime import datetime

from clinosim.modules.critical_care.oxygen_course import OxygenCourse


def on_ventilator_or_niv(oxygen: OxygenCourse, day_start: datetime) -> bool:
    """True when the patient is, or was after ``day_start``, on the ventilator or on NIV."""
    return oxygen.ventilated_during(day_start) or oxygen.niv_during(day_start)


def ventilation_blocks_release(ventilated: bool) -> bool:
    """No early release on a day of ventilator or NIV support."""
    return ventilated


def ventilation_keeps_at_ceiling(ventilated: bool) -> bool:
    """Kept at the ceiling while ventilated or on NIV, without a bound of its own."""
    return ventilated


def vasoactive_support_blocks_release(on_support: bool) -> bool:
    """No early release on or within the observation days after vasoactive support."""
    return on_support


def vasoactive_support_keeps_at_ceiling(
    on_support: bool, los_ceiling: int, max_los: int | None, max_extension_days: int
) -> bool:
    """Kept at the ceiling while on vasoactive support, up to ``max_los + max_extension_days``
    days; never for a protocol without a maximum stay."""
    return on_support and max_los is not None and los_ceiling < max_los + max_extension_days
