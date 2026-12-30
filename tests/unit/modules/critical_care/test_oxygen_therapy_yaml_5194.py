"""The oxygen device ladder is read from oxygen_therapy.yaml and checked at load (Issue #5194)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml
from clinosim.modules.critical_care import _oxygen_therapy_thresholds as oxygen

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t.pop("spo2_cap"),
        lambda t: t["severe"].update(flow_lpm=[10.0, 6.0]),
        lambda t: t["moderate"].pop("nasal_cannula_up_to_lpm"),
        lambda t: t.update(copd_spo2_cap=101.0),
    ],
)
def test_a_malformed_file_fails_at_load(change, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    table = load_data_yaml(oxygen._OXYGEN_YAML)
    change(table)
    path = tmp_path / "oxygen_therapy.yaml"
    path.write_text(yaml.safe_dump(table), encoding="utf-8")
    monkeypatch.setattr(oxygen, "_OXYGEN_YAML", path)
    oxygen._load_thresholds.cache_clear()
    with pytest.raises(ValidationError):
        oxygen._load_thresholds()
    oxygen._load_thresholds.cache_clear()


def test_a_missing_file_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(oxygen, "_OXYGEN_YAML", tmp_path / "absent.yaml")
    oxygen._load_thresholds.cache_clear()
    with pytest.raises(OSError):
        oxygen._load_thresholds()
    oxygen._load_thresholds.cache_clear()
