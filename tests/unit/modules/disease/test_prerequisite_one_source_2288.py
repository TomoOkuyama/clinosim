"""Prerequisite chronic conditions are defined once, per locale (Issue #2288).

The prerequisite conditions of a disease are read from
``locale/<cc>/demographics.yaml`` ``disease_incidence``. Since Issue #4483 a
disease YAML has no ``incidence`` block at all, so no copy can drift from them.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from clinosim.modules.disease.protocol import DiseaseProtocol

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "path", sorted(Path("clinosim/modules/disease/reference_data").glob("*.yaml")), ids=lambda p: p.stem
)
def test_disease_yamls_carry_no_prerequisite(path: Path) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    assert "incidence" not in data
    assert "prerequisite_condition" not in (data.get("planned", {}).get("incidence") or {})


def test_loader_rejects_a_prerequisite_in_the_disease_yaml() -> None:
    with pytest.raises(ValidationError, match="incidence"):
        DiseaseProtocol(disease_id="x", icd_codes={}, severity={}, incidence={"prerequisite_condition": "F20"})
