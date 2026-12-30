"""The ED vital-sign offset is read from ed_arrival.yaml and checked at load (Issue #5194)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml
from clinosim.modules.triage import _triage_thresholds as triage

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t.pop("vital_signs_offset_minutes"),
        lambda t: t.update(vital_signs_offset_minutes=-1),
        lambda t: t.update(vital_signs_offset_minutes="5"),
        lambda t: t.update(extra=1),
    ],
)
def test_a_malformed_file_fails_at_load(change, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    table = load_data_yaml(triage._ED_ARRIVAL_YAML)
    change(table)
    path = tmp_path / "ed_arrival.yaml"
    path.write_text(yaml.safe_dump(table), encoding="utf-8")
    monkeypatch.setattr(triage, "_ED_ARRIVAL_YAML", path)
    triage._load_thresholds.cache_clear()
    with pytest.raises(ValidationError):
        triage._load_thresholds()
    triage._load_thresholds.cache_clear()


def test_a_missing_file_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(triage, "_ED_ARRIVAL_YAML", tmp_path / "absent.yaml")
    triage._load_thresholds.cache_clear()
    with pytest.raises(OSError):
        triage._load_thresholds()
    triage._load_thresholds.cache_clear()
