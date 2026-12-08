"""Characterization of the severity-modifier and archetype-modifier condition vocabularies (Issue #4489).

Every modifier condition of the shipped disease YAMLs, every name of the
vocabulary tables and a set of edge strings are evaluated on fixed grids of
persons (severity modifiers) and of profile x patient pairs (archetype
modifiers). The stored signature of a name (whether the load-time validation
accepts it, how many grid points are True and a digest of the whole result
string) and of each disease (the modified severity distribution and archetype
probabilities on every grid point) was recorded with the evaluators that
preceded the named-predicate registry; the registry must reproduce them.

Regenerate (only when a change of a name's meaning is intended and reviewed)::

    PYTHONPATH=. python -m tests.unit.modules.disease.test_modifier_condition_characterization_4489 --write
"""

from __future__ import annotations

import hashlib
import itertools
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import clinosim
from clinosim.codes.valuesets import concept_group, patient_condition_names
from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course import engine as course
from clinosim.modules.clinical_course import modifier_conditions
from clinosim.modules.disease import severity

pytestmark = pytest.mark.unit

SIGNATURES = Path(__file__).with_name("modifier_condition_characterization_4489.json")
_DISEASE_YAMLS = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"

_SEVERITY_EDGES = (
    "",
    "not_a_condition",
    "age_over_70",
    "age_over_x",
    "age_under_18",
    "age_under_6",
    "Obesity",
    "tpa_received",
    "age >= 80",
)

_ARCHETYPE_EDGES = (
    "",
    "not_a_condition",
    "age >= 80",
    "age > 79.5",
    "age == 65",
    "age <= 4",
    "age < -1",
    "  age>=70 ",
    "age >= x",
    "age => 80",
    "immune_reactivity <= 0.3",
    "immune_reactivity == 0.5",
    "treatment_sensitivity >= 1.0",
    "treatment_sensitivity < 0.8",
    "prior_dka_episodes >= 1",
    "prior_abdominal_surgery > 0",
    "age_over_75",
    "age_over_70",
)

UNKNOWN_EXPRESSION_VARIABLE_EDGES: tuple[str, ...] = (
    "unknown_var > 0.1",
    "bmi >= 30",
    "renal_function < 0.5",
    "Age >= 80",
)
"""Comparisons on a variable that no archetype vocabulary knows. The validation
accepted them before Issue #4489 and rejects them since (no shipped YAML has
one); they evaluate False before and after."""


def _yaml_conditions() -> tuple[set[str], set[str]]:
    sev: set[str] = set()
    arch: set[str] = set()
    for path in sorted(_DISEASE_YAMLS.glob("*.yaml")):
        data = load_data_yaml(path) or {}
        for mod in (data.get("severity") or {}).get("modifiers") or []:
            sev.add(str(mod.get("condition", "")))
        for mod in data.get("archetype_modifiers") or []:
            arch.add(str(mod.get("condition", "")))
    return sev, arch


def severity_names() -> list[str]:
    sev, _ = _yaml_conditions()
    return sorted(sev | set(severity.KNOWN_MODIFIER_CONDITIONS) | set(_SEVERITY_EDGES))


def archetype_names() -> list[str]:
    _, arch = _yaml_conditions()
    return sorted(
        arch | set(severity.KNOWN_MODIFIER_CONDITIONS) | set(_ARCHETYPE_EDGES) | set(UNKNOWN_EXPRESSION_VARIABLE_EDGES)
    )


def _chronic_sets() -> list[Any]:
    groups = sorted(patient_condition_names())
    every = [concept_group(g).members[0] for g in groups]
    return [None, [], every, every[::2], every[1::2], every[:3], ["I10", "E11.9"]]


def persons() -> list[Any]:
    """Person records: every combination of age, BMI, smoking status and problem list, plus records
    that lack the attributes (the evaluators fall back to their defaults)."""
    out: list[Any] = [SimpleNamespace(), SimpleNamespace(age=90), SimpleNamespace(chronic_conditions=None)]
    for age, bmi, smoking, chronic in itertools.product(
        (0, 4, 5, 17, 18, 64, 65, 69, 70, 74, 75, 79, 80, 84, 85, 95),
        (16.0, 29.9, 30.0, 35.0),
        ("never", "current", "former"),
        _chronic_sets(),
    ):
        out.append(SimpleNamespace(age=age, sex="F", bmi=bmi, smoking_status=smoking, chronic_conditions=chronic))
    return out


def profiles() -> list[Any]:
    out: list[Any] = [SimpleNamespace(), SimpleNamespace(immune_reactivity=0.2)]
    for immune, treat in itertools.product((0.1, 0.3, 0.5, 0.9), (0.5, 0.8, 1.0, 1.2, 1.5)):
        out.append(SimpleNamespace(immune_reactivity=immune, treatment_sensitivity=treat))
    return out


