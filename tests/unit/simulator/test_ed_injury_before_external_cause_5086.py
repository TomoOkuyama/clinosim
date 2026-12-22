"""An ED injury visit is coded with the injury, the external cause is secondary (Issue #5086).

ICD-10-CM Official Guidelines I.C.20: an external-cause code (chapter XX: V, W, X, Y) can never be a
principal (first-listed) diagnosis. The traffic-accident, dog-bite and older-adult-fall protocols
therefore draw an injury (chapter XIX) code as the visit's diagnosis and list the external cause beside
it, in both countries.
"""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from clinosim.modules.encounter.protocol import EncounterConditionProtocol, load_encounter_condition
from clinosim.simulator.emergency import ed_diagnosis_code
from clinosim.simulator.injury_coding import external_cause_code

pytestmark = pytest.mark.unit

_PROTOCOLS = ("traffic_accident_minor", "animal_bite", "elderly_fall")
_CHAPTER_XX = ("V", "W", "X", "Y")
_REFERENCE = Path(__file__).resolve().parents[3] / "clinosim" / "modules" / "encounter" / "reference_data"


def _patient() -> SimpleNamespace:
    return SimpleNamespace(chronic_conditions=[])


@pytest.mark.parametrize("name", _PROTOCOLS)
@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_visit_diagnosis_is_an_injury_and_the_external_cause_is_secondary(name: str, country: str) -> None:
    spec = load_encounter_condition(name)
    for i in range(200):
        eid = f"ENC-{name}-{i}"
        principal = ed_diagnosis_code(spec, _patient(), country=country, encounter_id=eid)
        assert principal[0] == "S", principal
        cause = external_cause_code(spec, eid, country)
        assert cause and cause[0] in _CHAPTER_XX, cause


def test_no_encounter_protocol_has_an_external_cause_as_its_diagnosis() -> None:
    for path in sorted(_REFERENCE.glob("*.yaml")):
        spec = load_encounter_condition(path.stem)
        codes = [str(spec.get("icd10_code") or "")] + [
            c for v in spec.get("diagnosis_variants") or [] for c in v["codes"].values()
        ]
        assert not [c for c in codes if c[:1] in _CHAPTER_XX], path.name


def test_a_chapter_xx_code_cannot_be_loaded_as_the_principal_diagnosis() -> None:
    spec = copy.deepcopy(load_encounter_condition("traffic_accident_minor"))
    spec.pop("diagnosis_variants")
    spec.pop("external_cause")
    spec["icd10_code"] = "V89.2XXA"
    with pytest.raises(ValidationError, match="cannot be the principal diagnosis"):
        EncounterConditionProtocol.model_validate(spec)
