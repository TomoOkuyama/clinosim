"""Maintenance-dialysis marker of a CKD stage G5 person (Issue #4644).

A sourced share of the persons whose CKD (N18) problem is at stage G5 is on
maintenance dialysis (``locale/<country>/maintenance_dialysis_share.yaml``).
Which G5 persons are marked is a per-person value derived from the person id
and a named salt (SHA-256), so no random stream moves and a person unrelated to
CKD G5 is unchanged. The marker is sticky: dialysis dependence does not lapse
when a later stage restatement moves the label. It is carried on
``PersonRecord.maintenance_dialysis`` and ``PatientProfile.maintenance_dialysis``
and read by the dialysis visits and the hemodialysis dose rows.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from clinosim.determinism import sha_bernoulli
from clinosim.locale.loaders.clinical import load_maintenance_dialysis_share
from clinosim.types.patient import ChronicCondition

_SALT = "patient.maintenance_dialysis.v1"
_CKD_BASE = "N18"
_G5_STAGE = "CKD G5"
# ICD-10 Z99.2: dependence on renal dialysis, listed beside the CKD problem.
DIALYSIS_STATUS_CODE = "Z99.2"


def has_ckd_g5(conditions: Iterable[Any]) -> bool:
    """Whether a chronic problem is an N18 problem at stage G5."""
    for cond in conditions:
        code = str(getattr(cond, "code", "") or "")
        if code.split(".")[0] == _CKD_BASE and str(getattr(cond, "stage", "") or "") == _G5_STAGE:
            return True
    return False


def drawn_for_dialysis(person_id: str, country: str) -> bool:
    """The person's own draw against the country's share (no RNG stream)."""
    return sha_bernoulli(f"{_SALT}|{person_id}", load_maintenance_dialysis_share(country))


def mark_maintenance_dialysis(person: Any, conditions: Iterable[Any], country: str) -> bool:
    """Mark ``person`` as on maintenance dialysis when the person is at CKD
    stage G5 and the person's draw selects it; return whether the person is
    marked (also true for an earlier mark)."""
    if not getattr(person, "maintenance_dialysis", False) and has_ckd_g5(conditions):
        person.maintenance_dialysis = drawn_for_dialysis(person.person_id, country)
    return bool(getattr(person, "maintenance_dialysis", False))


def dialysis_status_conditions(conditions: Iterable[Any], on_dialysis: bool) -> list[ChronicCondition]:
    """The ``Z99.2`` problem a patient on maintenance dialysis carries beside
    the CKD problem, dated like it (empty when not on dialysis)."""
    if not on_dialysis:
        return []
    ckd = next((c for c in conditions if str(getattr(c, "code", "") or "").split(".")[0] == _CKD_BASE), None)
    onset = getattr(ckd, "onset_date", None)
    return [ChronicCondition(code=DIALYSIS_STATUS_CODE, system="icd-10-cm", onset_date=onset, severity="")]
