"""Generates a person's family history of disease, deterministically from a seeded random draw. It
sets the family history records of generated patients.

It belongs to the enrichers that are always on because the data they add is near-essential: without
it a record would be clinically inconsistent (AD-55). Only codes are stored, never display text
(AD-30).
"""

from __future__ import annotations

from functools import cache, lru_cache
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.age_bands import lookup_age_band
from clinosim.countries import load_optional_country_yaml
from clinosim.datafiles import load_data_yaml
from clinosim.modules._shared import normalize_probabilities
from clinosim.types.family_history import FamilyMemberHistoryRecord

_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"

# ---------------------------------------------------------------------------
# Sibling generation (Issue #637)
# ---------------------------------------------------------------------------

SIBLING_COUNT_OPTIONS: tuple[int, ...] = (0, 1, 2)
"""Candidate sibling counts sampled by ``rng.choice`` — paired with
YAML-driven ``_sib_probs`` by position. The 0-2 range keeps synthetic
families realistically small (matches OECD 2020 average children-per-
household distributions for US + JP)."""

SIBLING_SEX_MALE_PROBABILITY: float = 0.5
"""Probability that a sampled sibling is male — even split by design
(no bias toward one sex, matches observed newborn sex-ratio-at-birth
to two decimal places)."""


class _Offset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min: int
    max: int

    @model_validator(mode="after")
    def _ordered(self) -> _Offset:
        if self.min > self.max:
            raise ValueError(f"family_history.yaml offset min {self.min} > max {self.max}")
        return self


class _Heritable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heritability: float = Field(gt=0)
    sex: Literal["F", "M"] | None = None


class _FamilyHistoryConfig(BaseModel):
    """Shape of family_history.yaml (Issue #2763)."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    sibling_count_weights: list[float] = Field(min_length=1)
    parent_age_offset: _Offset
    sibling_age_offset: _Offset
    parent_deceased_base_age: int = Field(ge=0)
    parent_deceased_span: int = Field(gt=0)
    max_parent_deceased: float = Field(ge=0, le=1)
    conditions: dict[str, _Heritable] = Field(min_length=1)

    @field_validator("sibling_count_weights")
    @classmethod
    def _weights(cls, weights: list[float]) -> list[float]:
        if any(w < 0 for w in weights) or sum(weights) <= 0:
            raise ValueError("family_history.yaml sibling_count_weights must be non-negative with a positive sum")
        return weights


@cache
def load_reference() -> dict:
    """Load the family-history reference data (relatives, conditions, prevalence and heritability per
    country) and validate it against the typed model.
    """
    data = load_data_yaml(_REF_DIR / "family_history.yaml") or {}
    _FamilyHistoryConfig.model_validate(data)
    return data


@lru_cache(maxsize=2)
def load_prevalence(country: str) -> dict:
    """Load family-history prevalence for ``country``. Returns ``{}`` for
    a country without the file or without a profile, rather than silently
    falling back to US data."""
    prevalence = load_optional_country_yaml(country, "family_history_prevalence.yaml").get("prevalence", {})
    for code, bands in prevalence.items():
        for band, by_sex in bands.items():
            words = sorted({"male", "female"} & set(by_sex))
            if words:
                raise ValueError(
                    f"family_history_prevalence.yaml ({country}): {code} {band} is keyed {words}; "
                    "a table by sex is keyed M / F"
                )
    return prevalence


def _condition_code(c) -> str:
    """Extract an ICD code string from a chronic condition (str | dict | object)."""
    if isinstance(c, str):
        return c
    if isinstance(c, dict):
        return str(c.get("code", ""))
    return str(getattr(c, "code", ""))


def _prevalence(prev: dict, code: str, sex: str, age: int) -> float:
    rows = lookup_age_band(prev.get(code, {}), age, None)
    return 0.0 if rows is None else float(rows.get(sex, 0.0))


def _relative(
    prev: dict,
    conditions: dict,
    patient_codes: set[str],
    relationship: str,
    sex: str,
    age: int,
    deceased: bool,
    rng: np.random.Generator,
) -> FamilyMemberHistoryRecord:
    codes: list[str] = []
    for code, cfg in conditions.items():
        if cfg.get("sex") and cfg["sex"] != sex:
            continue
        p = _prevalence(prev, code, sex, age)
        if code in patient_codes:
            p = min(1.0, p * float(cfg.get("heritability", 1.0)))
        if rng.random() < p:
            codes.append(code)
    return FamilyMemberHistoryRecord(relationship=relationship, sex=sex, deceased=deceased, condition_codes=codes)


def generate_family_history(
    patient_age: int, patient_conditions: list[str], country: str, rng: np.random.Generator
) -> list[FamilyMemberHistoryRecord]:
    """Synthesize first-degree relatives + their diseases for one patient.

    Deterministic for a given rng. Conditions are assigned by locale prevalence
    (sex/age-banded), boosted by heritability when the patient carries the code.
    """
    ref = load_reference()
    prev = load_prevalence(country)
    conditions = ref["conditions"]
    patient_codes = {_condition_code(c).split(".")[0].upper() for c in (patient_conditions or []) if _condition_code(c)}

    po = ref["parent_age_offset"]
    out: list[FamilyMemberHistoryRecord] = []
    for rel, sex in (("MTH", "F"), ("FTH", "M")):
        age = patient_age + int(rng.integers(po["min"], po["max"] + 1))
        dp = min(
            ref["max_parent_deceased"], max(0.0, (age - ref["parent_deceased_base_age"]) / ref["parent_deceased_span"])
        )
        deceased = rng.random() < dp
        out.append(_relative(prev, conditions, patient_codes, rel, sex, age, deceased, rng))

    _sib_probs = normalize_probabilities(ref["sibling_count_weights"], fallback="raise")
    n_sib = int(rng.choice(SIBLING_COUNT_OPTIONS, p=_sib_probs))
    so = ref["sibling_age_offset"]
    for _ in range(n_sib):
        sex = "M" if rng.random() < SIBLING_SEX_MALE_PROBABILITY else "F"
        age = max(0, patient_age + int(rng.integers(so["min"], so["max"] + 1)))
        out.append(_relative(prev, conditions, patient_codes, "NSIB", sex, age, False, rng))
    return out


def with_maternal_conditions(
    fams: list[FamilyMemberHistoryRecord], maternal_codes: list[str]
) -> list[FamilyMemberHistoryRecord]:
    """``fams`` with the mother's known chronic conditions on the mother
    relative (Issue #3689): a newborn's mother is a known person whose
    conditions are on her record, not a relative sampled from prevalence. The
    ICD base codes of her conditions are added to the sampled ones; a Z-code
    (status, not a disease of hers) is not carried. Nothing is drawn, so the
    other relatives and the stream stay as sampled."""
    # The mother's own (full) codes are kept: a bare ICD category such as F17
    # or E66 is not a valid code in every locale's system (JP MHLW lists only
    # the subcodes), while her record's codes are (Issue #3689 CI). A code
    # whose category a sampled code already names is not added twice.
    own = [c for c in (_condition_code(x).strip().upper() for x in maternal_codes) if c and not c.startswith("Z")]
    if not own:
        return fams
    for rel in fams:
        if rel.relationship == "MTH":
            sampled = {c.split(".")[0] for c in rel.condition_codes}
            add = [c for c in own if c.split(".")[0] not in sampled]
            rel.condition_codes = list(dict.fromkeys([*add, *rel.condition_codes]))
    return fams
