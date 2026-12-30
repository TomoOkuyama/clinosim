"""Readers of ``perfusion_status`` and their classes (Issues #4539, #4540, #4541).

``perfusion_status`` is a baseline-plus-offset variable. The acute readers read the
perfusion plus the chronic shortfall of the patient's baseline below the healthy
reference of their age (``perfusion_acute_reading``), so a chronic reduction is not
counted again; a patient whose baseline is in the healthy spread reads the level.
The guard test keeps every reader of the variable in the table of
``clinosim/modules/physiology/SPEC.md`` with the reading it uses.
"""

from __future__ import annotations

import ast
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from clinosim.modules.clinical_course.complication_risk_conditions import STATE_ALIASES
from clinosim.modules.device.engine import _evaluate_indications
from clinosim.modules.observation.avpu import avpu_from_state
from clinosim.modules.patient.activator import expected_reserve
from clinosim.modules.physiology.engine import (
    derive_vital_signs,
    initialize_state,
    perfusion_acute_reading,
    perfusion_healthy_reference,
)
from clinosim.simulator.discharge_gate import _check_discharge_ready, is_unsafe_for_home
from clinosim.simulator.vitals_pipeline import monitoring_tier
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.patient import BaselineVitals, ChronicCondition, PatientPhysiologicalProfile

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[4]
_SPEC = _ROOT / "clinosim" / "modules" / "physiology" / "SPEC.md"
_READING_FUNCTIONS = {
    "perfusion_acute_reading": "acute",
    "perfusion_relative_to_baseline": "own_baseline",
    "lactate_perfusion_deficit": "lactate_deficit",
}
_ALLOWED_READS = {
    "acute": {"acute", "own_baseline", "lactate_deficit"},
    "chronic": {"level"},
    "coupling": {"level", "acute", "own_baseline", "lactate_deficit"},
    "state": {"level"},
}


def _spec_rows() -> dict[tuple[str, str], str]:
    text = _SPEC.read_text(encoding="utf-8")
    section = text.split("### Readers of `perfusion_status`", 1)[1].split("\n### ", 1)[0]
    rows: dict[tuple[str, str], str] = {}
    for m in re.finditer(r"^\| `([^`]+::[^`]+)` \| (\w+) \| (\w+) \|", section, re.M):
        rows[(m.group(1), m.group(2))] = m.group(3)
    return rows


