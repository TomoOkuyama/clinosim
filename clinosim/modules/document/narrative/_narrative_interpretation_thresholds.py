"""The cut-offs that turn lab and vital-sign numbers into the interpretation words of the notes.

The BMI, HbA1c and nutrition numbers are data in ``reference_data/narrative_interpretation.yaml`` (Issue #5194);
the blood-pressure and LDL bands are per country in ``reference_data/chronic_control_targets.yaml``, the notable
lab and progress-vital rules in ``notable_labs.yaml`` and ``progress_vitals.yaml``. This module loads and checks
those files.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from clinosim.countries import country_slot
from clinosim.datafiles import load_validated_yaml
from clinosim.modules.disease import known_disease_ids
from clinosim.modules.observation.findings import clinical_finding

__all__ = [
    "ChronicControlTargets",
    "chronic_control_targets",
    "BmiBand",
    "NARRATIVE_BMI_NORMAL_MAX_EXCLUSIVE",
    "NARRATIVE_BMI_OBESITY_MILD_MAX_EXCLUSIVE",
    "NARRATIVE_BMI_UNDERWEIGHT_MAX_EXCLUSIVE",
    "NARRATIVE_BP_HIGH_NORMAL_DBP_THRESHOLD",
    "NARRATIVE_BP_HIGH_NORMAL_SBP_THRESHOLD",
    "NARRATIVE_BP_HYPERTENSION_DBP_THRESHOLD",
    "NARRATIVE_BP_HYPERTENSION_SBP_THRESHOLD",
    "NARRATIVE_HBA1C_BORDERLINE_THRESHOLD",
    "NARRATIVE_HBA1C_DIABETES_THRESHOLD",
    "NARRATIVE_LDL_BORDERLINE_THRESHOLD",
    "NARRATIVE_LDL_ELEVATED_THRESHOLD",
    "NARRATIVE_LDL_HIGH_THRESHOLD",
    "NUTRITION_ENERGY_KCAL_PER_KG_MIDPOINT",
    "NUTRITION_PROTEIN_G_PER_KG_MIDPOINT",
    "bmi_band",
    "NotableLabFindingRule",
    "NotableLabRules",
    "notable_lab_rules",
    "ProgressVitalsRules",
    "progress_vitals_rules",
]


# ---------------------------------------------------------------------------
# BMI interpretation — JP 日本肥満学会 / WHO categories
# ---------------------------------------------------------------------------

_INTERPRETATION_YAML = Path(__file__).resolve().parents[1] / "reference_data" / "narrative_interpretation.yaml"


class _Numbers(BaseModel):
    """No unknown key, no type coercion, read-only."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _BmiBands(_Numbers):
    """Lower boundaries of the BMI bands."""

    normal_from: float = Field(gt=0)
    overweight_from: float = Field(gt=0)
    obese_from: float = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> _BmiBands:
        if not self.normal_from < self.overweight_from < self.obese_from:
            raise ValueError("narrative_interpretation.yaml: bmi boundaries must increase")
        return self


class _Hba1cBands(_Numbers):
    """Lower boundaries of the HbA1c bands."""

    borderline_from: float = Field(gt=0)
    diabetes_from: float = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> _Hba1cBands:
        if not self.borderline_from < self.diabetes_from:
            raise ValueError("narrative_interpretation.yaml: hba1c boundaries must increase")
        return self


class _NutritionPlan(_Numbers):
    """Starting estimates of a nutrition care plan, per kg of body weight and day."""

    energy_kcal_per_kg: float = Field(gt=0)
    protein_g_per_kg: float = Field(gt=0)


class _InterpretationFile(_Numbers):
    """Shape of ``narrative_interpretation.yaml``."""

    bmi: _BmiBands
    hba1c: _Hba1cBands
    nutrition_care_plan: _NutritionPlan


@lru_cache(maxsize=1)
def _interpretation() -> _InterpretationFile:
    """The checked content of ``narrative_interpretation.yaml``."""
    return _InterpretationFile.model_validate(load_validated_yaml(_INTERPRETATION_YAML, _InterpretationFile))


NARRATIVE_BMI_UNDERWEIGHT_MAX_EXCLUSIVE: float = _interpretation().bmi.normal_from
"""BMI (kg/m²) below which the interpretation is underweight. Also the "high malnutrition risk" boundary of
`build_ncp_nutrition_risk`."""

NARRATIVE_BMI_NORMAL_MAX_EXCLUSIVE: float = _interpretation().bmi.overweight_from
"""BMI (kg/m²) at or above which the interpretation leaves normal. Also the "overnutrition tendency" trigger of
`build_ncp_nutrition_risk`."""

