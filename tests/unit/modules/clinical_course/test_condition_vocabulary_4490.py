"""Guards of docs/design-guides/condition-vocabulary-spec.md (Issue #4490).

Every condition name a reference YAML writes is in the one named-predicate
registry: the three disease-protocol vocabularies (complication risk factors,
severity modifiers, archetype modifiers) as :class:`PredicateRegistry` objects,
and the two vocabularies evaluated by the module that owns their inputs (device
placement criteria, review-of-systems contradiction rules) as
``predicates.NAMED_CONDITIONS``. The report below lists every authored name
with its vocabulary and kind; print it with::

    PYTHONPATH=. python -m tests.unit.modules.clinical_course.test_condition_vocabulary_4490
"""

from __future__ import annotations

import importlib
import re
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.engine import RISK_FACTOR_PREDICATES, validate_complication_risk_factors
from clinosim.modules.clinical_course.modifier_conditions import (
    ARCHETYPE_MODIFIER_PREDICATES,
    SEVERITY_MODIFIER_PREDICATES,
)
from clinosim.modules.clinical_course.predicates import (
    DEVICE_PLACEMENT,
    NAMED_CONDITIONS,
    PLANNED,
    ROS_CONTRADICTION,
    PredicateRegistry,
    named_conditions,
)
from clinosim.modules.device.engine import INDICATION_TOKENS, _Criterion, _evaluate_indications, load_devices_config
from clinosim.modules.disease.reference_ids import disease_yaml_path, known_disease_ids
from clinosim.modules.document.narrative._ros_contradictions import RULES
from clinosim.modules.document.reference_data_loaders import HpiPertinentNegatives, load_hpi_pertinent_negatives
from clinosim.types.clinical import PhysiologicalState

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[4]
_SPEC = _ROOT / "docs" / "design-guides" / "condition-vocabulary-spec.md"
_SPEC_JA = _SPEC.with_name("condition-vocabulary-spec.ja.md")
_REGISTRIES: dict[str, PredicateRegistry] = {
    "complication risk factors": RISK_FACTOR_PREDICATES,
    "severity modifiers": SEVERITY_MODIFIER_PREDICATES,
    "archetype modifiers": ARCHETYPE_MODIFIER_PREDICATES,
}
_KIND_OF = {(c.used_in, c.name): c.kind for c in NAMED_CONDITIONS}


class AuthoredName(NamedTuple):
    """One condition name written in a shipped reference YAML; ``kind`` is None when no registry knows it."""

    vocabulary: str
    file: str
    key: str
    name: str
    kind: str | None


def _resolved(vocabulary: str, name: str) -> str | None:
    predicate = _REGISTRIES[vocabulary].resolve(name)
    return None if predicate is None else predicate.kind


def authored_condition_report() -> list[AuthoredName]:
    """Every condition name of the shipped reference YAMLs, with its vocabulary and kind."""
    rows: list[AuthoredName] = []
    for disease_id in known_disease_ids():
        data = load_data_yaml(disease_yaml_path(disease_id)) or {}
        file = f"{disease_id}.yaml"
        for i, comp in enumerate(data.get("complications") or []):
            for j, rf in enumerate(comp.get("risk_factors") or []):
                name = str(rf.get("condition", ""))
                vocabulary = "complication risk factors"
                key = f"complications[{i}].risk_factors[{j}].condition"
                rows.append(AuthoredName(vocabulary, file, key, name, _resolved(vocabulary, name)))
        for i, mod in enumerate((data.get("severity") or {}).get("modifiers") or []):
            name = str(mod.get("condition", ""))
            key = f"severity.modifiers[{i}].condition"
            rows.append(AuthoredName("severity modifiers", file, key, name, _resolved("severity modifiers", name)))
        for i, mod in enumerate(data.get("archetype_modifiers") or []):
            name = str(mod.get("condition", ""))
            key = f"archetype_modifiers[{i}].condition"
            rows.append(AuthoredName("archetype modifiers", file, key, name, _resolved("archetype modifiers", name)))
    for device, cfg in load_devices_config()["devices"].items():
        for i, clause in enumerate(cfg.get("placement_criteria") or []):
            for j, name in enumerate(clause.get("any") or []):
                key = f"devices.{device}.placement_criteria[{i}].any[{j}]"
                kind = _KIND_OF.get((DEVICE_PLACEMENT, name))
                rows.append(AuthoredName("device placement", "devices.yaml", key, name, kind))
    for disease_id, negatives in load_hpi_pertinent_negatives().items():
        for i, negative in enumerate(negatives):
            for j, name in enumerate(negative.contradicted_by):
                key = f"{disease_id}[{i}].contradicted_by[{j}]"
                kind = _KIND_OF.get((ROS_CONTRADICTION, name))
                rows.append(AuthoredName("ROS contradiction", "hpi_pertinent_negatives.yaml", key, name, kind))
    return rows


def test_every_authored_name_is_registered() -> None:
    rows = authored_condition_report()
    unknown = [r for r in rows if r.kind is None]
    assert not unknown, unknown
    entries = Counter(r.vocabulary for r in rows)
    # every vocabulary is written in the shipped data (the report would be vacuous otherwise)
    assert set(entries) == set(_REGISTRIES) | {"device placement", "ROS contradiction"}, entries
    print(
        {
            vocabulary: dict(sorted(Counter(r.kind for r in rows if r.vocabulary == vocabulary).items()))
            for vocabulary in sorted(entries)
        }
    )


