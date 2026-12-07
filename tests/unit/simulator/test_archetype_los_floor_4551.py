"""The stay is long enough for any archetype's authored step (Issue #4551).

The sampled length of stay is raised to the day of the archetype's last authored step (a treatment or an order
modification) plus two, whatever the archetype is called. An archetype with no authored step is not floored.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.disease.authored_steps import authored_step_los_floor as _authored_step_los_floor
from clinosim.modules.disease.protocol import load_disease_protocol

pytestmark = pytest.mark.unit


def _protocol(archetypes: dict) -> SimpleNamespace:
    return SimpleNamespace(course_archetypes=archetypes)


def test_plateau_then_recovery_with_a_day_7_step_is_floored_at_9() -> None:
    protocol = load_disease_protocol("vertebral_compression_fracture")
    floor = _authored_step_los_floor(protocol, "plateau_then_recovery")
    assert floor == 9
    assert max(4, floor) == 9  # a sampled stay of 4 days is raised to 9


def test_floor_reads_both_modification_blocks_and_takes_the_latest_day() -> None:
    protocol = _protocol(
        {"slow": {"treatment_modifications": {"day_3": {}, "day_5": {}}, "order_modifications": {"day_7": {}}}}
    )
    assert _authored_step_los_floor(protocol, "slow") == 9
    only_orders = _protocol({"slow": {"order_modifications": {"day_4": {}}}})
    assert _authored_step_los_floor(only_orders, "slow") == 6


def test_an_archetype_name_the_simulator_never_heard_of_is_floored() -> None:
    protocol = _protocol({"brand_new_course": {"treatment_modifications": {"day_6": {}}}})
    assert _authored_step_los_floor(protocol, "brand_new_course") == 8


@pytest.mark.parametrize(
    "archetypes, archetype",
    [
        ({"a": {}}, "a"),
        ({"a": {"treatment_modifications": {}, "order_modifications": {}}}, "a"),
        ({"a": {"treatment_modifications": {"day_3": {}}}}, "missing"),
        ({}, "a"),
        (None, "a"),
    ],
)
def test_no_authored_step_means_no_floor(archetypes: dict | None, archetype: str) -> None:
    assert _authored_step_los_floor(_protocol(archetypes), archetype) is None
