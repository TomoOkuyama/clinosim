"""The cut-offs behind condition names are read from condition_thresholds.yaml and checked at load (Issue #5194)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course import modifier_conditions as conditions

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t.pop("malnutrition_bmi_below"),
        lambda t: t.update(obesity_bmi_from="30"),
        lambda t: t["state_aliases"]["hyperglycemia"].update(variable="no_such_state"),
        lambda t: t["state_aliases"]["hyperglycemia"].update(operator="=="),
        lambda t: t["drug_classes"]["opioid"].update(names=["morphine"]),
    ],
)
def test_a_malformed_file_fails_at_load(change, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    table = load_data_yaml(conditions._THRESHOLDS_YAML)
    change(table)
    path = tmp_path / "condition_thresholds.yaml"
    path.write_text(yaml.safe_dump(table), encoding="utf-8")
    monkeypatch.setattr(conditions, "_THRESHOLDS_YAML", path)
    conditions.load_condition_thresholds.cache_clear()
    with pytest.raises(ValidationError):
        conditions.load_condition_thresholds()
    conditions.load_condition_thresholds.cache_clear()


def test_a_missing_file_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(conditions, "_THRESHOLDS_YAML", tmp_path / "absent.yaml")
    conditions.load_condition_thresholds.cache_clear()
    with pytest.raises(OSError):
        conditions.load_condition_thresholds()
    conditions.load_condition_thresholds.cache_clear()
