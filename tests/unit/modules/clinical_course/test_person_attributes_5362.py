"""The declared person attributes are what the code reads: their condition names are registered from the
declarations, a ``by`` table may name the ones with levels, the population draws a by-sex table from them, and an
attribute no decision point reads fails (``docs/design-guides/person-attributes-spec.md``, Issue #5362)."""

from __future__ import annotations

import json
import shutil
import sys
from dataclasses import fields as dataclass_fields
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import clinosim
from clinosim.locale.loader import load_demographics
from clinosim.modules.clinical_course import person_attributes as pa
from clinosim.modules.clinical_course.engine import RISK_FACTOR_PREDICATES
from clinosim.modules.clinical_course.modifier_conditions import (
    ARCHETYPE_MODIFIER_PREDICATES,
    SEVERITY_MODIFIER_PREDICATES,
    SEVERITY_PLANNED_COMPARISON_VARS,
    evaluate_person_condition,
)
from clinosim.modules.clinical_course.predicates import PLANNED
from clinosim.modules.clinical_course.risk_factors import PERSON_CATEGORIES
from clinosim.modules.population import engine as population_engine
from clinosim.modules.population._population_workflow_thresholds import LEGAL_ADULT_AGE
from clinosim.modules.population.attributes import category_probabilities, sample_category
from clinosim.simulator import cli
from clinosim.simulator.attribute_check import check_person_attributes, cohort_indicators, condition_names_of
from clinosim.types.patient import PatientProfile
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

_ROOT = Path(clinosim.__file__).parent.parent
_SPECS = ("docs/design-guides/person-attributes-spec.md", "docs/design-guides/person-attributes-spec.ja.md")
_MAX_PLANNED_PERSON_NAMES = 28
_MAX_PLANNED_STAY_NAMES = 104


def _attributes() -> dict[str, pa.PersonAttribute]:
    return pa.load_person_attributes()


def _field_names(record_type: type) -> set[str]:
    if hasattr(record_type, "model_fields"):
        return set(record_type.model_fields)
    return {f.name for f in dataclass_fields(record_type)}


def test_the_shipped_declarations_hold() -> None:
    assert sorted(_attributes()) == ["alcohol_use", "bmi", "marital_status", "occupation", "smoking_status"]
    assert check_person_attributes() == []


def test_every_attribute_is_a_field_of_the_person_and_of_the_patient() -> None:
    for attribute in _attributes().values():
        assert attribute.field in _field_names(PersonRecord), attribute.id
        assert attribute.field in _field_names(PatientProfile), attribute.id


def test_an_attribute_without_a_decision_point_does_not_load() -> None:
    content = _attributes()["marital_status"].model_dump()
    content["acts_on"] = []
    with pytest.raises(ValueError, match="an attribute no decision point reads is drawn for nothing"):
        pa.PersonAttribute.model_validate(content)
    content["acts_on"] = [{"decision_point": "bedside", "through": "condition", "description": "x"}]
    with pytest.raises(ValueError, match="'bedside' is not a decision point"):
        pa.PersonAttribute.model_validate(content)


def _with_acts_on(attribute_id: str, **entry: str) -> dict[str, pa.PersonAttribute]:
    acts_on = [pa.ActsOn(description="for the test", **entry)]  # type: ignore[arg-type]
    return {attribute_id: _attributes()[attribute_id].model_copy(update={"acts_on": acts_on})}


