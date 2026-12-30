"""Rate at which an E66 diagnosis (overweight or obesity) is recorded for a measured BMI. The BMI is
always measured, but the diagnosis is recorded at a documented rate that rises with the BMI class;
the sources are in e66_coding_rates.yaml. It decides which patients carry an E66 diagnosis.

The BMI of a person is always measured; the E66 Condition (overweight, obesity)
is recorded at a documented rate that rises with the BMI class
(``reference_data/e66_coding_rates.yaml``, sources there). This module owns that
rate; the ``e66_bmi`` enricher in ``engine.py`` owns the draw.

See Issue #4776.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.countries import country_code
from clinosim.datafiles import load_data_yaml

_YAML = Path(__file__).resolve().parent / "reference_data" / "e66_coding_rates.yaml"


class _Band(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    min_bmi: float = Field(gt=0)
    rate: float = Field(ge=0, le=1)


class _CountryRates(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bands: list[_Band] = Field(min_length=1)

    @model_validator(mode="after")
    def _ascending(self) -> _CountryRates:
        mins = [band.min_bmi for band in self.bands]
        if mins != sorted(set(mins)):
            raise ValueError("bands must have strictly ascending min_bmi")
        return self


class E66CodingRates(BaseModel):
    """Schema of ``reference_data/e66_coding_rates.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    countries: dict[str, _CountryRates]


@cache
def _load_rates() -> dict[str, _CountryRates]:
    return E66CodingRates.model_validate(load_data_yaml(_YAML)).countries


def e66_coding_rate(bmi: float, country: str) -> float:
    """The probability that an adult of this BMI has an E66 Condition recorded
    (0.0 below the first band). ``country`` is a country key (``"US"``, ``"JP"``)."""
    rate = 0.0
    for band in _load_rates()[country_code(country)].bands:
        if bmi < band.min_bmi:
            break
        rate = band.rate
    return rate
