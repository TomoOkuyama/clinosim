"""Every encounter protocol is reached by a scheduler or listed as unreachable (Issue #4645)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from clinosim.modules.encounter.protocol import load_all_encounter_conditions

pytestmark = pytest.mark.unit

_REGISTRY = yaml.safe_load((Path(__file__).with_name("protocol_reach.yaml")).read_text(encoding="utf-8"))
_ROOT = Path(__file__).resolve().parents[4]


def _reached_by_rule(spec: dict) -> bool:
    """The ED-slot draw (an emergency protocol) or the calendar (a schedule block)."""
    return spec.get("encounter_type") == "emergency" or bool(
        spec.get("screening_schedule") or spec.get("recurring_schedule")
    )


def test_every_protocol_is_reached_or_listed_unreachable() -> None:
    by_id, unreachable = _REGISTRY["scheduled_by_id"], _REGISTRY["unreachable"]
    missing = [
        cid
        for cid, spec in load_all_encounter_conditions().items()
        if not _reached_by_rule(spec) and cid not in by_id and cid not in unreachable
    ]
    assert not missing, f"no scheduler reaches {missing}: schedule it, or list it under `unreachable` with the reason"


def test_registry_entries_are_current() -> None:
    protocols = load_all_encounter_conditions()
    for cid in {*_REGISTRY["scheduled_by_id"], *_REGISTRY["unreachable"]}:
        assert cid in protocols, f"{cid} is listed but is not a protocol"
        assert not _reached_by_rule(protocols[cid]), f"{cid} is reached by rule: remove it from the registry"
    assert not set(_REGISTRY["scheduled_by_id"]) & set(_REGISTRY["unreachable"])
    for cid, entry in _REGISTRY["scheduled_by_id"].items():
        assert cid in (_ROOT / entry["where"]).read_text(encoding="utf-8"), f"{entry['where']} does not name {cid}"


def test_dialysis_session_is_reached_by_its_recurring_schedule() -> None:
    assert load_all_encounter_conditions()["dialysis_session"].get("recurring_schedule")
