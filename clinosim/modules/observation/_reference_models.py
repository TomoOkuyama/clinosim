"""Pydantic models of the observation reference YAML (configuration spec §2:
module reference YAML is validated at load by an ``extra="forbid"`` model).

``lab_aliases.yaml``, ``lab_constants.yaml`` and ``nursing_scores.yaml`` are
loaded through ``clinosim.datafiles.load_validated_yaml`` with these models;
the loaders keep returning the content as loaded, so the models only check.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    StrictFloat,
    StrictInt,
    StrictStr,
    model_validator,
)

_NonNegFloat = Annotated[StrictFloat, Field(ge=0)]
_NonNegInt = Annotated[StrictInt, Field(ge=0)]
_Probability = Annotated[StrictFloat, Field(ge=0, le=1)]
_Name = Annotated[StrictStr, Field(min_length=1)]


# ---------------------------------------------------------------------------
# lab_aliases.yaml
# ---------------------------------------------------------------------------


class LabAliases(RootModel[dict[_Name, _Name]]):
    """Shape of ``lab_aliases.yaml``: a flat order name → canonical analyte map.

    An alias resolves in one step, so a target is never itself an alias, and
    no name maps to itself.
    """

    @model_validator(mode="after")
    def _one_step(self) -> LabAliases:
        aliases = self.root
        self_maps = sorted(k for k, v in aliases.items() if k == v)
        if self_maps:
            raise ValueError(f"lab alias maps to itself: {self_maps}")
        chained = sorted(k for k, v in aliases.items() if v in aliases)
        if chained:
            raise ValueError(f"lab alias target is itself an alias (aliases resolve in one step): {chained}")
        return self


# ---------------------------------------------------------------------------
# lab_constants.yaml
# ---------------------------------------------------------------------------


def _is_ordered(lo: float | None, hi: float | None) -> bool:
    return lo is None or hi is None or lo < hi


class LabConstants(BaseModel):
    """Shape of ``lab_constants.yaml`` (Issue #2302): per-analyte constants
    keyed by canonical lab name. Every analyte a section names has a unit."""

    model_config = ConfigDict(extra="forbid")

    biological_cv: dict[_Name, _NonNegFloat] = Field(min_length=1)
    serial_biological_cv: dict[_Name, _NonNegFloat] = Field(default_factory=dict)
    log_scale_variation: list[_Name] = Field(default_factory=list)
    analytical_cv: dict[_Name, _NonNegFloat] = Field(min_length=1)
    precision: dict[_Name, _NonNegInt] = Field(min_length=1)
    units: dict[_Name, StrictStr] = Field(min_length=1)
    physiologic_limits: dict[_Name, tuple[StrictFloat, StrictFloat]] = Field(min_length=1)
    baseline_normals: dict[_Name, StrictFloat] = Field(min_length=1)
    panic_thresholds: dict[_Name, tuple[StrictFloat | None, StrictFloat | None]] = Field(min_length=1)

    @model_validator(mode="after")
    def _consistent(self) -> LabConstants:
        bad_limits = sorted(lab for lab, (lo, hi) in self.physiologic_limits.items() if not lo < hi)
        if bad_limits:
            raise ValueError(f"physiologic_limits: low must be below high for {bad_limits}")
        bad_panic = sorted(lab for lab, (lo, hi) in self.panic_thresholds.items() if not _is_ordered(lo, hi))
        if bad_panic:
            raise ValueError(f"panic_thresholds: low must be below high for {bad_panic}")
        empty_panic = sorted(lab for lab, (lo, hi) in self.panic_thresholds.items() if lo is None and hi is None)
        if empty_panic:
            raise ValueError(f"panic_thresholds: both cutoffs null for {empty_panic}")
        for section in (
            "biological_cv",
            "serial_biological_cv",
            "analytical_cv",
            "precision",
            "physiologic_limits",
            "baseline_normals",
            "panic_thresholds",
        ):
            no_unit = sorted(set(getattr(self, section)) - set(self.units))
            if no_unit:
                raise ValueError(f"{section}: analytes without a unit in `units`: {no_unit}")
        no_cv = sorted(set(self.log_scale_variation) - set(self.biological_cv))
        if no_cv:
            raise ValueError(f"log_scale_variation: analytes without a `biological_cv`: {no_cv}")
        return self


# ---------------------------------------------------------------------------
# nursing_scores.yaml
# ---------------------------------------------------------------------------

_Band = tuple[StrictFloat | None, StrictFloat | None, _NonNegInt]
_Avpu = Literal["A", "V", "P", "U"]


def _check_bands(name: str, bands: list[_Band]) -> None:
    bad = [b for b in bands if not (b[0] is None or b[1] is None or b[0] <= b[1])]
    if bad:
        raise ValueError(f"news2.{name}: band low above high: {bad}")


def _check_ascending(name: str, lows: list[float]) -> None:
    if lows != sorted(lows) or len(set(lows)) != len(lows):
        raise ValueError(f"{name}: lower bounds must be strictly ascending, got {lows}")


def _check_range(value: tuple[int, int]) -> tuple[int, int]:
    if value[0] >= value[1]:
        raise ValueError(f"score range: low must be below high, got {list(value)}")
    return value


_ScoreRange = Annotated[tuple[_NonNegInt, _NonNegInt], AfterValidator(_check_range)]


class _News2(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_age_years: _NonNegInt
    score_range: _ScoreRange
    required_inputs: list[str] = Field(min_length=1)
    respiratory_rate: list[_Band] = Field(min_length=1)
    spo2_scale1: list[_Band] = Field(min_length=1)
    on_supplemental_oxygen: _NonNegInt
    temperature_celsius: list[_Band] = Field(min_length=1)
    systolic_bp: list[_Band] = Field(min_length=1)
    heart_rate: list[_Band] = Field(min_length=1)
    consciousness: dict[_Avpu, _NonNegInt] = Field(min_length=4)
    urgent_response_threshold: _NonNegInt

    @model_validator(mode="after")
    def _bands(self) -> _News2:
        for name in ("respiratory_rate", "spo2_scale1", "temperature_celsius", "systolic_bp", "heart_rate"):
            _check_bands(name, getattr(self, name))
        return self


class _Gcs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    avpu_base: dict[_Avpu, Annotated[StrictInt, Field(ge=3, le=15)]] = Field(min_length=4)
    min: Annotated[StrictInt, Field(ge=3, le=15)]
    max: Annotated[StrictInt, Field(ge=3, le=15)]
    # total → (eye 1-4, verbal 1-5, motor 1-6), each row summing to its total.
    components: dict[
        StrictInt,
        tuple[
            Annotated[StrictInt, Field(ge=1, le=4)],
            Annotated[StrictInt, Field(ge=1, le=5)],
            Annotated[StrictInt, Field(ge=1, le=6)],
        ],
    ]

    @model_validator(mode="after")
    def _components(self) -> _Gcs:
        if self.min >= self.max:
            raise ValueError(f"gcs: min {self.min} must be below max {self.max}")
        bad_sum = sorted(total for total, parts in self.components.items() if sum(parts) != total)
        if bad_sum:
            raise ValueError(f"gcs.components: rows not summing to their total: {bad_sum}")
        missing = sorted(set(range(self.min, self.max + 1)) - set(self.components))
        if missing:
            raise ValueError(f"gcs.components: totals without components: {missing}")
        return self


class _Braden(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # [barthel_low_inclusive, subscale_value]
    barthel_to_subscale: list[tuple[_NonNegInt, Annotated[StrictInt, Field(ge=1, le=4)]]] = Field(min_length=1)
    # [barthel_low_inclusive, friction item value]
    friction_by_barthel: list[tuple[_NonNegInt, Annotated[StrictInt, Field(ge=1, le=3)]]] = Field(min_length=1)
    sensory_by_avpu: dict[_Avpu, Annotated[StrictInt, Field(ge=1, le=4)]] = Field(min_length=4)
    score_range: _ScoreRange

    @model_validator(mode="after")
    def _ascending(self) -> _Braden:
        _check_ascending("braden.barthel_to_subscale", [low for low, _ in self.barthel_to_subscale])
        _check_ascending("braden.friction_by_barthel", [low for low, _ in self.friction_by_barthel])
        return self


class _MorseForgetsLimitations(BaseModel):
    """Conditions that score the Morse mental-status item in an alert patient
    (Issue #3307)."""

    model_config = ConfigDict(extra="forbid")

    chronic_condition_stages: dict[_Name, list[_Name]] = Field(min_length=1)
    complications: list[_Name] = Field(default_factory=list)


class _Morse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    history_of_falling: _NonNegInt
    iv_access: _NonNegInt
    gait_impaired: _NonNegInt
    gait_weak: _NonNegInt
    gait_impaired_below_barthel: _NonNegInt
    gait_weak_below_barthel: _NonNegInt
    mental_status_forgets_limits: _NonNegInt
    history_age_without_stay_answer: _NonNegInt
    score_range: _ScoreRange
    fall_history_probability_by_age: list[tuple[_NonNegInt, _Probability]] = Field(min_length=1)
    secondary_diagnosis: _NonNegInt
    ambulatory_aid_by_barthel_mobility: dict[_NonNegInt, _NonNegInt] = Field(min_length=1)
    forgets_limitations: _MorseForgetsLimitations
    # [score_low_inclusive, level]
    risk_levels: list[tuple[_NonNegInt, Literal["low", "moderate", "high"]]] = Field(min_length=1)

    @model_validator(mode="after")
    def _ascending(self) -> _Morse:
        _check_ascending("morse.fall_history_probability_by_age", [a for a, _ in self.fall_history_probability_by_age])
        _check_ascending("morse.risk_levels", [s for s, _ in self.risk_levels])
        if self.gait_impaired_below_barthel >= self.gait_weak_below_barthel:
            raise ValueError("morse: gait_impaired_below_barthel must be below gait_weak_below_barthel")
        return self


class _BarthelItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: _Name
    loinc: Annotated[StrictStr, Field(pattern=r"^\d+-\d$")]
    answers: dict[_NonNegInt, Annotated[StrictStr, Field(pattern=r"^LA\d+-\d$")]] = Field(min_length=2)


class NursingScores(BaseModel):
    """Shape of ``nursing_scores.yaml``."""

    model_config = ConfigDict(extra="forbid")

    news2: _News2
    gcs: _Gcs
    braden: _Braden
    morse: _Morse
    barthel_items: list[_BarthelItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_items(self) -> NursingScores:
        fields = [i.field for i in self.barthel_items]
        dup = sorted({f for f in fields if fields.count(f) > 1})
        if dup:
            raise ValueError(f"barthel_items: duplicate fields {dup}")
        return self


# ---------------------------------------------------------------------------
# medication_effect_washout.yaml
# ---------------------------------------------------------------------------


class MedicationEffectWashout(BaseModel):
    """Shape of ``medication_effect_washout.yaml`` (Issue #4178): catalog drug
    id → days the drug keeps acting on lab values after its stop."""

    model_config = ConfigDict(extra="forbid")

    washout_days: dict[_Name, Annotated[StrictInt, Field(ge=1)]]


# ---------------------------------------------------------------------------
# medication_effect_onset.yaml
# ---------------------------------------------------------------------------


class MedicationEffectOnset(BaseModel):
    """Shape of ``medication_effect_onset.yaml`` (Issue #4274): catalog drug id
    → days from the start of a course to the drug's full effect on lab values."""

    model_config = ConfigDict(extra="forbid")

    onset_days: dict[_Name, Annotated[StrictInt, Field(ge=1)]]


# ---------------------------------------------------------------------------
# medication_effect_reversal.yaml
# ---------------------------------------------------------------------------


class MedicationEffectReversal(BaseModel):
    """Shape of ``medication_effect_reversal.yaml`` (Issue #4306): catalog drug
    id → the catalog drug ids whose order ends its effect on lab values."""

    model_config = ConfigDict(extra="forbid")

    reversed_by: dict[_Name, Annotated[list[_Name], Field(min_length=1)]]

    @model_validator(mode="after")
    def _catalog_drugs(self) -> MedicationEffectReversal:
        from clinosim.codes.drugs import get_drug

        unknown = sorted({d for drug, by in self.reversed_by.items() for d in (drug, *by) if get_drug(d) is None})
        if unknown:
            raise ValueError(f"not catalog drug ids (codes/data/drugs.yaml): {unknown}")
        return self


# ---------------------------------------------------------------------------
# anticoagulation_indications.yaml
# ---------------------------------------------------------------------------


class AnticoagulationIndication(BaseModel):
    """One indication of ``anticoagulation_indications.yaml`` (Issue #4372):
    its id, the disease protocols whose stay names it and the ICD-10
    categories of the chronic conditions that name it."""

    model_config = ConfigDict(extra="forbid")

    id: _Name
    diseases: list[_Name] = Field(min_length=1)
    chronic_conditions: list[_Name] = Field(min_length=1)


class AnticoagulationIndications(BaseModel):
    """Shape of ``anticoagulation_indications.yaml`` (Issue #4372): the
    indications in the order a chronic condition is looked up; ids, diseases
    and condition codes each appear once."""

    model_config = ConfigDict(extra="forbid")

    indications: list[AnticoagulationIndication] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> AnticoagulationIndications:
        for name, values in (
            ("id", [i.id for i in self.indications]),
            ("disease", [d for i in self.indications for d in i.diseases]),
            ("chronic condition", [c for i in self.indications for c in i.chronic_conditions]),
        ):
            repeated = sorted({v for v in values if values.count(v) > 1})
            if repeated:
                raise ValueError(f"anticoagulation indication {name} listed more than once: {repeated}")
        return self
