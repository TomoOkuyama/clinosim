"""The vasoactive dose-hold rule is owned by ``drug_safety`` (Issue #4209): its
YAML sits in the module's ``reference_data`` and is validated by an
``extra="forbid"`` model that rejects a misspelled, stray or unknown key."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.modules.drug_safety.vasoactive_hold import VasoactiveHoldRules, load_vasoactive_hold_rules

pytestmark = pytest.mark.unit

_YAML = (
    Path(__file__).resolve().parents[4]
    / "clinosim"
    / "modules"
    / "drug_safety"
    / "reference_data"
    / "vasoactive_hold.yaml"
)


def test_the_yaml_lives_in_the_module_and_validates() -> None:
    assert _YAML.is_file()
    assert load_validated_yaml(_YAML, VasoactiveHoldRules) == load_data_yaml(_YAML)
    assert load_vasoactive_hold_rules().reason


def test_the_yaml_is_gone_from_the_simulator() -> None:
    assert not (_YAML.parents[3] / "simulator" / "reference_data" / "vasoactive_hold.yaml").exists()


def _mutations() -> list[Any]:
    def misspelled_top(d: dict[str, Any]) -> None:
        d["trigger_classe"] = d.pop("trigger_classes")

    def stray(d: dict[str, Any]) -> None:
        d["extra_section"] = {}

    def unknown_class(d: dict[str, Any]) -> None:
        d["held_classes"].append("antihypertensives")

    return [misspelled_top, stray, unknown_class]


@pytest.mark.parametrize("mutate", _mutations())
def test_a_bad_file_is_rejected(mutate: Any) -> None:
    data = copy.deepcopy(load_data_yaml(_YAML))
    mutate(data)
    with pytest.raises(ValidationError):
        VasoactiveHoldRules.model_validate(data)
