"""Issue #4265: the stroke plan's anticoagulant replaces the aspirin bridge.

The antithrombotic plan of a cerebral infarction stay gives a patient with an
anticoagulant indication (atrial fibrillation) aspirin from the antiplatelet
start day and, on the anticoagulant start day, one step that stops the aspirin
and starts the anticoagulant. The drug-safety gate of that start checked the
anticoagulant against the aspirin the same step stops (``doac-plus-aspirin``,
``vka-plus-antiplatelet``) and rejected it, so no in-stay anticoagulant of the
plan was ever placed. The gate now sees the medications running after the
step's stops.
"""

from __future__ import annotations

import pytest

from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.simulator import daily_loop as dl
from clinosim.simulator.antithrombotic_plan import chosen_anticoagulant
from clinosim.types.encounter import OrderType
from tests.unit.simulator.test_complication_treatment_3864 import _run, _weight  # noqa: F401
from tests.unit.simulator.test_inpatient_edoxaban_reductions_4252 import _stroke_stay

pytestmark = pytest.mark.unit

_COUNTRY_KEY = {"JP": "japan", "US": "us"}


def _af_stroke(country: str, drug_id: str):
    """A moderate stroke stay of a 70 kg patient with atrial fibrillation and
    no home anticoagulant whose plan's anticoagulant is ``drug_id``."""
    key = _COUNTRY_KEY[country]
    stay = _stroke_stay(70.0)
    stay.country_key = key
    plan = stay.protocol.antithrombotic_plan
    for n in range(1, 200):
        if chosen_anticoagulant(stay.protocol, plan, key, "P1", f"E{n}")["drug_id"] == drug_id:
            stay.encounter_id = f"E{n}"
            return stay
    raise AssertionError(f"no encounter id picks {drug_id}")


def _medications(run, drug_id: str):
    return [
        o for o in run.orders if o.order_type == OrderType.MEDICATION and not is_stop_marker(o) and o.drug_id == drug_id
    ]


@pytest.mark.parametrize(
    ("country", "drug_id"), [("JP", "edoxaban"), ("JP", "warfarin"), ("US", "apixaban"), ("US", "warfarin")]
)
def test_the_anticoagulant_replaces_the_aspirin_bridge_on_its_start_day(country: str, drug_id: str) -> None:
    stay, run = _af_stroke(country, drug_id), _run()
    country_plan = stay.protocol.antithrombotic_plan.by_country[stay.country_key]
    dl._apply_antithrombotic_plan(stay, run, country_plan.antiplatelet_start_day)
    # The loading dose, then the maintenance order the stop names.
    loading, aspirin = _medications(run, "aspirin")
    assert aspirin.prior_order_id == loading.order_id

    dl._apply_antithrombotic_plan(stay, run, country_plan.anticoagulant_start_day["moderate"])

    (anticoagulant,) = _medications(run, drug_id)
    markers = [o for o in run.orders if is_stop_marker(o)]
    # One stop of the aspirin, the plan's own; the gate writes no second one.
    assert [(m.stops_order_id, m.stop_reason) for m in markers] == [(aspirin.order_id, "antithrombotic_plan")]
    assert run.orders.index(markers[0]) < run.orders.index(anticoagulant)
    assert anticoagulant.ordered_datetime == markers[0].ordered_datetime
    assert dl.running_medication_names(run) == [anticoagulant.display_name]
    assert not [e for e in stay.patient.safety_skip_log if drug_id in str(e).lower()]
