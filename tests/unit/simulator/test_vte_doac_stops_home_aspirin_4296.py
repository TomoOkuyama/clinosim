"""Issue #4296: a venous thromboembolism treated in the stay gets its DOAC, and the running
aspirin is the drug that stops, as the discharge prescription of the same stay decides.

The complication's oral DOAC used to be refused beside a running home aspirin
(``doac-plus-aspirin``), the aspirin was charted on, and the discharge prescription then
listed the DOAC without the aspirin. The rule now keeps the DOAC (``keeps``): the aspirin is
stopped from the treatment's order time with a stop marker and a ``switch`` entry, on every
path that places a DOAC through the stay's gate.
"""

from __future__ import annotations

import pytest

from clinosim.modules.order.medication_course import running_order
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.patient import HomeMedication
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    ONSET_ORDER,
    _fire,
    _meds,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit


def _home(name: str, order_id: str) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        ordered_datetime=ADMIT,
        status=OrderStatus.PLACED,
        dose_quantity=100.0,
        dose_unit="mg",
        frequency="daily",
        frequency_per_day=1,
        route="PO",
    )


def _on_home(country: str, *names: str):
    stay = _stay(country)
    stay.patient.current_medications = [HomeMedication(drug_name=n) for n in names]
    orders = [_home(n, f"ORD-E1-HM-0{i}") for i, n in enumerate(names, start=1)]
    return stay, _run(orders, creatinine=0.9)


def _stops(run):
    return [o for o in run.orders if o.display_name.startswith("DISCONTINUE:")]


@pytest.mark.parametrize(
    ("country", "anticoagulants", "doac"),
    [("japan", {"heparin", "edoxaban"}, "Edoxaban"), ("us", {"rivaroxaban"}, "Rivaroxaban")],
)
@pytest.mark.parametrize("complication", ["dvt", "pulmonary_embolism"])
def test_the_doac_is_ordered_and_the_aspirin_stopped(monkeypatch, country, anticoagulants, doac, complication):
    stay, run = _on_home(country, "Aspirin")
    _fire(monkeypatch, stay, run, complication)
    assert {o.drug_id for o in _meds(run, "anticoagulant")} == anticoagulants
    (stop,) = _stops(run)
    assert stop.display_name == "DISCONTINUE: Aspirin"
    assert stop.ordered_datetime == ONSET_ORDER
    assert running_order(run.orders, "Aspirin") is None
    log = stay.patient.safety_skip_log
    assert [e.verdict.rule_id for e in log if e.event_type == "avoid"] == []
    (entry,) = [e for e in log if e.event_type == "switch"]
    assert (entry.verdict.rule_id, entry.candidate_drug) == ("doac-plus-aspirin", "Aspirin")
    assert doac in entry.active_conflict
    assert entry.stopped_on_day == (ONSET_ORDER.date() - ADMIT.date()).days + 1


def test_the_aspirin_runs_on_when_the_doac_is_refused_for_another_rule(monkeypatch) -> None:
    """A P2Y12 inhibitor beside the DOAC is another rule (``doac-plus-p2y12``, no kept side): the
    DOAC is refused, the heparin runs on, and the aspirin is not stopped for a DOAC not given."""
    stay, run = _on_home("japan", "Aspirin", "Clopidogrel")
    _fire(monkeypatch, stay, run)
    assert {o.drug_id for o in _meds(run, "anticoagulant")} == {"heparin"}
    assert _stops(run) == []
    assert running_order(run.orders, "Aspirin") is not None
