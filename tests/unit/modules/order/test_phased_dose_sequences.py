"""A dose text that states phases ("x21 days, then ...", "1 mg/min x6h, then 0.5 mg/min") is given phase by
phase, each phase starting where the one before ends, in every path that carries the drug past a phase end.

Before, the order engine kept only the first phase: rivaroxaban "15mg PO BID x21 days, then 20mg PO daily" was
charted and prescribed as 15 mg BID (or as the raw text with no cadence) with no end; amiodarone "150mg IV over
10min, then 1mg/min x6h, then 0.5mg/min" was charted as 150 mg every 4 hours; azithromycin "500mg PO day1, then
250mg PO days 2-5" as 500 mg daily for 5 days.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.order.dose_text import Phase, remaining_phase_text, split_phases
from clinosim.modules.order.engine import protocol_medication_orders

pytestmark = pytest.mark.unit

_AT = datetime(2026, 3, 2, 9, 30)


def _orders(drug_id: str, dose: str, route: str = "PO"):
    return protocol_medication_orders(
        {"drug_id": drug_id, "dose": dose, "route": route},
        order_id="O1",
        encounter_id="E1",
        patient_id="P1",
        country="us",
        ordered_datetime=_AT,
        ordered_by="",
    )


def test_phases_are_read_with_their_lengths() -> None:
    assert split_phases("15mg PO BID x21 days, then 20mg PO daily") == [
        Phase("15mg PO BID", timedelta(days=21)),
        Phase("20mg PO daily", None),
    ]
    assert split_phases("15mg PO BID x21d then 20mg daily")[0].length == timedelta(days=21)
    assert split_phases("150mg IV over 10min, then 1mg/min x6h, then 0.5mg/min") == [
        Phase("150mg IV", timedelta(minutes=10)),
        Phase("1mg/min", timedelta(hours=6)),
        Phase("0.5mg/min", None),
    ]
    assert split_phases("500mg PO day1, then 250mg PO days 2-5") == [
        Phase("500mg PO", timedelta(days=1)),
        Phase("250mg PO", timedelta(days=4)),
    ]


@pytest.mark.parametrize(
    "text",
    ["300mg loading, then 75mg PO daily", "80 U/kg IV bolus, then 18 U/kg/h", "500mg PO daily x5 days", "5mg PO daily"],
)
def test_other_dose_texts_are_not_phased(text: str) -> None:
    assert split_phases(text) is None


def test_the_remainder_of_a_regimen_after_days_taken() -> None:
    text = "15mg PO BID x21 days, then 20mg PO daily"
    assert remaining_phase_text(text, 0) == text
    assert remaining_phase_text(text, 3) == "15mg PO BID x18 days, then 20mg PO daily"
    assert remaining_phase_text(text, 21) == "20mg PO daily"
    assert remaining_phase_text(text, 40) == "20mg PO daily"
    assert remaining_phase_text("5mg PO daily", 9) == "5mg PO daily"


def test_rivaroxaban_is_two_orders_the_later_starting_at_day_21() -> None:
    first, later = _orders("rivaroxaban", "15mg PO BID x21 days, then 20mg PO daily")
    assert (first.dose_quantity, first.frequency) == (15.0, "BID")
    assert (later.dose_quantity, later.frequency) == (20.0, "DAILY")
    start = datetime(2026, 3, 2)
    assert first.administration_end == start + timedelta(days=21) == later.administration_start
    assert later.administration_end is None
    assert later.prior_order_id == first.order_id


def test_amiodarone_is_a_bolus_then_two_infusion_rates() -> None:
    bolus, high, low = _orders("amiodarone", "150mg IV over 10min, then 1mg/min x6h, then 0.5mg/min", "IV")
    assert (bolus.dose_quantity, bolus.dose_unit, bolus.single_dose) == (150.0, "mg", True)
    assert (high.dose_quantity, high.dose_unit, high.frequency) == (1.0, "mg/min", "CONTINUOUS")
    assert (low.dose_quantity, low.dose_unit, low.frequency) == (0.5, "mg/min", "CONTINUOUS")
    assert high.administration_start == _AT + timedelta(minutes=10)
    assert high.administration_end == low.administration_start == high.administration_start + timedelta(hours=6)
    assert low.administration_end is None


def test_azithromycin_is_500_mg_on_day_one_then_250_mg_for_four_days() -> None:
    first, later = _orders("azithromycin", "500mg PO day1, then 250mg PO days 2-5")
    assert (first.dose_quantity, later.dose_quantity) == (500.0, 250.0)
    assert later.administration_start == datetime(2026, 3, 3) == first.administration_end
    assert later.administration_end == datetime(2026, 3, 7)


def test_a_regimen_is_stated_as_of_the_day_of_a_later_prescription() -> None:
    from datetime import date

    from clinosim.modules.order.dose_text import phased_dose_on

    text = "15mg PO BID x21 days, then 20mg PO daily"
    assert phased_dose_on(text, "2026-03-02", date(2026, 3, 5)) == "15mg PO BID x18 days, then 20mg PO daily"
    assert phased_dose_on(text, "2026-03-02", date(2026, 4, 30)) == "20mg PO daily"
    assert phased_dose_on(text, "", date(2026, 4, 30)) == text
    assert phased_dose_on("5mg PO daily", "2026-03-02", date(2026, 4, 30)) == "5mg PO daily"
