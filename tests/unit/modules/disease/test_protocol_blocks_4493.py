"""Typed course archetypes and archetype modifiers of disease protocols (Issue #4493).

``DiseaseProtocol`` checks ``course_archetypes`` and ``archetype_modifiers``
against the models of ``disease/protocol_blocks.py`` (so every constructed
protocol is checked, and so is every loaded one): an unknown key at the
archetype, day-step, start-entry or modifier level, or a malformed day key,
fails naming the file and the key path. The start-key, complication-treatment
and stop-action rules are part of the day-step model.
"""

from __future__ import annotations

from typing import Any

import pytest

from clinosim.modules.disease.protocol import DiseaseProtocol
from clinosim.modules.disease.protocol_blocks import validate_course_archetype_blocks
from tests.unit.modules.disease.protocol_block_helpers import load_edited, rejects

pytestmark = pytest.mark.unit

_BASE = {"disease_id": "test_disease", "icd_codes": {}, "severity": {}}


def _rename(path: tuple[Any, ...], old: str, new: str):
    def edit(data: dict[str, Any]) -> None:
        node = data
        for key in path:
            node = node[key]
        node[new] = node.pop(old)

    return edit


@pytest.mark.parametrize(
    ("disease_id", "path", "old", "new", "key_path"),
    [
        (
            "sepsis",
            ("course_archetypes", "dip_then_recovery"),
            "probability",
            "probabilty",
            "course_archetypes.dip_then_recovery.probabilty",
        ),
        (
            "sepsis",
            ("course_archetypes", "dip_then_recovery", "treatment_modifications", "day_2"),
            "start",
            "strat",
            "course_archetypes.dip_then_recovery.treatment_modifications.day_2.strat",
        ),
        (
            "sepsis",
            ("course_archetypes", "dip_then_recovery", "order_modifications"),
            "day_3",
            "day3",
            "course_archetypes.dip_then_recovery.order_modifications.day3",
        ),
        ("sepsis", ("archetype_modifiers", 0), "effect", "effects", "archetype_modifiers[0].effects"),
    ],
)
def test_a_misspelled_key_fails_at_load_naming_file_and_key_path(
    monkeypatch: pytest.MonkeyPatch, disease_id: str, path: tuple[Any, ...], old: str, new: str, key_path: str
) -> None:
    message = rejects(monkeypatch, disease_id, _rename(path, old, new))
    assert f"{disease_id}.yaml: invalid protocol blocks: " in message
    assert key_path in message


def test_a_misspelled_start_entry_key_fails_at_load(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        entry = data["course_archetypes"]["dip_then_recovery"]["treatment_modifications"]["day_2"]["start"]["all"][0]
        entry["drugid"] = entry.pop("drug_id")

    assert "treatment_modifications.day_2.start.all[0].drugid" in rejects(monkeypatch, "sepsis", edit)


def test_the_protocol_keeps_the_blocks_as_written(monkeypatch: pytest.MonkeyPatch) -> None:
    protocol = load_edited(monkeypatch, "diabetic_ketoacidosis", lambda data: None)
    trajectory = protocol.course_archetypes["sudden_deterioration"]["trajectory"]["ph_status"]
    assert 0.5 in trajectory  # a half-day point stays as written


@pytest.mark.parametrize(
    ("archetype", "fragment"),
    [
        ({"probability": 1.5}, "course_archetypes.a.probability: Input should be less than or equal to 1"),
        ({"trajectory": {"inflammation_level": {-1: 0.1}}}, "course_archetypes.a.trajectory.inflammation_level"),
        ({"order_modifications": {"day_x": {}}}, "course_archetypes.a.order_modifications.day_x"),
        ({"order_modifications": {"day_1": {"add_lab": ["CRP"]}}}, "order_modifications.day_1.add_lab"),
        ({"treatment_modifications": {"day_1": {"start": {"everyone": []}}}}, "unread keys: ['everyone']"),
        ({"treatment_modifications": {"day_1": {"stop_action": "hold_antithrombotics"}}}, "stop_action"),
        (
            {"treatment_modifications": {"day_1": {"complication_treatment": {"complication": "pe", "actions": []}}}},
            "day_1.complication_treatment.actions",
        ),
    ],
)
def test_a_malformed_archetype_names_the_key_path(archetype: dict[str, Any], fragment: str) -> None:
    with pytest.raises(ValueError, match=r"^custom\.yaml: invalid protocol blocks: ") as err:
        validate_course_archetype_blocks("x", {"a": archetype}, [], source="custom.yaml")
    assert fragment in str(err.value)


def test_a_malformed_modifier_names_the_key_path() -> None:
    with pytest.raises(ValueError, match=r"archetype_modifiers\[0\]\.notes"):
        validate_course_archetype_blocks("x", {}, [{"condition": "age >= 65", "effect": {}, "notes": "x"}])


def test_a_constructed_protocol_is_checked() -> None:
    expected = r"test_disease\.yaml: invalid protocol blocks: course_archetypes\.a\.trajectry"
    with pytest.raises(ValueError, match=expected):
        DiseaseProtocol(**_BASE, course_archetypes={"a": {"trajectry": {}}})
    DiseaseProtocol(**_BASE, course_archetypes={"a": {"trajectory": {"inflammation_level": {0: 0.1}}}})
