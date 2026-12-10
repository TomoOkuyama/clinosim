"""The metabolic reference YAMLs are validated by models that reject unknown
keys, nested ones included (Issue #4001; moved from the simulator's reference
YAML test of Issue #2956)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.modules.metabolic.e66_coding import E66CodingRates
from clinosim.modules.metabolic.ketoacidosis_resolution import KetoacidosisResolutionRules
from clinosim.modules.metabolic.statin_monitoring import StatinMonitoringRules

pytestmark = pytest.mark.unit

_DIR = Path(__file__).resolve().parents[4] / "clinosim" / "modules" / "metabolic" / "reference_data"

_MODELS: dict[str, type[BaseModel]] = {
    "e66_coding_rates.yaml": E66CodingRates,
    "ketoacidosis_resolution.yaml": KetoacidosisResolutionRules,
    "statin_monitoring.yaml": StatinMonitoringRules,
}


def _rename(d: dict[str, Any], old: str, new: str) -> None:
    d[new] = d.pop(old)


# A misspelled (or misshapen) entry below the top level.
_NESTED: dict[str, Callable[[dict[str, Any]], None]] = {
    "e66_coding_rates.yaml": lambda d: _rename(d["countries"]["US"]["bands"][0], "rate", "probability"),
    "ketoacidosis_resolution.yaml": lambda d: d.update(ph_min="acidic"),
    "statin_monitoring.yaml": lambda d: _rename(d["countries"]["US"]["step_up_ldl"][0], "ldl_mg_dl", "ldl_mgdl"),
}


def test_every_metabolic_reference_yaml_has_a_model() -> None:
    assert sorted(p.name for p in _DIR.glob("*.yaml")) == sorted(_MODELS)


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_shipped_file_validates(name: str) -> None:
    assert load_validated_yaml(_DIR / name, _MODELS[name]) == load_data_yaml(_DIR / name)


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_misspelled_top_level_key_raises(name: str) -> None:
    data = copy.deepcopy(load_data_yaml(_DIR / name))
    first = next(iter(data))
    _rename(data, first, first + "s")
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
