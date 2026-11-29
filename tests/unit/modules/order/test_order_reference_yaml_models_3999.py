"""The maintenance IV-fluid and permissive-hypertension reference YAMLs are validated by
models that reject unknown keys, nested ones included (Issues #2956, #3999)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.modules.order.maintenance_iv_fluid import MaintenanceIVFluidRules
from clinosim.modules.order.permissive_hypertension import PermissiveHypertensionRules

pytestmark = pytest.mark.unit

_DIR = Path(__file__).resolve().parents[4] / "clinosim" / "modules" / "order" / "reference_data"

_MODELS: dict[str, type[BaseModel]] = {
    "maintenance_iv_fluid.yaml": MaintenanceIVFluidRules,
    "permissive_hypertension_hold.yaml": PermissiveHypertensionRules,
}

_NESTED: dict[str, Callable[[dict[str, Any]], None]] = {
    "maintenance_iv_fluid.yaml": lambda d: d.update(grace_days={"days": 1}),
    "permissive_hypertension_hold.yaml": lambda d: d["held_classes"].append("antihypertensives"),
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
def test_stray_top_level_section_raises(name: str) -> None:
    data = copy.deepcopy(load_data_yaml(_DIR / name))
    data["extra_section"] = {}
    with pytest.raises(ValidationError):
        _MODELS[name].model_validate(data)


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_misspelled_nested_key_raises(name: str) -> None:
    data = copy.deepcopy(load_data_yaml(_DIR / name))
    _NESTED[name](data)
    with pytest.raises(ValidationError):
        _MODELS[name].model_validate(data)
