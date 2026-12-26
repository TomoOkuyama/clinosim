"""The narrowed-therapy doses are read from narrow_dose.yaml and checked at load (Issue #5170)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from pydantic import ValidationError

from clinosim.modules.antibiotic import _narrow_dose_defaults as narrow

pytestmark = pytest.mark.unit


@pytest.fixture
def table() -> dict:
    return copy.deepcopy(narrow.load_narrow_dose_table())


def test_a_drug_without_a_row_gets_the_default_regimen() -> None:
    assert narrow.narrow_regimen("no_such_drug") == ("1g", "q12h")
    assert narrow.narrow_regimen("cefepime") == ("1g", "q8h")


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t.pop("default_regimen"),
        lambda t: t["narrow_dose"]["cefazolin"].pop("dose"),
        lambda t: t["narrow_dose"]["cefazolin"].update(frequency="q5h"),
        lambda t: t["narrow_dose"]["cefazolin"].update(route="IV"),
        lambda t: t["narrow_dose"].update(no_such_drug={"dose": "1g", "frequency": "q8h"}),
    ],
)
def test_a_malformed_table_fails(table: dict, change) -> None:
    change(table)
    with pytest.raises(ValidationError):
        narrow._NarrowDoseFile.model_validate(table)


def test_a_missing_file_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    narrow.load_narrow_dose_table.cache_clear()
    monkeypatch.setattr(narrow, "_NARROW_DOSE_YAML", tmp_path / "absent.yaml")
    with pytest.raises(OSError):
        narrow.load_narrow_dose_table()
    narrow.load_narrow_dose_table.cache_clear()


def test_a_ladder_drug_without_a_row_fails(monkeypatch: pytest.MonkeyPatch, table: dict) -> None:
    del table["narrow_dose"]["cefazolin"]
    narrow.load_narrow_dose_table.cache_clear()
    monkeypatch.setattr(narrow, "load_validated_yaml", lambda _path, _model: table)
    with pytest.raises(ValueError, match="cefazolin"):
        narrow.load_narrow_dose_table()
    narrow.load_narrow_dose_table.cache_clear()
