"""The gate-input lists of the core files use ``drug_safety.active_medications`` (Issue #4181).

Each site built "home medications plus running names" inline. The guard checks
that the named functions no longer do; the characterization tests check that the
helper returns the list each site built, order included, so the switch changes
no output.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from clinosim.modules import drug_safety
from clinosim.types.patient import HomeMedication

_ROOT = Path(__file__).resolve().parents[3]

# (file, qualified function name) of every site the issue switches.
_SITES = [
    ("clinosim/simulator/daily_loop.py", "_apply_antithrombotic_plan"),
    ("clinosim/simulator/daily_loop.py", "_place_medication_orders"),
    ("clinosim/simulator/daily_loop.py", "_StayComplicationActions.gate_medication_orders"),
    ("clinosim/simulator/medication_pipeline.py", "apply_drug_safety_gate_to_orders"),
    ("clinosim/simulator/discharge_rx.py", "_add_complication_continuation"),
    ("clinosim/simulator/inpatient.py", "_finalize_discharge"),
    ("clinosim/modules/clinical_course/complication_handlers/treatment.py", "_nsaid_stops_and_active"),
]


def _function(path: str, qualname: str) -> ast.AST:
    tree = ast.parse((_ROOT / path).read_text(encoding="utf-8"))
    scope: ast.AST = tree
    for part in qualname.split("."):
        scope = next(
            n
            for n in ast.iter_child_nodes(scope)
            if isinstance(n, ast.FunctionDef | ast.ClassDef | ast.AsyncFunctionDef) and n.name == part
        )
    return scope


def _inline_home_lists(fn: ast.AST) -> list[int]:
    """Lines of a comprehension over ``*.current_medications`` that yields ``.drug_name``,
    and of a call of the simulator's own ``_home_medication_names``."""
    hits: list[int] = []
    for node in ast.walk(fn):
        if isinstance(node, ast.ListComp | ast.GeneratorExp | ast.SetComp):
            elt = node.elt
            iters = " ".join(ast.unparse(g.iter) for g in node.generators)
            if isinstance(elt, ast.Attribute) and elt.attr == "drug_name" and "current_medications" in iters:
                hits.append(node.lineno)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_home_medication_names":
            hits.append(node.lineno)
    return hits


@pytest.mark.parametrize(("path", "qualname"), _SITES)
def test_site_does_not_build_the_home_list_inline(path, qualname):
    assert _inline_home_lists(_function(path, qualname)) == [], f"{path}::{qualname}"


# --- characterization: the helper returns each site's former list --------------------------


def _person(*names: str | None, medications_none: bool = False) -> SimpleNamespace:
    if medications_none:
        return SimpleNamespace(current_medications=None)
    return SimpleNamespace(current_medications=[HomeMedication(drug_name=n or "") for n in names])


_PATIENTS = [
    _person("Warfarin", "Ibuprofen", "Metformin"),
    _person("Warfarin", None, "Ibuprofen"),
    _person(),
    _person(medications_none=True),
]


def _home(patient) -> list[str]:  # daily_loop._home_medication_names, medication_pipeline home_med_names
    return [m.drug_name for m in patient.current_medications or [] if m.drug_name]


@pytest.mark.parametrize("patient", _PATIENTS)
@pytest.mark.parametrize("running", [[], ["Heparin"], ["Heparin", "Aspirin", "Heparin"]])
def test_home_then_running_matches_the_day_loop_sites(patient, running):
    # _apply_antithrombotic_plan and the antibiotic handler's gate: home names, then running names.
    assert drug_safety.active_medications(patient, running) == [*_home(patient), *running]


@pytest.mark.parametrize("patient", _PATIENTS)
def test_home_only_matches_the_admission_gate_seed(patient):
    assert drug_safety.active_medications(patient) == _home(patient)


@pytest.mark.parametrize("patient", _PATIENTS)
def test_every_order_name_matches_the_complication_discharge_effects(patient):
    # inpatient._finalize_discharge: every medication order's display name, a
    # stop marker's and an empty one included, follows the home names.
    order_names = ["Heparin", "", "Heparin", "Ceftriaxone"]
    expected = [*(m.drug_name for m in patient.current_medications or [] if m.drug_name), *order_names]
    assert drug_safety.active_medications(patient, order_names) == expected


@pytest.mark.parametrize("patient", _PATIENTS[:3])
def test_treatment_home_names_with_and_without_leaving_classes(patient):
    def leaves(name: str) -> bool:
        return name == "Ibuprofen"

    with_stop = [m.drug_name for m in patient.current_medications or [] if m.drug_name and not leaves(m.drug_name)]
    assert drug_safety.active_medications(patient, exclude=leaves) == with_stop
    assert drug_safety.active_medications(patient) == _home(patient)


def _triple_items() -> list[dict]:
    return [
        {"drug_name": "Aspirin", "drug_name_ja": "アスピリン", "dose": "100 mg", "duration_days": 30},
        {"drug_name": "Prasugrel", "drug_name_ja": "プラスグレル", "dose": "3.75 mg", "duration_days": 30},
    ]


@pytest.mark.parametrize("home", [["Warfarin", ""], [""], ["", "Metformin"]])
def test_triple_antithrombotic_ignores_an_empty_home_name(home):
    # discharge_rx._add_complication_continuation passed every home name, an
    # empty one included; limit_triple_antithrombotic skips a falsy name, so the
    # helper's list (empty names dropped) limits the prescription identically.
    before, after = _triple_items(), _triple_items()
    drug_safety.limit_triple_antithrombotic(before, home_medications=list(home))
    drug_safety.limit_triple_antithrombotic(after, home_medications=drug_safety.active_medications(_person(*home)))
    assert after == before
    if "Warfarin" in home:
        assert before != _triple_items()  # the limit fired
