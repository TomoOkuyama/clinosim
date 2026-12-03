"""The disease protocols carry no unread order-protocol rule (Issue #4484).

Design section 6.4 of the modular-structure plan: an authored key that no code
reads is moved under ``planned:`` when it states intended but unmodelled
behavior, at the path it has outside the block. In ``order_protocols`` the order
engine reads ``admission_orders.labs`` / ``imaging`` / ``supportive``
(``place_admission_orders``) and ``daily_monitoring.labs``
(``place_daily_lab_orders``); nothing evaluates the trigger orders, the
free-text discharge criteria, the other monitoring and admission items, or the
``triggers`` of a course archetype. Those are under
``planned.order_protocols`` and ``planned.course_archetypes.<name>.triggers``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.modules.disease import disease_yaml_path, known_disease_ids
from clinosim.modules.disease.protocol import load_disease_protocol

pytestmark = pytest.mark.unit

_READ_ADMISSION_ORDERS = frozenset({"labs", "imaging", "supportive"})
_READ_DAILY_MONITORING = frozenset({"labs"})
_MOVED_ORDER_PROTOCOL_BLOCKS = ("trigger_orders", "discharge_criteria")
_IDS = known_disease_ids()


def _data(disease_id: str) -> dict[str, Any]:
    return load_data_yaml(Path(disease_yaml_path(disease_id)))


@pytest.mark.parametrize("disease_id", _IDS)
def test_order_protocols_hold_the_read_keys_only(disease_id: str) -> None:
    op = _data(disease_id)["order_protocols"]
    assert set(op) == {"admission_orders", "daily_monitoring"}
    assert set(op["admission_orders"]) <= _READ_ADMISSION_ORDERS
    assert set(op["daily_monitoring"]) == _READ_DAILY_MONITORING


@pytest.mark.parametrize("disease_id", _IDS)
def test_course_archetypes_carry_no_triggers(disease_id: str) -> None:
    archetypes = _data(disease_id)["course_archetypes"]
    assert not [name for name, arch in archetypes.items() if "triggers" in arch]


@pytest.mark.parametrize("disease_id", _IDS)
def test_the_rules_are_under_planned_at_their_path(disease_id: str) -> None:
    data = _data(disease_id)
    planned = data["planned"]
    op = planned["order_protocols"]
    # Every protocol authored discharge criteria per country.
    assert set(op["discharge_criteria"]) == {"japan", "us"}
    assert set(op) <= {"admission_orders", "daily_monitoring", *_MOVED_ORDER_PROTOCOL_BLOCKS}
    assert not set(op.get("admission_orders", {})) & _READ_ADMISSION_ORDERS
    assert not set(op.get("daily_monitoring", {})) & _READ_DAILY_MONITORING
    for name, arch in planned.get("course_archetypes", {}).items():
        assert name in data["course_archetypes"], name
        # Issue #4485 adds the unread day-step keys of the modifications beside the triggers.
        assert set(arch) <= {"triggers", "order_modifications", "treatment_modifications"}, name
        assert arch.get("triggers", True), name


@pytest.mark.parametrize("disease_id", _IDS)
def test_the_protocol_loads_without_the_rules(disease_id: str) -> None:
    protocol = load_disease_protocol(disease_id)
    assert "trigger_orders" not in protocol.order_protocols
    assert "discharge_criteria" not in protocol.order_protocols
    assert not any("triggers" in arch for arch in protocol.course_archetypes.values())


def test_the_moved_rules_are_kept_under_planned() -> None:
    planned = _data("sepsis")["planned"]
    op = planned["order_protocols"]
    assert op["trigger_orders"]["lactate_rising"]["condition"] == "Lactate > 4 mmol/L or rising despite resuscitation"
    assert op["discharge_criteria"]["japan"][0] == "Afebrile (< 37.0C) for 72 hours"
    assert op["daily_monitoring"]["vitals"] == {"stable": "q2h", "unstable": "q1h_or_continuous"}
    triggers = planned["course_archetypes"]["sudden_deterioration"]["triggers"]
    assert triggers[0] == {
        "day": 0,
        "condition": "perfusion_status < 0.3",
        "actions": ["icu_transfer", "start_vasopressor", "intubation_evaluation"],
    }
    assert _data("gi_bleeding")["planned"]["order_protocols"]["admission_orders"]["procedures"]