def _code_readers() -> set[tuple[str, str]]:
    """(``path::function``, reading) for every read of ``perfusion_status`` and every
    call of a reading function in ``clinosim/``, outside the reading functions."""
    found: set[tuple[str, str]] = set()
    for path in sorted((_ROOT / "clinosim").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        rel = path.relative_to(_ROOT).as_posix()
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or fn.name in _READING_FUNCTIONS:
                continue
            for node in ast.walk(fn):
                if (
                    isinstance(node, ast.Attribute)
                    and node.attr == "perfusion_status"
                    and isinstance(node.ctx, ast.Load)
                ):
                    found.add((f"{rel}::{fn.name}", "level"))
                if isinstance(node, ast.Call):
                    name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                    if name in _READING_FUNCTIONS:
                        found.add((f"{rel}::{fn.name}", _READING_FUNCTIONS[name]))
    return found


def test_every_perfusion_reader_is_classified_in_the_spec() -> None:
    rows = _spec_rows()
    code = _code_readers()
    spec_functions = {k for k in rows if not k[0].endswith("::STATE_ALIASES")}
    assert code - spec_functions == set(), "unlisted perfusion_status readers: add them to the physiology SPEC table"
    assert spec_functions - code == set(), "SPEC rows with no such reader in the code"


def test_each_class_reads_what_it_is_allowed_to() -> None:
    for (reader, reads), cls in _spec_rows().items():
        assert reads in _ALLOWED_READS[cls], (reader, reads, cls)


def test_the_complication_alias_reading_perfusion_is_listed() -> None:
    aliases = [name for name, (var, _op, _v) in STATE_ALIASES.items() if var == "perfusion_status"]
    assert aliases == ["cardiogenic_shock"]
    assert _spec_rows()[("clinosim/modules/clinical_course/complication_risk_conditions.py::STATE_ALIASES", "level")]


# --- the healthy reference ------------------------------------------------------------


def test_healthy_reference_is_the_mean_reserve_of_the_age() -> None:
    assert expected_reserve(0.0) == pytest.approx(30 / 32)
    assert expected_reserve(0.15) == pytest.approx(30 / 32 - 0.15)
    profile = PatientPhysiologicalProfile(cardiac_reserve=0.7, cardiac_reserve_expected=0.8)
    assert perfusion_healthy_reference(profile) == pytest.approx(0.8 * 0.8 + 0.2)


def test_without_an_expected_reserve_the_own_reserve_is_the_reference() -> None:
    profile = PatientPhysiologicalProfile(cardiac_reserve=0.7)
    assert perfusion_healthy_reference(profile) == pytest.approx(0.7 * 0.8 + 0.2)


def _state(reserve: float, expected: float, conditions: list[ChronicCondition] | None = None) -> PhysiologicalState:
    profile = PatientPhysiologicalProfile(cardiac_reserve=reserve, cardiac_reserve_expected=expected)
    return initialize_state(profile, conditions or [])


_HF = [ChronicCondition(code="I50.9", severity_score=0.8)]


def test_patient_in_the_healthy_spread_reads_the_level() -> None:
    below_mean = _state(0.75, 0.8)
    above_mean = _state(0.85, 0.8)
    # Below the mean of the age the shortfall is not chronic disease: the reading
    # is lifted to the reference; above the mean it is the level.
    assert perfusion_acute_reading(below_mean) == pytest.approx(below_mean.perfusion_healthy_reference)
    assert perfusion_acute_reading(above_mean) == pytest.approx(above_mean.perfusion_status)


def test_chronic_heart_failure_at_baseline_reads_the_healthy_reference() -> None:
    state = _state(0.8, 0.8, _HF)
    assert state.perfusion_baseline < state.perfusion_healthy_reference - 0.1
    assert perfusion_acute_reading(state) == pytest.approx(state.perfusion_healthy_reference)


def test_a_state_without_a_reference_reads_the_level() -> None:
    state = PhysiologicalState(perfusion_status=0.6, perfusion_baseline=0.7)
    assert perfusion_acute_reading(state) == 0.6


# --- acute readers: chronic patient at baseline, same acute drop -----------------------


def _pair(drop: float) -> tuple[PhysiologicalState, PhysiologicalState]:
    """A patient without and one with chronic heart failure, both ``drop`` below baseline."""
    healthy, chronic = _state(0.8, 0.8), _state(0.8, 0.8, _HF)
    for s in (healthy, chronic):
        s.perfusion_status = s.perfusion_baseline - drop
        s.volume_status = 0.0  # the comparison is about perfusion alone
        s.sodium_status = 0.0
    return healthy, chronic


def test_avpu_chronic_patient_at_baseline_is_alert() -> None:
    _, chronic = _pair(0.0)
    chronic.perfusion_status = 0.38  # a chronic level that read as hypoperfusion before
    chronic.perfusion_baseline = 0.38
    assert avpu_from_state(chronic, "acute_mi", 0, np.random.default_rng(1)) == "A"


@pytest.mark.parametrize("drop", [0.0, 0.25, 0.45, 0.6])
def test_avpu_same_acute_drop_same_level(drop: float) -> None:
    healthy, chronic = _pair(drop)
    assert avpu_from_state(chronic, "cerebral_infarction", 0, np.random.default_rng(7)) == avpu_from_state(
        healthy, "cerebral_infarction", 0, np.random.default_rng(7)
    )


@pytest.mark.parametrize("drop", [0.0, 0.2, 0.4, 0.6])
def test_monitoring_tier_same_acute_drop_same_tier(drop: float) -> None:
    healthy, chronic = _pair(drop)
    assert monitoring_tier(chronic, "bacterial_pneumonia", 5) == monitoring_tier(healthy, "bacterial_pneumonia", 5)


def _low_chronic() -> PhysiologicalState:
    """A stable patient whose chronic perfusion is below every acute threshold."""
    state = _state(0.8, 0.8, _HF)
    state.perfusion_baseline = state.perfusion_status = 0.45
    state.volume_status = 0.0
    state.sodium_status = 0.0
    return state


def test_monitoring_tier_chronic_patient_at_baseline_is_routine() -> None:
    assert monitoring_tier(_low_chronic(), "bacterial_pneumonia", 5) == "routine"


def test_discharge_gates_chronic_patient_at_baseline_is_safe() -> None:
    state = _low_chronic()
    assert not is_unsafe_for_home(state, None)
    state.perfusion_status = state.perfusion_baseline = 0.62  # reads 0.95 with the shortfall added back
    assert _check_discharge_ready(state, 10, "JP")


@pytest.mark.parametrize("drop", [0.0, 0.3, 0.5])
def test_discharge_gates_same_acute_drop_same_decision(drop: float) -> None:
    healthy, chronic = _pair(drop)
    assert is_unsafe_for_home(chronic, None) == is_unsafe_for_home(healthy, None)
    assert _check_discharge_ready(chronic, 10, "US") == _check_discharge_ready(healthy, 10, "US")


def test_device_hypoxia_chronic_patient_at_baseline_is_not_indicated() -> None:
    assert "hypoxia" not in _evaluate_indications(_low_chronic(), False, False)


@pytest.mark.parametrize("drop", [0.0, 0.3, 0.5])
def test_device_hypoxia_same_acute_drop_same_indication(drop: float) -> None:
    healthy, chronic = _pair(drop)
    assert ("hypoxia" in _evaluate_indications(chronic, False, False)) == (
        "hypoxia" in _evaluate_indications(healthy, False, False)
    )


@pytest.mark.parametrize("drop", [0.0, 0.2, 0.4])
def test_heart_rate_and_blood_pressure_same_acute_drop_same_vitals(drop: float) -> None:
    healthy, chronic = _pair(drop)
    baseline = BaselineVitals()
    at = datetime(2026, 1, 1, 8)
    a, b = derive_vital_signs(healthy, baseline, at), derive_vital_signs(chronic, baseline, at)
    for vital in ("heart_rate", "systolic_bp", "diastolic_bp"):
        assert a[vital] == b[vital], vital
