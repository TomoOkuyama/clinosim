"""``admitted_with_inpatient_unit`` is a typed block: a misspelled key or an
unknown severity fails at load naming the file (Issue #4487)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from clinosim.modules.encounter import protocol as encounter_protocol

_CONDITION = "psychotic_manic_crisis"


@pytest.fixture
def ref_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A copy of the shipped protocol, read by the loaders from ``tmp_path``."""
    source = encounter_protocol._REF_DIR / f"{_CONDITION}.yaml"
    (tmp_path / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(encounter_protocol, "_REF_DIR", tmp_path)
    encounter_protocol.load_encounter_condition.cache_clear()
    encounter_protocol.load_all_encounter_conditions.cache_clear()
    yield tmp_path
    encounter_protocol.load_encounter_condition.cache_clear()
    encounter_protocol.load_all_encounter_conditions.cache_clear()


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_the_shipped_block_loads_as_the_raw_dict(ref_dir: Path) -> None:
    raw = encounter_protocol.load_encounter_condition(_CONDITION)["admitted_with_inpatient_unit"]
    assert raw == {"department": "psychiatry", "severities": ["moderate", "severe"]}


def test_a_misspelled_key_fails_at_load_naming_the_file(ref_dir: Path) -> None:
    _edit(ref_dir / f"{_CONDITION}.yaml", "  severities: [moderate, severe]", "  severity: [moderate, severe]")
    with pytest.raises(ValueError, match=f"{_CONDITION}.yaml") as caught:
        encounter_protocol.load_all_encounter_conditions()
    assert "severity" in str(caught.value.__cause__)


def test_an_unknown_severity_fails_at_load(ref_dir: Path) -> None:
    _edit(ref_dir / f"{_CONDITION}.yaml", "[moderate, severe]", "[moderate, critical]")
    with pytest.raises(ValueError, match=f"{_CONDITION}.yaml") as caught:
        encounter_protocol.load_all_encounter_conditions()
    assert "critical" in str(caught.value.__cause__)
