"""The unread cascade keys of a complication are planned data (Issue #4155).

Design section 6.4 of the modular-structure plan: an authored key that no code
reads is moved under ``planned:`` when it states intended but unmodelled
behavior. In a complication block ``cascade`` (the follow-on complications it
can lead to), ``onset_days_after_parent`` (the delay of a child after its
parent) and ``note`` were read by no code: a child complication fires only
while the complication named by its own ``parent_complication`` is active
(``clinical_course.engine.evaluate_complications``), inside its
``onset_day_range``. They are kept under ``planned.complications.<name>``
(keyed by the complication's ``name``, beside the ``detection`` of #4486).

A planned ``cascade`` is intent, not a live reference: seven of them name a
complication their protocol does not define, and they are kept as written
(``_DANGLING``). No live ``cascade`` remains, so no load-time cross-reference
check is needed. ``ComplicationEntry`` keeps ``extra="forbid"``, so a block
that writes one of the keys again fails at load naming the file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.complication_entry import ComplicationEntry
from clinosim.modules.disease import protocol as protocol_module
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.disease.reference_ids import disease_yaml_path, known_disease_ids

pytestmark = pytest.mark.unit

_IDS = known_disease_ids()
_KEYS = ("cascade", "onset_days_after_parent", "note")
_PLANNED_KEYS = frozenset({"detection", *_KEYS})
# Planned entries per key after the move.
_COUNTS = {"cascade": 23, "onset_days_after_parent": 15, "note": 1}
# (protocol, complication, cascade name) whose name has no block in the protocol.
_DANGLING = {
    ("acute_appendicitis", "dvt", "pulmonary_embolism"),
    ("acute_cholecystitis", "cholangitis", "sepsis"),
    ("acute_cholecystitis", "dvt", "pulmonary_embolism"),
    ("acute_pancreatitis", "infected_necrosis", "sepsis"),
    ("ileus", "dvt", "pulmonary_embolism"),
    ("urinary_tract_infection", "urosepsis", "dic"),
    ("urinary_tract_infection", "urosepsis", "multiorgan_failure"),
}


def _raw(disease_id: str) -> dict[str, Any]:
    return load_data_yaml(disease_yaml_path(disease_id)) or {}


def _planned(disease_id: str) -> dict[str, dict[str, Any]]:
    return (_raw(disease_id).get("planned") or {}).get("complications") or {}


def test_the_model_has_none_of_the_keys() -> None:
    assert set(_KEYS).isdisjoint(ComplicationEntry.model_fields)
    assert ComplicationEntry.model_config.get("extra") == "forbid"


@pytest.mark.parametrize("disease_id", _IDS)
def test_no_live_block_writes_the_keys(disease_id: str) -> None:
    for block in _raw(disease_id).get("complications") or []:
        assert set(_KEYS).isdisjoint(block), f"{disease_id}: complication {block.get('name')!r}"


@pytest.mark.parametrize("disease_id", _IDS)
def test_planned_complications_hold_only_planned_keys(disease_id: str) -> None:
    blocks = {b["name"]: b for b in _raw(disease_id).get("complications") or []}
    for name, entry in _planned(disease_id).items():
        assert name in blocks, name
        assert entry and set(entry) <= _PLANNED_KEYS, (name, sorted(entry))
        if "cascade" in entry:
            assert entry["cascade"] and all(isinstance(c, str) and c for c in entry["cascade"]), name
        if "onset_days_after_parent" in entry:
            # only a child (a block with a parent) states a delay after its parent
            assert "parent_complication" in blocks[name], name
            first, last = entry["onset_days_after_parent"]
            assert 0 <= first <= last, name
        if "note" in entry:
            assert isinstance(entry["note"], str) and entry["note"], name


def test_planned_totals() -> None:
    counts = dict.fromkeys(_KEYS, 0)
    for disease_id in _IDS:
        for entry in _planned(disease_id).values():
            for key in _KEYS:
                counts[key] += key in entry
    assert counts == _COUNTS


def test_dangling_cascade_names_are_kept_as_written() -> None:
    dangling = set()
    for disease_id in _IDS:
        names = {b["name"] for b in _raw(disease_id).get("complications") or []}
        for name, entry in _planned(disease_id).items():
            dangling |= {(disease_id, name, c) for c in entry.get("cascade", []) if c not in names}
    assert dangling == _DANGLING


@pytest.mark.parametrize(
    ("key", "value"),
    [("cascade", ["septic_shock"]), ("onset_days_after_parent", [0, 2]), ("note", "free text")],
)
def test_a_readded_key_fails_at_load_naming_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str, value: Any
) -> None:
    data = yaml.safe_load(disease_yaml_path("sepsis").read_text(encoding="utf-8"))
    data["complications"][0][key] = value
    (tmp_path / "sepsis.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(protocol_module, "_REF_DIR", tmp_path)
    with pytest.raises(ValueError) as exc:
        load_disease_protocol.__wrapped__("sepsis")
    message = str(exc.value)
    assert "sepsis.yaml" in message
    assert "complications[0]" in message
    assert key in message
