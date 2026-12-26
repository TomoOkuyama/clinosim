"""Every simulator reference YAML is validated by a model that rejects unknown
keys, nested ones included (Issue #2956)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.simulator._parameters import (
    _DailyLoop,
    _DischargeGate,
    _EdWorkflow,
    _OutpatientVisit,
    _StayFile,
    _VitalsSchedule,
)
from clinosim.simulator.adl_ceiling import AdlCeilingRules
from clinosim.simulator.diagnosis_rules import DiagnosisRulesFile
from clinosim.simulator.golden_tokens import OwnerTextPolicy
from clinosim.simulator.helpers import ChronicPropagationRules
from clinosim.simulator.implied_chronic import ImpliedChronicPrevalence
from clinosim.simulator.mixed_condition import MixedConditionRules
from clinosim.simulator.oral_intake import OralIntakeRules
from clinosim.simulator.outpatient_order_timing import OutpatientOrderTiming
from clinosim.simulator.rehab_courses import RehabCoursesFile
from clinosim.simulator.sleep_study import SleepStudyRules
from clinosim.simulator.stroke_onset import StrokeOnsetRules
from clinosim.simulator.vasoactive_support import VasoactiveWeaningRules
from clinosim.simulator.vasopressor_initiation import VasopressorInitiationRules

pytestmark = pytest.mark.unit

_DIR = Path(__file__).resolve().parents[3] / "clinosim" / "simulator" / "reference_data"

_MODELS: dict[str, type[BaseModel]] = {
    "adl_functional_ceilings.yaml": AdlCeilingRules,
    "chronic_propagation.yaml": ChronicPropagationRules,
    "daily_loop.yaml": _DailyLoop,
    "diagnosis_rules.yaml": DiagnosisRulesFile,
    "discharge_gate.yaml": _DischargeGate,
    "ed_workflow.yaml": _EdWorkflow,
    "implied_chronic_prevalence.yaml": ImpliedChronicPrevalence,
    "mixed_condition.yaml": MixedConditionRules,
    "owner_text_policy.yaml": OwnerTextPolicy,
    "oral_intake.yaml": OralIntakeRules,
    "outpatient_order_timing.yaml": OutpatientOrderTiming,
    "outpatient_visit.yaml": _OutpatientVisit,
    "post_discharge_rehab.yaml": RehabCoursesFile,
    "sleep_study.yaml": SleepStudyRules,
    "stay.yaml": _StayFile,
    "stroke_onset_to_arrival.yaml": StrokeOnsetRules,
    "vasoactive_weaning.yaml": VasoactiveWeaningRules,
    "vasopressor_initiation.yaml": VasopressorInitiationRules,
    "vitals_schedule.yaml": _VitalsSchedule,
}


def _rename(d: dict[str, Any], old: str, new: str) -> None:
    d[new] = d.pop(old)


def test_every_simulator_reference_yaml_has_a_model() -> None:
    assert sorted(p.name for p in _DIR.glob("*.yaml")) == sorted(_MODELS)


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_shipped_file_validates(name: str) -> None:
    assert load_validated_yaml(_DIR / name, _MODELS[name]) == load_data_yaml(_DIR / name)


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_misspelled_top_level_key_raises(name: str) -> None:
    data = copy.deepcopy(load_data_yaml(_DIR / name))
    first = next(iter(data))
    _rename(data, first, first + "s")
    with pytest.raises(ValidationError):
        _MODELS[name].model_validate(data)


def _stray_top_level_key(data: dict[str, Any]) -> None:
    data["extra_section"] = {}


# A misspelled (or misshapen) entry below the top level. Files whose sections
# are plain lists or maps of scalars get a malformed nested value instead.
_NESTED: dict[str, Callable[[dict[str, Any]], None]] = {
    "adl_functional_ceilings.yaml": lambda d: d["conditions"][0].update(stage_atribute="x"),
    "chronic_propagation.yaml": lambda d: d["chronic_propagatable"].append("E11.9"),
    "daily_loop.yaml": lambda d: d["diet"].update(soft_abve=0.2),
    "diagnosis_rules.yaml": lambda d: _rename(d["unknown_condition_codes"]["default"], "admission", "admision"),
    "discharge_gate.yaml": lambda d: d["discharge"].update(anemia_belo=0.6),
    "ed_workflow.yaml": lambda d: d["lab"]["order_offset_minutes"].update(std=5.0),
    "implied_chronic_prevalence.yaml": lambda d: d["prevalence"]["cerebral_infarction"].update(I48=1.5),
    "mixed_condition.yaml": lambda d: d.update(recovery_days={"days": 1}),
    "oral_intake.yaml": lambda d: d.update(npo_consciousness_levels=["X"]),
    "owner_text_policy.yaml": lambda d: d.update(min_length_japanese=0),
    "outpatient_order_timing.yaml": lambda d: d.update(max_fraction_of_visit=1.5),
    "outpatient_visit.yaml": lambda d: d.update(procedure_default_minutes={"minutes": 15}),
    "post_discharge_rehab.yaml": lambda d: d["courses"]["acute_mi"].update(participaton=0.2),
    "sleep_study.yaml": lambda d: d.update(abnormal_from="high"),
    "stay.yaml": lambda d: d["urgent_admission_hour"].update(meen=14.0),
    "stroke_onset_to_arrival.yaml": lambda d: d["countries"]["us"].update(median_minute=155),
    "vasoactive_weaning.yaml": lambda d: d.update(stable_hours={"hours": 24}),
    "vasopressor_initiation.yaml": lambda d: d["fluid_drug_ids"].append({"drug": "normal_saline"}),
    "vitals_schedule.yaml": lambda d: d["days"].update(early_day=2),
}


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_misspelled_nested_key_raises(name: str) -> None:
    data = copy.deepcopy(load_data_yaml(_DIR / name))
    _NESTED[name](data)
    with pytest.raises(ValidationError):
        _MODELS[name].model_validate(data)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: _rename(d["visit_purpose_codes"], "fallback", "fallbak"),
        lambda d: d["visit_purpose_codes"]["by_visit_type"]["pediatric_visit"].update(by_vist={}),
        lambda d: _rename(d["differential_findings"]["labs"]["CRP"], "above", "abov"),
        lambda d: d["differential_findings"].update(day2_imaging={}),
        lambda d: d["unknown_condition_codes"]["by_pattern"]["fever_unknown"].update(resolved="R50.9"),
    ],
)
def test_diagnosis_rules_nested_typos_raise(mutate: Callable[[dict[str, Any]], None]) -> None:
    data = copy.deepcopy(load_data_yaml(_DIR / "diagnosis_rules.yaml"))
    mutate(data)
    with pytest.raises(ValidationError):
        DiagnosisRulesFile.model_validate(data)


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_stray_top_level_section_raises(name: str) -> None:
    data = copy.deepcopy(load_data_yaml(_DIR / name))
    _stray_top_level_key(data)
    with pytest.raises(ValidationError):
        _MODELS[name].model_validate(data)
