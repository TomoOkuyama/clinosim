"""The unit of a calibration target (Issue #5360): ``expected_lab_distributions`` states a lab in the unit of
that lab's reference range row, so the target can be compared with a generated value without a conversion,
and a name has one unit across the disease files."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest
import yaml

import clinosim
from clinosim.codes.ucum import ucum_code

pytestmark = pytest.mark.unit

_ROOT = Path(clinosim.__file__).parent
_DISEASES = _ROOT / "modules" / "disease" / "reference_data"

# A target whose unit is another kind of quantity than the reference range row of the lab, so it cannot be
# converted: the activity of CK-MB (U/L) against its mass concentration (ng/mL). It stays until a target in
# the generated unit is read from a source.
_OTHER_QUANTITY = {("CK_MB", "U/L")}


def _blocks(node: Any, key: str):
    if isinstance(node, dict):
        for name, value in node.items():
            if name == key:
                yield value
            else:
                yield from _blocks(value, key)
    elif isinstance(node, list):
        for item in node:
            yield from _blocks(item, key)


def _units(node: Any, name: str | None, found: dict[str, set[str]]) -> None:
    if isinstance(node, dict):
        if isinstance(node.get("unit"), str) and name:
            found[name].add(node["unit"])
        for key, value in node.items():
            _units(value, str(key), found)


def _target_units(block: str) -> dict[str, set[str]]:
    found: dict[str, set[str]] = defaultdict(set)
    for path in sorted(_DISEASES.glob("*.yaml")):
        for node in _blocks(yaml.safe_load(path.read_text(encoding="utf-8")) or {}, block):
            _units(node, None, found)
    return found


def _reference_units() -> dict[str, set[str]]:
    found: dict[str, set[str]] = defaultdict(set)
    for country in ("us", "jp"):
        ranges = yaml.safe_load((_ROOT / "locale" / country / "reference_range_lab.yaml").read_text(encoding="utf-8"))
        for lab, rows in ranges["ranges"].items():
            for row in rows:
                found[lab].add(ucum_code(row["unit"]))
    return found


@pytest.mark.parametrize("block", ["expected_lab_distributions", "expected_vital_distributions"])
def test_a_name_has_one_unit_across_the_disease_files(block: str):
    units = _target_units(block)
    assert len(units) >= 8, "the walk found too few targets; the key or the tree moved"
    assert {name: found for name, found in units.items() if len(found) > 1} == {}


def test_a_lab_target_is_in_the_unit_of_its_reference_range():
    reference = _reference_units()
    compared = 0
    wrong: list[str] = []
    for lab, units in sorted(_target_units("expected_lab_distributions").items()):
        if lab not in reference:
            continue
        for unit in units:
            compared += 1
            if ucum_code(unit) not in reference[lab] and (lab, unit) not in _OTHER_QUANTITY:
                wrong.append(f"{lab}: {unit!r}, reference range in {sorted(reference[lab])}")
    assert compared >= 25, "too few targets were compared; the lab names or the tree moved"
    assert not wrong, "\n".join(wrong)


def test_the_exception_is_still_needed():
    assert {(lab, unit) for lab, units in _target_units("expected_lab_distributions").items() for unit in units} >= (
        _OTHER_QUANTITY
    )
