"""The diseases with imaging coverage are read from report_diseases.yaml and checked at load (Issue #4753)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.modules.imaging import engine

pytestmark = pytest.mark.unit

_SHIPPED = engine._REF_DIR / "report_diseases.yaml"


def test_the_shipped_list_is_the_supported_set() -> None:
    assert engine.SUPPORTED_IMAGING_DISEASES == frozenset(load_data_yaml(_SHIPPED)["report_diseases"])
    assert len(engine.SUPPORTED_IMAGING_DISEASES) == len(load_data_yaml(_SHIPPED)["report_diseases"])


@pytest.mark.parametrize(
    "content",
    [{}, {"report_diseases": []}, {"report_diseases": ["sepsis", "sepsis"]}, {"report_diseases": ["a"], "x": 1}],
)
def test_a_malformed_list_fails(content: dict, tmp_path: Path) -> None:
    path = tmp_path / "report_diseases.yaml"
    path.write_text(yaml.safe_dump(content), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_validated_yaml(path, engine._ReportDiseases)


def test_a_missing_file_fails(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        load_validated_yaml(tmp_path / "absent.yaml", engine._ReportDiseases)
