"""The daily I/O record's IV intake is the volume of the day's charted IV administrations
(Issue #4888): a continuous infusion is its rate times the time it ran, a bolus or a diluted
dose its volume, and the patient-state draw is only the fallback of a day with no IV dose."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from clinosim.modules.observation.iv_intake import iv_intake_ml, load_iv_intake_rules, reconcile_iv_intake
from clinosim.types.encounter import IntakeOutputRecord, MedicationAdministration, Order

DAY = date(2026, 1, 10)


def _dose(order_id: str, at: datetime, dose: str, drug_id: str = "", route: str = "IV", status: str = "given"):
    return MedicationAdministration(
        order_id=order_id,
        drug_name=drug_id,
        drug_id=drug_id,
        scheduled_datetime=at,
        actual_datetime=at,
        status=status,
        dose=dose,
        route=route,
    )


def _order(order_id: str, **kw) -> Order:
    return Order(order_id=order_id, **kw)


def test_six_hour_infusion_of_500_ml_per_hour_is_3000_ml():
    start = datetime(2026, 1, 10, 6, 0)
    until = start + timedelta(hours=6)
    # q4h slots: 06:00 and 10:00 (the 12:00 slot is at the end and not given)
    mars = [
        _dose("O1", start, "500.0mL/h CONTINUOUS", "normal_saline"),
        _dose("O1", start + timedelta(hours=4), "500.0mL/h CONTINUOUS", "normal_saline"),
    ]
    orders = [_order("O1", administration_end=until)]
    assert iv_intake_ml(mars, orders, DAY, weight_kg=70.0) == 3000


def test_infusion_without_end_runs_to_midnight():
    mars = [_dose("O1", datetime(2026, 1, 10, 20, 0), "125.0mL/h continuous", "lactated_ringer_solution")]
    assert iv_intake_ml(mars, [_order("O1")], DAY, weight_kg=70.0) == 500  # 20:00 to 24:00


def test_infusion_continuing_from_the_day_before_is_counted_from_midnight():
    mars = [
        _dose("O1", datetime(2026, 1, 9, 20, 0), "100.0mL/h CONTINUOUS", "normal_saline"),
        _dose("O1", datetime(2026, 1, 10, 0, 30), "100.0mL/h CONTINUOUS", "normal_saline"),
    ]
    # the first slot of the day is covered from 00:00, the slot runs to midnight: 24 h
    assert iv_intake_ml(mars, [_order("O1")], DAY, weight_kg=70.0) == 2400


def test_volume_dose_counts_its_volume_and_a_drug_dose_its_diluent():
    rules = load_iv_intake_rules()
    mars = [
        _dose("B", datetime(2026, 1, 10, 9, 0), "238.0mL ONCE", "normal_saline"),
        _dose("A", datetime(2026, 1, 10, 10, 0), "4.5g Q6H", "piperacillin_tazobactam"),
        _dose("C", datetime(2026, 1, 10, 10, 5), "1.0L ONCE", "normal_saline"),
    ]
    assert iv_intake_ml(mars, [], DAY, weight_kg=70.0) == 238 + rules.intermittent_diluent_ml + 1000


def test_per_kg_rate_uses_the_weight():
    mars = [_dose("O1", datetime(2026, 1, 10, 22, 0), "15.0mL/kg/h CONTINUOUS", "normal_saline")]
    assert iv_intake_ml(mars, [_order("O1")], DAY, weight_kg=60.0) == 1800  # 900 mL/h for 2 h


def test_not_given_and_not_iv_doses_are_not_counted_and_no_dose_is_none():
    mars = [
        _dose("A", datetime(2026, 1, 10, 9, 0), "4.5g Q6H", "piperacillin_tazobactam", status="held"),
        _dose("P", datetime(2026, 1, 10, 9, 0), "500mg TID", "acetaminophen", route="PO"),
        _dose("Y", datetime(2026, 1, 11, 9, 0), "4.5g Q6H", "piperacillin_tazobactam"),
    ]
    assert iv_intake_ml(mars, [], DAY, weight_kg=70.0) is None


def test_reconcile_overwrites_a_day_with_doses_and_keeps_a_day_without():
    io = [
        IntakeOutputRecord(date=DAY, intake_iv_ml=2200, intake_oral_ml=500, output_urine_ml=900, net_balance_ml=1000),
        IntakeOutputRecord(date=DAY + timedelta(days=1), intake_iv_ml=800, net_balance_ml=300),
    ]
    mars = [_dose("B", datetime(2026, 1, 10, 9, 0), "500.0mL ONCE", "normal_saline")]
    out = reconcile_iv_intake(io, mars, [], weight_kg=70.0)
    assert [r.intake_iv_ml for r in out] == [500, 800]
    assert out[0].net_balance_ml == 1000 + (500 - 2200)  # the net follows the intake
    assert out[1].net_balance_ml == 300
