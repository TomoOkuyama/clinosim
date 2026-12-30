"""Hospital-operations helpers — ward selection, department resolution.

Extracted from ``simulator/helpers.py`` (Issue #544). Consumes
``hospital_ops`` dict loaded from ``config/hospital_operations.yaml``.
Callers historically imported these names from ``simulator/helpers``;
those imports keep working via the helpers.py re-export facade.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from clinosim.modules.facility.hospital_config import HospitalConfig, is_outpatient_area


def resolve_department(
    granular_dept: str,
    hospital_ops: dict | None,
) -> str:
    """Resolve a granular specialty to an available department at this hospital.

    Uses ``hospital_ops.department_rollup`` to map specialties (e.g.,
    pulmonology) to one of ``hospital_ops.available_departments`` (e.g.,
    internal_medicine). Falls back to ``internal_medicine`` if neither matches.
    """
    if not hospital_ops:
        return granular_dept or "internal_medicine"

    available = set(hospital_ops.get("available_departments", []))
    rollup = hospital_ops.get("department_rollup", {}) or {}

    if granular_dept in available:
        return granular_dept

    rolled = rollup.get(granular_dept)
    if rolled and rolled in available:
        return rolled

    if "internal_medicine" in available:
        return "internal_medicine"
    if available:
        return next(iter(available))
    return granular_dept or "internal_medicine"


def sample_ward(department: str, hospital_ops: dict | None, rng: Any) -> str:
    """Pick a ``ward_id`` for the given department from hospital config."""
    if hospital_ops:
        wards_map = hospital_ops.get("wards", {}) or {}
        # Issue #2641: the newborn nursery admits only inborn newborns.
        nursery = (hospital_ops.get("perinatal_wards") or {}).get("nursery")
        options = [w for w in wards_map.get(department, []) if w != nursery]
        if options:
            return str(rng.choice(options)) if len(options) > 1 else options[0]
    return "4E"


def perinatal_ward(hospital_ops: dict | None, role: str) -> str:
    """The ward the perinatal pathway admits to (``maternity`` / ``nursery``), or ""."""
    return str(((hospital_ops or {}).get("perinatal_wards") or {}).get(role) or "")


def inpatient_departments(hospital_ops: dict | None) -> frozenset[str]:
    """Departments with at least one inpatient ward (Issue #2132): an
    outpatient-only service line (``OPD-*``) does not admit."""
    wards = (hospital_ops or {}).get("wards", {}) or {}
    return frozenset(d for d, ws in wards.items() if any(not is_outpatient_area(w) for w in ws))


def validate_hospital_ops(hospital_ops: dict[str, Any], source: str) -> None:
    """Fail loudly on an incomplete or inconsistent hospital config (Issue #2128).

    The rules live in ``HospitalConfig`` (Issue #4496): required keys, no
    unknown key at any level, every ward department available, every
    inpatient ward with a capacity and every capacity with a ward, capacities
    summing to the bed count, perinatal wards with a capacity, rollup targets
    available. The ``pydantic.ValidationError`` (a ``ValueError``) carries the
    note ``in <source>``.
    """
    try:
        HospitalConfig.model_validate(hospital_ops)
    except ValidationError as exc:
        exc.add_note(f"in {source}")
        raise
