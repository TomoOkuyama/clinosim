"""The hospital configuration model rejects what the old hand-written check let through (Issue #4496)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from clinosim.simulator._setup import _load_hospital_ops

pytestmark = pytest.mark.unit

_CONFIG_DIR = Path(__file__).resolve().parents[4] / "clinosim" / "config"
_SHIPPED = sorted(_CONFIG_DIR.glob("hospital_*.yaml"))


def _write(tmp_path: Path, data: dict[str, Any]) -> Path:
    path = tmp_path / "hospital_custom.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def _shipped(name: str = "hospital_large.yaml") -> dict[str, Any]:
    return copy.deepcopy(yaml.safe_load((_CONFIG_DIR / name).read_text(encoding="utf-8")))


def test_there_are_three_shipped_configs() -> None:
    assert [p.name for p in _SHIPPED] == ["hospital_large.yaml", "hospital_operations.yaml", "hospital_small.yaml"]


@pytest.mark.parametrize("path", _SHIPPED, ids=lambda p: p.name)
def test_loader_returns_the_file_content_unchanged(path: Path) -> None:
    assert _load_hospital_ops(str(path)) == yaml.safe_load(path.read_text(encoding="utf-8"))


def test_unknown_top_level_key_fails_naming_file_and_key(tmp_path: Path) -> None:
    data = _shipped()
    data["wardz"] = {"internal_medicine": ["4E"]}
    path = _write(tmp_path, data)
    with pytest.raises(ValidationError) as err:
        _load_hospital_ops(str(path))
    text = "\n".join([str(err.value), *getattr(err.value, "__notes__", [])])
    assert str(path) in text
    assert "wardz" in text


@pytest.mark.parametrize(
    ("section", "path_in_section"),
    [
        ("resource_capacity", ()),
        ("staffing", ()),
        ("staffing", ("day",)),
        ("imaging", ()),
        ("perinatal_wards", ()),
        ("delay_limits", ("lab",)),
        ("delay_limits", ("lab", "max_delay_minutes")),
        ("daily_patterns", ("morning_lab_rush",)),
        ("reporting_time", ()),
    ],
)
def test_unknown_nested_key_fails(tmp_path: Path, section: str, path_in_section: tuple[str, ...]) -> None:
    data = _shipped()
    node = data[section]
    for step in path_in_section:
        node = node[step]
    node["misspelt_key"] = 1
    with pytest.raises(ValidationError, match="misspelt_key"):
        _load_hospital_ops(str(_write(tmp_path, data)))


def test_wrong_type_fails_naming_the_key(tmp_path: Path) -> None:
    data = _shipped()
    data["resource_capacity"]["ct_scanners"] = "many"
    with pytest.raises(ValidationError, match="ct_scanners"):
        _load_hospital_ops(str(_write(tmp_path, data)))


def test_cross_field_errors_keep_their_messages(tmp_path: Path) -> None:
    data = _shipped()
    data["ward_capacity"]["4E"] += 5
    with pytest.raises(ValidationError, match="not 236 beds"):
        _load_hospital_ops(str(_write(tmp_path, data)))
    data = _shipped()
    del data["wards"]
    with pytest.raises(ValidationError, match="wards"):
        _load_hospital_ops(str(_write(tmp_path, data)))


def test_default_loader_validates_the_default_file() -> None:
    from clinosim.modules.facility.hospital_state import load_hospital_operations

    assert load_hospital_operations() == yaml.safe_load((_CONFIG_DIR / "hospital_operations.yaml").read_text())