def archetype_points() -> list[tuple[Any, Any]]:
    patients = persons()[::11]
    return list(itertools.product(profiles(), patients))


def _sig(bits: str) -> dict[str, Any]:
    return {"true": bits.count("1"), "sha256": hashlib.sha256(bits.encode()).hexdigest()[:16]}


def _severity_accepts(name: str) -> bool:
    block = {"distribution": {"mild": 0.3, "moderate": 0.4, "severe": 0.3}, "modifiers": [{"condition": name}]}
    try:
        severity._validate_severity_block("x", block, None)
    except ValueError:
        return False
    return True


def _archetype_accepts(name: str) -> bool:
    try:
        course.validate_archetype_modifiers("x", [{"condition": name, "effect": {"a": 0.1}}], {"a"})
    except ValueError:
        return False
    return True


def _digest(values: list[Any]) -> str:
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:16]


def signatures() -> dict[str, Any]:
    people = persons()
    points = archetype_points()
    sev = {
        name: {
            "accepted": _severity_accepts(name),
            **_sig("".join("1" if severity.evaluate_condition(name, p) else "0" for p in people)),
        }
        for name in severity_names()
    }
    arch = {
        name: {
            "accepted": _archetype_accepts(name),
            **_sig("".join("1" if course._eval_archetype_condition(name, pr, pa) else "0" for pr, pa in points)),
        }
        for name in archetype_names()
    }
    diseases: dict[str, Any] = {}
    for path in sorted(_DISEASE_YAMLS.glob("*.yaml")):
        data = load_data_yaml(path) or {}
        sev_block = data.get("severity") or {}
        dist = sev_block.get("distribution") or {}
        mods = sev_block.get("modifiers") or []
        arch_mods = data.get("archetype_modifiers") or []
        if not mods and not arch_mods:
            continue
        base_probs = {name: 0.25 for name in sorted(data.get("course_archetypes") or {})}
        diseases[path.stem] = {
            "severity": _digest([severity._apply_modifiers(dict(dist), mods, p) for p in people]),
            "archetypes": _digest(
                [course._apply_archetype_modifiers(dict(base_probs), arch_mods, pr, pa) for pr, pa in points]
            ),
        }
    return {"severity_modifiers": sev, "archetype_modifiers": arch, "diseases": diseases}


def test_every_name_and_disease_evaluates_as_recorded() -> None:
    recorded = json.loads(SIGNATURES.read_text(encoding="utf-8"))
    current = signatures()
    for section in ("severity_modifiers", "archetype_modifiers", "diseases"):
        rec, cur = recorded[section], current[section]
        assert set(cur) >= set(rec), (section, sorted(set(rec) - set(cur)))
        changed = {n: (rec[n], cur[n]) for n in rec if rec[n] != cur[n]}
        if section == "archetype_modifiers":
            # The one intended difference: comparisons on an unknown variable are rejected at load.
            for name in UNKNOWN_EXPRESSION_VARIABLE_EDGES:
                if name in changed and changed[name][1] == {**changed[name][0], "accepted": False}:
                    del changed[name]
            # Issue #4641: a name that was only accepted as planned (never True) and that the record does not
            # decide at admission is rejected at load since; a history name is evaluated since.
            for name in list(changed):
                before, after = changed[name]
                if after == {**before, "accepted": False} and before["true"] == 0:
                    del changed[name]
                elif name in modifier_conditions.ARCHETYPE_HISTORY_NAMES and after["accepted"] and before["accepted"]:
                    del changed[name]
        assert not changed, (section, changed)


def test_the_grid_exercises_every_evaluable_name() -> None:
    """A name accepted and evaluated must be True somewhere on the grid, or its comparison is vacuous."""
    recorded = json.loads(SIGNATURES.read_text(encoding="utf-8"))
    # the history names read the person's earlier stays, which the grid persons have none of: they are exercised
    # by test_history_names_all_vocabularies_4676
    sev_never = sorted(
        n
        for n, s in recorded["severity_modifiers"].items()
        if n in severity.EVALUABLE_CONDITIONS
        and n not in modifier_conditions.ARCHETYPE_HISTORY_NAMES
        and s["true"] == 0
    )
    assert sev_never == [], sev_never
    arch_true = {n for n, s in recorded["archetype_modifiers"].items() if s["true"] > 0}
    assert {"age >= 80", "immune_reactivity < 0.3", "treatment_sensitivity > 1.2", "diabetes"} <= arch_true


if __name__ == "__main__" and "--write" in sys.argv:
    SIGNATURES.write_text(json.dumps(signatures(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
