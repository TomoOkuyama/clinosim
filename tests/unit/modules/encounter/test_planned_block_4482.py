"""An encounter protocol accepts a ``planned:`` block, and the loaders hand
generation the protocol without it (Issue #4482)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml, planned_keys
from clinosim.modules.encounter import protocol as encounter_protocol

_CONDITION = "ankle_sprain"
_PLANNED_YAML = "planned:\n  visit_duration_minutes: {mean: 20, sd: 5}\n  followup_instructions: [rest]\n"


@pytest.fixture
def ref_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A copy of the shipped protocol, read by both loaders from ``tmp_path``."""
    source = encounter_protocol._REF_DIR / f"{_CONDITION}.yaml"
    (tmp_path / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(encounter_protocol, "_REF_DIR", tmp_path)
    encounter_protocol.load_encounter_condition.cache_clear()
    encounter_protocol.load_all_encounter_conditions.cache_clear()
    yield tmp_path
    encounter_protocol.load_encounter_condition.cache_clear()
    encounter_protocol.load_all_encounter_conditions.cache_clear()


def _append(path: Path, text: str) -> None:
    path.write_text(path.read_text(encoding="utf-8") + "\n" + text, encoding="utf-8")


def _clear() -> None:
    encounter_protocol.load_encounter_condition.cache_clear()
    encounter_protocol.load_all_encounter_conditions.cache_clear()


def test_a_protocol_with_a_planned_block_loads(ref_dir: Path) -> None:
    plain = encounter_protocol.load_encounter_condition(_CONDITION)
    plain_all = encounter_protocol.load_all_encounter_conditions()
    _clear()
    path = ref_dir / f"{_CONDITION}.yaml"
    _append(path, _PLANNED_YAML)

    model = encounter_protocol.EncounterConditionProtocol.model_validate(load_data_yaml(path))
    assert model.planned == {
        "visit_duration_minutes": {"mean": 20, "sd": 5},
        "followup_instructions": ["rest"],
    }
    # The content reaches no other field.
    assert not hasattr(model, "visit_duration_minutes")
    assert not hasattr(model, "followup_instructions")
    # Generation reads the loaders' dicts: they are the protocol without the block.
    assert encounter_protocol.load_encounter_condition(_CONDITION) == plain
    assert encounter_protocol.load_all_encounter_conditions() == plain_all
    assert planned_keys(load_data_yaml(path)) == [
        "visit_duration_minutes.mean",
        "visit_duration_minutes.sd",
        "followup_instructions",
    ]


def test_planned_must_be_a_mapping(ref_dir: Path) -> None:
    _append(ref_dir / f"{_CONDITION}.yaml", "planned: visit_duration_minutes\n")
    with pytest.raises(ValidationError, match="planned"):
        encounter_protocol.load_encounter_condition(_CONDITION)
    with pytest.raises(ValueError, match=_CONDITION):
        encounter_protocol.load_all_encounter_conditions()


def test_an_unknown_top_level_key_still_fails(ref_dir: Path) -> None:
    _append(ref_dir / f"{_CONDITION}.yaml", "planed:\n  followup_instructions: [rest]\n")
    with pytest.raises(ValidationError, match="planed"):
        encounter_protocol.load_encounter_condition(_CONDITION)
