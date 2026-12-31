"""Issue #4393: an order the day loop builds carries the stay's encounter id at placement.

The archetype start order was built without ``encounter_id`` (``attach_orders``
filled it in after the stay), so the renal dose decided when it was placed
(Issue #4179) took the clearance with the weight of encounter id ``""`` rather
than the weight charted on the stay. Every order of the day loop (the
archetype's start, device and procedure orders and work-up, a complication's
monitoring order, the diet and non-invasive-ventilation orders) now sets
``encounter_id=stay.encounter_id`` when it is built. Draws nothing.
"""

from __future__ import annotations

import pytest

from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import OrderType
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    _run,
    _stay,
)

pytestmark = pytest.mark.unit

_STAY_WEIGHT_KG = 70.0
_EMPTY_ID_WEIGHT_KG = 50.0


@pytest.fixture
def _encounter_weight(monkeypatch):
    """The weight charted on encounter ``E1`` differs from that of encounter id ``""``."""
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda patient, encounter_id, *args, **kwargs: _STAY_WEIGHT_KG if encounter_id == "E1" else _EMPTY_ID_WEIGHT_KG,
    )


def test_an_archetype_start_antibiotic_is_dosed_with_the_weight_charted_on_the_stay(_encounter_weight) -> None:
    from clinosim.modules.renal.renal_antibiotic_dose import clearance_of_creatinine

    stay, run = _stay(), _run(creatinine=4.0)
    dl._start_archetype_treatments(stay, run, 3, {"start": {"us": [{"drug_id": "meropenem", "dose": "2g IV q8h"}]}})
    (order,) = run.orders
    assert order.encounter_id == "E1"
    on_stay = clearance_of_creatinine(stay.patient, "E1", stay.admission_datetime, 4.0, "us")
    on_empty = clearance_of_creatinine(stay.patient, "", stay.admission_datetime, 4.0, "us")
    assert round(on_stay, 1) != round(on_empty, 1)
    assert order.renal_crcl_ml_per_minute == round(on_stay, 1)


def test_every_order_built_by_the_archetype_steps_carries_the_stay_encounter_id() -> None:
    stay, run = _stay(), _run()
    dl._start_archetype_treatments(
        stay,
        run,
        3,
        {
            "start": {
                "all": [
                    {"drug_id": "meropenem", "dose": "1g IV q8h"},
                    {"drug_name": "NIV_BiPAP", "dose": ""},
                    {"procedure": "Thoracentesis", "detail": "ultrasound guided"},
                ]
            }
        },
    )
    dl._add_archetype_workup(stay, run, 3, {"add_labs": ["Lactate", "CRP"], "add_imaging": ["Chest CT"]})
    kinds = {o.order_type for o in run.orders}
    assert {OrderType.MEDICATION, OrderType.PROCEDURE, OrderType.IMAGING} <= kinds
    assert len(run.orders) >= 5
    assert [o.order_id for o in run.orders if o.encounter_id != "E1"] == []


def test_a_diet_order_carries_the_stay_encounter_id() -> None:
    from datetime import timedelta

    stay, run = _stay(), _run()
    run.prev_diet = None
    dl._append_diet_order(stay, run, 2, "NPO", stay.admission_datetime + timedelta(days=2))
    (order,) = run.orders
    assert order.order_type == OrderType.DIET and order.encounter_id == "E1"
