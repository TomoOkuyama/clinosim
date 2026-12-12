"""Typed model of the hospital configuration files (clinosim/config/hospital_*.yaml): every level
rejects unknown keys, nested maps are typed and the cross-field rules are checked at load. It
changes no generated data but rejects malformed hospital configurations.

Typed model of ``clinosim/config/hospital_*.yaml`` (Issue #4496).

A hospital configuration is validated at load: every level rejects unknown
keys (``extra="forbid"``), nested maps are typed, and the cross-field rules
of the old hand-written check (Issue #2128) are model validators. The loaders
(``hospital_state.load_hospital_operations``, ``simulator._setup._load_hospital_ops``)
validate through ``load_validated_yaml`` and keep returning the dict as loaded,
so the readers of the configuration are unchanged.

Only ``available_departments``, ``department_rollup``, ``wards``,
``ward_capacity`` and ``resource_capacity`` are required (the readers carry
fallbacks for the other keys); the three shipped files set all of them.
"""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

__all__ = ["HospitalConfig", "is_outpatient_area"]

_REQUIRED_KEYS = ("available_departments", "department_rollup", "wards", "ward_capacity", "resource_capacity")


def is_outpatient_area(ward: str) -> bool:
    """The ER, the OPD and the ``OPD-*`` service lines have no inpatient beds."""
    return ward in ("ER", "OPD") or ward.startswith("OPD-")


class ImagingConfig(BaseModel):
    """Imaging settings of a hospital: the base URL of the image viewer (WADO) endpoint written on
    imaging studies.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    wado_base_url: str


class ResourceCapacity(BaseModel):
    """Units of each resource; ``perinatal_beds`` are counted apart from ``inpatient_beds`` (Issue #2641)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    lab_analyzers: int | None = None
    ct_scanners: int | None = None
    mri_scanners: int | None = None
    xray_rooms: int | None = None
    ultrasound_rooms: int | None = None
    operating_rooms: int | None = None
    ed_beds: int | None = None
    inpatient_beds: int | None = None
    perinatal_beds: int | None = None


class ShiftStaffing(BaseModel):
    """Fraction of full capacity (0.0-1.0) of each staff group during one shift."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hours: tuple[int, int] | None = None
    lab_staff: float | None = None
    radiology_staff: float | None = None
    nursing_staff: float | None = None
    pharmacy_staff: float | None = None
    or_staff: float | None = None


class Staffing(BaseModel):
    """Staffing of a hospital by shift (day, evening, night) and the weekend modifier, which scales
    weekend staffing.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    day: ShiftStaffing | None = None
    evening: ShiftStaffing | None = None
    night: ShiftStaffing | None = None
    weekend_modifier: float | None = None


class DailyPattern(BaseModel):
    """A utilization pattern active in an hour window and/or on a weekday (``HospitalState.update_for_time``)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hours: tuple[int, int] | None = None
    weekday: int | None = None
    lab_queue_delta: float | None = None
    ct_queue_delta: float | None = None
    mri_queue_delta: float | None = None
    xray_queue_delta: float | None = None
    ultrasound_queue_delta: float | None = None
    or_queue_delta: float | None = None
    bed_occupancy_delta: float | None = None
    ed_crowding_delta: float | None = None


class StatRoutineMinutes(BaseModel):
    """Turnaround time in minutes for urgent (STAT) and routine requests."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    stat: float | None = None
    routine: float | None = None


class DelayLimit(BaseModel):
    """Turnaround ceiling of one resource (Issue #3287)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_load_factor: float | None = None
    max_delay_min: StatRoutineMinutes | None = None


class PerinatalWards(BaseModel):
    """The wards the perinatal pathway admits to (Issue #2641)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    maternity: str | None = None
    nursery: str | None = None


class HospitalConfig(BaseModel):
    """A hospital configuration file: scale, recommended population, imaging endpoint, departments and
    their roll-up, wards, ward and resource capacity and staffing. Unknown keys are rejected.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    hospital_scale: str | None = None
    recommended_population: int | dict[str, int] | None = None
    imaging: ImagingConfig | None = None
    available_departments: list[str]
    departments_without_physicians: list[str] | None = None
    department_rollup: dict[str, str]
    wards: dict[str, list[str]]
    ward_capacity: dict[str, int]
    resource_capacity: ResourceCapacity
    staffing: Staffing | None = None
    daily_patterns: dict[str, DailyPattern] | None = None
    base_processing_time: dict[str, float] | None = None
    delay_limits: dict[str, DelayLimit] | None = None
    reporting_time: StatRoutineMinutes | None = None
    perinatal_wards: PerinatalWards | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        """Departments, wards, capacities and beds agree (Issue #2128)."""
        empty = [
            k
            for k in _REQUIRED_KEYS
            if not (getattr(self, k) if k != "resource_capacity" else self.resource_capacity.model_fields_set)
        ]
        if empty:
            raise ValueError(f"missing {empty}")
        available = set(self.available_departments)
        unknown_depts = sorted(set(self.wards) - available)
        if unknown_depts:
            raise ValueError(f"wards for unavailable departments {unknown_depts}")
        inpatient_wards = {w for ws in self.wards.values() for w in ws if not is_outpatient_area(w)}
        capacity = self.ward_capacity
        if inpatient_wards != set(capacity):
            raise ValueError(
                f"wards without capacity {sorted(inpatient_wards - set(capacity))}, "
                f"capacity without ward {sorted(set(capacity) - inpatient_wards)}"
            )
        # Issue #2641: maternity beds and nursery bassinets are counted apart
        # from the general-ward beds (``perinatal_beds``).
        beds = (self.resource_capacity.inpatient_beds or 0) + (self.resource_capacity.perinatal_beds or 0)
        if sum(capacity.values()) != beds:
            raise ValueError(f"ward capacities sum to {sum(capacity.values())}, not {beds} beds")
        if self.perinatal_wards is not None:
            for role in sorted(self.perinatal_wards.model_fields_set):
                ward = getattr(self.perinatal_wards, role)
                if ward not in capacity:
                    raise ValueError(f"perinatal {role} ward {ward!r} has no capacity")
        bad_rollup = sorted(k for k, v in self.department_rollup.items() if v not in available)
        if bad_rollup:
            raise ValueError(f"rollup to unavailable departments for {bad_rollup}")
        return self
