"""An operation is named by its id in the procedure catalog (Issue #5360): the ids are snake_case, a
protocol names its operation by one of them, and a description in its place stops the load."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

import clinosim
from clinosim.codes.procedures import catalog_procedure_types, procedure_type_display
from clinosim.modules.disease.protocol_blocks import ProcedureBlock

pytestmark = pytest.mark.unit

_DISEASES = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"
_SNAKE = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")


def _types(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        if isinstance(node.get("type"), str):
            found.append(node["type"])
        for value in node.values():
            found.extend(_types(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_types(item))
    return found


def test_every_catalog_id_is_snake_case():
    assert len(catalog_procedure_types()) >= 40
    for proc_type in sorted(catalog_procedure_types()):
        assert _SNAKE.fullmatch(proc_type), proc_type


def test_an_operation_is_displayed_by_its_catalog_name_not_its_id():
    assert procedure_type_display("total_knee_arthroplasty", "en") == "Total knee arthroplasty"
    assert procedure_type_display("craniotomy", "ja") == "開頭術"


def test_every_protocol_names_its_operation_by_a_catalog_id():
    named = 0
    for path in sorted(_DISEASES.glob("*.yaml")):
        block = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("procedure") or {}
        for proc_type in _types(block):
            named += 1
            assert proc_type in catalog_procedure_types(), f"{path.name}: {proc_type!r}"
    assert named >= 10, "the walk found too few operations; the key or the tree moved"


@pytest.mark.parametrize("written", ["ORIF or hemiarthroplasty", "Craniotomy", "complex hand surgery / replantation"])
def test_a_description_in_place_of_the_id_stops_the_load(written: str):
    with pytest.raises(ValidationError, match="not an id of the procedure catalog"):
        ProcedureBlock.model_validate({"type": written})


def test_an_alternative_is_checked_too():
    block = {
        "type": "orif",
        "alternatives": [
            {"type": "ORIF", "probability": 0.5, "procedure_mapping_key": "orif_femur"},
            {"type": "hemiarthroplasty", "procedure_mapping_key": "hemiarthroplasty_hip"},
        ],
    }
    with pytest.raises(ValidationError, match="not an id of the procedure catalog"):
        ProcedureBlock.model_validate(block)
