"""Encounter.diagnosis lists one entry per diagnosis of a role (Issue #4911).

A generic and a specific code of one family in the same role (F32.2 with F32.9 as comorbidity),
and the same code twice, are not what an EHR shows; a generic admitting diagnosis beside a
specific discharge diagnosis (A41.9 then A41.81) is, because the roles differ.
"""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.conditions.primary_ref import chronic_condition_id, generalises
from clinosim.modules.output.fhir_r4.encounters.encounter import _build_encounter

pytestmark = pytest.mark.unit

_ENC = {
    "encounter_id": "enc-1",
    "encounter_type": "outpatient",
    "admission_datetime": "2026-05-01T10:00:00",
    "discharge_datetime": "2026-05-01T11:00:00",
}


def _roles(primary: str, chronic: list[str], country: str = "US", admit: str = "") -> list[tuple[str, str]]:
    res = _build_encounter(
        dict(_ENC),
        "pat-1",
        primary_dx_code=primary,
        admit_dx_code=admit,
        country=country,
        chronic_condition_codes=chronic,
        diagnosis_condition_ids=None,
    )
    return [
        (d["use"]["coding"][0]["code"], d["condition"]["reference"].split("/")[-1]) for d in res.get("diagnosis", [])
    ]


def _chronic(code: str) -> str:
    return chronic_condition_id("pat-1", code)


@pytest.mark.parametrize(
    ("general", "specific"),
    [("F32.9", "F32.2"), ("J44.9", "J44.1"), ("E11.9", "E11.10"), ("J45.909", "J45.901"), ("N18", "N18.6")],
)
def test_generalises_names_the_unspecified_code_of_a_family(general: str, specific: str) -> None:
    assert generalises(general, specific)
    assert not generalises(specific, general)


def test_unrelated_or_equally_specific_codes_do_not_generalise() -> None:
    assert not generalises("I50.9", "E11.10")
    assert not generalises("E11.65", "E11.42")
    assert not generalises("J45.909", "J45.909")


def test_generic_comorbidity_beside_the_specific_discharge_diagnosis_of_its_family_is_not_listed() -> None:
    roles = _roles("F32.2", ["F32.9", "I10"])
    refs = [ref for _, ref in roles]
    assert _chronic("F32.9") not in refs
    assert _chronic("I10") in refs
    assert roles[0][0] == "DD"


def test_unspecified_asthma_beside_asthma_with_exacerbation_is_not_listed() -> None:
    refs = [ref for _, ref in _roles("J45.901", ["J45.909"])]
    assert _chronic("J45.909") not in refs


def test_generic_comorbidity_beside_a_specific_comorbidity_is_not_listed() -> None:
    refs = [ref for _, ref in _roles("I50.9", ["J44.9", "J44.1"])]
    assert _chronic("J44.9") not in refs
    assert _chronic("J44.1") in refs


def test_the_discharge_diagnosis_code_is_not_listed_again_as_a_comorbidity_after_code_mapping() -> None:
    # JP folds the ICD-10-CM codes M54.50 and M54.59 to M54.5: the visit's own Condition and the
    # problem-list entry then carry one code.
    roles = _roles("M54.50", ["M54.59", "I10"], country="JP")
    refs = [ref for _, ref in roles]
    assert _chronic("M54.59") not in refs
    assert len(refs) == len(set(refs))


def test_generic_admitting_diagnosis_beside_the_specific_discharge_diagnosis_stays() -> None:
    roles = _roles("A41.81", [], admit="A41.9")
    assert [use for use, _ in roles] == ["DD", "AD"]


def test_unrelated_chronic_conditions_are_all_listed() -> None:
    roles = _roles("I50.9", ["E11.65", "E11.42", "I10"])
    assert len(roles) == 4
