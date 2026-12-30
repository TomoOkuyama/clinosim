"""Simulator and procedure validators still reject an id with no disease / condition YAML."""

from __future__ import annotations

import dataclasses

import pytest
from pydantic import ValidationError

from clinosim.modules.procedure import engine as procedure_engine
from clinosim.simulator import diagnosis_rules

pytestmark = pytest.mark.unit


def test_diagnosis_rules_reject_an_unknown_day1_imaging_disease() -> None:
    rules = dataclasses.replace(diagnosis_rules._load_rules(), day1_imaging={"no_such_disease": ("CT",)})
    with pytest.raises(ValueError, match="unknown disease no_such_disease"):
        diagnosis_rules._check(rules)


def test_procedure_rule_rejects_an_unknown_id_and_accepts_disease_and_encounter_ids() -> None:
    with pytest.raises(ValidationError, match=r"unknown disease / ED condition ids \['no_such_disease'\]"):
        procedure_engine._Rule(diseases=["no_such_disease"], procedures={"central_line": 0.5})
    from clinosim.modules.disease import known_disease_ids
    from clinosim.modules.encounter import known_condition_ids

    for known in (known_disease_ids()[0], known_condition_ids()[0]):
        procedure_engine._Rule(diseases=[known], procedures={"central_line": 0.5})
