"""The ``detection`` of a complication is planned data, not a live block key (Issue #4486).

Design section 6.4 of the modular-structure plan: an authored key that no code
reads is moved under ``planned:`` when it states intended but unmodelled
behavior, or deleted when it repeats a read key. ``detection: {test, finding}``
names the test that reveals a complication; no code orders it or reads it. The
complication blocks are a list, so the planned copy is keyed by the
complication's ``name``: ``planned.complications.<name>.detection``. A detection
whose ``test`` is a lab the same block already draws as ``monitoring_labs``
(Issue #4175) repeats that key and was deleted (the disseminated intravascular
coagulation of sepsis, ``DIC_panel``).

``ComplicationEntry`` has no ``detection`` field and keeps ``extra="forbid"``,
so a block that writes it again fails at load naming the file.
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

# Planned detections per protocol after the move (194 in all).
_PLANNED_COUNT = 194


def _raw(disease_id: str) -> dict[str, Any]:
    return load_data_yaml(disease_yaml_path(disease_id)) or {}


def test_the_model_has_no_detection_field() -> None:
    assert "detection" not in ComplicationEntry.model_fields
    assert ComplicationEntry.model_config.get("extra") == "forbid"


@pytest.mark.parametrize("disease_id", _IDS)
def test_no_live_block_writes_detection(disease_id: str) -> None:
    for block in _raw(disease_id).get("complications") or []:
        assert "detection" not in block, f"{disease_id}: complication {block.get('name')!r}"


@pytest.mark.parametrize("disease_id", _IDS)
def test_planned_detection_is_keyed_by_a_complication_of_the_file(disease_id: str) -> None:
    """``planned.complications`` names live complications, in their order; a
    planned ``detection`` is a test and a finding, and a test the block already
    draws as ``monitoring_labs`` is not repeated. (The other planned keys of a
    complication are checked by ``test_complication_cascade_planned_4155``.)"""
    data = _raw(disease_id)
    planned = (data.get("planned") or {}).get("complications") or {}
    blocks = {b["name"]: b for b in data.get("complications") or []}
    assert set(planned) <= set(blocks)
    assert list(planned) == [name for name in blocks if name in planned]
    for name, entry in planned.items():
        if "detection" not in entry:
            continue
        detection = entry["detection"]
        assert list(detection) == ["test", "finding"], name
        assert all(isinstance(v, str) and v for v in detection.values()), name
        assert detection["test"] not in blocks[name].get("monitoring_labs", []), name


def test_planned_detection_total() -> None:
    planned = [(_raw(d).get("planned") or {}).get("complications") or {} for d in _IDS]
    total = sum("detection" in entry for blocks in planned for entry in blocks.values())
    assert total == _PLANNED_COUNT


def test_a_monitored_lab_is_not_repeated_as_detection() -> None:
    """Sepsis draws the DIC panel while DIC is active (``monitoring_labs``); its
    detection test was the same panel and was deleted, not planned."""
    data = _raw("sepsis")
    dic = next(b for b in data["complications"] if b["name"] == "disseminated_intravascular_coagulation")
    assert dic["monitoring_labs"] == ["DIC_panel"]
    assert "disseminated_intravascular_coagulation" not in data["planned"]["complications"]


def test_a_readded_detection_fails_at_load_naming_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = yaml.safe_load(disease_yaml_path("sepsis").read_text(encoding="utf-8"))
    data["complications"][0]["detection"] = {"test": "lactate", "finding": "elevated"}
    (tmp_path / "sepsis.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(protocol_module, "_REF_DIR", tmp_path)
    with pytest.raises(ValueError) as exc:
        load_disease_protocol.__wrapped__("sepsis")
    message = str(exc.value)
    assert "sepsis.yaml" in message
    assert "complications[0]" in message
    assert "detection" in message
