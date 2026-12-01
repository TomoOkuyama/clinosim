"""Issue #4316: the daily loop reviews the running antibiotics' renal dose once
the day's results are drawn, before the day's administrations are charted: an
admission antibiotic placed on the home creatinine of an AKI admission is
changed when the admission creatinine is resulted."""

from __future__ import annotations

import inspect
from datetime import timedelta

import pytest

from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.simulator import daily_loop as dl
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit


def _admission(drug: str, dose: str, minutes: int = 30):
    (order,) = protocol_medication_orders(
        {"drug_id": drug, "dose": dose},
        order_id=f"ORD-E1-ADM-M01-{drug[:8]}",
        encounter_id="E1",
        patient_id="P1",
        country="us",
        ordered_datetime=ADMIT + timedelta(minutes=minutes),
        ordered_by="DR1",
    )
    return order


def test_an_aki_admission_antibiotic_is_changed_when_the_panel_is_resulted() -> None:
    stay = _stay()
    order = _admission("meropenem", "2g IV q8h")
    run = _run(orders=[order], creatinine=4.0)
    run.rrt_last_session_day = None
    dl._decide_admission_renal_doses(stay, run)
    assert not order.renal_dose_adjusted
    dl._review_renal_doses(stay, run, 0)
    assert [o.order_id for o in run.orders][0] == order.order_id
    marker, replacement = run.orders[1:]
    assert marker.stops_order_id == order.order_id and marker.stop_reason == "renal_dose_change"
    assert replacement.prior_order_id == order.order_id and replacement.ordered_by == "DR1"
    assert (replacement.dose_quantity, replacement.frequency) == (1.0, "Q12H")
    dl._review_renal_doses(stay, run, 0)
    assert len(run.orders) == 3


def test_a_minor_is_not_reviewed() -> None:
    stay = _stay()
    stay.child = object()
    order = _admission("meropenem", "2g IV q8h")
    run = _run(orders=[order], creatinine=4.0)
    run.rrt_last_session_day = None
    dl._review_renal_doses(stay, run, 0)
    assert run.orders == [order]


def test_a_stay_with_a_dialysis_session_is_not_reviewed() -> None:
    """Modelling choice (Issue #4316): once the stay has had a hemodialysis
    session, the creatinine follows the sessions, not the kidneys, so the
    placement decision stands for the rest of the stay."""
    from clinosim import fired_counters

    stay = _stay()
    order = _admission("meropenem", "2g IV q8h")
    run = _run(orders=[order], creatinine=4.0)
    run.rrt_last_session_day = 0
    dl._decide_admission_renal_doses(stay, run)
    fired_counters.reset()
    dl._review_renal_doses(stay, run, 1)
    assert run.orders == [order]
    assert fired_counters.snapshot().get("renal.antibiotic_dose.review.skipped_renal_replacement") == 1


def test_the_review_follows_the_day_results_and_precedes_the_mar() -> None:
    source = inspect.getsource(dl._run_daily_loop)
    admission = source.index("_decide_admission_renal_doses(stay, run)")
    review = source.index("_review_renal_doses(stay, run, day)")
    assert admission < review < source.index("respond_to_hyperkalemia(") < source.index("generate_mar(")
