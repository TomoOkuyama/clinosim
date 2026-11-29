"""Document reference-data models still reject a disease id that has no disease YAML."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml
from clinosim.modules.document import reference_data_loaders as loaders
from clinosim.modules.document.narrative import _narrative_interpretation_thresholds as thresholds
from clinosim.modules.document.narrative import _progress_symptoms as symptoms

pytestmark = pytest.mark.unit

_REF = Path(loaders.__file__).resolve().parent / "reference_data"


def test_disease_exam_rejects_an_unknown_disease() -> None:
    raw = copy.deepcopy(load_data_yaml(_REF / "disease_exam.yaml"))
    raw["diseases"]["no_such_disease"] = copy.deepcopy(next(iter(raw["diseases"].values())))
    with pytest.raises(ValidationError, match=r"disease_exam.yaml: unknown disease ids \['no_such_disease'\]"):
        loaders.DiseaseExam.model_validate(raw)


def test_progress_symptoms_rejects_an_unknown_disease() -> None:
    raw = copy.deepcopy(load_data_yaml(symptoms._YAML))
    raw["respiratory"]["diseases"].append("no_such_disease")
    with pytest.raises(ValidationError, match=r"progress_symptoms.yaml: unknown disease ids \['no_such_disease'\]"):
        symptoms.ProgressSymptomRules.model_validate(raw)


def test_progress_vitals_rejects_an_unknown_disease() -> None:
    raw = copy.deepcopy(load_data_yaml(thresholds._PROGRESS_VITALS_YAML))
    raw["pain_sites"]["no_such_disease"] = {"en": "chest"}
    with pytest.raises(ValidationError, match=r"progress_vitals.yaml: unknown disease ids \['no_such_disease'\]"):
        thresholds.ProgressVitalsRules.model_validate(raw)
