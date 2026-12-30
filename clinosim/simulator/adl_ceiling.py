"""Computes the premorbid ceiling of the Barthel Index items (ADL, activities of daily living) of a patient whose
chronic condition has a stage listed in `reference_data/adl_functional_ceilings.yaml` (for example dementia by CDR
stage), so an inpatient's ADL score never exceeds what the chronic disease allows however far the acute illness
recovers.

A patient whose chronic condition carries a stage listed in
``reference_data/adl_functional_ceilings.yaml`` (dementia by CDR stage) cannot
score above that stage's Barthel item ceilings, however far the acute illness
recovers. ``barthel_item_caps`` returns the per-item ceiling (the full Barthel
item maximum when no staged condition applies); the total ceiling is its sum.
Pure lookup, no RNG.

Background: see Issue #3237 for the discussion behind this module.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache
from pathlib import Path
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.datafiles import load_data_yaml
from clinosim.simulator._adl_thresholds import (
    MAX_ADL_COMP_BATHING,
    MAX_ADL_COMP_BLADDER,
    MAX_ADL_COMP_BOWEL,
    MAX_ADL_COMP_DRESSING,
    MAX_ADL_COMP_FEEDING,
    MAX_ADL_COMP_GROOMING,
    MAX_ADL_COMP_MOBILITY,
    MAX_ADL_COMP_STAIRS,
    MAX_ADL_COMP_TOILET,
    MAX_ADL_COMP_TRANSFERS,
)
from clinosim.types.patient import PatientProfile

_YAML = Path(__file__).resolve().parent / "reference_data" / "adl_functional_ceilings.yaml"

MAX_BARTHEL_ITEM: Mapping[str, int] = MappingProxyType(
    {
        "feeding": MAX_ADL_COMP_FEEDING,
        "bathing": MAX_ADL_COMP_BATHING,
        "grooming": MAX_ADL_COMP_GROOMING,
        "dressing": MAX_ADL_COMP_DRESSING,
        "bowel_control": MAX_ADL_COMP_BOWEL,
        "bladder_control": MAX_ADL_COMP_BLADDER,
        "toilet_use": MAX_ADL_COMP_TOILET,
        "transfers": MAX_ADL_COMP_TRANSFERS,
        "mobility": MAX_ADL_COMP_MOBILITY,
        "stairs": MAX_ADL_COMP_STAIRS,
    }
)
"""The ten Barthel items (``ADLAssessment`` field names) and their maxima."""

_BARTHEL_STEP = 5


class _ConditionCeiling(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    stage_attribute: str = Field(min_length=1)
    item_caps_by_stage: dict[str, dict[str, int]] = Field(min_length=1)

    @field_validator("item_caps_by_stage")
    @classmethod
    def _items_on_the_barthel_scale(cls, v: dict[str, dict[str, int]]) -> dict[str, dict[str, int]]:
        for stage, caps in v.items():
            for item, cap in caps.items():
                if item not in MAX_BARTHEL_ITEM:
                    raise ValueError(f"{stage!r}: {item!r} is not a Barthel item")
                if not 0 <= cap <= MAX_BARTHEL_ITEM[item] or cap % _BARTHEL_STEP:
                    raise ValueError(f"{stage!r}: {item} ceiling {cap} is not a level of the item")
        return v

    @model_validator(mode="after")
    def _stages_of_a_markov_attribute(self) -> _ConditionCeiling:
        from clinosim.modules.longitudinal.loader import load_attribute_specs
        from clinosim.modules.longitudinal.patterns.markov import MarkovSpec

        spec = load_attribute_specs().get(self.stage_attribute)
        if spec is None or not isinstance(spec.body, MarkovSpec):
            raise ValueError(f"{self.stage_attribute!r} is not a Markov stage attribute")
        unknown = sorted(set(self.item_caps_by_stage) - set(spec.body.states))
        if unknown:
            raise ValueError(f"{self.stage_attribute}: stages {unknown} are not states of the attribute")
        return self

    @property
    def icd_base(self) -> str:
        from clinosim.modules.longitudinal.loader import load_attribute_specs

        return str(load_attribute_specs()[self.stage_attribute].body.icd_base)  # type: ignore[union-attr]


class AdlCeilingRules(BaseModel):
    """Schema of ``reference_data/adl_functional_ceilings.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    conditions: tuple[_ConditionCeiling, ...] = Field(min_length=1)


@cache
def load_adl_ceiling_rules() -> AdlCeilingRules:
    """The validated premorbid ADL ceiling rules."""
    return AdlCeilingRules.model_validate(load_data_yaml(_YAML))


def barthel_item_caps(patient: PatientProfile) -> dict[str, int]:
    """Per-item Barthel ceiling for ``patient``: the lowest ceiling of every
    staged chronic condition listed in the rules, else the item maximum."""
    caps = dict(MAX_BARTHEL_ITEM)
    for rule in load_adl_ceiling_rules().conditions:
        base = rule.icd_base
        for cc in patient.chronic_conditions:
            if not cc.code.startswith(base):
                continue
            for item, cap in rule.item_caps_by_stage.get(cc.stage, {}).items():
                caps[item] = min(caps[item], cap)
    return caps
