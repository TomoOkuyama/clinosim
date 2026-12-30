"""Import-time route-vocabulary validation guards (Issue #458).

Pre-fix: a YAML author could add `route: TRANSDERMAL` (or a typo like
`route: PPO`) to any disease / encounter / chronic-medications YAML and the
simulation would ship green. Runtime `ROUTE_SNOMED.get(route)` returned
None and the FHIR builder silently emitted `{"text": VALUE}` with no
`coding` — the exact silent-no-op class CLAUDE.md documents under
"Import-time canonical-constants validation".

These tests pin three properties:
  1. Every current disease / encounter / chronic-medications YAML has route
     values that pass the validator (guards against regression when the
     recognized set is tightened by mistake).
  2. Unknown route values are rejected loudly, per loader (guards against
     the validator being removed or a walker regression).
  3. `KNOWN_ROUTE_VOCABULARY` is the union of the three source sets — no
     silent membership drift.
"""

from __future__ import annotations

import pytest

from clinosim.codes.route import (
    KNOWN_ROUTE_VOCABULARY,
    ROUTE_ALIASES,
    ROUTE_SNOMED,
    ROUTE_TEXT_ONLY_BY_DESIGN,
    iter_route_values,
    validate_yaml_route_value,
)
from clinosim.locale.loader import load_chronic_medications
from clinosim.modules.disease.protocol import (
    load_all_disease_protocols,
)
from clinosim.modules.encounter.protocol import (
    load_all_encounter_conditions,
)

pytestmark = pytest.mark.unit


def test_known_route_vocabulary_is_union_of_the_three_sources():
    """The exported vocabulary must equal canonical ∪ aliases ∪ by-design.
    A drift (e.g. `ROUTE_ALIASES` extended without the vocabulary being
    rebuilt) would let unknown values sneak through the validator."""
    expected = set(ROUTE_SNOMED.keys()) | set(ROUTE_ALIASES.keys()) | set(ROUTE_TEXT_ONLY_BY_DESIGN)
    assert set(KNOWN_ROUTE_VOCABULARY) == expected


def test_all_disease_yaml_route_values_are_recognized():
    """Import-time validation runs during `load_all_disease_protocols` —
    if that call succeeds, every route in every disease YAML is on
    KNOWN_ROUTE_VOCABULARY. This test double-guards by enumerating the
    values so a future regression that skips the validator (but keeps
    load_all_disease_protocols wired) is still caught."""
    protocols = load_all_disease_protocols()
    for disease_id in protocols:
        # protocols[] holds the DiseaseProtocol; we re-load the raw YAML via a
        # protocol-level walker over Pydantic .model_dump(). Simpler: read the
        # YAML file directly since the loader cached it.
        from clinosim.modules.disease.protocol import _REF_DIR

        with open(_REF_DIR / f"{disease_id}.yaml") as f:
            import yaml

            data = yaml.safe_load(f)
        for raw in iter_route_values(data):
            # A raise here would be a regression in the validator + the loader
            # (loader path already returned) — the tests catch either.
            validate_yaml_route_value(raw, source=f"disease {disease_id!r}")


def test_all_encounter_yaml_route_values_are_recognized():
    """Sibling of the disease test — same guard for encounter YAMLs."""
    conditions = load_all_encounter_conditions()
    for cid, data in conditions.items():
        for raw in iter_route_values(data):
            validate_yaml_route_value(raw, source=f"encounter {cid!r}")


def test_chronic_medications_route_values_are_recognized():
    """Same guard for the chronic-medications YAML (single file)."""
    data = load_chronic_medications()
    for raw in iter_route_values(data):
        validate_yaml_route_value(raw, source="chronic_medications.yaml")


def test_unknown_route_value_raises():
    """Direct guard on the validator — an unknown token must fail loudly.
    Uses a value chosen to never plausibly become canonical."""
    with pytest.raises(ValueError, match="unknown route value"):
        validate_yaml_route_value("PPO_TYPO", source="test")


def test_validator_accepts_only_the_token_as_written():
    """Another letter case or an alias is rejected with the token to write (Issue #5367)."""
    validate_yaml_route_value("PO", source="test")
    validate_yaml_route_value("PROCEDURAL", source="test")
    for other in ("po", "neb", "procedural", "INHALED"):
        with pytest.raises(ValueError, match="write"):
            validate_yaml_route_value(other, source="test")
    with pytest.raises(ValueError):
        validate_yaml_route_value("bogus", source="test")


def test_validator_accepts_by_design_text_only_values():
    """The by-design text-only set (PROCEDURAL / CATHETER / NASAL etc.)
    intentionally emits `text` without coding — they must not fail
    validation just because they lack a SNOMED code."""
    for value in ROUTE_TEXT_ONLY_BY_DESIGN:
        validate_yaml_route_value(value, source="test")


def test_iter_route_values_walks_nested_dicts_and_lists():
    """The walker yields every string ``route`` value at any depth and
    ignores non-string ``route`` values and other keys."""
    data = {
        "route": "PO",
        "drugs": [{"route": "IV", "dose": "1 g"}, {"nested": {"route": "SC"}}],
        "other": {"route": 3, "items": [[{"route": "IM"}]]},
        "routes": "TOPICAL",
    }
    assert list(iter_route_values(data)) == ["PO", "IV", "SC", "IM"]
    assert list(iter_route_values("PO")) == []
    assert list(iter_route_values(None)) == []
