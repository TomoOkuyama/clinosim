"""Restates the stage of chronic conditions from the lab results after the records are built: the
chronic kidney disease G category from the eGFR (kidney filtration rate) held over the chronicity
window, and the diabetes stage from the latest HbA1c. It keeps the stored stage consistent with the
labs shown beside it and draws no random number.

The longitudinal engine draws a chronic condition's stage once a year, apart
from the labs the simulation then produces, so a record's stored stage could
read "CKD G3a" beside an eGFR of 27. ``refresh_stages_from_labs`` is a
post-records pass that restates each record's staged conditions from the
results of the stage's lab known by the end of that record: the CKD G
category the eGFR has held over the chronicity window (an N18 problem;
results drawn while an acute kidney injury is active do not count, Issue
#4549) and the latest HbA1c of a diabetes problem whose stage is an HbA1c.
It draws no random number; thresholds and formats are in
``modules/longitudinal/reference_data/stage_from_labs.yaml``.

See Issue #3273.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.age_bands import age_in_years
from clinosim.datafiles import load_data_yaml
from clinosim.modules._shared import get_attr_or_key
from clinosim.timeutil import parse_iso_datetime
from clinosim.types.encounter import OrderResult

_YAML = Path(__file__).resolve().parent / "reference_data" / "stage_from_labs.yaml"


class _Stage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    min_egfr: float = Field(ge=0)
    stage: str


class _StageEgfr(BaseModel):
    """Where inside the category of the stage a baseline eGFR lies (Issue #5347)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    low: float = Field(ge=0, le=1)
    high: float = Field(ge=0, le=1)
    reserve_at_low: float = Field(ge=0, le=1)
    reserve_at_high: float = Field(ge=0, le=1)
    open_category_width: float = Field(gt=0)

    @model_validator(mode="after")
    def _check(self) -> _StageEgfr:
        if self.low > self.high or self.reserve_at_low >= self.reserve_at_high:
            raise ValueError("stage_egfr: low <= high and reserve_at_low < reserve_at_high")
        return self


class _Ckd(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    icd_base: str
    lab: str
    creatinine_lab: str
    creatinine_unit: str
    format: str
    chronicity_days: int = Field(gt=0)
    stages: list[_Stage] = Field(min_length=1)
    stage_egfr: _StageEgfr

    @model_validator(mode="after")
    def _check(self) -> _Ckd:
        bounds = [s.min_egfr for s in self.stages]
        if bounds != sorted(bounds, reverse=True) or bounds[-1] != 0:
            raise ValueError("ckd stages must descend and end at min_egfr 0")
        return self


class _Hba1c(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    lab: str
    prefix: str
    decimals: int = Field(ge=0)


class StageFromLabs(BaseModel):
    """Shape of stage_from_labs.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    metadata: dict[str, Any] = Field(default_factory=dict)
    ckd: _Ckd
    hba1c: _Hba1c


@cache
def load_stage_from_labs_rules() -> StageFromLabs:
    """The validated ``stage_from_labs.yaml`` (shared, read-only)."""
    return StageFromLabs.model_validate(load_data_yaml(_YAML))


def ckd_g_category(egfr: float) -> str:
    """The KDIGO CKD G category ("G3a") of an eGFR (mL/min/1.73 m2)."""
    stages = load_stage_from_labs_rules().ckd.stages
    for row in stages:
        if egfr >= row.min_egfr:
            return row.stage
    return stages[-1].stage


def ckd_stage_label(egfr: float) -> str:
    """The stored stage label ("CKD G3a") of an eGFR."""
    return load_stage_from_labs_rules().ckd.format.format(stage=ckd_g_category(egfr))


def _age_at(patient: Any, at: datetime) -> int | None:
    """The patient's age in years at ``at`` (from the date of birth, else the
    stored age)."""
    dob = get_attr_or_key(patient, "date_of_birth", None)
    if dob is not None and hasattr(dob, "year"):
        return age_in_years(dob, at)
    age = get_attr_or_key(patient, "age", None)
    return int(age) if isinstance(age, (int, float)) else None


def creatinine_egfr(patient: Any, creatinine: Any, at: datetime, unit: Any = None) -> float | None:
    """The eGFR (mL/min/1.73 m2) of a serum creatinine result at ``at`` with
    the patient's country equation (Issue #3466): the single derivation the
    stage refresh and the narrative share. ``None`` when the value or unit is
    not a creatinine in the unit the rule names, or the patient's age / height
    is outside what the equation covers."""
    from clinosim.modules.physiology.egfr import estimated_gfr

    rules = load_stage_from_labs_rules().ckd
    if isinstance(creatinine, bool) or not isinstance(creatinine, (int, float)):
        return None
    if unit and str(unit).strip().lower() != rules.creatinine_unit.lower():
        return None
    age = _age_at(patient, at)
    if age is None:
        return None
    address = get_attr_or_key(patient, "address", None)
    country = str(get_attr_or_key(address, "country", "") or "US")
    egfr = estimated_gfr(
        float(creatinine),
        age,
        str(get_attr_or_key(patient, "sex", "") or ""),
        get_attr_or_key(patient, "height_cm", None),
        country,
    )
    return None if egfr is None else round(egfr, 1)


def _naive(value: Any) -> datetime | None:
    at = value if isinstance(value, datetime) else parse_iso_datetime(value, lenient=True)
    return at.replace(tzinfo=None) if at is not None else None


def _record_start(record: Any) -> datetime:
    encounters = get_attr_or_key(record, "encounters", []) or []
    at = _naive(get_attr_or_key(encounters[0], "admission_datetime", None)) if encounters else None
    return at or datetime.min


def chronic_ckd_stage(egfr: list[tuple[datetime, float]], end: datetime, stored: str) -> str | None:
    """The CKD stage label the eGFR results ``(time, eGFR)`` known by ``end``
    have held over the chronicity window (Issue #4549), ``None`` when they do
    not restate ``stored``.

    KDIGO 2024 defines CKD by an abnormality "present for a minimum of 3
    months" (">90 days", ``chronicity_days`` in ``stage_from_labs.yaml``). The
    window runs from the latest result more than ``chronicity_days`` before the
    latest result to the latest result; without such an earlier result the
    stored stage stays. A worse stage needs every result of the window to be
    in it or worse (the stage is the category of the window's highest eGFR), a
    better stage needs every result to be in it or better (the category of the
    lowest eGFR); a stored stage between the two stays. An unstaged problem
    takes the category of the window's highest eGFR. The caller passes only
    results drawn outside an active acute kidney injury."""
    rules = load_stage_from_labs_rules().ckd
    rows = sorted(r for r in egfr if r[0] <= end)
    if not rows:
        return None
    last = rows[-1][0]
    anchor = max((t for t, _v in rows if t < last - timedelta(days=rules.chronicity_days)), default=None)
    if anchor is None:
        return None
    values = [v for t, v in rows if t >= anchor]
    labels = [rules.format.format(stage=row.stage) for row in rules.stages]
    mildest, severest = ckd_stage_label(max(values)), ckd_stage_label(min(values))
    current = labels.index(stored) if stored in labels else None
    if current is None or current < labels.index(mildest):
        return mildest
    if current > labels.index(severest):
        return severest
    return None


def restated_stage(condition: Any, latest: dict[str, float], *, ckd_stage: str | None = None) -> str | None:
    """The stage the labs state for ``condition``, ``None`` when no lab states
    it (the stored stage stays): ``ckd_stage`` (from :func:`chronic_ckd_stage`)
    for an N18 problem, the latest HbA1c (``latest``: ``{lab name: value}``)
    for a problem whose stored stage is an HbA1c."""
    rules = load_stage_from_labs_rules()
    code = str(get_attr_or_key(condition, "code", "") or "")
    stored = str(get_attr_or_key(condition, "stage", "") or "")
    if code.upper().startswith(rules.ckd.icd_base):
        return ckd_stage
    if stored.startswith(rules.hba1c.prefix) and rules.hba1c.lab in latest:
        return f"{rules.hba1c.prefix} {latest[rules.hba1c.lab]:.{rules.hba1c.decimals}f}%"
    return None


def _aki_course(record: Any, creatinine_lab: str) -> Any:
    """The AKI course (``renal.aki_response.aki_course``, KDIGO 2012) of one
    record's creatinine results (Issue #4549); a result drawn at a time the
    course calls active was drawn during an acute kidney injury."""
    from clinosim.modules.observation.engine import canonical_lab_name
    from clinosim.modules.renal.aki_response import aki_course, load_aki_response_rules

    lab_name = load_aki_response_rules().creatinine_lab
    results = []
    for lab in get_attr_or_key(record, "lab_results", []) or []:
        value = get_attr_or_key(lab, "value", None)
        at = _naive(get_attr_or_key(lab, "result_datetime", None))
        name = canonical_lab_name(str(get_attr_or_key(lab, "lab_name", "") or ""))
        if name == creatinine_lab and at is not None and isinstance(value, (int, float)):
            results.append(OrderResult(result_datetime=at, lab_name=lab_name, value=float(value)))
    return aki_course(results)


def _held_ckd_stage(
    condition: Any, egfr: list[tuple[datetime, float]], end: datetime, held: dict[str, tuple[str, str]]
) -> str:
    """The CKD stage of a record ending at ``end`` (Issue #4764). It starts from
    the stage the previous record of the patient stated, unless the record
    arrived with another stage (the yearly ladder moved it), and changes only
    when the eGFR window of :func:`chronic_ckd_stage` restates it, so a mixed
    window does not take a restated stage back to the earlier one. ``held``
    (per code) is updated."""
    code = str(get_attr_or_key(condition, "code", "") or "")
    arrived = str(get_attr_or_key(condition, "stage", "") or "")
    previous = held.get(code)
    current = previous[1] if previous is not None and previous[0] == arrived else arrived
    stage = chronic_ckd_stage(egfr, end, current) or current
    held[code] = (arrived, stage)
    return stage


def _with_stage(condition: Any, stage: str) -> Any:
    """A copy of ``condition`` stating ``stage``, with the severity score of that
    stage, as the activation derives it (Issue #4764: the score must not keep
    describing the earlier stage)."""
    from clinosim.modules.patient.activator import stage_severity_score

    base = str(get_attr_or_key(condition, "code", "") or "").split(".")[0]
    score = stage_severity_score(base, stage)
    if score is None:
        return dataclasses.replace(condition, stage=stage)
    return dataclasses.replace(condition, stage=stage, severity_score=score)


def refresh_stages_from_labs(ctx: Any) -> None:
    """Post-records enricher: restate each record's staged conditions from the
    lab results of the patient known by the end of the record (the CKD stage
    over the chronicity window, :func:`chronic_ckd_stage`; the latest HbA1c).
    A record whose patient has no such lab keeps its stage; a record's
    patient object is replaced by a copy, never mutated in place (profiles may
    be shared)."""
    from clinosim.modules.observation.engine import canonical_lab_name

    rules = load_stage_from_labs_rules()
    by_patient: dict[str, list[Any]] = {}
    for record in ctx.records:
        patient = get_attr_or_key(record, "patient", None)
        if patient is not None:
            by_patient.setdefault(str(get_attr_or_key(patient, "patient_id", "") or ""), []).append(record)
    for records in by_patient.values():
        records.sort(key=_record_start)
        hba1c: list[tuple[datetime, float]] = []
        measured: list[tuple[datetime, float, bool]] = []
        derived: list[tuple[datetime, float, bool]] = []
        for record in records:
            course = None
            for lab in get_attr_or_key(record, "lab_results", []) or []:
                name = str(get_attr_or_key(lab, "lab_name", "") or "")
                value = get_attr_or_key(lab, "value", None)
                at = _naive(get_attr_or_key(lab, "result_datetime", None))
                if at is None:
                    continue
                if name == rules.hba1c.lab and isinstance(value, (int, float)):
                    hba1c.append((at, float(value)))
                    continue
                if name == rules.ckd.lab and isinstance(value, (int, float)):
                    egfr: float | None = float(value)
                    target = measured
                elif canonical_lab_name(name) == rules.ckd.creatinine_lab:
                    egfr = creatinine_egfr(
                        get_attr_or_key(record, "patient", None), value, at, get_attr_or_key(lab, "unit", None)
                    )
                    target = derived
                else:
                    continue
                if egfr is None:
                    continue
                if course is None:
                    course = _aki_course(record, rules.ckd.creatinine_lab)
                # Issue #4549: a result drawn while the record's AKI course
                # is active is not a chronic kidney function.
                target.append((at, egfr, course.is_active_at(at)))
        # A creatinine-derived eGFR joins the eGFR series; a measured eGFR at
        # the same time wins (Issue #3466).
        measured_at = {r[0] for r in measured}
        chronic = [(t, v) for t, v, acute in (*measured, *(r for r in derived if r[0] not in measured_at)) if not acute]
        # Issue #4764: per code, (stage the record arrived with, stage stated for
        # it), so a later record starts from what the earlier one stated.
        held: dict[str, tuple[str, str]] = {}
        for record in records:
            end = _record_end(record)
            latest_hba1c = max((r for r in hba1c if r[0] <= end), default=None, key=lambda r: r[0])
            known = {rules.hba1c.lab: latest_hba1c[1]} if latest_hba1c is not None else {}
            patient = record.patient
            conditions = list(get_attr_or_key(patient, "chronic_conditions", []) or [])
            changed = False
            for i, cond in enumerate(conditions):
                stage: str | None
                if str(get_attr_or_key(cond, "code", "") or "").upper().startswith(rules.ckd.icd_base):
                    stage = _held_ckd_stage(cond, chronic, end, held)
                else:
                    stage = restated_stage(cond, known)
                if stage is not None and stage != get_attr_or_key(cond, "stage", ""):
                    conditions[i] = _with_stage(cond, stage)
                    changed = True
            if changed:
                record.patient = dataclasses.replace(patient, chronic_conditions=conditions)


def _record_end(record: Any) -> datetime:
    encounters = get_attr_or_key(record, "encounters", []) or []
    ends = [
        _naive(get_attr_or_key(e, "discharge_datetime", None)) or _naive(get_attr_or_key(e, "admission_datetime", None))
        for e in encounters
    ]
    lab_times = [
        _naive(get_attr_or_key(lab, "result_datetime", None))
        for lab in get_attr_or_key(record, "lab_results", []) or []
    ]
    candidates = [t for t in (*ends, *lab_times) if t is not None]
    return max(candidates) if candidates else datetime.max
