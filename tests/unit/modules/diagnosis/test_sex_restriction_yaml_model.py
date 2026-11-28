"""The ICD-10 sex-restriction table is validated by a model that rejects unknown
keys, nested ones included (Issue #2956; moved with the file to the diagnosis
module, Issue #3996)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.modules.diagnosis.sex_gating import SexRestrictionRules

pytestmark = pytest.mark.unit

_PATH = (
    Path(__file__).resolve().parents[4]
    / "clinosim"
    / "modules"
    / "diagnosis"
    / "reference_data"
    / "icd10_sex_restrictions.yaml"
)


def test_shipped_file_validates() -> None:
    assert load_validated_yaml(_PATH, SexRestrictionRules) == load_data_yaml(_PATH)


def test_misspelled_top_level_key_raises() -> None:
    data = copy.deepcopy(load_data_yaml(_PATH))
    first = next(iter(data))
    data[first + "s"] = data.pop(first)
    with pytest.raises(ValidationError):
        SexRestrictionRules.model_validate(data)


def test_misspelled_nested_value_raises() -> None:
    data = copy.deepcopy(load_data_yaml(_PATH))
    data["male_only"].append({"code": "N40"})
    with pytest.raises(ValidationError):
        SexRestrictionRules.model_validate(data)


def test_stray_top_level_section_raises() -> None:
    data: dict[str, Any] = copy.deepcopy(load_data_yaml(_PATH))
    data["extra_section"] = {}
    with pytest.raises(ValidationError):
        SexRestrictionRules.model_validate(data)


def test_sex_restrictions_reject_a_code_locked_to_both_sexes() -> None:
    data = copy.deepcopy(load_data_yaml(_PATH))
    data["female_only"].append(data["male_only"][0])
    with pytest.raises(ValidationError, match="locked to both sexes"):
        SexRestrictionRules.model_validate(data)