NARRATIVE_BMI_OBESITY_MILD_MAX_EXCLUSIVE: float = _interpretation().bmi.obese_from
"""BMI (kg/m²) at or above which the interpretation is obese."""


BmiBand = Literal["underweight", "normal", "overweight", "obese"]


def bmi_band(bmi: float) -> BmiBand:
    """WHO / 日本肥満学会 band of ``bmi`` (kg/m²), each boundary inclusive on
    its upper band: 18.5 is normal, 25.0 overweight (肥満 1 度), 30.0 obese
    (Issue #2528). Callers classify the value they display (rounded to one
    decimal) so the printed number and its band agree."""
    if bmi < NARRATIVE_BMI_UNDERWEIGHT_MAX_EXCLUSIVE:
        return "underweight"
    if bmi < NARRATIVE_BMI_NORMAL_MAX_EXCLUSIVE:
        return "normal"
    if bmi < NARRATIVE_BMI_OBESITY_MILD_MAX_EXCLUSIVE:
        return "overweight"
    return "obese"


# ---------------------------------------------------------------------------
# Blood pressure interpretation — JP 高血圧治療ガイドライン 2019
# ---------------------------------------------------------------------------


class _OlderBpTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    min_age: int = Field(gt=0)
    target: tuple[int, int]
    # ICD-10 prefixes that keep the general target at any age.
    keep_target_with: list[str] = Field(default_factory=list)


