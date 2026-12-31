"""The spelling of a supportive order type (Issue #5360): lower-case words joined by ``_``, where a listed
abbreviation keeps its capitals, so a type is not written two ways."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

import clinosim
from clinosim.modules.disease.protocol_blocks import SupportiveItem
from clinosim.modules.order.engine import (
    _load_admission_order_sets,
    load_admission_care_supportive_types,
    validate_supportive_type,
)
from clinosim.modules.order.treatment_classifier import CARE_PLAN_TYPE_HINTS, MEDICATION_TYPE_HINTS

pytestmark = pytest.mark.unit

_ROOT = Path(clinosim.__file__).parent


def _supportive_types() -> set[str]:
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "supportive" and isinstance(value, list):
                    found.update(item["type"] for item in value if isinstance(item, dict) and "type" in item)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for path in sorted((_ROOT / "modules" / "disease" / "reference_data").glob("*.yaml")):
        walk(yaml.safe_load(path.read_text(encoding="utf-8")))
    return found


@pytest.mark.parametrize("value", ["fall_precautions", "IV_fluid", "NPO", "O2", "I_and_O", "large_bore_IV", "diet"])
def test_a_type_in_its_spelling_is_accepted(value: str):
    assert validate_supportive_type(value) == value


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("iv_fluid", "'IV' is written in capitals"),
        ("npo", "'NPO' is written in capitals"),
        ("Iv_fluid", "'IV' is written in capitals"),
        ("Fall_precautions", "write 'fall'"),
        ("IV_Fluid", "write 'fluid'"),
        ("IV fluid", "not words joined by '_'"),
        ("IV-fluid", "not words joined by '_'"),
    ],
)
def test_another_spelling_is_refused_with_the_spelling_to_write(value: str, message: str):
    with pytest.raises(ValueError, match=message):
        validate_supportive_type(value)


def test_a_protocol_line_is_checked_at_load():
    assert SupportiveItem(type="IV_fluid", detail="NS 80 mL/h").type == "IV_fluid"
    with pytest.raises(ValidationError, match="'IV' is written in capitals"):
        SupportiveItem(type="iv_fluid", detail="NS 80 mL/h")


def test_the_types_of_the_disease_files_have_one_spelling_each():
    types = _supportive_types()
    assert len(types) >= 60, "the walk found too few supportive lines; the key or the tree moved"
    assert len({value.lower() for value in types}) == len(types)
    for value in types:
        validate_supportive_type(value)


def test_the_lists_that_name_a_type_use_the_same_spelling():
    """A list compared with the type by exact text would silently stop matching in another spelling."""
    mixed = yaml.safe_load(
        (_ROOT / "simulator" / "reference_data" / "mixed_condition.yaml").read_text(encoding="utf-8")
    )
    named = (
        set(load_admission_care_supportive_types())
        | MEDICATION_TYPE_HINTS
        | CARE_PLAN_TYPE_HINTS
        | set(mixed["always_skipped_supportive_types"])
    )
    for value in sorted(named):
        validate_supportive_type(value)


def test_every_listed_abbreviation_is_used():
    words = {word for value in _supportive_types() for word in value.split("_")}
    unused = set(_load_admission_order_sets()["supportive_type_abbreviations"]) - words
    assert unused == set()
