"""#4007: the disease protocol validates its YAML through the public ``validate_*``
functions of the vocabulary owners (clinical_course, physiology), not private names."""

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_PUBLIC = {
    "clinosim.modules.clinical_course.engine": (
        "validate_course_archetypes",
        "validate_archetype_modifiers",
        "FALLBACK_PROBABILITIES",
    ),
    "clinosim.modules.physiology.engine": (
        "validate_initial_state_impact",
        "validate_complications_state_impact",
    ),
}


@pytest.mark.parametrize(("module", "names"), _PUBLIC.items())
def test_public_names_exist_and_private_aliases_are_gone(module, names):
    import importlib

    mod = importlib.import_module(module)
    for name in names:
        assert hasattr(mod, name), name
        assert not hasattr(mod, "_" + name), f"private alias _{name} must not remain"


def test_disease_protocol_imports_no_private_name_of_other_modules():
    src = Path("clinosim/modules/disease/protocol.py").read_text(encoding="utf-8")
    bad = []
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("clinosim.modules."):
            if (node.module or "").startswith("clinosim.modules.disease"):
                continue
            bad += [f"{node.module}.{a.name}" for a in node.names if a.name.startswith("_")]
    assert bad == []
