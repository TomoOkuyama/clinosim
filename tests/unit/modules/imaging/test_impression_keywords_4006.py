"""The imaging module loads its impression keyword vocabulary for the FHIR diagnostic-report builder."""

from __future__ import annotations

from pathlib import Path

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.modules.imaging import engine
from clinosim.modules.imaging.engine import imaging_impression_keywords

pytestmark = pytest.mark.unit


def test_the_loader_returns_the_yaml_phrases_in_file_order() -> None:
    raw = load_data_yaml(Path(engine.__file__).resolve().parent / "reference_data" / "imaging-impression-keywords.yaml")
    assert imaging_impression_keywords() == {"normal": tuple(raw["normal"]), "abnormal": tuple(raw["abnormal"])}
    assert imaging_impression_keywords()["normal"]
    assert imaging_impression_keywords()["abnormal"]


def test_the_diagnostic_report_builder_reads_through_the_loader() -> None:
    from clinosim.modules.output.fhir_r4.labs import diagnostic_report

    assert diagnostic_report._imaging_normal_impression_patterns() == imaging_impression_keywords()["normal"]
    assert diagnostic_report._imaging_abnormal_impression_patterns() == imaging_impression_keywords()["abnormal"]
