"""Guard the shape of the CIF: the top-level fields of ``CIFMetadata`` and ``CIFPatientRecord``.

The recorded field sets live in ``cif_shape_table_4596.yaml``, keyed by ``CIF_SCHEMA_VERSION``.
The table is data, not computed from the dataclasses, so the test can fail.
"""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest
import yaml

from clinosim.types.output import CIF_SCHEMA_VERSION, CIFMetadata, CIFPatientRecord

pytestmark = pytest.mark.unit

_TABLE_PATH = Path(__file__).with_name("cif_shape_table_4596.yaml")
_CLASSES: dict[str, type] = {"CIFMetadata": CIFMetadata, "CIFPatientRecord": CIFPatientRecord}


def _load_table() -> dict[int, dict[str, list[str]]]:
    return yaml.safe_load(_TABLE_PATH.read_text(encoding="utf-8"))


def shape_violations(table: dict[int, dict[str, list[str]]], version: int, classes: dict[str, Any]) -> list[str]:
    """Messages for every way the dataclasses disagree with the table row of ``version``."""
    row = table.get(version)
    if row is None:
        return [
            f"CIF_SCHEMA_VERSION is {version} but the shape table has no entry for it: "
            "add the field sets of this version to cif_shape_table_4596.yaml."
        ]
    problems: list[str] = []
    for name, cls in classes.items():
        actual = [f.name for f in fields(cls)]
        recorded = list(row.get(name, []))
        added = [n for n in actual if n not in recorded]
        removed = [n for n in recorded if n not in actual]
        if removed:
            problems.append(
                f"{name} lost or renamed {removed}: bump CIF_SCHEMA_VERSION (a reader of the previous "
                "version would misread the file), add a table entry for the new version, "
                "and say so in the CHANGELOG."
            )
        if added:
            problems.append(
                f"{name} gained {added}: add the field to the table; bump CIF_SCHEMA_VERSION only if a "
                "reader of the previous version would misread the file (removal, rename, or a change of "
                "meaning), and say so in the CHANGELOG."
            )
    return problems


def test_the_dataclasses_match_the_recorded_shape() -> None:
    problems = shape_violations(_load_table(), CIF_SCHEMA_VERSION, _CLASSES)
    assert not problems, "\n".join(problems)


def test_the_table_has_no_entry_beyond_the_current_version() -> None:
    table = _load_table()
    assert max(table) == CIF_SCHEMA_VERSION, "a table entry exists for a version the code does not declare yet"
    assert sorted(table) == list(range(1, CIF_SCHEMA_VERSION + 1)), "versions in the table must be 1..N without gaps"


def test_an_added_field_is_reported_with_the_table_instruction() -> None:
    table = _load_table()
    table[CIF_SCHEMA_VERSION]["CIFMetadata"].remove("llm_mode")  # the dataclass now "gained" llm_mode
    (msg,) = shape_violations(table, CIF_SCHEMA_VERSION, _CLASSES)
    assert "gained ['llm_mode']" in msg and "add the field to the table" in msg and "only if" in msg


def test_a_renamed_or_removed_field_demands_a_version_bump() -> None:
    table = _load_table()
    table[CIF_SCHEMA_VERSION]["CIFPatientRecord"].append("a_field_the_code_no_longer_has")
    (msg,) = shape_violations(table, CIF_SCHEMA_VERSION, _CLASSES)
    assert "bump CIF_SCHEMA_VERSION" in msg and "a_field_the_code_no_longer_has" in msg


def test_a_version_without_a_table_entry_is_reported() -> None:
    (msg,) = shape_violations(_load_table(), CIF_SCHEMA_VERSION + 1, _CLASSES)
    assert "no entry" in msg
