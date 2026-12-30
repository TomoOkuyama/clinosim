"""The BMI, HbA1c and nutrition numbers of note wording are read from narrative_interpretation.yaml and checked at
load (Issue #5194).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml
from clinosim.modules.document.narrative import _narrative_interpretation_thresholds as interpretation

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t["countries"]["jp"].pop("hba1c"),
        lambda t: t["countries"].pop("us"),
        lambda t: t["countries"]["us"]["bmi"].update(obese_from=20.0),
        lambda t: t["countries"]["jp"]["bmi"].update(obese_grade_2_from=25.0),
        lambda t: t["countries"]["jp"]["hba1c"].update(diabetes_from=5.0),
        lambda t: t["nutrition_care_plan"].update(protein_g_per_kg=0.0),
    ],
)
def test_a_malformed_file_fails_at_load(change, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    table = load_data_yaml(interpretation._INTERPRETATION_YAML)
    change(table)
    path = tmp_path / "narrative_interpretation.yaml"
    path.write_text(yaml.safe_dump(table), encoding="utf-8")
    monkeypatch.setattr(interpretation, "_INTERPRETATION_YAML", path)
    interpretation._load_interpretation.cache_clear()
    with pytest.raises(ValidationError):
        interpretation._load_interpretation()
    interpretation._load_interpretation.cache_clear()


def test_a_missing_file_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(interpretation, "_INTERPRETATION_YAML", tmp_path / "absent.yaml")
    interpretation._load_interpretation.cache_clear()
    with pytest.raises(OSError):
        interpretation._load_interpretation()
    interpretation._load_interpretation.cache_clear()


def test_each_country_has_its_own_obesity_and_prediabetes_cut_offs() -> None:
    assert interpretation.interpretation_bands("US").bmi.obese_from == 30.0
    assert interpretation.interpretation_bands("JP").bmi.obese_from == 25.0
    assert interpretation.interpretation_bands("US").hba1c.borderline_from == 5.7
    assert interpretation.interpretation_bands("JP").hba1c.borderline_from == 5.6


@pytest.mark.parametrize(("bmi", "us", "jp"), [(24.9, "normal", "normal"), (25.0, "overweight", "obese")])
def test_bmi_25_is_obese_in_japan_only(bmi: float, us: str, jp: str) -> None:
    assert (interpretation.bmi_band(bmi, "US"), interpretation.bmi_band(bmi, "JP")) == (us, jp)
