"""The three renal reference YAMLs are validated by models that reject unknown
keys, nested ones included (Issues #2956, #3994)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.modules.renal.aki_response import AkiResponseRules
from clinosim.modules.renal.renal_antibiotic_dose import RenalAntibioticDosing
from clinosim.modules.renal.renal_replacement import RenalReplacementRules

pytestmark = pytest.mark.unit

_DIR = Path(__file__).resolve().parents[4] / "clinosim" / "modules" / "renal" / "reference_data"

_MODELS: dict[str, type[BaseModel]] = {
    "aki_response.yaml": AkiResponseRules,
    "renal_antibiotic_dosing.yaml": RenalAntibioticDosing,
    "renal_replacement.yaml": RenalReplacementRules,
}

# A misspelled (or misshapen) entry below the top level.
_NESTED: dict[str, Callable[[dict[str, Any]], None]] = {
    "aki_response.yaml": lambda d: d.update(fever_celsius="hot"),
    "renal_antibiotic_dosing.yaml": lambda d: d["drugs"]["meropenem"]["US"]["bands"][0].update(dose_factr=0.5),
    "renal_replacement.yaml": lambda d: d.update(clearance_per_sesion=0.7),
}


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_shipped_file_validates(name: str) -> None:
    assert load_validated_yaml(_DIR / name, _MODELS[name]) == load_data_yaml(_DIR / name)


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_misspelled_top_level_key_raises(name: str) -> None:
    data = copy.deepcopy(load_data_yaml(_DIR / name))
    first = next(iter(data))
    data[first + "s"] = data.pop(first)
    with pytest.raises(ValidationError):
        _MODELS[name].model_validate(data)


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_misspelled_nested_key_raises(name: str) -> None:
    data = copy.deepcopy(load_data_yaml(_DIR / name))
    _NESTED[name](data)
    with pytest.raises(ValidationError):
        _MODELS[name].model_validate(data)


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_stray_top_level_section_raises(name: str) -> None:
    data = copy.deepcopy(load_data_yaml(_DIR / name))
    data["extra_section"] = {}
    with pytest.raises(ValidationError):
        _MODELS[name].model_validate(data)
