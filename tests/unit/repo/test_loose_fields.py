"""Rename-aware ratchet on loosely typed Pydantic fields (Issue #4481).

The counter in ``tests/unit/loose_fields.py`` reads every Python file under
``clinosim/`` with the AST and counts one rule, ``loose_field``: a field of a
Pydantic model (a class deriving transitively from ``BaseModel``) whose
annotation contains ``Any``, ``object`` or a bare ``dict`` / ``list``. The total
may not rise; a decrease passes without editing the baseline, and moving a model
is not a raise. The stored total is lowered by
``python -m tests.unit.loose_fields --write``, never inside a feature change.
"""

from __future__ import annotations

import json
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from tests.unit import loose_fields as lf
from tests.unit.ratchet_baseline import Ratchet

pytestmark = pytest.mark.unit

SYNTHETIC = """
from typing import Any, ClassVar, Literal, Annotated
from pydantic import BaseModel

class Base(BaseModel):
    pass

class Child(Base):
    loose: Any
    typed: dict[str, int]
    nested_any: dict[str, Any]
    bare_dict: dict
    bare_list: list = []
    opt_any: "Any | None" = None
    obj: object = None
    ok_list: list[str] = []
    lit: Literal["dict", "Any"] = "dict"
    ann: Annotated[int, "Any"] = 0
    cv: ClassVar[dict] = {}
    class Inner(BaseModel):
        inner_loose: Any
        inner_typed: int

class Plain:
    not_a_model: Any

def method(self):
    local: Any = 1
"""


def _pkg(root: Path, files: dict[str, str]) -> Path:
    pkg = root / "clinosim"
    for rel, text in {"__init__.py": "", **files}.items():
        (pkg / rel).parent.mkdir(parents=True, exist_ok=True)
        (pkg / rel).write_text(text, encoding="utf-8")
    return pkg


def _keys(pkg: Path) -> dict[str, int]:
    return dict(lf.scan(pkg)["loose_field"])


def test_the_counting_rule_on_a_synthetic_module(tmp_path: Path) -> None:
    assert _keys(_pkg(tmp_path, {"m.py": SYNTHETIC})) == {
        "loose_field::Child::loose": 1,
        "loose_field::Child::nested_any": 1,
        "loose_field::Child::bare_dict": 1,
        "loose_field::Child::bare_list": 1,
        "loose_field::Child::opt_any": 1,
        "loose_field::Child::obj": 1,
        "loose_field::Child.Inner::inner_loose": 1,
    }


def test_a_model_is_found_through_a_base_in_another_file(tmp_path: Path) -> None:
    pkg = _pkg(
        tmp_path,
        {
            "a.py": "from pydantic import BaseModel\nclass Base(BaseModel):\n    pass\n",
            "b.py": "from typing import Any\nfrom a import Base\nclass Derived(Base):\n    x: Any\n",
        },
    )
    assert _keys(pkg) == {"loose_field::Derived::x": 1}


def test_moving_a_model_keeps_its_content_key(tmp_path: Path) -> None:
    src = "from typing import Any\nfrom pydantic import BaseModel\nclass M(BaseModel):\n    x: Any\n"
    before = _keys(_pkg(tmp_path / "a", {"old/m.py": src}))
    after = _keys(_pkg(tmp_path / "b", {"new/place/m.py": src}))
    assert before == after == {"loose_field::M::x": 1}


@pytest.mark.parametrize(
    ("annotation", "loose"),
    [
        ("Any", True),
        ("typing.Any", True),
        ("dict[str, Any]", True),
        ("list[dict]", True),
        ("dict | None", True),
        ("Optional[Any]", True),
        ("dict[str, int]", False),
        ("list[Foo]", False),
        ("str | None", False),
        ("Literal['Any']", False),
    ],
)
def test_annotation_classification(annotation: str, loose: bool) -> None:
    import ast

    assert lf.is_loose(ast.parse(annotation, mode="eval").body) is loose


def test_a_new_loose_field_raises_the_total_and_names_its_key(tmp_path: Path) -> None:
    src = "from typing import Any\nfrom pydantic import BaseModel\nclass M(BaseModel):\n    x: Any\n"
    baseline = lf.baseline_from(lf.scan(_pkg(tmp_path, {"m.py": src})))
    grown = _pkg(tmp_path, {"m.py": src + "    y: dict[str, Any]\n"})
    verdict = lf.compare(baseline, lf.scan(grown))
    assert verdict.raised == {"loose_field": (2, 1)}
    assert verdict.new_keys == ["loose_field::M::y"]


def test_removing_a_loose_field_passes_and_write_lowers_but_never_raises(tmp_path: Path) -> None:
    src = "from typing import Any\nfrom pydantic import BaseModel\nclass M(BaseModel):\n    x: Any\n    y: Any\n"
    baseline = lf.baseline_from(lf.scan(_pkg(tmp_path, {"m.py": src})))
    fewer = _pkg(tmp_path, {"m.py": src.replace("    y: Any\n", "")})
    verdict = lf.compare(baseline, lf.scan(fewer))
    assert not verdict.raised and verdict.lowered == {"loose_field": (1, 2)}
    assert lf.lowered_baseline(baseline, lf.scan(fewer))["totals"] == {"loose_field": 1}
    more = _pkg(tmp_path, {"m.py": src + "    z: Any\n"})
    with pytest.raises(ValueError, match="refusing to raise"):
        lf.lowered_baseline(baseline, lf.scan(more))


def test_a_net_zero_swap_is_reported(tmp_path: Path) -> None:
    src = "from typing import Any\nfrom pydantic import BaseModel\nclass M(BaseModel):\n    x: Any\n"
    baseline = lf.baseline_from(lf.scan(_pkg(tmp_path, {"m.py": src})))
    swapped = _pkg(tmp_path, {"m.py": src.replace("x: Any", "w: Any")})
    verdict = lf.compare(baseline, lf.scan(swapped))
    assert not verdict.raised and verdict.new_keys == ["loose_field::M::w"]


def test_ratchet_shares_the_baseline_machinery() -> None:
    assert isinstance(lf.RATCHET, Ratchet)
    assert lf.RATCHET.kinds == ("loose_field",)


def test_the_loose_field_total_does_not_exceed_its_stored_total() -> None:
    verdict = lf.compare(lf.load_baseline(), lf.current_scan())
    assert "loose_field" not in verdict.raised, (
        f"{lf.RULES['loose_field']} -- total rose (found, stored): {verdict.raised['loose_field']}. "
        f"New content keys: {verdict.new_keys}. "
        "Type the field (a nested model, dict[str, X], list[X], a Literal or an enum) instead of "
        "Any / object / a bare dict or list. A move is not a raise."
    )


def test_new_content_keys_are_reported() -> None:
    verdict = lf.compare(lf.load_baseline(), lf.current_scan())
    if verdict.new_keys:
        warnings.warn(f"loose-field ratchet: new content keys: {verdict.new_keys}", stacklevel=1)
    if verdict.lowered:
        warnings.warn(
            f"loose-field ratchet: the total can be lowered with: {lf.REGENERATE} ({verdict.lowered})", stacklevel=1
        )


def test_the_printing_command_reports_the_current_total() -> None:
    out = subprocess.run(
        [sys.executable, "-m", "tests.unit.loose_fields"],
        capture_output=True,
        text=True,
        check=True,
        cwd=Path(__file__).resolve().parents[3],
    ).stdout
    assert out.splitlines()[0] == json.dumps(lf.totals(lf.current_scan()))
