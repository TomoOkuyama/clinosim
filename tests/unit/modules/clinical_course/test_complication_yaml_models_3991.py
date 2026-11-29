"""The complication reference YAMLs of ``clinical_course`` are validated by
models that reject unknown keys, nested ones included (Issues #2956, #3991,
#4145)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.modules.clinical_course.complication_actions import ComplicationActionRules
from clinosim.modules.clinical_course.complication_dx import ComplicationDiagnosisCodes
from clinosim.modules.clinical_course.delirium import DeliriumRules

pytestmark = pytest.mark.unit

_DIR = Path(__file__).resolve().parents[4] / "clinosim" / "modules" / "clinical_course" / "reference_data"

_MODELS: dict[str, type[BaseModel]] = {
    "complication_actions.yaml": ComplicationActionRules,
    "complication_diagnosis_codes.yaml": ComplicationDiagnosisCodes,
    "delirium_derivation.yaml": DeliriumRules,
}

# A misspelled (or misshapen) entry below the top level.
_NESTED: dict[str, Callable[[dict[str, Any]], None]] = {
    "complication_actions.yaml": lambda d: d.update(order_hour="noon"),
    "complication_diagnosis_codes.yaml": lambda d: d["codes"].update(dvt=["I82.40"]),
    "delirium_derivation.yaml": lambda d: d.update(susceptibility_min="high"),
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
