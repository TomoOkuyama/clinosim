"""Default dose and frequency of each antibiotic that can be chosen as a narrowed-down
(culture-directed) therapy, for normal kidney function. It sets the doses written on
narrow-spectrum antibiotic orders.

The values are data in ``reference_data/narrow_dose.yaml``; this module loads and checks that file
(Issue #5170). The orders are dosed for the creatinine clearance when they are written, by the renal
dose rule of the protocol antibiotics (``clinosim.modules.renal``, Issue #4019), and a minor's by
weight (Issue #3082).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.datafiles import load_validated_yaml
from clinosim.modules.antibiotic import ANTIBIOTIC_DRUGS
from clinosim.modules.antibiotic.engine import FREQ_PER_DAY, load_narrow_ladder

__all__ = [
    "load_narrow_dose_table",
    "narrow_regimen",
]

_NARROW_DOSE_YAML = Path(__file__).resolve().parent / "reference_data" / "narrow_dose.yaml"


class _Regimen(BaseModel):
    """One dose and frequency."""

    model_config = ConfigDict(extra="forbid")

    dose: str = Field(min_length=1)
    frequency: str

    @field_validator("frequency")
    @classmethod
    def _known_frequency(cls, value: str) -> str:
        if value not in FREQ_PER_DAY:
            raise ValueError(f"unknown frequency {value!r}; known: {sorted(FREQ_PER_DAY)}")
        return value


class _NarrowDoseFile(BaseModel):
    """Shape of ``narrow_dose.yaml``."""

    model_config = ConfigDict(extra="forbid")

    narrow_dose: dict[str, _Regimen] = Field(min_length=1)
    default_regimen: _Regimen

    @model_validator(mode="after")
    def _known_drugs(self) -> _NarrowDoseFile:
        unknown = sorted(set(self.narrow_dose) - set(ANTIBIOTIC_DRUGS))
        if unknown:
            raise ValueError(f"narrow_dose.yaml: unknown antibiotics {unknown}")
        return self


@lru_cache(maxsize=1)
def load_narrow_dose_table() -> dict[str, Any]:
    """The checked content of ``narrow_dose.yaml``. Every drug of the narrow ladder must have a row,
    so a narrowed order never gets ``default_regimen`` by omission."""
    data = load_validated_yaml(_NARROW_DOSE_YAML, _NarrowDoseFile)
    ladder_drugs = {d for by_organism in load_narrow_ladder().values() for drugs in by_organism.values() for d in drugs}
    missing = sorted(ladder_drugs - set(data["narrow_dose"]))
    if missing:
        raise ValueError(f"narrow_dose.yaml: no regimen for the narrow-ladder drugs {missing}")
    return data


def narrow_regimen(drug_key: str) -> tuple[str, str]:
    """``(dose, frequency)`` of the narrowed therapy with ``drug_key`` for normal kidney function."""
    table = load_narrow_dose_table()
    row = table["narrow_dose"].get(drug_key, table["default_regimen"])
    return row["dose"], row["frequency"]
