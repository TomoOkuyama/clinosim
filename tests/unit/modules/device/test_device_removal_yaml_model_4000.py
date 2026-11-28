"""The device removal reference YAML is validated by a model that rejects unknown
keys, nested ones included (Issues #2956, #4000)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.modules.device.device_removal import DeviceRemovalRules

pytestmark = pytest.mark.unit

_FILE = (
    Path(__file__).resolve().parents[4] / "clinosim" / "modules" / "device" / "reference_data" / "device_removal.yaml"
)


def _rename(d: dict[str, Any], old: str, new: str) -> None:
    d[new] = d.pop(old)


def test_shipped_file_validates() -> None:
    assert load_validated_yaml(_FILE, DeviceRemovalRules) == load_data_yaml(_FILE)


def test_misspelled_top_level_key_raises() -> None:
    data = copy.deepcopy(load_data_yaml(_FILE))
    first = next(iter(data))
    data[first + "s"] = data.pop(first)
    with pytest.raises(ValidationError):
        DeviceRemovalRules.model_validate(data)


def test_misspelled_nested_key_raises() -> None:
    data = copy.deepcopy(load_data_yaml(_FILE))
    _rename(data["kinds"]["cvc"]["indications"]["hemodynamic_monitoring"], "anchor", "ancor")
    with pytest.raises(ValidationError):
        DeviceRemovalRules.model_validate(data)


def test_stray_top_level_section_raises() -> None:
    data = copy.deepcopy(load_data_yaml(_FILE))
    data["extra_section"] = {}
    with pytest.raises(ValidationError):
        DeviceRemovalRules.model_validate(data)
