"""Rate at which an E66 diagnosis (overweight or obesity) is recorded for a measured BMI. The BMI is
always measured, but the diagnosis is recorded at a documented rate that rises with the BMI class;
the sources are in e66_coding_rates.yaml. It decides which patients carry an E66 diagnosis.

How often an E66 diagnosis is recorded for a measured BMI (Issue #4776).

The BMI of a person is always measured; the E66 Condition (overweight, obesity)
is recorded at a documented rate that rises with the BMI class
(``reference_data/e66_coding_rates.yaml``, sources there). This module owns that
rate; the ``e66_bmi`` enricher in ``engine.py`` owns the draw.
"""

from __future__ import annotations

import functools
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.countries import country_code
from clinosim.datafiles import load_data_yaml

_YAML = Path(__file__).resolve().parent / "reference_data" / "e66_coding_rates.yaml"


class _Band(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bmi_min: float = Field(gt=0)
    rate: float = Field(ge=0, le=1)


class _CountryRates(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bands: list[_Band] = Field(min_length=1)

    @model_validator(mode="after")
    def _ascending(self) -> _CountryRates:
        mins = [band.bmi_min for band in self.bands]
        if mins != sorted(set(mins)):
            raise ValueError("bands must have strictly ascending bmi_min")
        return self


class E66CodingRates(BaseModel):
    """Schema of ``reference_data/e66_coding_rates.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    countries: dict[str, _CountryRates]


@functools.cache
def _rates() -> dict[str, _CountryRates]:
    return E66CodingRates.model_validate(load_data_yaml(_YAML)).countries


def e66_coding_rate(bmi: float, country: str) -> float:
    """The probability that an adult of this BMI has an E66 Condition recorded
    (0.0 below the first band). ``country`` is a country key (``"US"``, ``"JP"``)."""
    rate = 0.0
    for band in _rates()[country_code(country)].bands:
        if bmi < band.bmi_min:
            break
        rate = band.rate
    return rate
