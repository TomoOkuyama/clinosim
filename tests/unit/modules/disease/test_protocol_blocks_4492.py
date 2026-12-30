"""Typed severity block of disease protocols (Issue #4492).

``disease.severity._validate_severity_block`` (called by
``load_disease_protocol``) checks the block against
``protocol_blocks.SeverityBlock``: a misspelled modifier key, which used to be
accepted and ignored, fails at load naming the file and the key path, as do a
missing category, a non-positive multiplier and an unknown condition.
"""

from __future__ import annotations

from typing import Any

import pytest

from clinosim.modules.disease.severity import _validate_severity_block
from tests.unit.modules.disease.protocol_block_helpers import load_edited, rejects

pytestmark = pytest.mark.unit

_DIST = {"mild": 0.3, "moderate": 0.4, "severe": 0.3}


def test_a_misspelled_modifier_key_fails_at_load_naming_file_and_key(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        modifier = data["severity"]["modifiers"][0]
        modifier["severe_multipler"] = modifier.pop("severe_multiplier")

    message = rejects(monkeypatch, "sepsis", edit)
    assert message.startswith("sepsis.yaml: severity.modifiers[0].severe_multipler: Extra inputs are not permitted")


def test_a_misspelled_block_key_fails_at_load(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        data["severity"]["modifier"] = data["severity"].pop("modifiers")

    assert rejects(monkeypatch, "sepsis", edit).startswith("sepsis.yaml: severity.modifier: Extra inputs")


def test_the_protocol_keeps_the_block_as_written(monkeypatch: pytest.MonkeyPatch) -> None:
    protocol = load_edited(monkeypatch, "sepsis", lambda data: None)
    assert all("mild_multiplier" not in m or m["mild_multiplier"] for m in protocol.severity["modifiers"])
    assert "note" not in protocol.severity["modifiers"][0]  # no default is added


@pytest.mark.parametrize(
    ("block", "fragment"),
    [
        ({"distribution": {"mild": 0.5, "moderate": 0.5}}, "severity.distribution: missing ['severe']"),
        ({"distribution": {**_DIST, "critical": 0.1}}, "severity.distribution.critical"),
        ({"distribution": {"mild": 0.0, "moderate": 0.0, "severe": 0.0}}, "severity.distribution: sums to 0"),
        ({"distribution": {**_DIST, "mild": "0.3"}}, "severity.distribution.mild"),
        (
            {"distribution": _DIST, "modifiers": [{"condition": "age >= 75", "severe_multiplier": 0.0}]},
            "severity.modifiers[0].severe_multiplier: Input should be greater than 0",
        ),
        (
            {"distribution": _DIST, "modifiers": [{"condition": "age >= 75", "severe_multipler": 2.0}]},
            "severity.modifiers[0].severe_multipler: Extra inputs are not permitted",
        ),
        (
            {"distribution": _DIST, "modifiers": [{"condition": "age_over_57", "severe_multiplier": 2.0}]},
            "severity.modifiers[0].condition: unknown severity modifier condition 'age_over_57'; write 'age >= 57'",
        ),
    ],
)
def test_a_malformed_block_names_the_file_and_key_path(block: dict[str, Any], fragment: str) -> None:
    with pytest.raises(ValueError, match=r"^custom\.yaml: ") as err:
        _validate_severity_block("x", block, None, source="custom.yaml")
    assert fragment in str(err.value)


def test_a_bad_minimum_severity_still_fails() -> None:
    with pytest.raises(ValueError, match="minimum_severity 'critical' not a category"):
        _validate_severity_block("x", {"distribution": _DIST}, "critical")


def test_a_valid_block_passes() -> None:
    _validate_severity_block(
        "x",
        {"distribution": _DIST, "modifiers": [{"condition": "diabetes", "mild_multiplier": 0.5, "note": "n"}]},
        "moderate",
    )
