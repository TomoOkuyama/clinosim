"""Archetype-modifier conditions the patient record decides, centred on their share (#4554)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.engine import _apply_archetype_modifiers
from clinosim.modules.clinical_course.modifier_conditions import (
    ARCHETYPE_MODIFIER_PREDICATES,
    ARCHETYPE_STAY_KINDS,
    ArchetypeFacts,
    _load_prevalence,
    archetype_modifier_prevalence,
)
from clinosim.modules.disease.reference_ids import disease_yaml_path, known_disease_ids

pytestmark = pytest.mark.unit


def _home_meds(*drugs: str) -> SimpleNamespace:
    return SimpleNamespace(current_medications=[SimpleNamespace(drug_name=d) for d in drugs])


def test_anticoagulant_use_reads_the_home_oral_anticoagulants() -> None:
    predicate = ARCHETYPE_MODIFIER_PREDICATES.resolve("anticoagulant_use")
    assert predicate is not None and predicate.kind == "home_medication"
    assert predicate.evaluate(ArchetypeFacts(None, _home_meds("Apixaban")))
    assert predicate.evaluate(ArchetypeFacts(None, _home_meds("Warfarin", "Metoprolol")))
    assert not predicate.evaluate(ArchetypeFacts(None, _home_meds("Aspirin", "Enoxaparin")))
    assert not predicate.evaluate(ArchetypeFacts(None, _home_meds()))


def test_centring_keeps_the_mean_archetype_mix() -> None:
    modifiers = [{"condition": "anticoagulant_use", "effect": {"a": 0.1, "b": -0.1}}]
    base = {"a": 0.3, "b": 0.7}
    share = 0.2
    holder = _apply_archetype_modifiers(
        dict(base), modifiers, None, _home_meds("Apixaban"), {"anticoagulant_use": share}
    )
    other = _apply_archetype_modifiers(dict(base), modifiers, None, _home_meds(), {"anticoagulant_use": share})
    assert holder["a"] == pytest.approx(0.3 + 0.1 * 0.8) and other["a"] == pytest.approx(0.3 - 0.1 * 0.2)
    for arch in base:
        assert share * holder[arch] + (1 - share) * other[arch] == pytest.approx(base[arch])
    # no entry for the condition: the authored delta only, as before
    plain = _apply_archetype_modifiers(dict(base), modifiers, None, _home_meds("Apixaban"))
    assert plain["a"] == pytest.approx(0.4)


def test_prevalence_table_names_stay_conditions_of_the_disease() -> None:
    for disease in _load_prevalence().prevalence:
        assert disease in known_disease_ids()
        used = {m["condition"] for m in load_data_yaml(disease_yaml_path(disease)).get("archetype_modifiers") or []}
        decided = {c for c in used if ARCHETYPE_MODIFIER_PREDICATES.resolve(c).kind in ARCHETYPE_STAY_KINDS}  # type: ignore[union-attr]
        assert set(archetype_modifier_prevalence(disease, "US")) == decided
