"""Acuity and monitoring traits of disease protocols (Issue #4499).

Four disease-id sets in Python (``disease.acuity`` EMERGENCY_PRIORITY /
CRITICAL_MONITORING, ``_RESPIRATORY_DISEASES`` plus heart failure in
``simulator/vitals_pipeline.py``, ``_NEURO_DISEASES`` in ``observation/avpu.py``)
became ``traits:`` of the disease YAMLs. The sets below are the literals the
code held before the move: every disease that was in a set has the trait and no
other disease has it (the byte-identity guard of the move; to be deleted by a
later cleanup).
"""

from __future__ import annotations

from typing import Any

import pytest

from clinosim.modules.disease import known_disease_ids
from clinosim.modules.disease.acuity import CRITICAL_MONITORING_DISEASES, EMERGENCY_PRIORITY_DISEASES
from clinosim.modules.disease.traits import NO_TRAITS, DiseaseTraits, diseases_with_trait, traits_of
from tests.unit.modules.disease.protocol_block_helpers import load_edited, rejects

pytestmark = pytest.mark.unit

_ACUITY = frozenset({"acute_mi", "sepsis", "hemorrhagic_stroke", "subdural_hematoma", "traffic_accident_severe"})
_RESPIRATORY = frozenset(
    {
        "bacterial_pneumonia",
        "aspiration_pneumonia",
        "copd_exacerbation",
        "asthma_exacerbation",
        "pulmonary_embolism",
        "heart_failure_exacerbation",
    }
)
_NEURO = frozenset(
    {
        "cerebral_infarction",
        "hemorrhagic_stroke",
        "subdural_hematoma",
        "diabetic_ketoacidosis",
        "sepsis",
        "liver_cirrhosis_decompensated",
    }
)


@pytest.mark.parametrize(
    ("trait", "before"),
    [
        ("emergency_priority", _ACUITY),
        ("critical_monitoring_days", _ACUITY),
        ("respiratory_monitoring", _RESPIRATORY),
        ("neurological_hypoperfusion", _NEURO),
    ],
)
def test_the_trait_is_set_on_exactly_the_diseases_of_the_old_set(trait: str, before: frozenset[str]) -> None:
    assert diseases_with_trait(trait) == before
    for disease_id in known_disease_ids():
        assert getattr(traits_of(disease_id), trait) is (disease_id in before), disease_id


def test_the_acuity_names_are_derived_from_the_traits() -> None:
    assert EMERGENCY_PRIORITY_DISEASES == _ACUITY
    assert CRITICAL_MONITORING_DISEASES == _ACUITY
    assert "sepsis" in EMERGENCY_PRIORITY_DISEASES
    assert "influenza" not in CRITICAL_MONITORING_DISEASES
    assert "" not in EMERGENCY_PRIORITY_DISEASES


def test_an_id_without_a_protocol_has_no_traits() -> None:
    for condition_id in ("", "chest_pain", "unknown_condition", "P59.9"):
        assert traits_of(condition_id) == NO_TRAITS


def test_a_protocol_without_traits_has_the_defaults() -> None:
    assert traits_of("influenza") == DiseaseTraits()


def test_an_unknown_trait_fails_at_load_naming_file_and_key(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        data["traits"] = {**data.get("traits", {}), "emergency_priorty": True}

    message = rejects(monkeypatch, "sepsis", edit)
    assert message.startswith("sepsis.yaml: invalid protocol blocks: traits.emergency_priorty: Extra inputs")


def test_a_quoted_trait_value_is_a_wrong_type(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        data["traits"] = {"respiratory_monitoring": "yes"}

    assert "traits.respiratory_monitoring: Input should be a valid boolean" in rejects(monkeypatch, "influenza", edit)


def test_the_traits_are_read_from_the_yaml(monkeypatch: pytest.MonkeyPatch) -> None:
    protocol = load_edited(monkeypatch, "influenza", lambda data: data.update(traits={"respiratory_monitoring": True}))
    assert protocol.traits.respiratory_monitoring
    assert "traits" not in protocol.model_dump()


def test_an_unknown_trait_name_is_rejected_by_the_accessors() -> None:
    with pytest.raises(ValueError, match="unknown disease trait"):
        diseases_with_trait("emergency")
