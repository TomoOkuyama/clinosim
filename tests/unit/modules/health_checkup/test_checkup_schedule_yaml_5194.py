"""Checkup participation, age and visit times are read from checkup_schedule.yaml and checked at load (Issue #5194)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml
from clinosim.modules.health_checkup import engine

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t.pop("participation_rate"),
        lambda t: t.update(participation_rate=1.5),
        lambda t: t.update(min_age_years="40"),
        lambda t: t["visit_times"].update(arrival="9am"),
        lambda t: t["visit_times"].pop("reported"),
    ],
)
def test_a_malformed_file_fails_at_load(change, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    table = load_data_yaml(engine._SCHEDULE_YAML)
    change(table)
    path = tmp_path / "checkup_schedule.yaml"
    path.write_text(yaml.safe_dump(table), encoding="utf-8")
    monkeypatch.setattr(engine, "_SCHEDULE_YAML", path)
    engine._schedule_file.cache_clear()
    with pytest.raises(ValidationError):
        engine._schedule_file()
    engine._schedule_file.cache_clear()


def test_a_missing_file_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(engine, "_SCHEDULE_YAML", tmp_path / "absent.yaml")
    engine._schedule_file.cache_clear()
    with pytest.raises(OSError):
        engine._schedule_file()
    engine._schedule_file.cache_clear()
