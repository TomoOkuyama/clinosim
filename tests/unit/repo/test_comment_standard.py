"""Guard for the comment standard: YAML headers and Python docstrings (policy section 4.1).

Both allow-lists may only shrink: an entry that now conforms must be removed, and no
file or item outside the list may fail. The checker is ``scripts/check_comments.py``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("check_comments", _ROOT / "scripts" / "check_comments.py")
assert _spec is not None and _spec.loader is not None
cc = importlib.util.module_from_spec(_spec)
sys.modules["check_comments"] = cc
_spec.loader.exec_module(cc)
yh = cc.yaml_headers

# The sizes of the allow-lists when the standard was introduced. They never rise.
_YAML_MAX = 519
_PYTHON_MAX = 553

_GOOD = """\
# What it is: A list of things.
# Affects: Which things appear in generated records.
# Read by: clinosim/x.py
# How to edit: Text edit only.
# Units: mg
# Source: modelling choice of this simulator
# Terms: n/a
a: 1
"""


_BAD = (
    '"""Fix for Issue #12.\n\nMore."""\n\n'
    "def f(x):\n    a = 1\n    b = 2\n    return a + b + x\n\n"
    "def _g(x):\n    a = 1\n    b = 2\n    return a\n"
)


def _yaml_allow() -> set[str]:
    return set(yh.read_allowlist())


def test_yaml_headers_ratchet() -> None:
    allowed = _yaml_allow()
    failing = {yh.rel(p): yh.problems(p) for p in yh.yaml_files()}
    failing = {k: v for k, v in failing.items() if v}
    new = sorted(set(failing) - allowed)
    assert not new, f"YAML files without the standard header (see policy 4.1): {new[:10]}"
    stale = sorted(allowed - set(failing))
    assert not stale, f"these conform now: remove them from yaml_header_allowlist.txt: {stale[:10]}"
    assert len(allowed) <= _YAML_MAX


def test_python_docstrings_ratchet() -> None:
    allowed = set(cc.read_py_allowlist())
    found = cc.python_items(cc.python_files())
    new = sorted(set(found) - allowed)
    assert not new, f"Python items without the required docstring (see policy 4.1): {new[:10]}"
    stale = sorted(allowed - set(found))
    assert not stale, f"these conform now: remove them from python_docstring_allowlist.txt: {stale[:10]}"
    assert len(allowed) <= _PYTHON_MAX


def test_worked_examples_conform() -> None:
    for name in (
        "clinosim/codes/data/bcp-47-language.yaml",
        "clinosim/config/pediatric_cutoff.yaml",
        "clinosim/locale/shared/condition_mortality_smr.yaml",
        "clinosim/locale/_template/code_mapping_diagnosis.yaml",
        "clinosim/modules/disease/reference_data/psychosis_inpatient.yaml",
        "clinosim/modules/encounter/reference_data/ankle_sprain.yaml",
    ):
        assert yh.problems(_ROOT / name) == [], name


def test_checker_accepts_a_conforming_header(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text(_GOOD, encoding="utf-8")
    assert _problems(path) == []


def test_checker_rejects_missing_empty_and_internal(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text(_GOOD.replace("# Source: modelling choice of this simulator\n", ""), encoding="utf-8")
    assert "missing 'Source:'" in _problems(path)
    path.write_text(_GOOD.replace("# Terms: n/a", "# Terms:"), encoding="utf-8")
    assert "empty 'Terms:'" in _problems(path)
    path.write_text(_GOOD.replace("A list of things.", "Added for Issue #123."), encoding="utf-8")
    assert any("internal label" in p for p in _problems(path))


def test_units_na_only_without_numbers(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text(_GOOD.replace("# Units: mg", "# Units: n/a"), encoding="utf-8")
    assert any("numeric" in p for p in _problems(path))
    path.write_text(_GOOD.replace("# Units: mg", "# Units: n/a").replace("a: 1", "a: text"), encoding="utf-8")
    assert _problems(path) == []


def test_continuation_lines_and_history_after_labels(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    text = _GOOD.replace("A list of things.", "A list\n#   of things.").replace("a: 1", "#\n# History: Issue #5\na: 1")
    path.write_text(text, encoding="utf-8")
    assert yh.header_sections(text)["What it is"] == "A list of things."
    assert _problems(path) == []


def test_python_checker(tmp_path: Path) -> None:
    root = cc.ROOT
    good = tmp_path / "good.py"
    good.write_text(
        '"""Does a thing in plain words."""\n\ndef f(x):\n    """Doc."""\n    a = 1\n    b = 2\n    return a + b + x\n'
    )
    assert _py(good) == []
    bad = tmp_path / "bad.py"
    bad.write_text(
        '"""Fix for Issue #12.\n\nMore."""\n\ndef f(x):\n    a = 1\n    b = 2\n    return a + b + x\n\n'
        "def _g(x):\n    a = 1\n    b = 2\n    return a\n"
    )
    problems = _py(bad)
    assert any("internal label" in p for p in problems)
    assert any(p.startswith("f:") for p in problems)
    assert not any(p.startswith("_g") for p in problems)
    assert root.exists()


def _problems(path: Path) -> list[str]:
    return yh.problems(path)


def _py(path: Path) -> list[str]:
    # python_problems reports paths relative to the repository; tmp files are outside it.
    original = cc.ROOT
    cc.ROOT = path.parent
    try:
        return cc.python_problems(path)
    finally:
        cc.ROOT = original


def test_comment_only_helper() -> None:
    spec = importlib.util.spec_from_file_location(
        "check_yaml_comment_only", _ROOT / "scripts" / "check_yaml_comment_only.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.data_equal("a: 1\nb: [1, 2]\n", "# note\na: 1  # unit\nb: [1, 2]\n")
    assert not mod.data_equal("a: 1\n", "a: 2\n")
