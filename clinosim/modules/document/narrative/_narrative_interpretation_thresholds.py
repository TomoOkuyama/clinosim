"""The clinical cut-offs that turn lab and vital-sign numbers into the interpretation words of the notes (for example
normal, borderline, hypertension, diabetes range).

They are the published values of the Japanese specific health checkup, the hypertension and atherosclerosis
guidelines and the diabetes diagnostic criteria, named in each constant's docstring, so they change only with the
guideline.

Lifts previously-inline clinical cutoffs from
:mod:`clinosim.modules.document.narrative.template_generator`. These
values are consumed by the narrative-generation helpers that translate
raw lab / vital numbers into human-readable Japanese / English
interpretations (「基準内」/「境界」/「高血圧」/「糖尿病型」/…).

All values are grounded in the JP 特定健診 / 高血圧治療ガイドライン
2019 / 動脈硬化性疾患予防ガイドライン 2022 / JDS DM diagnostic criteria
— documented in each constant's docstring. Not empirical simulator
tuning: these ARE the published clinical thresholds and must not be
adjusted without a matching guideline update.

Byte-diff verification: the narrative-generation code path is
deterministic given a fixed set of lab values; the constant
substitution preserves the branch decisions bit-identically.

Background: see Issue #637 for the discussion behind this module.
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

NARRATIVE_BMI_UNDERWEIGHT_MAX_EXCLUSIVE: float = 18.5
"""BMI (kg/m²) below which the interpretation is 「低体重」
(underweight). Matches the WHO underweight cutoff (< 18.5).

Also used by `build_ncp_nutrition_risk` as the "high malnutrition
risk" boundary — same clinical semantics."""

NARRATIVE_BMI_NORMAL_MAX_EXCLUSIVE: float = 25.0
"""BMI (kg/m²) at or above which the interpretation moves out of
「標準」 (normal). Matches the JP 日本肥満学会 obesity category-1
boundary and the WHO overweight boundary (both = 25.0).

Also used by `build_ncp_nutrition_risk` as the "overnutrition
tendency" trigger — same clinical semantics."""

NARRATIVE_BMI_OBESITY_MILD_MAX_EXCLUSIVE: float = 30.0
"""BMI (kg/m²) at or above which the interpretation moves out of
「肥満 1 度」 into 「肥満 2 度以上」. Matches the JP 日本肥満学会
obesity category-2 boundary and the WHO obesity class-I upper
boundary (both = 30.0)."""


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

NARRATIVE_HBA1C_DIABETES_THRESHOLD: float = 6.5
"""HbA1c (%) at or above which the interpretation is 「糖尿病型」
(diabetic-pattern). Matches the JDS + ADA diabetes diagnostic
threshold (HbA1c ≥ 6.5%)."""

NARRATIVE_HBA1C_BORDERLINE_THRESHOLD: float = 5.6
"""HbA1c (%) at or above which the interpretation is 「境界」
(borderline). Matches the JP 特定健診 prediabetes threshold
(HbA1c ≥ 5.6%, aligned to the ADA prediabetes range 5.7-6.4%)."""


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

NUTRITION_ENERGY_KCAL_PER_KG_MIDPOINT: float = 27.5
"""Energy (kcal/kg body-weight/day) midpoint used in the initial
nutrition-care-plan estimate. 25-30 kcal/kg/day is the standard
initial-planning range; 27.5 is the midpoint (design spec §3c)."""

NUTRITION_PROTEIN_G_PER_KG_MIDPOINT: float = 1.1
"""Protein (g/kg body-weight/day) midpoint used in the initial
nutrition-care-plan estimate. 1.0-1.2 g/kg/day is the standard
initial-planning range for a general adult inpatient; 1.1 is the
midpoint (design spec §3c)."""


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