class _BpTargets(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hypertension: tuple[int, int]
    high_normal: tuple[int, int]
    target: tuple[int, int]
    older: _OlderBpTarget | None = None


class _LdlTargets(BaseModel):
    model_config = ConfigDict(extra="forbid")
    high: int = Field(gt=0)
    borderline: int = Field(gt=0)
    elevated: int = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> _LdlTargets:
        if not self.elevated < self.borderline < self.high:
            raise ValueError("ldl thresholds must satisfy elevated < borderline < high")
        return self


class ChronicControlTargets(BaseModel):
    """One country's BP and LDL bands and stated targets (Issue #2860)."""

    model_config = ConfigDict(extra="forbid")
    bp: _BpTargets
    ldl: _LdlTargets


class _ChronicControlTargetsFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    countries: dict[Literal["jp", "us"], ChronicControlTargets]


_TARGETS_YAML = Path(__file__).resolve().parents[1] / "reference_data" / "chronic_control_targets.yaml"


@lru_cache(maxsize=1)
def _targets_by_country() -> dict[str, ChronicControlTargets]:
    data = load_validated_yaml(_TARGETS_YAML, _ChronicControlTargetsFile)
    return {k: ChronicControlTargets.model_validate(v) for k, v in data["countries"].items()}


def chronic_control_targets(country: str) -> ChronicControlTargets:
    """The BP / LDL bands and targets of ``country`` (``chronic_control_targets.yaml``)."""
    return _targets_by_country()[country_slot(country)]


_JP_TARGETS = chronic_control_targets("JP")

NARRATIVE_BP_HYPERTENSION_SBP_THRESHOLD: int = _JP_TARGETS.bp.hypertension[0]
"""SBP (mmHg) at or above which the JP interpretation is 「高血圧」 —
JSH 2019 office grade-I hypertension (≥ 140 / ≥ 90)."""

NARRATIVE_BP_HYPERTENSION_DBP_THRESHOLD: int = _JP_TARGETS.bp.hypertension[1]
"""DBP (mmHg) paired with :data:`NARRATIVE_BP_HYPERTENSION_SBP_THRESHOLD`."""

NARRATIVE_BP_HIGH_NORMAL_SBP_THRESHOLD: int = _JP_TARGETS.bp.high_normal[0]
"""SBP (mmHg) at or above which the JP interpretation is 「高値注意」
(JSH 2019 high-normal, 130-139 / 85-89)."""

NARRATIVE_BP_HIGH_NORMAL_DBP_THRESHOLD: int = _JP_TARGETS.bp.high_normal[1]
"""DBP (mmHg) paired with :data:`NARRATIVE_BP_HIGH_NORMAL_SBP_THRESHOLD`."""


BpBand = Literal["hypertension", "high_normal", "normal"]


def bp_target(country: str, age: int | None, condition_codes: list[str]) -> tuple[int, int]:
    """The patient's one blood-pressure target ``(SBP, DBP)`` (Issue #3021):
    ``bp.target``, or ``bp.older.target`` from its ``min_age`` on unless one of
    the patient's conditions keeps the general target (JSH 2019 for JP)."""
    bp = chronic_control_targets(country).bp
    older = bp.older
    if older is None or age is None or age < older.min_age:
        return bp.target
    if any(str(c).upper().startswith(tuple(older.keep_target_with)) for c in condition_codes):
        return bp.target
    return older.target


def bp_control(
    sbp: float, dbp: float, target: tuple[int, int], country: str
) -> Literal["at_goal", "above_target", "hypertension"]:
    """Control of a reading against the patient's target (Issue #3021): at goal
    below it; above it, ``hypertension`` in the hypertension band, else
    ``above_target``."""
    if sbp < target[0] and dbp < target[1]:
        return "at_goal"
    return "hypertension" if bp_band(sbp, dbp, country) == "hypertension" else "above_target"


def bp_band(sbp: float, dbp: float, country: str) -> BpBand:
    """Office band of a blood pressure for ``country`` (Issue #2751; per
    country since #2860 — JSH 2019 for JP, 2017 ACC/AHA for the US):
    hypertension when either reading reaches its hypertension threshold,
    high-normal when either reaches its high-normal threshold, else normal."""
    bp = chronic_control_targets(country).bp
    if sbp >= bp.hypertension[0] or dbp >= bp.hypertension[1]:
        return "hypertension"
    if sbp >= bp.high_normal[0] or dbp >= bp.high_normal[1]:
        return "high_normal"
    return "normal"


# ---------------------------------------------------------------------------
# Notable inpatient lab results — selection cap, findings, KDIGO AKI
# ---------------------------------------------------------------------------


class _NotableLabMaxItems(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: int = Field(gt=0)
    llm_context: int = Field(gt=0)


class NotableLabFindingRule(BaseModel):
    """When a flagged result names its abnormality: on a panic result only
    (default), beyond ``beyond``, or on any flag of its side."""

    model_config = ConfigDict(extra="forbid")
    finding: str
    beyond: float | None = None
    any_flag: bool = False


class _NotableLabFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    high: NotableLabFindingRule | None = None
    low: NotableLabFindingRule | None = None


class _AkiCriteria(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analyte: str
    absolute_rise: float = Field(gt=0)
    absolute_rise_unit: str
    absolute_window_hours: int = Field(gt=0)
    relative_rise: float = Field(gt=1)
    relative_window_days: int = Field(gt=0)


class _NotableLabRelevance(BaseModel):
    """Clinical classes of an analyte for ranking (Issue #3545)."""

    model_config = ConfigDict(extra="forbid")
    acute_phase: list[str]
    organ_injury: list[str]
    chronic: list[str]


class NotableLabRules(BaseModel):
    """``notable_labs.yaml`` (Issue #3230)."""

    model_config = ConfigDict(extra="forbid")
    window_hours: int = Field(gt=0)
    draw_window_minutes: int = Field(gt=0)
    max_items: _NotableLabMaxItems
    relevance: _NotableLabRelevance
    findings: dict[str, _NotableLabFinding]
    aki: _AkiCriteria

    def relevance_rank(self, analyte: str) -> int:
        """Ranking class of a canonical analyte: acute phase 0, organ injury 1,
        unlisted 2, chronic 3."""
        if analyte in self.relevance.acute_phase:
            return 0
        if analyte in self.relevance.organ_injury:
            return 1
        return 3 if analyte in self.relevance.chronic else 2

    @model_validator(mode="after")
    def _known_analytes(self) -> NotableLabRules:
        from clinosim.modules.observation.engine import PRECISION

        listed = [*self.relevance.acute_phase, *self.relevance.organ_injury, *self.relevance.chronic]
        unknown = sorted(a for a in [*self.findings, self.aki.analyte, *listed] if a not in PRECISION)
        if unknown:
            raise ValueError(f"notable_labs.yaml: unknown lab analytes {unknown}")
        return self


_NOTABLE_LABS_YAML = Path(__file__).resolve().parents[1] / "reference_data" / "notable_labs.yaml"


@lru_cache(maxsize=1)
def notable_lab_rules() -> NotableLabRules:
    """The window, selection cap, per-analyte findings and KDIGO AKI criteria
    of a daily note's notable labs (``notable_labs.yaml``)."""
    return NotableLabRules.model_validate(load_validated_yaml(_NOTABLE_LABS_YAML, NotableLabRules))


# ---------------------------------------------------------------------------
# HbA1c interpretation — JDS diabetes diagnostic criteria
# ---------------------------------------------------------------------------

NARRATIVE_HBA1C_DIABETES_THRESHOLD: float = _interpretation().hba1c.diabetes_from
"""HbA1c (%) at or above which the interpretation is 「糖尿病型」 (diabetic pattern)."""

NARRATIVE_HBA1C_BORDERLINE_THRESHOLD: float = _interpretation().hba1c.borderline_from
"""HbA1c (%) at or above which the interpretation is 「境界」 (borderline)."""


# ---------------------------------------------------------------------------
# LDL interpretation — JAS 動脈硬化性疾患予防ガイドライン 2022
# ---------------------------------------------------------------------------

NARRATIVE_LDL_HIGH_THRESHOLD: int = _JP_TARGETS.ldl.high
"""LDL (mg/dL) at or above which the interpretation is 「高 LDL
血症」 (severe hypercholesterolemia). Matches the JAS 動脈硬化性疾患
予防ガイドライン 2022 severe hyper-LDL cutoff (≥ 160)."""

NARRATIVE_LDL_BORDERLINE_THRESHOLD: int = _JP_TARGETS.ldl.borderline
"""LDL (mg/dL) at or above which the interpretation is 「境界域」
(borderline). Matches the JAS 動脈硬化性疾患予防ガイドライン 2022
hyper-LDL cutoff (≥ 140)."""

NARRATIVE_LDL_ELEVATED_THRESHOLD: int = _JP_TARGETS.ldl.elevated
"""LDL (mg/dL) at or above which the interpretation is 「高値注意」
(elevated). Matches the JAS 動脈硬化性疾患予防ガイドライン 2022
mild-elevation boundary (120-139)."""


# ---------------------------------------------------------------------------
# Nutrition care plan energy + protein estimation
# ---------------------------------------------------------------------------

NUTRITION_ENERGY_KCAL_PER_KG_MIDPOINT: float = _interpretation().nutrition_care_plan.energy_kcal_per_kg
"""Energy (kcal/kg body weight/day) of the initial nutrition care plan estimate."""

NUTRITION_PROTEIN_G_PER_KG_MIDPOINT: float = _interpretation().nutrition_care_plan.protein_g_per_kg
"""Protein (g/kg body weight/day) of the initial nutrition care plan estimate."""


class _ProgressVitalsTrend(BaseModel):
    """The changes between periods that make a trend word; the thresholds are
    the findings of ``observation/reference_data/clinical_findings.yaml``
    (Issue #4502)."""

    model_config = ConfigDict(extra="forbid")
    fever_rise_c: float = Field(gt=0)
    spo2_drop: float = Field(gt=0)


# The vitals whose extremes the Objective can print (a
# ``progress.vital_extreme.<vital>_<max|min>`` phrase exists for each).
_EXTREME_VITALS = frozenset({"temperature_celsius", "heart_rate", "respiratory_rate", "systolic_bp", "spo2"})


def _known_extreme_finding(name: str) -> str:
    if clinical_finding(name).vital not in _EXTREME_VITALS:
        raise ValueError(f"progress_vitals.yaml: extreme {name} judges a vital the Objective does not print")
    return name


class ComplaintPainSite(BaseModel):
    """A pain site named when the chief complaint contains one of its terms."""

    model_config = ConfigDict(extra="forbid")
    terms: dict[str, list[str]]
    site: dict[str, str]

    @model_validator(mode="after")
    def _english(self) -> ComplaintPainSite:
        if "en" not in self.terms or not self.terms["en"] or "en" not in self.site or not self.site["en"].strip():
            raise ValueError("progress_vitals.yaml: complaint pain sites need English terms and an English site")
        return self


class ProgressVitalsRules(BaseModel):
    """``progress_vitals.yaml`` (Issues #3235, #3247)."""

    model_config = ConfigDict(extra="forbid")
    trend: _ProgressVitalsTrend
    self_report_avpu: list[Literal["A", "V", "P", "U"]] = Field(min_length=1)
    # The findings of clinical_findings.yaml whose extreme value is printed.
    extremes: list[Annotated[str, AfterValidator(_known_extreme_finding)]] = Field(min_length=1)
    pain_sites: dict[str, dict[str, str]]
    complaint_pain_sites: list[ComplaintPainSite] = Field(default_factory=list)

    @model_validator(mode="after")
    def _known_diseases(self) -> ProgressVitalsRules:
        no_english = sorted(d for d, text in self.pain_sites.items() if "en" not in text or not text["en"].strip())
        if no_english:
            raise ValueError(f"progress_vitals.yaml: pain sites without English text {no_english}")
        known = set(known_disease_ids())
        unknown = sorted(d for d in self.pain_sites if d not in known)
        if unknown:
            raise ValueError(f"progress_vitals.yaml: unknown disease ids {unknown}")
        return self


_PROGRESS_VITALS_YAML = Path(__file__).resolve().parents[1] / "reference_data" / "progress_vitals.yaml"


@lru_cache(maxsize=1)
def progress_vitals_rules() -> ProgressVitalsRules:
    """The trend thresholds, self-report AVPU levels, printed extremes and
    pain sites of a progress note's vitals (``progress_vitals.yaml``)."""
    return ProgressVitalsRules.model_validate(load_validated_yaml(_PROGRESS_VITALS_YAML, ProgressVitalsRules))