def test_an_acts_on_line_no_file_backs_is_a_fault() -> None:
    # marital status declares no condition name, so no severity list can name it
    faults = check_person_attributes(_with_acts_on("marital_status", decision_point="severity", through="condition"))
    assert faults == [
        "marital_status.yaml: acts_on: no file of severity names a condition of this attribute (it declares none)"
    ]
    # smoking_current is written in a severity list, not in a yearly-onset file
    faults = check_person_attributes(
        _with_acts_on("smoking_status", decision_point="chronic_onset", through="condition")
    )
    assert faults == [
        "smoking_status.yaml: acts_on: no file of chronic_onset names a condition of this attribute (smoking_current)"
    ]
    faults = check_person_attributes(_with_acts_on("alcohol_use", decision_point="acute_incidence", through="by"))
    assert faults == ["alcohol_use.yaml: acts_on: no risk_factors list of acute_incidence has 'by: alcohol_use'"]
    faults = check_person_attributes(
        _with_acts_on(
            "occupation",
            decision_point="adl_ceiling",
            through="own_table",
            read_in="clinosim/simulator/adl_ceiling.py",
        )
    )
    assert faults == ["occupation.yaml: acts_on: clinosim/simulator/adl_ceiling.py does not read 'occupation'"]


def test_the_condition_names_are_registered_from_the_declarations() -> None:
    for attribute in _attributes().values():
        for condition in attribute.conditions:
            predicate = SEVERITY_MODIFIER_PREDICATES.resolve(condition.name)
            assert predicate is not None and predicate.kind == attribute.id
            assert ARCHETYPE_MODIFIER_PREDICATES.resolve(condition.name) is not None
            assert RISK_FACTOR_PREDICATES.resolve(condition.name) is not None

    def holds(name: str, **values: object) -> bool:
        return evaluate_person_condition(name, SimpleNamespace(chronic_conditions=[], age=50, **values))

    assert holds("smoking_current", smoking_status="current")
    assert not holds("smoking_current", smoking_status="former")
    assert holds("obesity", bmi=30.0) and not holds("obesity", bmi=29.9)
    assert holds("malnutrition", bmi=18.4) and not holds("malnutrition", bmi=18.5)
    assert not holds("malnutrition", bmi=0.0)  # an unknown BMI is not a low one


