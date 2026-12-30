"""Issue #4402: the basal insulin of a resolved ketoacidosis is given before the
insulin infusion stops.

The consensus report on hyperglycaemic crises in adults (Diabetes Care 2024,
PMC11343900) states "it is important to allow an overlap of 1–2 h between the
administration of subcutaneous insulin and the discontinuation of intravenous
insulin" and that basal insulin is "initiated at least 1–2 h before cessation
of intravenous insulin infusion". The basal order of the transition is placed
at the start of the hospital day and the infusions end ``overlap_hours`` later,
so its first dose is charted at the order time (``first_dose_at_start``), not
at the daily slot (08:00, six hours after the infusion stopped); the next doses
follow every 24 hours at that time (Issue #4440). A stay discharged on the day of the transition gets
that first dose charted too, with the other doses of the discharge day (Issue #4430).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.metabolic.ketoacidosis_resolution import load_ketoacidosis_resolution_rules
from clinosim.modules.metabolic.ketoacidosis_transition import ketoacidosis_subcutaneous_orders
from clinosim.modules.order.mar import generate_mar
from clinosim.simulator import daily_loop as dl
from clinosim.types.staff import StaffRoster

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 1, 1, 14, 30)
DAY = 2
DAY_START = datetime(2026, 1, 3, 0, 0)


def _basal(country_key: str = "us"):  # type: ignore[no-untyped-def]
    orders = ketoacidosis_subcutaneous_orders(
        load_disease_protocol("diabetic_ketoacidosis").drugs or {},
        country_key=country_key,
        encounter_id="ENC-1",
        patient_id="P-1",
        attending_id="PR-1",
        day=DAY,
        day_start=DAY_START,
        home_meds=[],
        weight_kg=lambda: 70.0,
    )
    assert orders is not None and len(orders) == 1
    return orders[0]


def _mar(order, day: int) -> list:  # type: ignore[no-untyped-def]
    patient = SimpleNamespace(patient_id="P-1", current_medications=[], age=34, baseline_vitals=None)
    return generate_mar(patient, [order], day, ADMIT, roster=StaffRoster(), rng=np.random.default_rng(day))


@pytest.mark.parametrize("country_key", ["us", "japan"])
def test_basal_order_is_first_given_at_its_order_time(country_key: str) -> None:
    order = _basal(country_key)
    assert order.administration_start == DAY_START
    assert order.first_dose_at_start is True


@pytest.mark.parametrize("country_key", ["us", "japan"])
def test_first_basal_dose_is_charted_before_the_infusion_stop(country_key: str) -> None:
    order = _basal(country_key)
    stop = DAY_START + timedelta(hours=load_ketoacidosis_resolution_rules().overlap_hours)
    doses = _mar(order, DAY)
    # One dose on the transition day: at the order time, the overlap before the
    # infusions end; the 08:00 daily slot is within the spacing after it.
    assert [m.scheduled_datetime for m in doses] == [DAY_START]
    assert doses[0].scheduled_datetime + timedelta(hours=load_ketoacidosis_resolution_rules().overlap_hours) == stop
    # The next dose 24 hours after the first, at its clock time (Issue #4440;
    # was the 08:00 slot of the next day, 32 hours after the first).
    assert [m.scheduled_datetime for m in _mar(order, DAY + 1)] == [DAY_START + timedelta(days=1)]
    # Nothing before the order.
    assert _mar(order, DAY - 1) == []


def _discharge_day_stay():  # type: ignore[no-untyped-def]
    return SimpleNamespace(
        disease_id="diabetic_ketoacidosis",
        admission_datetime=ADMIT,
        patient=SimpleNamespace(patient_id="P-1", baseline_chronic_medications=[], current_medications=[]),
        protocol=SimpleNamespace(drugs={}),
        country_key="us",
        encounter_id="ENC-1",
        attending_id="PR-1",
    )


@pytest.mark.parametrize("discharge_day", [True, False])
def test_transition_leaves_the_basal_dose_to_the_day_mar(monkeypatch: pytest.MonkeyPatch, discharge_day: bool) -> None:
    """The transition charts no dose itself: on a loop day the day's MAR call
    charts the placed basal order, on the discharge day the discharge day's MAR
    (``_discharge_day_doses``, Issue #4430; it was charted here before). The
    discharge-day case is counted."""
    basal = _basal()
    charted: list[tuple] = []
    monkeypatch.setattr(dl, "ketoacidosis_transition_time", lambda orders, results, day_start: day_start)
    monkeypatch.setattr(dl, "ketoacidosis_subcutaneous_orders", lambda *a, **k: [basal])
    monkeypatch.setattr(dl, "_place_medication_orders", lambda stay, run, orders: list(orders))
    monkeypatch.setattr(dl, "stop_ketoacidosis_infusions", lambda *a, **k: [])
    monkeypatch.setattr(dl, "chart_new_orders", lambda stay, run, orders, day: charted.append((list(orders), day)))
    run = SimpleNamespace(orders=[], lab_results=[])
    fired_counters.reset()
    dl._transition_ketoacidosis_to_subcutaneous(_discharge_day_stay(), run, DAY, discharge_day=discharge_day)
    assert charted == []
    assert fired_counters.snapshot().get("ketoacidosis.basal_first_dose.charted_on_discharge_day", 0) == int(
        discharge_day
    )
