"""Issue #4421: the in-stay renal review does not flip an antibiotic between
bands on the day-to-day variation of the creatinine. An order a review
replaced is held for ``review_stability.dwell_days`` unless the clearance moves
``min_band_steps`` band edges (a modelling choice of clinosim, stated in
``renal_antibiotic_dosing.yaml``); a sustained change is still applied."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim import fired_counters
from clinosim.modules.order.engine import enrich_medication_order, protocol_medication_orders
from clinosim.modules.renal.renal_antibiotic_dose import (
    RenalDoseContext,
    RenalDoseReview,
    _load_rules,
    apply_renal_dose_at_placement,
    review_renal_dose,
)
from clinosim.types.encounter import Order, OrderResult

pytestmark = pytest.mark.unit

_ADM = datetime(2026, 3, 28, 15, 0)
_FIRST_DOSE = _ADM + timedelta(hours=1)


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda patient, *args, **kwargs: patient.weight_kg,
    )


def _subject() -> SimpleNamespace:
    return SimpleNamespace(
        patient_id="P1",
        age=70,
        sex="M",
        date_of_birth=date(1956, 3, 28),
        weight_kg=70.0,
        height_cm=170.0,
        current_medications=[],
        baseline_vitals=None,
    )


def _result(value: float, at: datetime) -> OrderResult:
    return OrderResult(result_datetime=at, performed_by="T", lab_name="Creatinine", value=value, unit="mg/dL", flag="")


def _meropenem() -> Order:
    (order,) = protocol_medication_orders(
        {"drug_id": "meropenem", "dose": "1g IV q8h"},
        order_id="ORD-E1-ADM-M01",
        encounter_id="E1",
        patient_id="P1",
        country="US",
        ordered_datetime=_ADM + timedelta(minutes=30),
        ordered_by="DR",
    )
    enrich_medication_order(order)
    return order


def _placed(creatinine: float) -> Order:
    order = _meropenem()
    context = RenalDoseContext([_result(creatinine, _ADM)], "US")
    assert apply_renal_dose_at_placement(order, _subject(), _ADM, _FIRST_DOSE, context)
    return order


def _review(order: Order, series: list[tuple[float, float]], last_change_at: datetime | None = None):
    """The review of ``order`` given ``(hours after admission, creatinine)``."""
    context = RenalDoseContext([_result(v, _ADM + timedelta(hours=h)) for h, v in series], "US")
    return review_renal_dose(
        order, _subject(), _ADM, context, decided_at=_FIRST_DOSE, disease_id="", last_change_at=last_change_at
    )


def _replaced(review: RenalDoseReview) -> Order:
    """The replacement order a review gives, as the order module writes it."""
    assert review.regimen is not None
    review.regimen.ordered_datetime = review.result_datetime
    return review.regimen


def test_the_stability_rule_is_stated_in_the_yaml() -> None:
    stability = _load_rules().review_stability
    assert (stability.dwell_days, stability.min_band_steps) == (3, 2)
    yaml_text = open("clinosim/modules/renal/reference_data/renal_antibiotic_dosing.yaml", encoding="utf-8").read()
    assert "MODELLING CHOICE OF" in yaml_text and "CLINOSIM" in yaml_text


def test_a_creatinine_oscillating_across_a_boundary_gives_one_change_not_three() -> None:
    # Creatinine 1.0 (clearance 68) places the written 1 g q8h; 2.0 (34) is the q12h band.
    placed = _placed(1.0)
    assert (placed.dose_quantity, placed.frequency) == (1.0, "q8h")
    first = _review(placed, [(0, 1.0), (24, 2.0)])
    assert first is not None and first.regimen is not None and first.regimen.frequency == "q12h"
    running = _replaced(first)
    fired_counters.reset()
    # The next day's result is back across the boundary (68 again): held.
    assert _review(running, [(0, 1.0), (24, 2.0), (48, 1.0)], first.result_datetime) is None
    assert fired_counters.snapshot().get("renal.antibiotic_dose.review.dwell_held") == 1
    # And on to a further day inside the dwell: still held.
    assert _review(running, [(0, 1.0), (24, 2.0), (48, 1.0), (60, 2.0)], first.result_datetime) is None


def test_a_sustained_change_is_applied_once_the_dwell_is_over() -> None:
    placed = _placed(1.0)
    first = _review(placed, [(0, 1.0), (24, 2.0)])
    assert first is not None
    running = _replaced(first)
    # Creatinine back to 1.0 and staying there: applied from the first result after the dwell.
    after = _review(running, [(24, 2.0), (48, 1.0), (24 + 24 * 3 + 1, 1.0)], first.result_datetime)
    assert after is not None and after.regimen is not None
    assert (after.regimen.dose_quantity, after.regimen.frequency) == (1.0, "q8h")


def test_a_clearance_two_band_edges_away_is_applied_inside_the_dwell() -> None:
    placed = _placed(1.0)
    first = _review(placed, [(0, 1.0), (24, 2.0)])
    assert first is not None
    running = _replaced(first)
    # Creatinine 9.0 gives a clearance of 7: below the edges 25 and 9 from 34 (two steps).
    worse = _review(running, [(24, 2.0), (48, 9.0)], first.result_datetime)
    assert worse is not None and worse.regimen is not None
    assert (worse.regimen.dose_quantity, worse.regimen.frequency) == (500.0, "daily")


def test_an_order_no_review_has_replaced_is_not_held() -> None:
    placed = _placed(1.0)
    review = _review(placed, [(0, 1.0), (24, 2.0)], last_change_at=None)
    assert review is not None


def test_the_edges_counted_are_those_of_the_orders_bands() -> None:
    from clinosim.modules.renal.renal_antibiotic_dose import _band_steps, _rule

    order = _meropenem()
    rule = _rule(order, "US")
    assert rule is not None
    assert _band_steps(rule, order, 34, 34) == 0
    assert _band_steps(rule, order, 34, 68) == 1  # the 50 edge
    assert _band_steps(rule, order, 68, 7) == 3  # 50, 25 and 9
    assert _band_steps(rule, order, 51, 80) == 0  # both above the last band
