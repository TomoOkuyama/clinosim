"""The surgery, bedside-procedure and rehabilitation values are read from procedure_parameters.yaml and checked
at load (Issue #5186)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml
from clinosim.modules.procedure import _parameters as parameters

pytestmark = pytest.mark.unit


@pytest.fixture
def table() -> dict:
    return load_data_yaml(parameters._PARAMETERS_YAML)


@pytest.fixture
def fresh_cache():
    parameters.load_procedure_parameters.cache_clear()
    yield
    parameters.load_procedure_parameters.cache_clear()


def test_the_shipped_file_loads(fresh_cache) -> None:
    loaded = parameters.load_procedure_parameters()
    assert loaded.surgery.asa_class.base == 2
    assert loaded.bedside.severity_multiplier.severe == 1.3
    assert loaded.rehabilitation.phase_last_day.mid == 14


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t.pop("surgery"),
        lambda t: t["surgery"].pop("spinal_anesthesia_probability"),
        lambda t: t["surgery"].update(spinal_anesthesia_probability=1.5),
        lambda t: t["surgery"].update(minimum_duration_minutes="30"),
        lambda t: t["surgery"]["asa_class"].update(highest=1),
        lambda t: t["bedside"]["severity_multiplier"].update(critical=2.0),
        lambda t: t["bedside"]["default_duration_minutes"].pop("minimum"),
        lambda t: t["rehabilitation"]["phase_last_day"].update(mid=3),
        lambda t: t["rehabilitation"].update(session_start_hour=24),
    ],
)
def test_a_malformed_file_fails_at_load(
    table: dict, change, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fresh_cache
) -> None:
    change(table)
    path = tmp_path / "procedure_parameters.yaml"
    path.write_text(yaml.safe_dump(table), encoding="utf-8")
    monkeypatch.setattr(parameters, "_PARAMETERS_YAML", path)
    with pytest.raises(ValidationError):
        parameters.load_procedure_parameters()


def test_a_missing_file_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fresh_cache) -> None:
    monkeypatch.setattr(parameters, "_PARAMETERS_YAML", tmp_path / "absent.yaml")
    with pytest.raises(OSError):
        parameters.load_procedure_parameters()
