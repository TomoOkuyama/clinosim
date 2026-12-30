"""Heart rate of an arrhythmia stay such as atrial fibrillation with rapid ventricular response: the
presenting rate until the first rate-control dose, then a linear fall to the controlled rate. It
sets the recorded heart rate of these stays.

A protocol that declares ``ventricular_rate`` (``VentricularRateSpec``; atrial
fibrillation with rapid ventricular response) records a heart rate that
follows the ventricular response, not the sinus baseline: the presenting rate
of the severity until the first given rate-control dose, then a linear fall
to the controlled rate over the course archetype's hours to control. The
vitals pass it to ``derive_observed_vitals(ventricular_rate=...)``, which
records the higher of it and the physiology-derived rate.

Both rates are hash draws keyed on the encounter (``sha_normal``): no stream
draw is added, and the ED arrival vitals and the stay's vitals see the same
presenting rate.

The stay stays until the rate is controlled: ``ventricular_rate_uncontrolled``
compares the rate at the end of a hospital day with the protocol's
``discharge_below_bpm``, and the discharge criterion of
``clinical_course.discharge_criteria`` (Issue #4142) blocks an early release
while it holds and keeps the patient at the stay ceiling up to the protocol's
maximum stay.

See Issue #3274.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from clinosim.codes.drugs import drug_classes
from clinosim.determinism import sha_normal
from clinosim.fired_counters import count
from clinosim.modules.disease.protocol import RateBand, VentricularRateSpec
from clinosim.types.encounter import MedicationAdministration

_SECONDS_PER_HOUR = 3600.0


def _banded(band: RateBand, salt: str) -> float:
    return min(band.max, max(band.min, sha_normal(salt, band.mean, band.sd)))


def presenting_ventricular_rate(spec: VentricularRateSpec, severity: str, encounter_id: str) -> float:
    """The encounter's ventricular rate before rate control (beats/min). The
    protocol validator guarantees a band for every severity it samples."""
    return _banded(spec.presenting_bpm[severity], f"ventricular-rate-presenting|{encounter_id}")


def first_rate_control_dose(spec: VentricularRateSpec, mars: Iterable[MedicationAdministration]) -> datetime | None:
    """Time of the earliest given dose of a ``rate_control_classes`` drug in
    ``mars``; None when none was given."""
    classes = set(spec.rate_control_classes)
    times = [
        m.actual_datetime or m.scheduled_datetime
        for m in mars
        if m.status == "given" and classes & set(drug_classes(m.drug_id or m.drug_name))
    ]
    count("ventricular_rate.first_dose.searched")
    count("ventricular_rate.first_dose.found", when=bool(times))
    return min(times) if times else None


@dataclass(frozen=True)
class VentricularRateCourse:
    """The ventricular rate of one stay over time."""

    presenting: float
    controlled: float
    first_dose_datetime: datetime | None
    hours_to_control: float

    @classmethod
    def build(
        cls,
        spec: VentricularRateSpec,
        severity: str,
        archetype: str,
        encounter_id: str,
        first_dose: datetime | None,
    ) -> VentricularRateCourse:
        count("ventricular_rate.course.built")
        return cls(
            presenting=presenting_ventricular_rate(spec, severity, encounter_id),
            controlled=_banded(spec.controlled_bpm, f"ventricular-rate-controlled|{encounter_id}"),
            first_dose_datetime=first_dose,
            hours_to_control=spec.hours_to_control_for(archetype),
        )

    def at(self, when: datetime) -> float:
        """The ventricular rate at ``when`` (beats/min)."""
        count("ventricular_rate.course.read")
        if self.first_dose_datetime is None or when <= self.first_dose_datetime:
            return self.presenting
        count("ventricular_rate.course.falling")
        elapsed = (when - self.first_dose_datetime).total_seconds() / _SECONDS_PER_HOUR
        fraction = min(1.0, elapsed / self.hours_to_control)
        return self.presenting + (self.controlled - self.presenting) * fraction


def ventricular_rate_course(
    spec: VentricularRateSpec | None,
    severity: str,
    archetype: str,
    encounter_id: str,
    mars: Iterable[MedicationAdministration],
) -> VentricularRateCourse | None:
    """The stay's ventricular-rate course when the protocol declares one, from
    the first rate-control dose given in ``mars`` so far; None for a protocol
    without a ventricular rate. Draws nothing from a stream."""
    if spec is None:
        return None
    return VentricularRateCourse.build(spec, severity, archetype, encounter_id, first_rate_control_dose(spec, mars))


def is_ventricular_rate_uncontrolled(
    spec: VentricularRateSpec | None, course: VentricularRateCourse | None, end_of_day: datetime
) -> bool:
    """True while the ventricular rate at ``end_of_day`` is at or above the
    protocol's ``discharge_below_bpm``; False for a protocol without a
    ventricular rate."""
    if course is None or spec is None:
        return False
    return course.at(end_of_day) >= spec.discharge_below_bpm


def ventricular_rate_blocks_release(uncontrolled: bool) -> bool:
    """No early release while the ventricular rate is uncontrolled (Issue #3274)."""
    return uncontrolled


def ventricular_rate_keeps_at_ceiling(uncontrolled: bool, los_ceiling: int, max_los: int | None) -> bool:
    """Kept at the ceiling while the rate is uncontrolled, up to the protocol's
    maximum stay; never for a protocol without one."""
    return uncontrolled and max_los is not None and los_ceiling < max_los
