"""The coded amount of a dose instruction that states it in words, such as "1 drop in the affected eye".

The rules are data (``reference_data/sig_dose_amounts.yaml``); an instruction no rule matches has no coded amount.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from clinosim.codes.ucum import ucum_quantity
from clinosim.countries import lang_for
from clinosim.datafiles import load_validated_yaml

_DATA_FILE = Path(__file__).resolve().parents[1] / "reference_data" / "sig_dose_amounts.yaml"


class _Rule(BaseModel):
    """One rule: the pattern of the instruction, the UCUM code and the unit word per language."""

    model_config = ConfigDict(extra="forbid")

    match: str
    code: str
    unit: dict[str, str]


class _Rules(BaseModel):
    """Shape of sig_dose_amounts.yaml."""

    model_config = ConfigDict(extra="forbid")

    amounts: list[_Rule]


@lru_cache(maxsize=1)
def _load_rules() -> list[dict[str, Any]]:
    return list(load_validated_yaml(_DATA_FILE, _Rules)["amounts"])


def sig_dose_codes() -> frozenset[str]:
    """The UCUM codes a sig rule states (drops, centimetres of ointment)."""
    return frozenset(rule["code"] for rule in _load_rules())


def sig_dose_quantity(instruction_en: str, country: str) -> dict[str, Any] | None:
    """The amount the English instruction states, as a UCUM Quantity; ``None`` when it states none."""
    for rule in _load_rules():
        found = re.match(rule["match"], instruction_en.strip())
        if found:
            number = float(found.group(1))
            value = int(number) if number.is_integer() else number
            return ucum_quantity(value, rule["unit"][lang_for(country)], code=rule["code"])
    return None
