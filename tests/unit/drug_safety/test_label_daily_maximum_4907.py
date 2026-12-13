"""Issue #4907: no rolling 24 hours of a record holds more than the label's daily maximum of a drug
(acetaminophen 4 g, all routes and products), whatever the administration-time offsets are."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.drug_safety.daily_maximum import limit_to_daily_maximum
from clinosim.types.encounter import MedicationAdministration

pytestmark = pytest.mark.unit

DAY = datetime(2026, 4, 2)


def _ma(
    order: str, when: datetime, dose: str, drug: str = "Acetaminophen", status: str = "given"
) -> MedicationAdministration:
    return MedicationAdministration(
        order_id=order,
        drug_name=drug,
        scheduled_datetime=when,
        actual_datetime=when if status == "given" else None,
        status=status,
        dose=dose,
        route="IV",
    )


def _max_in_24h(mars: list[MedicationAdministration], per_dose_mg: dict[str, float]) -> float:
    given = sorted(
        (m.actual_datetime, per_dose_mg[m.order_id]) for m in mars if m.status == "given" and m.actual_datetime
    )
    return max(sum(mg for t, mg in given if s <= t < s + timedelta(hours=24)) for s, _ in given)


def test_jittered_q6h_doses_never_exceed_four_grams_in_any_24_hours() -> None:
    times = [(0, 2), (6, 13), (11, 42), (18, 5), (23, 55)]
    mars = [_ma("O1", DAY.replace(hour=h, minute=m), "1000mg IV Q6H") for h, m in times]
    mars.append(_ma("O1", DAY + timedelta(days=1, hours=6, minutes=3), "1000mg IV Q6H"))
    changed = limit_to_daily_maximum(mars)
    assert changed >= 1
    assert _max_in_24h(mars, {"O1": 1000.0}) <= 4000.0
    # a small delay, not a skipped dose
    assert all(m.status == "given" for m in mars)
    assert max(m.actual_datetime - m.scheduled_datetime for m in mars) <= timedelta(minutes=60)


def test_scheduled_and_as_needed_orders_share_the_daily_maximum() -> None:
    mars = [_ma("SCHED", DAY.replace(hour=h), "1000mg IV Q6H") for h in (0, 6, 12, 18)]
    mars += [_ma("PRN", DAY.replace(hour=h, minute=30), "500mg PO Q6H PRN") for h in (3, 9)]
    limit_to_daily_maximum(mars)
    assert _max_in_24h(mars, {"SCHED": 1000.0, "PRN": 500.0}) <= 4000.0
    # an over-limit dose that cannot wait is held with the reason
    held = [m for m in mars if m.status == "held"]
    assert held and all(m.actual_datetime is None and m.hold_reason for m in held)


def test_combination_product_counts_its_acetaminophen_content() -> None:
    mars = [_ma("A", DAY.replace(hour=h), "1000mg IV Q6H") for h in (0, 6, 12)]
    mars += [
        _ma("C", DAY.replace(hour=h, minute=20), "5/325mg PO Q6H PRN", "Oxycodone/Acetaminophen")
        for h in (14, 16, 18, 20)
    ]
    limit_to_daily_maximum(mars)
    total = 0.0
    given = sorted((m.actual_datetime, 1000.0 if m.order_id == "A" else 325.0) for m in mars if m.status == "given")
    for s, _ in given:
        total = max(total, sum(mg for t, mg in given if s <= t < s + timedelta(hours=24)))
    assert total <= 4000.0


def test_other_drugs_and_refused_doses_are_left_alone() -> None:
    mars = [_ma("X", DAY.replace(hour=h), "1000mg IV Q6H", "Ketorolac") for h in (0, 6, 12, 18, 23)]
    mars.append(_ma("O1", DAY, "1000mg IV Q6H", status="refused"))
    before = [(m.actual_datetime, m.status) for m in mars]
    assert limit_to_daily_maximum(mars) == 0
    assert [(m.actual_datetime, m.status) for m in mars] == before