def test_a_level_condition_is_named_by_the_rule(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = Path(pa.__file__).parent / "reference_data" / "person_attributes" / "smoking_status.yaml"
    text = source.read_text(encoding="utf-8")
    assert "name: smoking_current" in text
    (tmp_path / "smoking_status.yaml").write_text(
        text.replace("name: smoking_current", "name: smoker"), encoding="utf-8"
    )
    monkeypatch.setattr(pa, "_DIR", tmp_path)
    with pytest.raises(ValueError, match="smoking_status.yaml: conditions: 'smoker' is written 'smoking_current'"):
        pa.load_person_attributes.__wrapped__()
    shutil.copy(source, tmp_path / "tobacco.yaml")
    (tmp_path / "smoking_status.yaml").unlink()
    with pytest.raises(ValueError, match="tobacco.yaml: id: 'smoking_status' is not the file name"):
        pa.load_person_attributes.__wrapped__()


def test_a_by_table_may_name_every_attribute_with_levels() -> None:
    with_levels = {a.id for a in _attributes().values() if a.value_type == pa.CATEGORY}
    assert set(PERSON_CATEGORIES) == with_levels == {"alcohol_use", "marital_status", "occupation", "smoking_status"}
    person = SimpleNamespace(alcohol_use="heavy", marital_status="W", occupation="retired", smoking_status="never")
    assert {name: read(person) for name, read in PERSON_CATEGORIES.items()} == {
        "alcohol_use": "heavy",
        "marital_status": "W",
        "occupation": "retired",
        "smoking_status": "never",
    }


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_by_sex_attribute_is_drawn_as_its_declaration_says(country: str) -> None:
    demo = load_demographics(country)
    for attribute_id, key in (("smoking_status", "smoking"), ("alcohol_use", "alcohol")):
        declared = _attributes()[attribute_id].distribution
        assert declared.min_age == LEGAL_ADULT_AGE
        minor = np.random.default_rng(7)
        assert sample_category(attribute_id, demo, "M", LEGAL_ADULT_AGE - 1, minor) == declared.level_below_min_age
        assert minor.random() == np.random.default_rng(7).random()  # nothing was drawn for the minor
        for sex in ("M", "F"):
            table = demo["lifestyle_distribution"][key][sex]
            levels, weights = list(table), np.array(list(table.values()), dtype=float)
            expected = str(np.random.default_rng(11).choice(levels, p=weights / weights.sum()))
            assert sample_category(attribute_id, demo, sex, 40, np.random.default_rng(11)) == expected
            probabilities = category_probabilities(attribute_id, demo, sex, 40)
            assert probabilities == pytest.approx({level: table[level] / weights.sum() for level in levels})
        # a country file without the table: the fallback of the declaration
        assert category_probabilities(attribute_id, {}, "F", 40) == declared.fallback
        assert sample_category(attribute_id, {}, "F", 40, np.random.default_rng(3)) in declared.fallback


def test_a_level_brings_its_chronic_code_and_the_names_that_test_it() -> None:
    assert pa.derived_icd_code("smoking_status", "current") == "F17.210"
    assert pa.derived_icd_code("alcohol_use", "heavy") == "F10.20"
    assert pa.derived_icd_code("alcohol_use", "social") is None
    conditions: list[str] = []
    population_engine._add_derived_conditions(conditions, "current", "heavy")
    assert conditions == ["F17.210", "F10.20"]
    assert condition_names_of(_attributes()["alcohol_use"]) == {"alcohol_dependence"}
    assert condition_names_of(_attributes()["bmi"]) == {"obesity", "malnutrition"}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_occupation_a_person_can_get_is_a_declared_level(country: str) -> None:
    levels = set(_attributes()["occupation"].levels)
    assert population_engine._OCCUPATIONS_BY_AGE <= levels
    assert set(load_demographics(country)["occupation_distribution"]["working_age"]) <= levels


def test_the_number_of_planned_condition_names_only_falls() -> None:
    """A planned name is accepted and never holds. A total may fall (a name becomes real when the attribute or
    the finding behind it exists); a rise means a disease file names something nothing stands behind. Lower the
    constant when a total falls."""
    of_a_person = set(SEVERITY_MODIFIER_PREDICATES.names_of_kind(PLANNED)) | set(SEVERITY_PLANNED_COMPARISON_VARS)
    assert ARCHETYPE_MODIFIER_PREDICATES.names_of_kind(PLANNED) == frozenset()
    assert len(of_a_person) <= _MAX_PLANNED_PERSON_NAMES, sorted(of_a_person)
    of_a_stay = set(RISK_FACTOR_PREDICATES.names_of_kind(PLANNED))
    assert len(of_a_stay) <= _MAX_PLANNED_STAY_NAMES, sorted(of_a_stay)


def _cif_json(patient_id: str, smoking: str, codes: list[str], diagnosis: str, severity: str) -> dict[str, object]:
    return {
        "patient": {
            "patient_id": patient_id,
            "age": 60,
            "smoking_status": smoking,
            "bmi": 31.0 if smoking == "current" else 22.0,
            "chronic_conditions": [{"code": code} for code in codes],
        },
        "encounters": [{"encounter_type": "inpatient", "severity": severity, "discharge_disposition": "home"}],
        "clinical_diagnosis": {"discharge_diagnosis_code": diagnosis},
        "deceased": False,
    }


def test_the_cohort_indicators_count_per_level(tmp_path: Path) -> None:
    patients = tmp_path / "cif" / "structural" / "patients"
    patients.mkdir(parents=True)
    records = [
        _cif_json("P1", "current", ["J44.9", "I10"], "J44.1", "severe"),
        _cif_json("P1", "current", ["J44.9", "I10"], "J18.9", "mild"),
        _cif_json("P2", "current", ["I10"], "I21.4", "moderate"),
        _cif_json("P3", "never", [], "S72.0", "mild"),
    ]
    for index, record in enumerate(records):
        (patients / f"ENC-{index}.json").write_text(json.dumps(record), encoding="utf-8")
    rows = cohort_indicators(tmp_path, _attributes()["smoking_status"])
    assert rows == [
        {
            "level": "never",
            "patients": 1,
            "chronic_condition_share[J44]": 0.0,
            "chronic_condition_share[C34]": 0.0,
            "chronic_condition_share[E11]": 0.0,
            "chronic_condition_share[I25]": 0.0,
            "chronic_condition_share[C67]": 0.0,
            "chronic_condition_share[I48]": 0.0,
            "encounters_per_1000_patients[J44]": 0.0,
        },
        {
            "level": "former",
            "patients": 0,
            "chronic_condition_share[J44]": None,
            "chronic_condition_share[C34]": None,
            "chronic_condition_share[E11]": None,
            "chronic_condition_share[I25]": None,
            "chronic_condition_share[C67]": None,
            "chronic_condition_share[I48]": None,
            "encounters_per_1000_patients[J44]": None,
        },
        {
            "level": "current",
            "patients": 2,
            "chronic_condition_share[J44]": 0.5,
            "chronic_condition_share[C34]": 0.0,
            "chronic_condition_share[E11]": 0.0,
            "chronic_condition_share[I25]": 0.0,
            "chronic_condition_share[C67]": 0.0,
            "chronic_condition_share[I48]": 0.0,
            "encounters_per_1000_patients[J44]": 500.0,
        },
    ]
    by_bmi = {row["level"]: row for row in cohort_indicators(tmp_path, _attributes()["bmi"])}
    assert by_bmi["obesity"]["patients"] == 2 and by_bmi["obesity"]["severe_share"] == pytest.approx(0.3333)
    assert by_bmi["none of obesity / malnutrition"]["severe_share"] == 0.0
    assert cohort_indicators(tmp_path, _attributes()["smoking_status"], min_age=61) == [
        {
            "level": level,
            "patients": 0,
            "chronic_condition_share[J44]": None,
            "chronic_condition_share[C34]": None,
            "chronic_condition_share[E11]": None,
            "chronic_condition_share[I25]": None,
            "chronic_condition_share[C67]": None,
            "chronic_condition_share[I48]": None,
            "encounters_per_1000_patients[J44]": None,
        }
        for level in ("never", "former", "current")
    ]
    with pytest.raises(FileNotFoundError, match="no cif/structural/patients directory"):
        cohort_indicators(tmp_path / "missing", _attributes()["smoking_status"])


def test_the_command_checks_and_prints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["clinosim", "check-attributes"])
    cli.main()
    out = capsys.readouterr().out
    assert "5 person attributes declared" in out
    assert (
        "  alcohol_use: acts at chronic_prevalence (own_table), chronic_onset (by), acute_incidence (condition)" in out
        and "condition names: alcohol_dependence" in out
    )
    assert "PASS every acts_on line is backed by a file" in out
    monkeypatch.setattr(sys, "argv", ["clinosim", "check-attributes", "--attribute", "frailty"])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    assert "FAIL no person attribute 'frailty'" in capsys.readouterr().out


@pytest.mark.parametrize("rel", _SPECS)
def test_the_specification_lists_every_declared_attribute(rel: str) -> None:
    text = (_ROOT / rel).read_text(encoding="utf-8")
    block = text.split("<!-- BEGIN PERSON ATTRIBUTES -->", 1)[1].split("<!-- END PERSON ATTRIBUTES -->", 1)[0]
    rows = [line for line in block.strip().splitlines() if line.startswith("|")][2:]
    listed = [[cell.strip() for cell in row.strip("|").split(" | ")] for row in rows]
    expected = [
        [
            f"`{a.id}`",
            a.value_type,
            ", ".join(f"`{name}`" for name in sorted(condition_names_of(a))) or "—",
            ", ".join(f"`{entry.decision_point}` ({entry.through})" for entry in a.acts_on),
        ]
        for a in _attributes().values()
    ]
    # the second column is the description, in the language of the file
    assert [[row[0], row[2], row[3], row[4]] for row in listed] == expected
