"""The admission renal holds and the vital-sign holds are owned by ``drug_safety``
(Issue #4207): the renal drug list sits in the module's ``reference_data``, the
readers of it and of the ``hold_conditions`` of ``chronic_medications.yaml`` are
``drug_safety`` functions, and the simulator neither defines them nor builds a
path to the YAML."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.modules.drug_safety.admission_holds import (
    RenalMedicationRules,
    metformin_admission_hold_threshold,
    renal_admission_hold_reason,
    renal_medication_rules,
)
from clinosim.modules.drug_safety.hold_conditions import hold_conditions
from clinosim.modules.drug_safety.vital_holds import apply_vital_holds, latest_vitals_at, mar_vital_hold_reason

pytestmark = pytest.mark.unit

_CLINOSIM = Path(__file__).resolve().parents[4] / "clinosim"
_YAML = _CLINOSIM / "modules" / "drug_safety" / "reference_data" / "renal_medication_rules.yaml"
_MOVED = {
    "hold_conditions",
    "_hold_conditions",
    "metformin_admission_hold_threshold",
    "RenalMedicationRules",
    "renal_medication_rules",
    "renal_admission_hold_reason",
    "mar_vital_hold_reason",
    "_LatestVitals",
    "latest_vitals_at",
    "apply_vital_holds",
}


def test_the_renal_yaml_lives_in_the_module_and_validates() -> None:
    assert _YAML.is_file()
    assert load_validated_yaml(_YAML, RenalMedicationRules) == load_data_yaml(_YAML)
    assert renal_medication_rules()["ibuprofen"] == "hold"
    assert renal_admission_hold_reason()


def test_the_renal_yaml_is_gone_from_the_simulator() -> None:
    assert not (_CLINOSIM / "simulator" / "reference_data" / "renal_medication_rules.yaml").exists()


def test_the_hold_conditions_reader_is_the_module_s() -> None:
    assert any(rule.get("field") == "systolic_bp" for rule in hold_conditions())
    assert metformin_admission_hold_threshold() > 0


def test_no_simulator_file_defines_a_moved_hold_source() -> None:
    defined: list[str] = []
    for path in sorted((_CLINOSIM / "simulator").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef | ast.ClassDef) and node.name in _MOVED:
                defined.append(f"{path.name}::{node.name}")
    assert not defined, defined


def test_the_moved_functions_are_the_module_s() -> None:
    for fn in (apply_vital_holds, latest_vitals_at, mar_vital_hold_reason, renal_medication_rules):
        assert fn.__module__.startswith("clinosim.modules.drug_safety."), fn
