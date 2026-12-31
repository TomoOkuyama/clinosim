"""The key ``frequency`` is read by code in the vocabulary of its block (Issue #5360): the label of a
medication, the schedule kind of a vaccine, the cadence of a follow-up procedure, the cadence of a daily
monitoring lab. A word outside the vocabulary of a vaccine or of a follow-up procedure stops the load."""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from clinosim.locale.loaders.clinical import _check_followup_procedure_cadences, load_chronic_followup
from clinosim.modules.immunization.engine import _check_schedule_kinds, load_schedule
from clinosim.modules.order.engine import place_daily_lab_orders

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_vaccine_schedules_load(country: str):
    assert len(load_schedule(country)) >= 10


def test_an_unknown_vaccine_schedule_kind_stops_the_load():
    with pytest.raises(ValueError, match="'yearly' not in"):
        _check_schedule_kinds({"influenza": {"frequency": "yearly"}})
    with pytest.raises(ValueError, match="None not in"):
        _check_schedule_kinds({"influenza": {}})


def test_the_follow_up_procedures_load_and_an_unknown_cadence_stops_the_load():
    assert sum(len(block.get("procedures") or []) for block in load_chronic_followup().values()) >= 7
    with pytest.raises(ValueError, match="C22: procedure frequency 'semiannual' not in"):
        _check_followup_procedure_cadences({"C22": {"procedures": [{"frequency": "semiannual"}]}})


def _ordered_tests(frequency: str | None, day_number: int, multiplier: float) -> list[str]:
    lab = {"test": "CRP"} if frequency is None else {"test": "CRP", "frequency": frequency}
    orders = place_daily_lab_orders(
        protocol={"order_protocols": {"daily_monitoring": {"labs": [lab]}}},
        patient_id="pt",
        encounter_id="enc",
        day_number=day_number,
        order_time=datetime(2026, 6, 30, 8, 0),
        lab_frequency_multiplier=multiplier,
        rng=np.random.default_rng(1),
        ordered_by="doc",
    )
    return [order.display_name for order in orders]


def test_a_monitoring_lab_frequency_is_read():
    """What the comment on ``MonitoringLab.frequency`` says: ``daily`` (also when absent) is thinned by the
    country's multiplier, ``every_3_days`` is every third day, and any other text is ordered each day."""
    assert _ordered_tests("daily", 2, 0.0) == []
    assert _ordered_tests(None, 2, 0.0) == []
    assert len(_ordered_tests("daily", 2, 1.0)) == 1
    assert _ordered_tests("every_3_days", 2, 1.0) == []
    assert len(_ordered_tests("every_3_days", 3, 1.0)) == 1
    assert len(_ordered_tests("q6h_first_24h_then_daily", 2, 0.0)) == 1
