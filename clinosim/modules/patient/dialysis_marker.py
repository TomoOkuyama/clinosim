"""Marks which persons with chronic kidney disease stage G5 are on maintenance dialysis, using a
sourced share per country. The mark is derived from the person id and a named salt (SHA-256), so no
random stream moves, and it stays once set. It sets dialysis visits and dialysis-related doses of
generated patients.

Maintenance-dialysis marker of a CKD stage G5 person (Issue #4644).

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
from datetime import date
from types import SimpleNamespace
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


def mark_from_stage_history(person: Any, year: int, country: str) -> bool:
    """Mark ``person`` as on maintenance dialysis from the CKD stage the
    longitudinal history gives for ``year`` (the stage the activator reads for
    an encounter of that year), so the calendar of ``year`` schedules the
    dialysis visits before any encounter of the year activates the patient
    (Issue #4645). Same rule and same draw as :func:`mark_maintenance_dialysis`;
    a person with no staged N18 problem is not marked. Draws no randomness."""
    if getattr(person, "maintenance_dialysis", False):
        return True
    if not any(str(c).split(".")[0] == _CKD_BASE for c in getattr(person, "chronic_conditions", []) or []):
        return False
    from clinosim.modules.patient.activator import _stage_at_year

    stage = _stage_at_year(person, _CKD_BASE, year)
    return mark_maintenance_dialysis(person, [SimpleNamespace(code=_CKD_BASE, stage=stage)], country)


def dialysis_onset(person: Any, ckd_onset: date | None) -> date | None:
    """When the dialysis dependence began (Issue #4648): the first day of the
    year of the first longitudinal snapshot at stage G5 when an earlier snapshot
    held a lower CKD stage (the stage ladder moves at the year boundary), never
    before the CKD problem's own onset; otherwise the CKD onset, since the person
    was already at G5 when the history begins. Draws no randomness."""
    history = list(getattr(person, "longitudinal_history", None) or [])
    for i, snap in enumerate(history):
        if (snap.chronic_stages or {}).get(_CKD_BASE) != _G5_STAGE:
            continue
        earlier = [(s.chronic_stages or {}).get(_CKD_BASE) for s in history[:i]]
        if any(stage and stage != _G5_STAGE for stage in earlier):
            progressed = date(snap.year, 1, 1)
            return max(progressed, ckd_onset) if ckd_onset else progressed
        break
    return ckd_onset


def dialysis_status_conditions(
    conditions: Iterable[Any], on_dialysis: bool, person: Any = None
) -> list[ChronicCondition]:
    """The ``Z99.2`` problem a patient on maintenance dialysis carries beside
    the CKD problem (empty when not on dialysis), dated from when the dialysis
    dependence began (:func:`dialysis_onset`; the CKD onset when ``person`` is
    not given)."""
    if not on_dialysis:
        return []
    ckd = next((c for c in conditions if str(getattr(c, "code", "") or "").split(".")[0] == _CKD_BASE), None)
    onset = getattr(ckd, "onset_date", None)
    if person is not None:
        onset = dialysis_onset(person, onset)
    return [ChronicCondition(code=DIALYSIS_STATUS_CODE, system="icd-10-cm", onset_date=onset, severity="")]
