"""Response to acute kidney injury (AKI) during the stay: the KDIGO 2012 definition is applied to the
serum creatinine results, nephrotoxic or renally cleared drugs (NSAIDs, ACE inhibitors, angiotensin
receptor blockers, thiazide and potassium-sparing diuretics, metformin) are held while it is met,
and the discharge gate keeps the patient while creatinine is rising, a fever persists or potassium
or total CO2 stays abnormal. It sets the held doses and the length of stay of generated AKI stays.

From the stay's serum creatinine results the KDIGO 2012 AKI definition is
applied (``aki_course``). While the latest creatinine meets it, scheduled doses
of nephrotoxic or renally cleared drugs (NSAIDs, ACE inhibitors / ARBs,
thiazide and potassium-sparing diuretics, metformin) are held
(``AkiCourse.holds``), and the discharge gate keeps the patient in hospital
while the creatinine is still rising (Issue #4574), a fever persists or the potassium / total
CO2 of kidney failure persists (``discharge_findings_unresolved``); a stay that
reaches the extension cap with any of them unresolved is discharged to a skilled
nursing facility (its outcome is then unchanged or worsened, never improved,
Issue #3830) and the discharge instructions carry the recheck. Values live in
``reference_data/aki_response.yaml``. Everything here is RNG-free.

See Issue #3281.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.codes.drugs import all_drug_ids, drug_classes, drug_key
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules._shared import get_attr_or_key
from clinosim.types.encounter import OrderResult, VitalSignRecord
from clinosim.types.patient import RESUME_WHEN_NEVER, ResumeWhen


class LactateHoldRules(BaseModel):
    """The ``lactate_hold`` block of ``aki_response.yaml`` (Issue #3539)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    lab: str = Field(min_length=1)
    hold_at_or_above_mmol_l: float = Field(gt=0)
    hold_drugs: tuple[str, ...] = Field(min_length=1)
    reason: str = Field(min_length=1)
    # Issue #4434: the restart rule of a drug held at discharge for the lactate
    # (a held medication of reason ``LACTATE_HOLD_REASON``), in the vocabulary
    # of a protocol hold's ``resume``.
    resume_when: ResumeWhen

    @field_validator("hold_drugs")
    @classmethod
    def _catalog_drugs(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        unknown = sorted(d for d in v if d not in set(all_drug_ids()))
        if unknown:
            raise ValueError(f"hold_drugs {unknown} are not catalog drug ids")
        return v

    @field_validator("reason")
    @classmethod
    def _localized_reason(cls, v: str) -> str:
        from clinosim.locale.loader import load_medication_hold_reasons

        if v not in load_medication_hold_reasons():
            raise ValueError(f"reason {v!r} is not in medication_hold_reasons.yaml")
        return v


class AkiHoldResume(BaseModel):
    """The ``resume`` block of ``aki_response.yaml`` (Issue #4350): the restart
    rule of a home medication the AKI course held at discharge, in the
    vocabulary of a protocol hold's ``resume`` (``types.patient.ResumeWhen``):
    ``when`` for every held drug except those of ``stopped_classes`` (catalog
    classes), which stay stopped."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    when: ResumeWhen
    stopped_classes: tuple[str, ...] = ()

    @field_validator("stopped_classes")
    @classmethod
    def _catalog_classes(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        known = {c for d in all_drug_ids() for c in drug_classes(d)}
        unknown = sorted(set(v) - known)
        if unknown:
            raise ValueError(f"drug classes {unknown} are not classes of any catalog drug")
        return v


class AkiResponseRules(BaseModel):
    """Schema of ``reference_data/aki_response.yaml`` (Issue #3281)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    creatinine_lab: str = Field(min_length=1)
    complication: str = Field(min_length=1)
    abs_rise_mg_dl: float = Field(gt=0)
    abs_rise_window_hours: int = Field(gt=0)
    ratio: float = Field(gt=1)
    recovery_fall_share: float = Field(gt=0, lt=1)
    hold_classes: tuple[str, ...] = ()
    hold_drugs: tuple[str, ...] = ()
    reason: str = Field(min_length=1)
    fever_celsius: float = Field(gt=0)
    fever_window_hours: int = Field(gt=0)
    max_extension_days: int = Field(ge=0)
    fever_max_extension_days: int = Field(ge=0)
    potassium_lab: str = Field(min_length=1)
    total_co2_lab: str = Field(min_length=1)
    unresolved_total_co2_mmol_l: float = Field(gt=0)
    lactate_hold: LactateHoldRules
    resume: AkiHoldResume

    @field_validator("hold_classes")
    @classmethod
    def _catalog_classes(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        known = {c for d in all_drug_ids() for c in drug_classes(d)}
        unknown = sorted(set(v) - known)
        if unknown:
            raise ValueError(f"drug classes {unknown} are not classes of any catalog drug")
        return v

    @field_validator("hold_drugs")
    @classmethod
    def _catalog_drugs(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        unknown = sorted(d for d in v if d not in set(all_drug_ids()))
        if unknown:
            raise ValueError(f"hold_drugs {unknown} are not catalog drug ids")
        return v

    @field_validator("reason")
    @classmethod
    def _localized_reason(cls, v: str) -> str:
        from clinosim.locale.loader import load_medication_hold_reasons

        if v not in load_medication_hold_reasons():
            raise ValueError(f"reason {v!r} is not in medication_hold_reasons.yaml")
        return v


@cache
def load_aki_response_rules() -> AkiResponseRules:
    """The validated AKI hold and discharge-gate rules."""
    return AkiResponseRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "aki_response.yaml")
    )


def holds_for_aki(drug: str) -> bool:
    """True when the drug (catalog id, name or order string) is held during AKI."""
    rules = load_aki_response_rules()
    if set(drug_classes(drug)) & set(rules.hold_classes):
        return True
    return drug_key(drug) in rules.hold_drugs


def aki_hold_resume_when(drug: str) -> ResumeWhen:
    """The restart rule (``types.patient.ResumeWhen``) of a home medication the
    AKI course held at discharge (Issue #4350): ``never`` for a drug of the
    ``resume`` block's ``stopped_classes`` (the NSAIDs), else its ``when``."""
    resume = load_aki_response_rules().resume
    if set(drug_classes(drug)) & set(resume.stopped_classes):
        return RESUME_WHEN_NEVER
    return resume.when


def lactate_hold_resume_when() -> ResumeWhen:
    """The restart rule (``types.patient.ResumeWhen``) of a home medication the
    discharge held for a high lactate (Issue #4434): ``resume_when`` of the
    ``lactate_hold`` block."""
    return load_aki_response_rules().lactate_hold.resume_when


def stay_baseline_creatinine(results: Iterable[OrderResult]) -> float | None:
    """The lowest creatinine (``creatinine_lab``) of a stay's results, the
    baseline the AKI definition reads (``aki_course``: the lowest result of the
    stay; a pre-admission value is not read during the stay); ``None``
    without one (Issue #4350). A held medication's restart
    reads it only for a patient without a physiological profile (Issue
    #4433)."""
    lab = load_aki_response_rules().creatinine_lab
    values = [float(r.value) for r in results if r.lab_name == lab and isinstance(r.value, (int, float))]
    return min(values) if values else None


def is_renal_recovered(creatinine: float, baseline: float) -> bool:
    """True when a creatinine drawn after the stay no longer meets the AKI
    definition against the hold's ``baseline`` (Issue #4350; the patient's
    usual creatinine, Issue #4433): it is below
    ``ratio`` times the baseline (KDIGO 2012 recommendation 2.1.1, "Increase in
    SCr to >=1.5 times baseline"). The definition's other creatinine criterion,
    a rise of ``abs_rise_mg_dl`` within ``abs_rise_window_hours``, has no
    earlier result within its window at a visit after the discharge. That this
    restarts a held drug is a clinosim modelling choice (``aki_response.yaml``)."""
    return creatinine < load_aki_response_rules().ratio * baseline - 1e-9


@dataclass(frozen=True)
class AkiCourse:
    """The stay's creatinine results ``(resulted at, mg/dL, AKI active)`` in
    time order. The injury is sticky (Issue #3538): it is active from the first
    result that meets the definition until a result falls by
    ``recovery_fall_share`` from the peak since the injury began, and it is
    active again when a later result is back within that fraction of the peak."""

    points: tuple[tuple[datetime, float, bool], ...] = ()

    def is_active_at(self, at: datetime) -> bool:
        """True when the injury is active at the latest creatinine resulted at
        or before ``at``."""
        active = False
        for when, _value, meets in self.points:
            if when > at:
                break
            active = meets
        return active

    @property
    def is_active(self) -> bool:
        """True when the injury is active at the latest creatinine."""
        return bool(self.points) and self.points[-1][2]

    @property
    def is_worsening(self) -> bool:
        """True while AKI is active and the latest creatinine is a new peak of
        the injury: higher than the one before it and than every result since
        the injury began (Issue #4574). Once it has begun to fall the injury may
        still be active (its drugs stay held) but no longer keeps the patient in
        hospital; a rebound that stays below the peak (between hemodialysis
        sessions, or a small rise of a recovering value) is not worsening.
        Before, a creatinine within ``recovery_fall_share`` of its peak kept
        the patient, an amount no source fixes."""
        if not self.is_active or len(self.points) < 2:
            return False
        first = next(i for i, p in enumerate(self.points) if p[2])
        latest = self.points[-1][1]
        return latest > self.points[-2][1] + 1e-9 and all(latest >= p[1] - 1e-9 for p in self.points[first:])


def aki_course(results: Iterable[OrderResult]) -> AkiCourse:
    """Apply the KDIGO 2012 definition (Recommendation 2.1.1) to every
    creatinine result: a rise of ``abs_rise_mg_dl`` over the lowest result of
    the preceding ``abs_rise_window_hours``, or ``ratio`` times the lowest
    result of the stay so far. A plateau does not end the injury: after the
    first result that meets the definition, a result stays active while it is
    above ``(1 - recovery_fall_share)`` of the peak since then (Issue
    #3538)."""
    rules = load_aki_response_rules()
    series = sorted(
        (r.result_datetime, float(r.value))
        for r in results
        if r.lab_name == rules.creatinine_lab and isinstance(r.value, (int, float))
    )
    abs_window = timedelta(hours=rules.abs_rise_window_hours)
    points: list[tuple[datetime, float, bool]] = []
    peak: float | None = None  # highest result since the first one that met the definition
    for i, (when, value) in enumerate(series):
        earlier = series[:i]
        low_abs = min((v for t, v in earlier if when - t <= abs_window), default=None)
        low_ratio = min((v for _t, v in earlier), default=None)
        meets = (low_abs is not None and value - low_abs >= rules.abs_rise_mg_dl - 1e-9) or (
            low_ratio is not None and value >= rules.ratio * low_ratio - 1e-9
        )
        if meets:
            peak = value if peak is None else max(peak, value)
        elif peak is not None:
            peak = max(peak, value)
        active = meets or (peak is not None and value > (1 - rules.recovery_fall_share) * peak)
        points.append((when, value, active))
    count("aki.course.evaluated")
    count("aki.course.active", when=any(p[2] for p in points))
    return AkiCourse(tuple(points))


def date_aki_complications(
    complications: Iterable[dict[str, Any] | str], results: Iterable[OrderResult], admission_datetime: datetime
) -> list[dict[str, Any] | str]:
    """The stay's complication entries with each AKI dated by the lab (Issue
    #3642). The diagnosis is made from the creatinine, so the onset is the
    first result that meets the KDIGO definition (``aki_course``), never
    earlier than the onset the daily loop recorded; an AKI that no creatinine
    of the stay shows is not recorded (the state impact stays, and no lab is
    invented). Other complications are returned unchanged. RNG-free."""
    count("aki.complication.date_pass")
    name = load_aki_response_rules().complication
    first = next((when for when, _value, meets in aki_course(results).points if meets), None)
    out: list[dict[str, Any] | str] = []
    for comp in complications:
        if not isinstance(comp, dict) or comp.get("name") != name:
            out.append(comp)
            continue
        if first is None:
            continue
        recorded = datetime.fromisoformat(comp["onset_datetime"]) if comp.get("onset_datetime") else None
        if recorded is not None and first <= recorded:
            out.append(comp)
            continue
        count("aki.complication.onset_moved")
        out.append(
            {**comp, "onset_datetime": first.isoformat(), "onset_day": (first.date() - admission_datetime.date()).days}
        )
    return out


@dataclass(frozen=True)
class LactateCourse:
    """The stay's lactate results ``(resulted at, mmol/L)`` in time order
    (Issue #3539). The hold begins at the first result at or above
    ``hold_at_or_above_mmol_l`` and lasts until a later result is below it."""

    points: tuple[tuple[datetime, float], ...] = ()

    def is_active_at(self, at: datetime) -> bool:
        """True when the latest lactate resulted at or before ``at`` is at or
        above the hold threshold."""
        threshold = load_aki_response_rules().lactate_hold.hold_at_or_above_mmol_l
        active = False
        for when, value in self.points:
            if when > at:
                break
            active = value >= threshold - 1e-9
        return active


def lactate_course(results: Iterable[OrderResult]) -> LactateCourse:
    """The stay's lactate results as a ``LactateCourse``."""
    lab = load_aki_response_rules().lactate_hold.lab
    return LactateCourse(
        tuple(
            sorted(
                (r.result_datetime, float(r.value))
                for r in results
                if r.lab_name == lab and isinstance(r.value, (int, float))
            )
        )
    )


def holds_for_lactate(drug: str) -> bool:
    """True when the drug (catalog id, name or order string) is held while the
    lactate is high."""
    return drug_key(drug) in load_aki_response_rules().lactate_hold.hold_drugs


def fever_persists(vitals: Iterable[VitalSignRecord]) -> bool:
    """True when a temperature of at least ``fever_celsius`` was recorded in
    the ``fever_window_hours`` up to the latest recorded vital signs."""
    rules = load_aki_response_rules()
    temps = [(v.recorded_datetime, v.temperature_celsius) for v in vitals if v.temperature_celsius is not None]
    if not temps:
        return False
    since = max(t for t, _ in temps) - timedelta(hours=rules.fever_window_hours)
    return any(t > since and c >= rules.fever_celsius for t, c in temps)


def has_unresolved_metabolic_findings(results: Iterable[OrderResult]) -> bool:
    """True when the latest potassium is at or above the hyperkalemia treatment
    threshold or the latest total CO2 is at or below
    ``unresolved_total_co2_mmol_l`` (Issue #3830)."""
    from clinosim.modules.drug_safety.hyperkalemia import load_hyperkalemia_rules

    rules = load_aki_response_rules()
    latest: dict[str, tuple[datetime, float]] = {}
    for r in results:
        if r.lab_name in (rules.potassium_lab, rules.total_co2_lab) and isinstance(r.value, (int, float)):
            if r.lab_name not in latest or r.result_datetime >= latest[r.lab_name][0]:
                latest[r.lab_name] = (r.result_datetime, float(r.value))
    potassium = latest.get(rules.potassium_lab)
    co2 = latest.get(rules.total_co2_lab)
    return bool(
        (potassium is not None and potassium[1] >= load_hyperkalemia_rules().treat_threshold_mmol_l)
        or (co2 is not None and co2[1] <= rules.unresolved_total_co2_mmol_l)
    )


def has_unresolved_discharge_findings(
    course: AkiCourse,
    vitals: Iterable[VitalSignRecord],
    results: Iterable[OrderResult] = (),
    dialysis_recent: bool = False,
) -> bool:
    """True while the patient is not fit to go home for the kidneys or a
    fever: AKI that is still worsening (``AkiCourse.is_worsening``), a fever in the last day, the
    potassium / total CO2 of kidney failure, or a hemodialysis session in the
    last days, whose labs say nothing about the kidneys (Issue #3830)."""
    return (
        course.is_worsening or fever_persists(vitals) or has_unresolved_metabolic_findings(results) or dialysis_recent
    )


def discharge_extension_days(
    course: AkiCourse,
    vitals: Iterable[VitalSignRecord],
    results: Iterable[OrderResult] = (),
    dialysis_recent: bool = False,
) -> int:
    """How many days past the sampled stay the patient may be kept for the
    findings still unresolved (Issue #3637): ``fever_max_extension_days`` while
    a fever persists, ``max_extension_days`` for AKI that is still worsening
    or metabolic findings that persist, 0 when nothing is unresolved."""
    rules = load_aki_response_rules()
    vitals = list(vitals)
    if fever_persists(vitals):
        count("aki.discharge_extension.fever")
        return rules.fever_max_extension_days
    if course.is_worsening or has_unresolved_metabolic_findings(results) or dialysis_recent:
        count("aki.discharge_extension.findings")
        return rules.max_extension_days
    return 0


def findings_unresolved_blocks_release(unresolved: bool) -> bool:
    """No early release while ``discharge_findings_unresolved`` holds (Issue #3281)."""
    return unresolved


def findings_unresolved_keeps_at_ceiling(
    unresolved: bool,
    los_ceiling: int,
    target_los: int,
    course: AkiCourse,
    vitals: Iterable[VitalSignRecord],
    results: Iterable[OrderResult] = (),
    dialysis_recent: bool = False,
) -> bool:
    """Kept at the ceiling while the findings are unresolved, up to
    ``target_los + discharge_extension_days(...)`` days (the fever cap or the
    kidney cap). The cap is read only when the findings are unresolved; reading
    it counts an ``aki.discharge_extension.*`` fired counter."""
    return unresolved and los_ceiling < target_los + discharge_extension_days(
        course, vitals, results, dialysis_recent=dialysis_recent
    )


def _when(value: object) -> datetime | None:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value if isinstance(value, datetime) else None


def _results_from_records(records: Iterable[object]) -> list[OrderResult]:
    results: list[OrderResult] = []
    for rec in records:
        when, value = _when(get_attr_or_key(rec, "result_datetime")), get_attr_or_key(rec, "value")
        if when is not None and isinstance(value, (int, float)):
            results.append(
                OrderResult(result_datetime=when, lab_name=str(get_attr_or_key(rec, "lab_name") or ""), value=value)
            )
    return results


def _course_from_records(records: Iterable[object]) -> AkiCourse:
    return aki_course(_results_from_records(records))


def is_aki_active_from_records(records: Iterable[object]) -> bool:
    """Whether the final creatinine of ``records`` (``OrderResult`` objects or
    their JSON dicts) meets the AKI definition — the discharge instructions'
    gate (``applies_when: {aki_at_discharge: true}``)."""
    count("aki.records.active_checked")
    return _course_from_records(records).is_active


def _vitals_from_records(records: Iterable[object]) -> list[VitalSignRecord]:
    vitals: list[VitalSignRecord] = []
    for rec in records:
        when, temp = _when(get_attr_or_key(rec, "recorded_datetime")), get_attr_or_key(rec, "temperature_celsius")
        if when is not None and isinstance(temp, (int, float)):
            vitals.append(VitalSignRecord(recorded_datetime=when, temperature_celsius=float(temp)))
    return vitals


def fever_persists_from_records(vital_records: Iterable[object]) -> bool:
    """``fever_persists`` over recorded vital signs (objects or JSON dicts)."""
    count("aki.records.fever_checked")
    return fever_persists(_vitals_from_records(vital_records))


def has_unresolved_discharge_findings_from_records(
    lab_records: Iterable[object], vital_records: Iterable[object]
) -> bool:
    """``discharge_findings_unresolved`` over a stay's recorded creatinine
    results and vital signs (objects or their JSON dicts): True when the stay
    ended with AKI not recovering or a fever in the last day, i.e. it was
    discharged at the deferral cap rather than because the gate was met."""
    count("aki.records.discharge_findings_checked")
    results = _results_from_records(lab_records)
    return has_unresolved_discharge_findings(aki_course(results), _vitals_from_records(vital_records), results)


def has_unresolved_metabolic_findings_from_records(lab_records: Iterable[object]) -> bool:
    """``metabolic_findings_unresolved`` over recorded lab results (objects or
    their JSON dicts)."""
    count("aki.records.metabolic_checked")
    return has_unresolved_metabolic_findings(_results_from_records(lab_records))