def test_named_condition_entries_are_well_formed() -> None:
    keys = [(c.used_in, c.name) for c in NAMED_CONDITIONS]
    assert len(keys) == len(set(keys))
    assert {c.used_in for c in NAMED_CONDITIONS} == {DEVICE_PLACEMENT, ROS_CONTRADICTION}
    for c in NAMED_CONDITIONS:
        importlib.import_module(c.owner)  # the owner is a real module
        assert c.kind and c.kind != PLANNED, c  # these vocabularies have no planned names
    with pytest.raises(KeyError):
        named_conditions("no_such_file.yaml: key")


def test_device_load_check_reads_the_registry() -> None:
    assert INDICATION_TOKENS == named_conditions(DEVICE_PLACEMENT)
    _Criterion(any=["high_respiratory_demand"])  # nameable, though no shipped criterion names it
    with pytest.raises(ValueError, match=r"devices\.yaml: unknown placement tokens \['hypoxemia'\]"):
        _Criterion(any=["hypoxia", "hypoxemia"])


def test_device_evaluator_produces_exactly_the_registered_names() -> None:
    worst = PhysiologicalState(perfusion_status=0.1, oxygenation_impairment=0.9, respiratory_fraction=0.9)
    best = PhysiologicalState(perfusion_status=1.0, oxygenation_impairment=0.0, respiratory_fraction=0.0)
    produced: set[str] = set()
    for state in (worst, best):
        for flags in ((True, True, True), (False, False, False)):
            produced |= _evaluate_indications(state, flags[0], flags[1], intubated=flags[2])
    assert produced == named_conditions(DEVICE_PLACEMENT)
    assert _evaluate_indications(best, False, False) == set()


def test_ros_load_check_reads_the_registry() -> None:
    assert set(RULES) == named_conditions(ROS_CONTRADICTION)
    with pytest.raises(
        ValueError, match=r"hpi_pertinent_negatives\.yaml: unknown contradicted_by rule\(s\) \['nope'\]"
    ):
        HpiPertinentNegatives.model_validate(
            {"d": [{"text": {"en": "x"}, "contradicted_by": ["fever_present", "nope"]}]}
        )


def test_no_condition_mini_language() -> None:
    """A condition is one name, never a boolean expression (design anti-goal: no ``and`` / ``or``)."""
    operator_word = re.compile(r"(?:^|\s)(?:and|or|not)(?:\s|$)", re.IGNORECASE)
    assert not [r for r in authored_condition_report() if operator_word.search(r.name)]
    for registry in _REGISTRIES.values():
        assert registry.resolve("female and diabetes") is None
        assert registry.resolve("not diabetes") is None


@pytest.mark.parametrize(
    "name",
    ["age_over_x", "age_under_", "age_over_6.5", "immobility_days >= 3", "immobility_days", "immobility_days_x > 3"],
)
def test_malformed_family_names_are_rejected_at_load(name: str) -> None:
    """A name that only starts like a family with a number could only evaluate False; it is unknown."""
    assert RISK_FACTOR_PREDICATES.resolve(name) is None
    complications = [{"name": "dvt", "risk_factors": [{"condition": "age_over_75"}, {"condition": name}]}]
    with pytest.raises(ValueError, match=r"stroke\.yaml: complications\[0\]\.risk_factors\[1\]\.condition"):
        validate_complication_risk_factors("stroke", complications)


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("age_over_75", "age"),
        ("age_under_18", "age"),
        ("immobility_days > 3", "immobility"),
        ("immobility_days>5", "immobility"),
    ],
)
def test_well_formed_family_names_resolve(name: str, kind: str) -> None:
    predicate = RISK_FACTOR_PREDICATES.resolve(name)
    assert predicate is not None and predicate.kind == kind


def _table_rows(text: str) -> list[int]:
    """Rows per table, in document order (header and separator lines excluded)."""
    counts: list[int] = []
    previous_was_table = False
    for line in text.splitlines():
        is_row = line.startswith("|")
        if is_row and not previous_was_table:
            counts.append(-2)
        if is_row:
            counts[-1] += 1
        previous_was_table = is_row
    return counts


def test_spec_en_ja_parity() -> None:
    en, ja = _SPEC.read_text(encoding="utf-8"), _SPEC_JA.read_text(encoding="utf-8")
    assert _table_rows(en) == _table_rows(ja)
    assert len(re.findall(r"^#{1,3} ", en, re.MULTILINE)) == len(re.findall(r"^#{1,3} ", ja, re.MULTILINE))
    for vocabulary in (
        "risk_factors",
        "severity.modifiers",
        "archetype_modifiers",
        "placement_criteria",
        "contradicted_by",
    ):
        assert vocabulary in en and vocabulary in ja, vocabulary


if __name__ == "__main__":
    for row in authored_condition_report():
        print("\t".join((row.vocabulary, row.file, row.key, row.name, str(row.kind))))
