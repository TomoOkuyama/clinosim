"""A draw carries each analyte once (Issue #4040; lab-orders spec, one analyte per draw).

The chronic-condition monitoring tests of a stay are listed per condition and
per drug, so several name the same analyte (potassium for an ACE inhibitor and a
potassium-sparing diuretic); and the first slot of a scheduled four-times-daily
test (06:00) is the morning draw, which may hold the analyte in a panel.
"""

from __future__ import annotations

from datetime import datetime

from clinosim.modules.observation.order_routing import placed_lab_analytes
from clinosim.simulator.medication_pipeline import _place_chronic_monitoring_orders
from clinosim.types.encounter import Order, OrderStatus, OrderType

ADMIT = datetime(2025, 9, 1, 14, 0)
DAY = 2
SIX = datetime(2025, 9, 3, 6, 0)


def lab(name: str, when: datetime = SIX) -> Order:
    return Order(
        order_id=f"ORD-E-{name}-{when:%H%M}",
        patient_id="P",
        order_type=OrderType.LAB,
        display_name=name,
        ordered_datetime=when,
        status=OrderStatus.PLACED,
    )


def place(monitoring: list[dict], placed: list[Order] | None = None) -> list[Order]:
    return _place_chronic_monitoring_orders(
        monitoring, "P", DAY, ADMIT, None, encounter_id="E", ordered_by="DR", placed_orders=placed or []
    )


def test_a_daily_test_named_by_two_conditions_is_ordered_once() -> None:
    orders = place([{"test": "K"}, {"test": "Creatinine"}, {"test": "Creatinine"}, {"test": "K"}])
    assert sorted(o.display_name for o in orders) == ["Creatinine", "K"]


def test_a_scheduled_slot_at_the_morning_draw_is_not_ordered_beside_a_panel_that_holds_the_analyte() -> None:
    orders = place([{"test": "Glucose", "frequency": "qid"}], placed=[lab("BMP")])
    assert [o.ordered_datetime.hour for o in orders] == [11, 17, 21]


def test_a_scheduled_slot_at_another_time_is_a_different_draw() -> None:
    orders = place([{"test": "Glucose", "frequency": "qid"}], placed=[lab("BMP", datetime(2025, 9, 3, 7, 15))])
    assert [o.ordered_datetime.hour for o in orders] == [6, 11, 17, 21]


def test_two_scheduled_tests_of_one_analyte_share_each_slot() -> None:
    orders = place([{"test": "Glucose", "frequency": "tid"}, {"test": "Glucose", "frequency": "tid"}])
    assert [o.ordered_datetime.hour for o in orders] == [8, 14, 20]


def test_no_draw_of_the_result_holds_an_analyte_twice() -> None:
    monitoring = [{"test": "K"}, {"test": "Glucose", "frequency": "qid"}, {"test": "Creatinine"}, {"test": "K"}]
    placed = [lab("BMP")]
    orders = place(monitoring, placed)
    for hour in (6, 11, 17, 21):
        at = datetime(2025, 9, 3, hour, 0)
        every = [*placed, *orders]
        in_draw = [o for o in every if o.ordered_datetime == at]
        analytes = [a for o in in_draw for a in sorted(placed_lab_analytes([o], at))]
        assert len(analytes) == len(set(analytes)), (hour, analytes)
