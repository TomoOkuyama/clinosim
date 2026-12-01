"""Issue #4316: the post-encounter stop flip stops the order a renal dose
change replaced, but a dose change is not a treatment change: it logs no
"discontinued" safety entry (the daily note states the dose change instead),
and a later real stop of the drug is still logged with its own reason."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.order.discontinue_flip import enrich_discontinue_flip
from clinosim.modules.order.stop_marker import (
    STOP_REASON_ARCHETYPE_SWITCH,
    STOP_REASON_RENAL_DOSE_CHANGE,
    stop_marker_order,
)
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.enricher import EnricherContext

pytestmark = pytest.mark.unit

ADMIT = datetime(2024, 6, 15, 17, 0)
_RENAL = "Day 0: Meropenem dose and interval changed for renal function (CrCl 16 mL/min)"


def _med(order_id: str, hours: float, prior: str = "") -> Order:
    return Order(
        order_id=order_id,
        order_type=OrderType.MEDICATION,
        display_name="Meropenem",
        drug_id="meropenem",
        ordered_datetime=ADMIT + timedelta(hours=hours),
        status=OrderStatus.PLACED,
        prior_order_id=prior,
    )


def _stop(stops: str, hours: float, reason: str, label: str, intent: str) -> Order:
    return stop_marker_order(
        "Meropenem",
        stops_order_id=stops,
        stop_reason=reason,
        encounter_id="ENC-4316",
        day=int(hours // 24),
        label=label,
        patient_id="P1",
        ordered_datetime=ADMIT + timedelta(hours=hours),
        urgency="routine",
        clinical_intent=intent,
        clinical_intent_ja="",
    )


def _flip(orders: list[Order]) -> list:
    encounter = SimpleNamespace(encounter_id="ENC-4316", admission_datetime=ADMIT)
    patient = SimpleNamespace(safety_skip_log=[])
    rec = SimpleNamespace(orders=orders, encounter=encounter, encounters=[encounter], patient=patient)
    enrich_discontinue_flip(EnricherContext(config=SimpleNamespace(country="US"), master_seed=0, records=[rec]))
    return patient.safety_skip_log


def test_a_dose_change_stops_the_replaced_order_and_logs_no_discontinuation() -> None:
    first = _med("ORD-ENC-4316-ADM-M01", 1)
    change = _stop(first.order_id, 2, STOP_REASON_RENAL_DOSE_CHANGE, "RENAL0", _RENAL)
    new = _med("ORD-ENC-4316-RENAL0-D0-meropene", 2, prior=first.order_id)
    log = _flip([first, change, new])
    assert first.status == OrderStatus.STOPPED and new.status == OrderStatus.PLACED
    assert log == []


def test_a_later_stop_of_the_changed_drug_is_logged() -> None:
    first = _med("ORD-ENC-4316-ADM-M01", 1)
    change = _stop(first.order_id, 2, STOP_REASON_RENAL_DOSE_CHANGE, "RENAL0", _RENAL)
    new = _med("ORD-ENC-4316-RENAL0-D0-meropene", 2, prior=first.order_id)
    stop = _stop(new.order_id, 72, STOP_REASON_ARCHETYPE_SWITCH, "0", "Day 3 treatment_resistant: stop Meropenem")
    log = _flip([first, change, new, stop])
    assert first.status == new.status == OrderStatus.STOPPED
    assert len(log) == 1 and log[0].stopped_on_day == 4
    assert log[0].context_hint == "Day 3 treatment_resistant: stop Meropenem"
