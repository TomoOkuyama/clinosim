"""The condition mutex rules are a reference-data table (Issue #4194).

``condition_mutex.yaml`` holds the codes and their relations; the functions of
``clinosim.modules.population.condition_mutex`` read it. The tests pin the
results of every rule against the hand-written logic the table replaced, over
every combination of the codes the rules mention, and the shape of the table.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import reset, snapshot
from clinosim.modules.population import condition_mutex as cm

pytestmark = pytest.mark.unit

_TABLE = Path(cm.__file__).resolve().parent / "reference_data" / "condition_mutex.yaml"

_DEPRESSION_CODES = ["F31", "F32", "F33", "I10"]
_DIABETES_CODES = ["E11.9", "E11.21", "E11.42", "E11", "E10.9", "I10"]


def _expected_depression(chronic: list[str]) -> list[str]:
    """The pre-table rule: F31 drops F32 and F33; F33 drops F32."""
    out = list(chronic)
    if "F31" in out:
        for code in ("F32", "F33"):
            if code in out:
                out.remove(code)
        return out
    if "F33" in out and "F32" in out:
        out.remove("F32")
    return out


def _combos(codes: list[str]):
    for r in range(len(codes) + 1):
        for subset in itertools.permutations(codes, r):
            yield list(subset)


@pytest.mark.parametrize("chronic", list(_combos(_DEPRESSION_CODES)), ids=lambda c: "+".join(c) or "empty")
def test_depression_mutex_matches_the_rule(chronic: list[str]) -> None:
    got = list(chronic)
    cm.apply_depression_mutex(got)
    assert got == _expected_depression(chronic)


def test_depression_mutex_removes_one_occurrence_per_dropped_code() -> None:
    got = ["F31", "F32", "F32", "F33"]
    cm.apply_depression_mutex(got)
    assert got == ["F31", "F32"]


@pytest.mark.parametrize("chronic", list(_combos(_DIABETES_CODES)), ids=lambda c: "+".join(c) or "empty")
def test_diabetes_emit_rule_matches_the_rule(chronic: list[str]) -> None:
    complicated = any(c.startswith("E11.") and not c.startswith("E11.9") for c in chronic)
    expect_idx = frozenset(i for i, c in enumerate(chronic) if complicated and c.startswith("E11.9"))
    assert cm.redundant_uncomplicated_diabetes_indices(chronic) == expect_idx
    assert cm.without_redundant_uncomplicated_diabetes(chronic) == [
        c for i, c in enumerate(chronic) if i not in expect_idx
    ]
    for code in chronic + ["E11.9", "J18.9"]:
        first = next((c for c in chronic if c.startswith("E11.") and not c.startswith("E11.9")), None)
        want = first if code.startswith("E11.9") and first else code
        assert cm.principal_code_for_problem_list(code, chronic) == want
    for code in _DIABETES_CODES:
        assert cm.is_complicated_diabetes_code(code) == (code.startswith("E11.") and not code.startswith("E11.9"))


def test_canonical_uncomplicated_code_is_exported() -> None:
    assert cm.E11_UNCOMPLICATED_CODE == "E11.9"


def test_counters_count_each_dropped_code_and_each_redundant_entry() -> None:
    reset()
    cm.apply_depression_mutex(["F31", "F32", "F33"])
    cm.apply_depression_mutex(["F33", "F32"])
    cm.redundant_uncomplicated_diabetes_indices(["E11.9", "E11.21"])
    assert snapshot() == {
        "population.condition_mutex.dropped": 3,
        "population.condition_mutex.redundant_at_emit": 1,
    }
    reset()


# --- the table ----------------------------------------------------------------


def test_table_declares_the_rules() -> None:
    data = load_data_yaml(_TABLE)
    assert data["drop_when_present"] == [
        {"present": "F31", "drop": ["F32", "F33"]},
        {"present": "F33", "drop": ["F32"]},
    ]
    assert data["redundant_at_emit"] == {
        "redundant_prefix": "E11.9",
        "made_redundant_by_prefix": "E11.",
        "except_prefix": "E11.9",
    }


def test_table_model_rejects_unknown_keys_and_empty_rules() -> None:
    from clinosim.modules.population.condition_mutex import _ConditionMutexTable

    good = {
        "drop_when_present": [{"present": "F31", "drop": ["F32"]}],
        "redundant_at_emit": {
            "redundant_prefix": "E11.9",
            "made_redundant_by_prefix": "E11.",
            "except_prefix": "E11.9",
        },
    }
    _ConditionMutexTable.model_validate(good)
    with pytest.raises(ValidationError):
        _ConditionMutexTable.model_validate({**good, "extra": 1})
    with pytest.raises(ValidationError):
        _ConditionMutexTable.model_validate({**good, "drop_when_present": [{"present": "F31", "drop": []}]})
    with pytest.raises(ValidationError):
        _ConditionMutexTable.model_validate({**good, "drop_when_present": [{"present": "F31", "drop": ["F31"]}]})
